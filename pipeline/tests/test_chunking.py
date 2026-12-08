"""Authored tokenizer fixtures test chunk rules, not E5/model quality."""

from copy import deepcopy
import re
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ai_library.text_utils import (
    TextTokenizerHelper, chunk_chapter, compute_sha256, generate_chunk_id,
    split_sentences_vietnamese, validate_chapter_chunks,
)


class FixtureTokenizer:
    """Deterministic fast-tokenizer interface with explicit offset behavior."""
    is_fast = True

    def __init__(self, mode="words"):
        self.mode = mode

    def spans(self, text):
        if self.mode in {"characters", "emoji"}:
            spans = [(i, i + 1) for i in range(len(text))]
            return [span for span in spans
                    for _ in range(2 if self.mode == "emoji" and ord(text[span[0]]) > 0xFFFF else 1)]
        words = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
        if self.mode == "pairs":
            return [(words[i][0], words[min(i + 1, len(words) - 1)][1]) for i in range(0, len(words), 2)]
        return words

    def encode(self, text, *, add_special_tokens, truncation):
        assert truncation is False
        return list(range(len(self.spans(text)) + (2 if add_special_tokens else 0)))

    def __call__(self, text, *, add_special_tokens, truncation, padding, return_offsets_mapping):
        assert not add_special_tokens and not truncation and not padding and return_offsets_mapping
        return {"offset_mapping": self.spans(text)}


@pytest.fixture
def helper():
    return TextTokenizerHelper(FixtureTokenizer())


def source(*values):
    paragraphs, offset = [], 0
    for order, value in enumerate(values, 1):
        paragraphs.append(dict(text=value, order_no=order, char_start=offset, char_end=offset + len(value)))
        offset += len(value) + 2
    return "\n\n".join(values), paragraphs


def run(helper, *values, **limits):
    text, paragraphs = source(*values)
    before = deepcopy(paragraphs)
    chunks = chunk_chapter("B", "H", text, paragraphs, helper, **limits)
    assert paragraphs == before
    covered = set()
    for chunk in chunks:
        start, end = chunk["char_start"], chunk["char_end"]
        assert chunk["text"] == text[start:end]
        assert chunk["content_hash"] == compute_sha256(text[start:end])
        assert chunk["chunk_id"] == generate_chunk_id("B", "H", start, end, text[start:end])
        assert chunk["token_count"] == helper.count_tokens(text[start:end])
        assert chunk["token_count"] <= limits.get("max_total_tokens", 480)
        assert helper.count_content_tokens(text[start:end]) <= limits.get("max_content_tokens", 400)
        covered.update(range(start, end))
    assert all(i in covered for i, char in enumerate(text) if not char.isspace())
    assert len({c["chunk_id"] for c in chunks}) == len(chunks)
    return chunks, text, paragraphs


@pytest.mark.parametrize("text,expected", [
    ('Một câu.”) Hai câu! “Ba?” Kết thúc', ['Một câu.”)', 'Hai câu!', '“Ba?”', 'Kết thúc']),
    ("Giá 3.14, v1.2. Xong…\nCâu sau.", ["Giá 3.14, v1.2.", "Xong…", "Câu sau."]),
    ("A... B?! C!) D']", ["A...", "B?!", "C!)", "D']"]),
    ("Không.cắt.giữa.từ", ["Không.cắt.giữa.từ"]), ("", []),
])
def test_sentence_boundaries_and_closing_quotes(text, expected):
    assert split_sentences_vietnamese(text) == expected


def test_exact_content_and_encoder_token_counts(helper):
    assert helper.count_content_tokens("Một hai ba") == 3
    assert helper.count_tokens("Một hai ba") == 6


def test_tokenizer_is_required_and_must_supply_offsets():
    with pytest.raises(ValueError, match="tokenizer E5"):
        TextTokenizerHelper()
    with pytest.raises(ValueError, match="fast tokenizer"):
        TextTokenizerHelper(SimpleNamespace(is_fast=False))
    text, paragraphs = source("Nội dung.")
    with pytest.raises(ValueError, match="tokenizer_helper"):
        chunk_chapter("B", "H", text, paragraphs)


