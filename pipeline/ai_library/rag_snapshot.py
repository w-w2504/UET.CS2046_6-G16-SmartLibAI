"""Assemble a local RAG snapshot from a verified core snapshot and chunk export."""

from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

import click

from ai_library.e5_encoder import DIMENSION, MODEL_ID, REVISION
from ai_library.snapshot_control import ID, file_lock
from ai_library.snapshot_validation import validate_snapshot_directory
from ai_library.text_utils import TextTokenizerHelper, validate_chapter_chunks


def _load_bundle(chunk_file: Path, bundle: Path):
    raw = chunk_file.read_bytes()
    report = json.loads((bundle / "build-report.json").read_bytes())
    chunks = [json.loads(line) for line in raw.splitlines()]
    expected = defaultdict(list)
    for row in chunks:
        expected[f"chunks:{row['book_id']}"].append(row)
    if (not chunks or len(chunks) != len({row["chunk_id"] for row in chunks})
            or not all(ID.fullmatch(name[7:]) for name in expected)
            or report.get("chunk_file_sha256") != hashlib.sha256(raw).hexdigest()
            or report.get("model_id") != MODEL_ID or report.get("revision") != REVISION
            or report.get("dimension") != DIMENSION or report.get("book_count") != len(expected)
            or report.get("vector_count") != len(chunks)):
        raise ValueError("Báo cáo embedding không khớp với bộ chunk hoặc cấu hình E5")

    mapping = [json.loads(line) for line in (bundle / "mapping.jsonl").read_bytes().splitlines()]
    counts = Counter()
    for row in mapping:
        index_name, row_id = row["index_name"], row["row_id"]
        if (index_name not in expected or type(row_id) is not int or row_id != counts[index_name]
                or row_id >= len(expected[index_name])):
            raise ValueError("Mapping FAISS sai tên chỉ mục hoặc thứ tự hàng")
        chunk = expected[index_name][row_id]
        if row["object_id"] != chunk["chunk_id"] or row["content_hash"] != chunk["content_hash"]:
            raise ValueError("Mapping FAISS không khớp chunk, ấn bản, hash hoặc thứ tự hàng")
        counts[index_name] += 1
    if len(mapping) != len(chunks):
        raise ValueError("Một số chunk chưa có hàng mapping")
    return chunks, mapping, counts


def _validate_source_chunks(db, chunks, tokenizer):
    db.row_factory = sqlite3.Row
    chapters = db.execute(
        "SELECT c.book_id, c.chapter_id, c.text FROM chapters c "
        "JOIN books b USING(snapshot_id, book_id) WHERE b.has_fulltext=1"
    ).fetchall()
    by_chapter = defaultdict(list)
    for chunk in chunks:
        by_chapter[chunk["chapter_id"]].append(chunk)
    if by_chapter.keys() != {chapter["chapter_id"] for chapter in chapters}:
        raise ValueError("Các chương trong bộ chunk không khớp chương toàn văn của snapshot nguồn")

    paragraphs = defaultdict(list)
    for row in db.execute("SELECT * FROM paragraphs ORDER BY chapter_id, order_no"):
        paragraphs[row["chapter_id"]].append(dict(row))
    for chapter in chapters:
        chapter_id = chapter["chapter_id"]
        validate_chapter_chunks(
            chapter["book_id"], chapter_id, chapter["text"], paragraphs[chapter_id],
            sorted(by_chapter[chapter_id], key=lambda chunk: chunk["char_start"]), tokenizer,
        )


