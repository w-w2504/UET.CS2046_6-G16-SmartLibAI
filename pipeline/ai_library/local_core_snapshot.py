"""Build a localhost-only snapshot for catalog, E5 Search, Recommendation and Reader."""

from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from time import monotonic
from uuid import uuid4

import click
import faiss
import numpy as np

from ai_library.book_embeddings import book_text
from ai_library.catalog_sqlite import import_catalog_to_sqlite
from ai_library.classroom_demo import LOCAL_CORE_KIND
from ai_library.collation import get_icu_versions
from ai_library.e5_encoder import E5Encoder, embedding_config, validate_vectors
from ai_library.importer import validate_and_load_batch
from ai_library.reader_snapshot import ROOT, digest


def _reuse_vectors(snapshot: Path, manifest: dict) -> dict:
    artifacts = {entry["path"]: entry for entry in manifest["files"]}
    payload = {}
    for name in ("books.faiss", "mapping.jsonl"):
        entry = artifacts[name]
        blob = (snapshot / name).read_bytes()
        if digest(blob) != entry["sha256"] or len(blob) != entry["size_bytes"]:
            raise ValueError(f"Hash hoặc kích thước artefact r8 sai: {name}")
        payload[name] = blob
    if manifest["embedding"] != embedding_config():
        raise ValueError("Cấu hình E5 của snapshot nguồn khác cấu hình đang dùng")
    rows = [json.loads(line) for line in payload["mapping.jsonl"].splitlines()]
    index = faiss.deserialize_index(np.frombuffer(payload["books.faiss"], dtype=np.uint8).copy())
    if not isinstance(index, faiss.IndexFlatIP) or index.ntotal != len(rows):
        raise ValueError("FAISS và mapping của snapshot nguồn không khớp")
    vectors = index.reconstruct_n(0, index.ntotal)
    validate_vectors(vectors, len(rows))
    result = {}
    for position, row in enumerate(rows):
        if (row["snapshot_id"] != manifest["snapshot_id"] or row["index_name"] != "books"
                or row["row_id"] != position or row["object_id"] in result):
            raise ValueError("Mapping của snapshot nguồn sai ID hoặc thứ tự")
        result[row["object_id"]] = (row["content_hash"], vectors[position])
    return result


