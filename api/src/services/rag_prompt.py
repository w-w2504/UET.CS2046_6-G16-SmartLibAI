"""Versioned prompt shared by the local snapshot builder and QA."""

from pathlib import Path

PROMPT_FILE = "rag_vi_v1.txt"


def release_prompt_bytes() -> bytes:
    return Path(__file__).with_name(PROMPT_FILE).read_text(encoding="utf-8").encode("utf-8")
