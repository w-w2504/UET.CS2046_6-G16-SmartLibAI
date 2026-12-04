"""RAG capability describes verified snapshot artifacts, not Gemini readiness."""

from collections import Counter

import pytest

from ai_library.rag_snapshot import _rag_capability


def test_reader_only_snapshot_has_no_rag_capability():
    assert _rag_capability(Counter(), [{"path": "catalog.sqlite"}]) is False


def test_complete_chunk_bundle_has_rag_capability():
    files = [{"path": name} for name in (
        "catalog.sqlite", "mapping.jsonl", "rag_vi_v1.txt", "chunks/B_example.faiss",
    )]
    assert _rag_capability(Counter({"chunks:B_example": 3}), files) is True


@pytest.mark.parametrize("missing", ["mapping.jsonl", "rag_vi_v1.txt", "chunks/B_example.faiss"])
def test_incomplete_chunk_bundle_is_rejected(missing):
    names = {"catalog.sqlite", "mapping.jsonl", "rag_vi_v1.txt", "chunks/B_example.faiss"}
    with pytest.raises(ValueError, match="artifact"):
        _rag_capability(Counter({"chunks:B_example": 3}), [{"path": name} for name in names - {missing}])


def test_empty_chunk_index_is_rejected():
    with pytest.raises(ValueError, match="artifact"):
        _rag_capability(Counter({"chunks:B_example": 0}), [
            {"path": name} for name in ("catalog.sqlite", "mapping.jsonl", "rag_vi_v1.txt", "chunks/B_example.faiss")
        ])