def test_local_loader_locks_revision_and_never_downloads(monkeypatch):
    revision = "fd1525a9fd15316a2d503bf26ab031a61d056e98"
    snapshot_dir = f"fixture-cache/models--intfloat--multilingual-e5-small/snapshots/{revision}"
    resolve_snapshot = Mock(return_value=snapshot_dir)
    factory = Mock(return_value=FixtureTokenizer())
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=resolve_snapshot))
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(
        AutoTokenizer=SimpleNamespace(from_pretrained=factory),
    ))
    tokenizer = TextTokenizerHelper.from_pretrained(cache_dir="fixture-cache")
    resolve_snapshot.assert_called_once_with(
        "intfloat/multilingual-e5-small", revision=revision, cache_dir="fixture-cache", local_files_only=True,
    )
    factory.assert_called_once_with(snapshot_dir, use_fast=True, local_files_only=True)
    assert tokenizer.count_tokens("Nội dung") > 0


def test_empty_chapter_without_tokenizer():
    assert chunk_chapter("B", "H", "", []) == []


def test_short_paragraphs_are_greedily_grouped(helper):
    chunks, text, _ = run(helper, "Một hai.", "Ba bốn.")
    assert len(chunks) == 1 and chunks[0]["text"] == text
    assert (chunks[0]["paragraph_start"], chunks[0]["paragraph_end"]) == (1, 2)


def test_default_long_sentence_splits_without_fragment_overlap(helper):
    chunks, _, _ = run(helper, " ".join(["từ"] * 1001))
    assert [helper.count_content_tokens(c["text"]) for c in chunks] == [400, 400, 201]
    assert all(a["char_end"] == b["char_start"] for a, b in zip(chunks, chunks[1:]))


def test_paragraph_overlap_is_complete(helper):
    chunks, _, paragraphs = run(helper, *["một hai ba bốn"] * 4,
                               max_content_tokens=10, max_overlap_tokens=4)
    assert len(chunks) == 3
    assert [c["char_start"] for c in chunks[1:]] == [p["char_start"] for p in paragraphs[1:3]]
    assert [c["paragraph_end"] for c in chunks] == [2, 3, 4]


@pytest.mark.parametrize("last,expected_paragraph", [
    ("a b c d e f g h", 2), ("a b c d e f g h i", 3),
])
def test_overlap_is_reduced_or_dropped_to_fit_new_content(helper, last, expected_paragraph):
    chunks, _, paragraphs = run(helper, "một hai ba", "bốn năm", last,
                               max_content_tokens=10, max_overlap_tokens=5)
    assert len(chunks) == 2
    assert chunks[1]["char_start"] == paragraphs[expected_paragraph - 1]["char_start"]


def test_long_paragraph_carries_whole_sentences(helper):
    chunks, _, _ = run(helper, "Một hai. Ba bốn. Năm sáu. Bảy tám.",
                       max_content_tokens=5, max_overlap_tokens=2)
    assert len(chunks) == 3
    assert chunks[0]["text"] == "Một hai. Ba bốn."
    assert chunks[1]["text"].strip() == "Ba bốn. Năm sáu."


def test_total_limit_includes_prefix_and_special_tokens(helper):
    chunks, _, _ = run(helper, "a b c d e f g h", max_content_tokens=10,
                       max_total_tokens=6, max_overlap_tokens=0)
    assert [c["token_count"] for c in chunks] == [6, 6, 5]


def test_impossible_total_budget_does_not_emit_oversized_chunk(helper):
    with pytest.raises(ValueError, match="ngân sách"):
        run(helper, "a b c", max_total_tokens=2)


def test_whole_slice_count_includes_paragraph_separators():
    helper = TextTokenizerHelper(FixtureTokenizer("characters"))
    chunks, _, _ = run(helper, "ab", "cd", "ef", max_content_tokens=8,
                       max_total_tokens=20, max_overlap_tokens=2)
    assert [c["text"] for c in chunks] == ["ab\n\ncd", "cd\n\nef"]


def test_counts_are_not_assumed_additive():
    helper = TextTokenizerHelper(FixtureTokenizer("pairs"))
    chunks, _, _ = run(helper, "a b c", "d e f", max_content_tokens=3, max_overlap_tokens=0)
    assert len(chunks) == 1


def test_unicode_offsets_with_multiple_tokens_sharing_one_code_point():
    helper = TextTokenizerHelper(FixtureTokenizer("emoji"))
    chunks, _, _ = run(helper, "A🌿🙂B.", max_content_tokens=3,
                       max_total_tokens=20, max_overlap_tokens=0)
    assert [c["text"] for c in chunks] == ["A🌿", "🙂B", "."]


def test_repeated_sentences_keep_offsets_and_deterministic_ids(helper):
    chunks, text, paragraphs = run(helper, *["Lặp lại. Lặp lại. Lặp lại."] * 2,
                                  max_content_tokens=3, max_overlap_tokens=0)
    assert chunks == chunk_chapter("B", "H", text, paragraphs, helper,
                                   max_content_tokens=3, max_overlap_tokens=0)
    assert [c["char_end"] for c in chunks] == sorted({c["char_end"] for c in chunks})


