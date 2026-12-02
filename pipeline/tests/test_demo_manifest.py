"""Verify the real checked-in demo and its LF-bound Reader inputs."""

import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]


def test_official_demo_verifier_passes_from_checkout():
    result = subprocess.run(
        [sys.executable, str(ROOT / "pipeline/scripts/verify_p4_week3.py"), "--component", "demo"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    report = json.loads(result.stdout)[0]
    assert report["catalog_books"] == 306 and report["reader_works"] == 20
    assert report["reader_chapters"] == 1020 and report["files_sha256_checked"] == 22


def test_reader_source_bytes_and_checkout_attributes_are_lf():
    paths = [f"data/archive/input/reader/integrated-20/{name}"
             for name in ("catalog.jsonl", "id_registry.json", "review.json")]
    attributes = subprocess.check_output(["git", "check-attr", "eol", "--", *paths], cwd=ROOT, text=True)
    assert all(line.endswith(": eol: lf") for line in attributes.splitlines())
    for path in paths:
        assert b"\r" not in (ROOT / path).read_bytes()
