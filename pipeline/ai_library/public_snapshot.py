"""Package the approved Scope10 release using its verified catalog and indexes."""

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

import click
import faiss
import numpy as np

from ai_library.classroom_demo import LOCAL_CORE_KIND
from ai_library.snapshot_control import ID, file_lock
from ai_library.snapshot_validation import validate_snapshot_directory


PUBLIC_BOOK_LIMIT = 300


def build_public_snapshot(source: Path, approval: Path, output: Path) -> dict:
    proof = validate_snapshot_directory(source)
    from src.services.catalog import TABLES, dataset_hash

    manifest = proof["manifest"]
    if manifest.get("data_kind") != LOCAL_CORE_KIND or manifest["thresholds"]["rag"] is None:
        raise ValueError("Expected a calibrated local RAG snapshot")
    if not ID.fullmatch(output.name) or output.name == source.name:
        raise ValueError("A public release needs a new snapshot ID")
    review_bytes = approval.read_bytes()
    review = json.loads(review_bytes)
    if (review.get("scope") != "public" or review.get("metadata_and_summary") != "all"
            or review.get("source_manifest_sha256") != proof["manifest_sha256"]
            or not all(isinstance(review.get(key), str) and review[key].strip()
                       for key in ("reviewed_by", "reviewed_at", "basis"))):
        raise ValueError("The public release review does not match the source snapshot")

    output = output.absolute()
    sid = output.name
    output.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(output.with_name(f".{sid}.lock"), timeout=0):
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        with TemporaryDirectory(prefix=f".{sid}-", dir=output.parent) as temporary:
            stage = Path(temporary) / sid
            stage.mkdir()
            for entry in manifest["files"]:
                name = entry["path"]
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source / name, target)
                if hashlib.sha256(target.read_bytes()).hexdigest() != entry["sha256"]:
                    raise ValueError(f"Source changed while copying {name}")

            with closing(sqlite3.connect(stage / "catalog.sqlite")) as db:
                db.row_factory = sqlite3.Row
                books = db.execute("SELECT book_id, has_fulltext FROM books ORDER BY has_fulltext DESC, book_id").fetchall()
                fulltext = {row["book_id"] for row in books if row["has_fulltext"]}
                if len(books) < 200 or len(fulltext) > PUBLIC_BOOK_LIMIT:
                    raise ValueError("The source falls outside the public catalog limits")
                if set(review.get("fulltext_book_ids", [])) != fulltext:
                    raise ValueError("The review does not cover the exact set of Reader editions")
                chunk_keys = set(manifest["counts"]["vector_count"]) - {"books"}
                if chunk_keys != {f"chunks:{book_id}" for book_id in fulltext}:
                    raise ValueError("The RAG indexes do not cover every approved Reader edition")
                excluded = {row["book_id"] for row in books[PUBLIC_BOOK_LIMIT:]}
                book_rows = db.execute("SELECT * FROM vector_mapping WHERE index_name='books' ORDER BY row_id").fetchall()
                book_rows = [row for row in book_rows if row["object_id"] not in excluded]

                db.execute("PRAGMA foreign_keys=ON")
                with db:
                    db.execute("BEGIN")
                    db.execute("PRAGMA defer_foreign_keys=ON")
                    db.executemany("DELETE FROM books WHERE book_id=?", ((book_id,) for book_id in sorted(excluded)))
                    db.execute("DELETE FROM works WHERE work_id NOT IN (SELECT work_id FROM books)")
                    db.execute("DELETE FROM vector_mapping WHERE index_name='books'")
                    for table in TABLES:
                        db.execute(f"UPDATE {table} SET snapshot_id=?", (sid,))
                    db.execute("DELETE FROM sources WHERE rights_status <> 'approved'")
                    db.execute(
                        "UPDATE sources SET reviewed_at=?, reviewed_by=?, rights_note=CASE "
                        "WHEN content_type='fulltext' THEN ? ELSE ? END",
                        (review["reviewed_at"], review["reviewed_by"],
                         "Nhóm SmartLibAI xác nhận công khai đúng bản toàn văn đã kiểm. Giữ ghi công tác giả, "
                         "nguồn số hóa, liên kết phiên bản và ghi nhận thay đổi định dạng. Áp dụng CC BY-SA "
                         "cho phần nguồn được cấp phép theo điều khoản đó. Phạm vi không bao gồm ảnh, "
                         "bản dịch hoặc chú thích biên tập ngoài bản đã duyệt.",
                         "Nhóm SmartLibAI duyệt công khai thông tin thư mục và mô tả do dự án biên soạn. "
                         "Giữ nguồn đối chiếu và ghi công khi áp dụng."),
                    )
                    db.executemany(
                        "INSERT INTO vector_mapping VALUES (?, 'books', ?, ?, ?)",
                        ((sid, row_id, row["object_id"], row["content_hash"]) for row_id, row in enumerate(book_rows)),
                    )
                work_count = db.execute("SELECT COUNT(*) FROM works").fetchone()[0]
                mapping = [dict(row) for row in db.execute("SELECT * FROM vector_mapping ORDER BY index_name,row_id")]

            index = faiss.read_index(str(stage / "books.faiss"))
            vectors = index.reconstruct_n(0, index.ntotal)[[row["row_id"] for row in book_rows]]
            filtered = faiss.IndexFlatIP(index.d)
            filtered.add(np.ascontiguousarray(vectors))
            faiss.write_index(filtered, str(stage / "books.faiss"))
            (stage / "mapping.jsonl").write_text(
                "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in mapping), encoding="utf-8", newline="\n",
            )
            files = [
                {"path": entry["path"], "size_bytes": (stage / entry["path"]).stat().st_size,
                 "sha256": hashlib.sha256((stage / entry["path"]).read_bytes()).hexdigest()}
                for entry in manifest["files"]
            ]
            manifest.update(
                snapshot_id=sid, data_kind="public_library", access_scope="public", files=files,
                created_at=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                dataset_hash=dataset_hash(files), excluded_book_ids=sorted(excluded),
            )
            manifest["counts"].update(book_count=len(book_rows), work_count=work_count)
            manifest["counts"]["vector_count"]["books"] = len(book_rows)
            manifest["source_manifests"].update(
                public_base_sha256=proof["manifest_sha256"], release_review_sha256=hashlib.sha256(review_bytes).hexdigest(),
            )
            (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                                   encoding="utf-8", newline="\n")
            validate_snapshot_directory(stage, allow_local_core=False)
            stage.rename(output)

    return {"snapshot_id": sid, "book_count": len(book_rows), "chunk_indexes": len(chunk_keys), "excluded_book_ids": sorted(excluded)}


@click.command()
@click.option("--source", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--release-review", required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--output-dir", required=True, type=click.Path(file_okay=False, path_type=Path))
def main(source: Path, release_review: Path, output_dir: Path) -> None:
    try:
        result = build_public_snapshot(source, release_review, output_dir)
    except (OSError, ValueError, KeyError, sqlite3.Error, RuntimeError) as error:
        raise click.ClickException(str(error)) from error
    click.echo(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
