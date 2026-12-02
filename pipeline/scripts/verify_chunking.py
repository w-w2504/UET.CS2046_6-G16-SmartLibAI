"""Verify every chapter with the frozen, local E5 tokenizer; do not publish data."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "pipeline")]

from ai_library.e5_encoder import MODEL_ID, REVISION
from ai_library.text_utils import TextTokenizerHelper, chunk_chapter
from src.services.catalog import open_catalog


def verify(snapshot: Path, cache_dir: Path):
    started = monotonic()
    helper = TextTokenizerHelper.from_pretrained(cache_dir=cache_dir)
    snapshot = snapshot.absolute()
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
    for position, chapter in enumerate(chapters, 1):
        chunks = chunk_chapter(
            chapter["book_id"], chapter["chapter_id"], chapter["text"],
            paragraphs[chapter["chapter_id"]], helper,
        )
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
    return {**report, "elapsed_seconds": round(monotonic() - started, 3)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=Path("models/hub"))
    arguments = parser.parse_args()
    print(json.dumps(verify(arguments.snapshot, arguments.cache_dir), ensure_ascii=False))