def _file_entry(root: Path, name: str) -> dict:
    content = (root / name).read_bytes()
    return {"path": name, "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}


def _rag_capability(counts: Counter, files: list[dict]) -> bool:
    """Describe the assembled artifacts, independently of provider availability."""
    from src.services.rag_prompt import PROMPT_FILE

    if not counts:
        return False
    names = {entry["path"] for entry in files}
    required = {"catalog.sqlite", "mapping.jsonl", PROMPT_FILE}
    required.update(f"chunks/{name[7:]}.faiss" for name in counts)
    if any(not name.startswith("chunks:") or count <= 0 for name, count in counts.items()) or not required <= names:
        raise ValueError("Không đủ artifact cho capability RAG")
    return True


def build_rag_snapshot(source: Path, chunk_file: Path, bundle: Path, output: Path, *, tokenizer) -> dict:
    from src.services.catalog import LOCAL_CORE_KIND, TABLES, dataset_hash
    from src.services.rag_prompt import PROMPT_FILE, release_prompt_bytes

    output = output.parent.resolve() / output.name
    sid = output.name
    if not ID.fullmatch(sid) or sid == source.name:
        raise ValueError("Snapshot RAG phải có ID hợp lệ và khác snapshot nguồn")
    source_proof = validate_snapshot_directory(source)
    manifest = source_proof["manifest"]
    if manifest.get("data_kind") != LOCAL_CORE_KIND or set(manifest["counts"]["vector_count"]) != {"books"}:
        raise ValueError("Cần snapshot local core chưa có chỉ mục RAG")
    chunks, chunk_mapping, counts = _load_bundle(chunk_file, bundle)
    output.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(output.with_name(f".{sid}.lock"), timeout=0):
        if output.exists() or output.is_symlink():
            raise FileExistsError(f"Đường dẫn snapshot đã tồn tại: {output}")
        with TemporaryDirectory(prefix=f".{sid}-", dir=output.parent) as temporary:
            stage = Path(temporary) / sid
            stage.mkdir()
            names = {entry["path"] for entry in manifest["files"]}
            for entry in manifest["files"]:
                name = entry["path"]
                (stage / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source / name, stage / name)
                if _file_entry(stage, name) != entry:
                    raise ValueError(f"Tệp snapshot nguồn không còn khớp manifest: {name}")
            with closing(sqlite3.connect(stage / "catalog.sqlite")) as db:
                _validate_source_chunks(db, chunks, tokenizer)
                db.execute("PRAGMA foreign_keys=ON")
                with db:
                    db.execute("BEGIN")
                    db.execute("PRAGMA defer_foreign_keys=ON")
                    for table in TABLES:
                        db.execute(f"UPDATE {table} SET snapshot_id=?", (sid,))
                    db.executemany(
                        "INSERT INTO chunks VALUES (:snapshot_id,:chunk_id,:book_id,:chapter_id,"
                        ":paragraph_start,:paragraph_end,:char_start,:char_end,:text,:token_count,:content_hash)",
                        ({**chunk, "snapshot_id": sid} for chunk in chunks),
                    )
                    db.executemany(
                        "INSERT INTO vector_mapping VALUES (:snapshot_id,:index_name,:row_id,:object_id,:content_hash)",
                        ({**row, "snapshot_id": sid} for row in chunk_mapping),
                    )
                mapping = db.execute("SELECT * FROM vector_mapping ORDER BY index_name,row_id").fetchall()

            (stage / "mapping.jsonl").write_text(
                "".join(json.dumps(dict(row), ensure_ascii=False) + "\n" for row in mapping),
                encoding="utf-8", newline="\n",
            )
            (stage / "chunks").mkdir()
            for index_name in counts:
                name = f"chunks/{index_name[7:]}.faiss"
                shutil.copyfile(bundle / name, stage / name)
                names.add(name)
            prompt = release_prompt_bytes()
            (stage / PROMPT_FILE).write_bytes(prompt)
            names.add(PROMPT_FILE)
            files = [_file_entry(stage, name) for name in sorted(names)]
            manifest.update(
                snapshot_id=sid,
                created_at=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                files=files,
                dataset_hash=dataset_hash(files),
                code_commit=subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[2], text=True,
                ).strip(),
                chunking={"version": "spec-11.3-v1", "limits": {
                    "max_content_tokens": 400, "max_total_tokens": 480, "max_overlap_tokens": 60,
                }},
            )
            manifest["counts"]["vector_count"].update(counts)
            # The source core has no chunk indexes. A successful bundle check and
            # stage validation establish snapshot capability; provider readiness
            # (including Gemini credentials) remains a separate runtime concern.
            manifest.setdefault("capabilities", {})["rag"] = _rag_capability(counts, files)
            manifest["thresholds"]["rag"] = None
            manifest["qa_config"]["prompt_hash"] = hashlib.sha256(prompt).hexdigest()
            manifest["source_manifests"]["core_sha256"] = source_proof["manifest_sha256"]
            (stage / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n",
            )
            validate_snapshot_directory(stage)
            if output.exists() or output.is_symlink():
                raise FileExistsError(f"Đường dẫn snapshot đã tồn tại: {output}")
            stage.rename(output)
    return {"snapshot_id": sid, "chunk_count": len(chunks), "chunk_index_count": len(counts),
            "dataset_hash": manifest["dataset_hash"], "output": str(output)}


@click.command()
@click.option("--source", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--chunks", "chunk_file", type=click.Path(exists=True, dir_okay=False, path_type=Path), required=True)
@click.option("--bundle", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--output-dir", type=click.Path(file_okay=False, path_type=Path), required=True)
@click.option("--tokenizer-cache", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
def main(source, chunk_file, bundle, output_dir, tokenizer_cache):
    """Tạo một bộ snapshot RAG để kiểm thử cục bộ từ đầu ra chia chunk."""
    from src.services.catalog import CatalogError

    try:
        tokenizer = TextTokenizerHelper.from_pretrained(cache_dir=tokenizer_cache)
        result = build_rag_snapshot(source, chunk_file, bundle, output_dir, tokenizer=tokenizer)
    except (CatalogError, KeyError, OSError, RuntimeError, sqlite3.Error, ValueError) as error:
        raise click.ClickException(str(error)) from error
    click.echo(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
