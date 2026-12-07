"""Rebuild the evaluated scope10 snapshot from an authorized Reader v4 handoff.

The source path is supplied by the caller and may live outside the checkout.
No raw fulltext or source snapshot is copied into Git.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from ai_library.snapshot_validation import validate_snapshot_directory
from build_scope10_rag import build
from finalize_scope10_corpus import finalize

REPO = Path(__file__).resolve().parents[2]
DOSSIER = REPO / "data/reader/scope10"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_reader(source: Path) -> None:
    provenance = json.loads((DOSSIER / "provenance.json").read_text(encoding="utf-8"))
    expected = provenance["artifact_hashes"]["reader_v4_manifest"]["sha256"]
    handoff = json.loads((DOSSIER / "checksums.json").read_text(encoding="utf-8"))["reader_v4"]
    for entry in handoff["files"]:
        path = source / entry["path"]
        if not path.is_file() or path.stat().st_size != entry["size_bytes"] or sha(path) != entry["sha256"]:
            raise ValueError(f"Reader v4 handoff file mismatch: {entry['path']}")
    actual = sha(source / "manifest.json")
    if actual != expected:
        raise ValueError(f"Reader v4 manifest mismatch: {actual} != {expected}")
    proof = validate_snapshot_directory(source)
    counts = proof["manifest"]["counts"]
    if (counts["book_count"], counts["fulltext_work_count"], counts["vector_count"]["books"]) != (306, 10, 306):
        raise ValueError(f"Unexpected Reader v4 counts: {counts}")


def verify_release(output: Path) -> dict:
    proof = validate_snapshot_directory(output)
    manifest = proof["manifest"]
    counts = manifest["counts"]
    vectors = counts["vector_count"]
    if (counts["book_count"], counts["fulltext_work_count"], vectors.get("books")) != (306, 10, 306):
        raise ValueError(f"Unexpected catalog/Reader counts: {counts}")
    with sqlite3.connect(f"file:{(output / 'catalog.sqlite').resolve()}?mode=ro", uri=True) as db:
        sections = db.execute("SELECT count(*) FROM chapters").fetchone()[0]
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity check failed")
    if sections != 94:
        raise ValueError(f"Expected 94 Reader sections, got {sections}")
    chunk_counts = {key: value for key, value in vectors.items() if key.startswith("chunks:")}
    if len(chunk_counts) != 10 or sum(chunk_counts.values()) != 1385:
        raise ValueError(f"Unexpected RAG indexes/vectors: {chunk_counts}")
    if manifest["thresholds"]["rag"] != -1.0:
        raise ValueError("RAG threshold differs from evaluated release")
    expected = json.loads((DOSSIER / "checksums.json").read_text(encoding="utf-8"))["release"]
    mismatches = [entry["path"] for entry in expected["files"]
                  if not (output / entry["path"]).is_file()
                  or (output / entry["path"]).stat().st_size != entry["size_bytes"]
                  or sha(output / entry["path"]) != entry["sha256"]]
    return {"snapshot": str(output), "book_count": counts["book_count"],
            "fulltext_work_count": counts["fulltext_work_count"], "reader_sections": sections,
            "chunk_count": sum(chunk_counts.values()), "chunk_indexes": len(chunk_counts),
            "release_file_hash_mismatches": mismatches,
            "manifest_sha256": sha(output / "manifest.json"),
            "evaluated_manifest_sha256": expected["manifest_sha256"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader-v4", type=Path, required=True, help="Authorized, pinned Reader v4 directory")
    parser.add_argument("--output-root", type=Path, required=True, help="New snapshot root")
    parser.add_argument("--work-root", type=Path, required=True, help="Checkpoint/report directory")
    parser.add_argument("--tokenizer-cache", type=Path, required=True, help="Pinned E5 model cache")
    parser.add_argument("--verify-only", action="store_true", help="Verify an existing output without rebuilding")
    args = parser.parse_args()
    source = args.reader_v4.resolve()
    verify_reader(source)
    accepted = args.output_root / "local-reader-scope10-accepted-v1"
    output = args.output_root / "local-rag-scope10-rc1"
    if args.verify_only:
        result = verify_release(output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if result["release_file_hash_mismatches"]:
            raise ValueError("Rebuilt artifact bytes differ from evaluated release")
        return
    if accepted.exists() or output.exists():
        raise FileExistsError("Use a fresh output root; existing snapshots are never overwritten")
    finalize(source, accepted, args.work_root / "reader-acceptance.json")
    build(accepted, None, args.work_root, output, args.tokenizer_cache)
    manifest_path = output / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["thresholds"]["rag"] = -1.0
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = verify_release(output)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["release_file_hash_mismatches"]:
        raise ValueError("Rebuilt artifact bytes differ from evaluated release")


if __name__ == "__main__":
    main()