@pytest.mark.parametrize("limits", [
    {"max_content_tokens": 0}, {"max_content_tokens": 401}, {"max_content_tokens": True},
    {"max_total_tokens": 481}, {"max_total_tokens": -1},
    {"max_overlap_tokens": 61}, {"max_overlap_tokens": -1},
])
def test_invalid_limits_are_not_silently_clamped(helper, limits):
    with pytest.raises(ValueError, match="Giới hạn"):
        run(helper, "Một câu.", **limits)


@pytest.mark.parametrize("field,value", [
    ("char_start", 1), ("char_end", 100), ("order_no", 2), ("order_no", True),
    ("chapter_id", "another"), ("book_id", "another"), ("text", " La\u0303o "),
])
def test_bad_or_cross_chapter_paragraphs_are_rejected(helper, field, value):
    text, paragraphs = source("Một câu.")
    paragraphs[0][field] = value
    with pytest.raises(ValueError):
        chunk_chapter("B", "H", text, paragraphs, helper)


def test_noncanonical_chapter_is_not_silently_normalized(helper):
    text, paragraphs = source("Một câu.", "Câu hai.")
    with pytest.raises(ValueError, match="hai LF"):
        chunk_chapter("B", "H", text.replace("\n\n", "\n"), paragraphs, helper)


@pytest.mark.parametrize("field,value", [
    ("content_hash", "0" * 64), ("chunk_id", "K_wrong"), ("book_id", "other"),
    ("chapter_id", "other"), ("token_count", 1), ("paragraph_start", 2), ("text", "Changed"),
])
def test_validator_detects_tampered_metadata(helper, field, value):
    chunks, text, paragraphs = run(helper, "Một câu.", "Câu hai.")
    chunks[0][field] = value
    with pytest.raises(ValueError):
        validate_chapter_chunks("B", "H", text, paragraphs, chunks, helper)


def test_validator_detects_missing_content_and_excessive_overlap(helper):
    chunks, text, paragraphs = run(helper, *["a b c d"] * 4,
                                  max_content_tokens=10, max_overlap_tokens=4)
    with pytest.raises(ValueError, match="phủ"):
        validate_chapter_chunks("B", "H", text, paragraphs, chunks[:-1], helper,
                                max_content_tokens=10, max_overlap_tokens=4)
    with pytest.raises(ValueError, match="giới hạn token"):
        validate_chapter_chunks("B", "H", text, paragraphs, chunks, helper,
                                max_content_tokens=10, max_overlap_tokens=0)


def test_validator_rejects_overlap_of_long_sentence_fragments(helper):
    text, paragraphs = source("a b c d e f g h i j")
    chunks = []
    for start, end in [(0, 9), (8, 17), (16, len(text))]:
        value = text[start:end]
        chunks.append(dict(
            chunk_id=generate_chunk_id("B", "H", start, end, value),
            book_id="B", chapter_id="H", paragraph_start=1, paragraph_end=1,
            char_start=start, char_end=end, text=value,
            token_count=helper.count_tokens(value), content_hash=compute_sha256(value),
        ))
    with pytest.raises(ValueError, match="hoàn chỉnh"):
        validate_chapter_chunks("B", "H", text, paragraphs, chunks, helper,
                                max_content_tokens=5, max_overlap_tokens=2)


def test_validator_rejects_overlap_before_previous_chunk(helper):
    text, paragraphs = source("Alpha.", "Beta.", "Gamma.")
    chunks = []
    for first, last in [(1, 1), (2, 2), (1, 3)]:
        start = paragraphs[first - 1]["char_start"]
        end = paragraphs[last - 1]["char_end"]
        value = text[start:end]
        chunks.append(dict(
            chunk_id=generate_chunk_id("B", "H", start, end, value),
            book_id="B", chapter_id="H", paragraph_start=first, paragraph_end=last,
            char_start=start, char_end=end, text=value,
            token_count=helper.count_tokens(value), content_hash=compute_sha256(value),
        ))

    with pytest.raises(ValueError, match="hậu tố của chunk liền trước"):
        validate_chapter_chunks("B", "H", text, paragraphs, chunks, helper)


def test_bad_offset_mapping_cannot_escape_source():
    class BadOffsets(FixtureTokenizer):
        def __call__(self, text, **kwargs):
            return {"offset_mapping": [(0, len(text) + 1)]}
    with pytest.raises(ValueError, match="offset_mapping"):
        run(TextTokenizerHelper(BadOffsets()), "a b c d", max_content_tokens=2)
