"""Build a public release from a verified SmartLibAI snapshot and a release review."""

from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sqlite3
import sys
from time import monotonic
from uuid import uuid4

import click
import faiss
import numpy as np

from ai_library.classroom_demo import LOCAL_CORE_KIND
from ai_library.e5_encoder import validate_vectors
from ai_library.local_core_snapshot import _reuse_vectors
from ai_library.reader_snapshot import ROOT, digest
from ai_library.schema import init_database


def _read_release_review(path: Path, source_sha: str, fulltext_ids: set[str]) -> tuple[dict, str]:
    payload = path.read_bytes()
    review = json.loads(payload)
    if (review.get("scope") != "public"
            or review.get("source_manifest_sha256") != source_sha
            or review.get("metadata_and_summary") != "all"
            or set(review.get("fulltext_book_ids", [])) != fulltext_ids):
        raise ValueError("Hồ sơ công khai không khớp phạm vi và danh sách nguồn của snapshot.")
    for key in ("reviewed_by", "reviewed_at", "basis"):
        if not isinstance(review.get(key), str) or not review[key].strip():
            raise ValueError(f"Hồ sơ công khai thiếu {key}.")
    return review, digest(payload)


def build_public_snapshot(source: Path, approval: Path, output: Path) -> dict:
    sys.path.insert(0, str(ROOT / "api"))
    from src.services.catalog import (
        CatalogHandle, ID_PATTERN, REQUIRED_COLUMNS, dataset_hash, validate_manifest,
    )
    from src.services.search import _validate_snapshot

    sid = output.name
    if not ID_PATTERN.fullmatch(sid) or output.exists() or output.is_symlink():
        raise ValueError("Cần ID snapshot mới và thư mục đích chưa tồn tại.")
    source_file = source / "manifest.json"
    source_sha = digest(source_file.read_bytes())
    deadline = monotonic() + 120
    original = validate_manifest(source, source.name, deadline, allow_local_core=True)
    if original.get("data_kind") != LOCAL_CORE_KIND:
        raise ValueError("Đầu vào phải là snapshot core đã kiểm.")
    existing_vectors = _reuse_vectors(source, original)
    source_db = source.resolve() / "catalog.sqlite"
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = output.parent.resolve() / f".public-{uuid4().hex}"
    stage.mkdir()
    try:
        db_path = stage / "catalog.sqlite"
        with closing(sqlite3.connect(f"{source_db.as_uri()}?mode=ro&immutable=1", uri=True)) as old:
            old.row_factory = sqlite3.Row
            CatalogHandle(source.name, old, original, deadline).validate()
            catalog = old.execute("SELECT * FROM books ORDER BY has_fulltext DESC, book_id").fetchall()
            books = catalog[:300]
            if len(books) < 200:
                raise ValueError("Snapshot phát hành cần ít nhất 200 ấn bản.")
            book_ids = {book["book_id"] for book in books}
            work_ids = {book["work_id"] for book in books}
            fulltext = [book for book in catalog if book["has_fulltext"]]
            fulltext_ids = {book["book_id"] for book in fulltext}
            if not fulltext_ids <= book_ids:
                raise ValueError("Số ấn bản toàn văn vượt giới hạn phát hành.")
            review, review_sha = _read_release_review(approval, source_sha, fulltext_ids)

            chapters = [row for row in old.execute("SELECT * FROM chapters") if row["book_id"] in fulltext_ids]
            chapter_ids = {row["chapter_id"] for row in chapters}
            metadata_rights = "Nhóm SmartLibAI duyệt công khai dữ liệu thư mục và mô tả do dự án biên soạn."
            with closing(init_database(db_path)) as db, db:
                for table, rows in (
                    ("works", (row for row in old.execute("SELECT * FROM works") if row["work_id"] in work_ids)),
                    ("books", books),
                    ("book_authors", (row for row in old.execute("SELECT * FROM book_authors") if row["book_id"] in book_ids)),
                    ("taxonomy", old.execute("SELECT * FROM taxonomy")),
                    ("book_labels", (row for row in old.execute("SELECT * FROM book_labels") if row["book_id"] in book_ids)),
                    ("chapters", chapters),
                    ("paragraphs", (row for row in old.execute("SELECT * FROM paragraphs") if row["chapter_id"] in chapter_ids)),
                ):
                    placeholders = ", ".join("?" for _ in REQUIRED_COLUMNS[table].split())
                    db.executemany(f"INSERT INTO {table} VALUES ({placeholders})",
                                   ((sid, *tuple(row)[1:]) for row in rows))
                for row in old.execute("SELECT * FROM sources WHERE rights_status='approved'"):
                    if row["book_id"] not in book_ids or row["content_type"] == "cover":
                        continue
                    rights_note = metadata_rights
                    if row["content_type"] == "fulltext":
                        rights_note = (
                            "Nhóm SmartLibAI xác nhận duyệt hiển thị bản toàn văn này công khai. "
                            "Giữ ghi công và các điều kiện giấy phép của nguồn. "
                            "Căn cứ và phạm vi của lượt rà trước: " + row["rights_note"]
                        )
                    db.execute(
                        "INSERT INTO sources VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (sid, row["source_id"], row["book_id"], row["content_type"], row["source_url"],
                         row["source_note"], "approved", rights_note, review["reviewed_at"], review["reviewed_by"]),
                    )
                ordered_ids = sorted(book_ids)
                mapping = [
                    dict(snapshot_id=sid, index_name="books", row_id=i, object_id=bid,
                         content_hash=existing_vectors[bid][0])
                    for i, bid in enumerate(ordered_ids)
                ]
                db.executemany("INSERT INTO vector_mapping VALUES (:snapshot_id, :index_name, :row_id, :object_id, :content_hash)",
                               mapping)
                if (db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                        or db.execute("PRAGMA foreign_key_check").fetchone()):
                    raise ValueError("Snapshot công khai không qua kiểm tra toàn vẹn SQLite.")

        vectors = np.stack([existing_vectors[bid][1] for bid in ordered_ids])
        validate_vectors(vectors, len(book_ids))
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        faiss.write_index(index, str(stage / "books.faiss"))
        (stage / "mapping.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in mapping), encoding="utf-8", newline="\n",
        )
        files = [
            dict(path=name, sha256=digest((stage / name).read_bytes()), size_bytes=(stage / name).stat().st_size)
            for name in ("catalog.sqlite", "books.faiss", "mapping.jsonl")
        ]
        excluded_ids = sorted(book["book_id"] for book in catalog[300:])
        manifest = {
            **original,
            "snapshot_id": sid,
            "data_kind": "public_library",
            "access_scope": "public",
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "files": files,
            "dataset_hash": dataset_hash(files),
            "counts": {"book_count": len(books), "work_count": len(work_ids),
                       "fulltext_work_count": len({book["work_id"] for book in fulltext}),
                       "vector_count": {"books": len(ordered_ids)}},
            "source_manifests": {"core_sha256": source_sha, "release_review_sha256": review_sha},
            "excluded_book_ids": excluded_ids,
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        deadline = monotonic() + 120
        checked = validate_manifest(stage, sid, deadline)
        with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            db.row_factory = sqlite3.Row
            CatalogHandle(sid, db, checked, deadline).validate()
        _validate_snapshot(stage, sid, False, deadline)
        if digest(source_file.read_bytes()) != source_sha or digest(approval.read_bytes()) != review_sha:
            raise ValueError("Manifest nguồn hoặc hồ sơ duyệt thay đổi trong lúc build.")
        if output.exists() or output.is_symlink():
            raise FileExistsError("Đích snapshot đã xuất hiện trong lúc build.")
        stage.rename(output)
    finally:
        if stage.exists() and not stage.is_symlink() and stage.resolve().parent == output.parent.resolve():
            shutil.rmtree(stage)
    return {**manifest["counts"], "excluded_book_ids": excluded_ids, "output": str(output)}


@click.command()
@click.option("--source", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--release-review", required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--output-dir", required=True, type=click.Path(file_okay=False, path_type=Path))
def main(source: Path, release_review: Path, output_dir: Path) -> None:
    """Dựng snapshot công khai từ bộ core và hồ sơ xác nhận tương ứng."""
    try:
        result = build_public_snapshot(source, release_review, output_dir)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, RuntimeError) as error:
        raise click.ClickException(str(error)) from error
    click.echo(json.dumps(result))


if __name__ == "__main__":
    main()
