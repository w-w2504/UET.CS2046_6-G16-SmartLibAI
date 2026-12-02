"""Verify chapter chunks and optionally export their local FAISS bundle."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "pipeline")]

from ai_library.e5_encoder import DIMENSION, MODEL_ID, REVISION, E5Encoder, validate_vectors
from ai_library.snapshot_control import ID
from ai_library.text_utils import TextTokenizerHelper, chunk_chapter
from src.services.catalog import open_catalog


def verify(snapshot: Path, cache_dir: Path, *, bundle_dir: Path | None = None):
    started = monotonic()
    helper = TextTokenizerHelper.from_pretrained(cache_dir=cache_dir)
    snapshot = snapshot.resolve()
    if bundle_dir is not None and bundle_dir.resolve().is_relative_to(snapshot):
        raise ValueError("Thư mục bộ chỉ mục phải nằm ngoài snapshot nguồn")
    with open_catalog(snapshot, snapshot.name, allow_local_core=True) as handle:
        chapters = [dict(row) for row in handle.rows(
            """SELECT c.* FROM chapters c JOIN books b USING(snapshot_id,book_id)
               WHERE b.has_fulltext=1 ORDER BY c.book_id,c.order_no"""
        )]
        paragraphs = defaultdict(list)
        for row in handle.rows("SELECT * FROM paragraphs ORDER BY chapter_id,order_no"):
            paragraphs[row["chapter_id"]].append(dict(row))
    if not chapters:
        raise ValueError("Snapshot không có chương toàn văn")
    report = dict(
        snapshot_id=snapshot.name, model_id=MODEL_ID, revision=REVISION,
        manifest_sha256=hashlib.sha256((snapshot / "manifest.json").read_bytes()).hexdigest(),
        book_count=len({row["book_id"] for row in chapters}), chapter_count=len(chapters),
        paragraph_count=sum(len(paragraphs[row["chapter_id"]]) for row in chapters),
        chunk_count=0, max_content_tokens=0, max_total_tokens=0, max_overlap_tokens=0,
    )
    by_book = defaultdict(list) if bundle_dir is not None else None
    for position, chapter in enumerate(chapters, 1):
        chunks = chunk_chapter(
            chapter["book_id"], chapter["chapter_id"], chapter["text"],
            paragraphs[chapter["chapter_id"]], helper,
        )
        if by_book is not None:
            by_book[chapter["book_id"]].extend(chunks)
        previous_end = 0
        for chunk in chunks:
            report["chunk_count"] += 1
            report["max_content_tokens"] = max(report["max_content_tokens"], helper.count_content_tokens(chunk["text"]))
            report["max_total_tokens"] = max(report["max_total_tokens"], chunk["token_count"])
            overlap = chapter["text"][chunk["char_start"]:previous_end]
            report["max_overlap_tokens"] = max(report["max_overlap_tokens"], helper.count_content_tokens(overlap))
            previous_end = chunk["char_end"]
        if position % 100 == 0:
            print(f"Verified {position}/{len(chapters)} chapters", file=sys.stderr, flush=True)
    if by_book is not None:
        write_bundle(bundle_dir, by_book, E5Encoder(cache_dir=cache_dir))
        report["bundle_dir"] = str(bundle_dir)
    return {**report, "elapsed_seconds": round(monotonic() - started, 3)}


def write_bundle(output: Path, by_book, encoder: E5Encoder) -> None:
    import faiss

    if not by_book or any(not ID.fullmatch(book_id) or not chunks for book_id, chunks in by_book.items()):
        raise ValueError("Bộ chunk thiếu sách hoặc có ID không hợp lệ")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".rag-bundle-", dir=output.parent) as staging:
        stage = Path(staging) / "bundle"
        (stage / "chunks").mkdir(parents=True)
        chunk_file = stage / "chunks.jsonl"
        vector_count = 0
        with chunk_file.open("w", encoding="utf-8", newline="\n") as exported, (
            stage / "mapping.jsonl"
        ).open("w", encoding="utf-8", newline="\n") as mapping:
            for book_id, chunks in by_book.items():
                vectors = encoder.encode_passages([chunk["text"] for chunk in chunks])
                validate_vectors(vectors, len(chunks))
                index = faiss.IndexFlatIP(DIMENSION)
                index.add(vectors)
                # Serialize bytes via pathlib to support Unicode paths on Windows.
                (stage / "chunks" / f"{book_id}.faiss").write_bytes(faiss.serialize_index(index).tobytes())
                for row_id, chunk in enumerate(chunks):
                    exported.write(json.dumps(chunk, ensure_ascii=False) + "\n")
                    mapping.write(json.dumps({
                        "index_name": f"chunks:{book_id}", "row_id": row_id,
                        "object_id": chunk["chunk_id"], "content_hash": chunk["content_hash"],
                    }, ensure_ascii=False) + "\n")
                vector_count += len(chunks)
                print(f"Indexed {book_id}: {len(chunks)} chunks", file=sys.stderr, flush=True)
        report = dict(model_id=MODEL_ID, revision=REVISION, dimension=DIMENSION,
                      book_count=len(by_book), vector_count=vector_count,
                      chunk_file_sha256=hashlib.sha256(chunk_file.read_bytes()).hexdigest())
        (stage / "build-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if output.exists() or output.is_symlink():
            raise FileExistsError(f"Bộ chỉ mục đã tồn tại: {output}")
        stage.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=Path("models/hub"))
    parser.add_argument("--bundle-dir", type=Path, help="Xuất chunk, mapping và chỉ mục FAISS vào thư mục mới")
    arguments = parser.parse_args()
    if arguments.bundle_dir and (arguments.bundle_dir.exists() or arguments.bundle_dir.is_symlink()):
        parser.error("Thư mục đầu ra đã tồn tại. Hãy chọn thư mục mới.")
    print(json.dumps(verify(arguments.snapshot, arguments.cache_dir, bundle_dir=arguments.bundle_dir), ensure_ascii=False))