def build_local_core(
    batch: Path, taxonomy: Path, reader: Path, search: Path, output: Path, *, model_root: Path,
) -> dict:
    sys.path.insert(0, str(ROOT / "api"))
    from src.services.catalog import (
        CatalogHandle, ID_PATTERN, REQUIRED_COLUMNS, dataset_hash, open_catalog, validate_manifest,
    )
    from src.services.eligibility import eligible_book_ids

    sid = output.name
    if not ID_PATTERN.fullmatch(sid) or output.exists() or output.is_symlink():
        raise ValueError("Cần ID snapshot mới và thư mục đích chưa tồn tại")
    inputs = [batch / "catalog.jsonl", taxonomy, reader / "manifest.json",
              reader / "catalog.sqlite", search / "manifest.json"]
    fingerprints = {path: digest(path.read_bytes()) for path in inputs}
    report, data = validate_and_load_batch(batch, taxonomy_path=taxonomy, metadata_only=True)
    books = data["books"]
    if report.errors or not books or any(book.cover_url for book in books.values()):
        raise ValueError("Catalog đầu vào lỗi, rỗng hoặc có ảnh bìa ngoài phạm vi")
    fulltext_ids = {bid for bid, book in books.items() if book.fulltext_approved}
    with open_catalog(search, search.name, classroom_demo=True) as search_handle:
        search_manifest = search_handle.manifest
        existing = _reuse_vectors(search, search_manifest)
    with open_catalog(reader, reader.name) as reader_handle:
        reader_manifest = reader_handle.manifest
        reader_books = {row["book_id"]: row["work_id"] for row in reader_handle.rows(
            "SELECT book_id, work_id FROM books WHERE has_fulltext=1"
        )}
        source_fields = REQUIRED_COLUMNS["sources"].split()[1:]
        source_sql = "SELECT " + ", ".join(source_fields) + " FROM sources WHERE content_type='fulltext'"
        prior_sources = {tuple(row) for row in reader_handle.rows(source_sql)}
        reader_rows = {
            table: reader_handle.rows(f"SELECT {', '.join(REQUIRED_COLUMNS[table].split()[1:])} FROM {table}")
            for table in ("chapters", "paragraphs")
        }
    icu, cldr = get_icu_versions()
    collation = reader_manifest["collation"]
    if icu != collation["icu_version"] or cldr not in {"unknown", collation["cldr_version"]}:
        raise ValueError("Môi trường build cần cùng ICU/CLDR với Reader nguồn")
    if reader_books != {bid: books[bid].work_id for bid in fulltext_ids}:
        raise ValueError("Danh sách toàn văn và book_id/work_id khác snapshot Reader")
    # Bind full text to the exact sources already validated with the chapters.
    catalog_sources = {
        (source.source_id, bid, source.content_type, source.source_url, source.source_note,
         source.rights_status, source.rights_note, source.reviewed_at, source.reviewed_by)
        for bid, book in books.items() for source in book.sources if source.content_type == "fulltext"
    }
    if prior_sources != catalog_sources:
        raise ValueError("Nguồn toàn văn của catalog khác nguồn đã duyệt trong Reader")

    output.parent.mkdir(parents=True, exist_ok=True)
    stage = output.parent.resolve() / f".local-core-{uuid4().hex}"
    stage.mkdir()
    try:
        db_path = stage / "catalog.sqlite"
        report = import_catalog_to_sqlite(batch, db_path, snapshot_id=sid, taxonomy_path=taxonomy)
        if report.errors or report.valid["books"] != len(books):
            raise ValueError("Không thể nhập catalog vào SQLite")
        with closing(sqlite3.connect(db_path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.executemany(
                    "INSERT INTO sources VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    ((sid, *row) for row in sorted(prior_sources)),
                )
                db.executemany("UPDATE books SET has_fulltext=1 WHERE snapshot_id=? AND book_id=?",
                               ((sid, bid) for bid in fulltext_ids))
                for table, rows in reader_rows.items():
                    placeholders = ", ".join("?" for _ in REQUIRED_COLUMNS[table].split())
                    db.executemany(f"INSERT INTO {table} VALUES ({placeholders})",
                                   ((sid, *row) for row in rows))
            eligible = sorted(eligible_book_ids(db, sid))
            if not eligible or not fulltext_ids <= set(eligible):
                raise ValueError("Mô tả hoặc metadata chưa duyệt cho sách toàn văn")
            genres = {row[0]: row[1] for row in db.execute("SELECT code,label FROM taxonomy WHERE kind='genre'")}
            topics = {row[0]: row[1] for row in db.execute("SELECT code,label FROM taxonomy WHERE kind='topic'")}
            texts = {bid: book_text(books[bid], genres, topics) for bid in eligible}
            hashes = {bid: digest(text.encode()) for bid, text in texts.items()}
            reused = {bid: existing[bid][1] for bid in eligible if bid in existing and existing[bid][0] == hashes[bid]}
            missing = [bid for bid in eligible if bid not in reused]
            if missing:
                computed = E5Encoder(cache_dir=model_root / "hub").encode_passages([texts[bid] for bid in missing])
                reused.update(zip(missing, computed, strict=True))
            vectors = np.stack([reused[bid] for bid in eligible])
            validate_vectors(vectors, len(eligible))
            index = faiss.IndexFlatIP(vectors.shape[1])
            index.add(vectors)
            faiss.write_index(index, str(stage / "books.faiss"))
            mapping = [
                dict(snapshot_id=sid, index_name="books", row_id=position, object_id=bid, content_hash=hashes[bid])
                for position, bid in enumerate(eligible)
            ]
            with db:
                db.executemany(
                    "INSERT INTO vector_mapping VALUES (:snapshot_id,:index_name,:row_id,:object_id,:content_hash)", mapping,
                )
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Snapshot gộp bị lỗi khóa ngoại")
            work_count = db.execute("SELECT count(*) FROM works").fetchone()[0]

        (stage / "mapping.jsonl").write_text("".join(json.dumps(row) + "\n" for row in mapping),
                                            encoding="utf-8", newline="\n")
        files = [dict(path=name, sha256=digest((stage / name).read_bytes()), size_bytes=(stage / name).stat().st_size)
                 for name in ("catalog.sqlite", "books.faiss", "mapping.jsonl")]
        manifest = {
            "schema_version": 1, "snapshot_id": sid, "data_kind": LOCAL_CORE_KIND,
            "access_scope": "localhost_vietnam",
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "files": files, "dataset_hash": dataset_hash(files), "embedding": embedding_config(),
            "counts": {"book_count": len(books), "work_count": work_count,
                       "fulltext_work_count": len(set(reader_books.values())), "vector_count": {"books": len(eligible)}},
            "thresholds": {"search": search_manifest["thresholds"]["search"], "rag": None},
            "collation": reader_manifest["collation"], "chunking": reader_manifest["chunking"],
            "qa_config": reader_manifest["qa_config"], "lock_hashes": {},
            "code_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "capabilities": {"catalog": True, "reader": True, "search": True, "recommend": True, "rag": False},
            "source_manifests": {"catalog_sha256": fingerprints[batch / "catalog.jsonl"],
                                 "reader_sha256": fingerprints[reader / "manifest.json"],
                                 "search_sha256": fingerprints[search / "manifest.json"]},
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        # Offline validation uses the serving checks without the HTTP request deadline.
        deadline = monotonic() + 90
        validated = validate_manifest(stage, sid, deadline, allow_local_core=True)
        with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            db.row_factory = sqlite3.Row
            CatalogHandle(sid, db, validated, deadline).validate()
        if fingerprints != {path: digest(path.read_bytes()) for path in inputs}:
            raise ValueError("Tệp nguồn thay đổi trong quá trình build")
        if output.exists() or output.is_symlink():
            raise FileExistsError("Thư mục snapshot đã xuất hiện trong lúc build")
        stage.rename(output)
    finally:
        if stage.exists() and not stage.is_symlink() and stage.resolve().parent == output.parent.resolve():
            shutil.rmtree(stage)
    return {**manifest["counts"], "reused_vectors": len(eligible) - len(missing),
            "encoded_vectors": len(missing), "output": str(output)}


@click.command()
@click.option("--batch", type=click.Path(exists=True, file_okay=False, path_type=Path), default="data/raw")
@click.option("--taxonomy", type=click.Path(exists=True, dir_okay=False, path_type=Path), default="data/taxonomy.json")
@click.option("--reader", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--search", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--model-root", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--output-dir", type=click.Path(file_okay=False, path_type=Path), required=True)
def main(batch, taxonomy, reader, search, model_root, output_dir):
    """Gộp các bộ đã kiểm vào snapshot local cho một API."""
    try:
        result = build_local_core(batch, taxonomy, reader, search, output_dir, model_root=model_root)
    except (OSError, ValueError, KeyError, sqlite3.Error, RuntimeError) as error:
        raise click.ClickException(str(error)) from error
    click.echo(json.dumps(result))


if __name__ == "__main__":
    main()
