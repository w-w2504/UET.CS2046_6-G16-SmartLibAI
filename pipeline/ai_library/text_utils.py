from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Dict, Any


def normalize_metadata_text(text: str) -> str:
    """Chuẩn hóa metadata theo Mục 9.4:
    NFC, trim hai đầu, gộp khoảng trắng liên tiếp thành một dấu cách, giữ nguyên chữ hoa/dấu.
    """
    if not text:
        return ""
    # Chuẩn hóa Unicode NFC
    norm = unicodedata.normalize("NFC", text)
    # Gộp khoảng trắng (space, tab, non-breaking space...) thành 1 khoảng trắng duy nhất
    norm = re.sub(r"\s+", " ", norm)
    return norm.strip()


def normalize_fulltext_content(text: str) -> str:
    """Chuẩn hóa toàn văn chương/đoạn theo Mục 9.4:
    CRLF/CR -> LF, NFC, bỏ khoảng trắng cuối dòng, trim hai đầu; giữ khoảng trắng nội bộ và dấu câu.
    """
    if not text:
        return ""
    # Chuyển CRLF và CR thành LF
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Chuẩn hóa Unicode NFC
    text = unicodedata.normalize("NFC", text)
    # Tách dòng để loại bỏ khoảng trắng cuối dòng và trim
    lines = [re.sub(r"[ \t]+$", "", line) for line in text.split("\n")]
    return "\n".join(lines).strip()


def compute_sha256(text: str) -> str:
    """Tính SHA-256 của byte UTF-8 sau chuẩn hóa (hex chữ thường) theo Mục 9.4."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest().lower()


def generate_chunk_id(book_id: str, chapter_id: str, char_start: int, char_end: int, text: str) -> str:
    """chunk_id là K_ ghép SHA-256 của book_id, chapter_id, offset và text theo Mục 3.1 & 11.3."""
    payload = {
        "book_id": book_id,
        "chapter_id": chapter_id,
        "char_start": char_start,
        "char_end": char_end,
        "text": text,
    }
    canonical_json = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    h = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest().lower()
    return f"K_{h}"


_SENTENCE_END = re.compile(r"""[.!?…]+["'’”»)\]}]*(?=\s|$)""")


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    """Retain whitespace in the next span so every offset refers to the source."""
    start = 0
    spans = []
    for match in _SENTENCE_END.finditer(text):
        end = match.end()
        spans.append((start, end))
        start = end
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def split_sentences_vietnamese(paragraph_text: str) -> List[str]:
    """SPEC 11.3 punctuation/closing-quote boundaries; preserve sentence text."""
    return [paragraph_text[start:end].strip() for start, end in _sentence_spans(paragraph_text)
            if paragraph_text[start:end].strip()]


class TextTokenizerHelper:
    """Exact E5 token counts and Unicode offsets; never estimate word counts."""

    def __init__(self, tokenizer: Any = None):
        if tokenizer is None:
            raise ValueError("Cần tokenizer E5 thật; truyền tokenizer hoặc dùng TextTokenizerHelper.from_pretrained()")
        if getattr(tokenizer, "is_fast", False) is not True:
            raise ValueError("Cần fast tokenizer hỗ trợ offset_mapping để giữ vị trí văn bản")
        self._tokenizer = tokenizer

    @classmethod
    def from_pretrained(cls, *, cache_dir=None):
        """Load only the frozen tokenizer from local cache, without model weights."""
        from huggingface_hub import snapshot_download
        from transformers import AutoTokenizer
        from ai_library.e5_encoder import MODEL_ID, REVISION

        snapshot_dir = snapshot_download(MODEL_ID, revision=REVISION, cache_dir=cache_dir, local_files_only=True)
        # A Hub model ID can still trigger metadata lookup in Transformers 4.57.6.
        return cls(AutoTokenizer.from_pretrained(snapshot_dir, use_fast=True, local_files_only=True))

    def count_tokens(self, text: str, prefix: str = "passage: ") -> int:
        return len(self._tokenizer.encode(prefix + text, add_special_tokens=True, truncation=False))

    def count_content_tokens(self, text: str) -> int:
        return len(self._tokenizer.encode(text, add_special_tokens=False, truncation=False))

    def token_ends(self, text: str) -> list[int]:
        encoded = self._tokenizer(
            text, add_special_tokens=False, truncation=False, padding=False,
            return_offsets_mapping=True,
        )
        offsets = encoded["offset_mapping"]
        if any(type(start) is not int or type(end) is not int or not 0 <= start <= end <= len(text)
               for start, end in offsets):
            raise ValueError("Tokenizer trả offset_mapping không hợp lệ")
        # Byte-fallback tokens may share a code point. Never cut its UTF-8 bytes
        # or use decode(), which can replace or normalize the original text.
        return sorted({end for start, end in offsets if end > start} | {len(text)})


@dataclass(frozen=True)
class _Unit:
    start: int
    end: int
    paragraph: int
    complete: bool = True


def _check_limits(content: int, total: int, overlap: int) -> None:
    if (type(content) is not int or not 1 <= content <= 400
            or type(total) is not int or not 1 <= total <= 480
            or type(overlap) is not int or not 0 <= overlap <= 60):
        raise ValueError("Giới hạn phải là số nguyên: content 1–400, total 1–480, overlap 0–60")


def _check_paragraphs(book_id, chapter_id, text, paragraphs):
    if not isinstance(book_id, str) or not book_id or not isinstance(chapter_id, str) or not chapter_id:
        raise ValueError("Cần book_id và chapter_id")
    if not isinstance(text, str) or not isinstance(paragraphs, (list, tuple)):
        raise ValueError("Văn bản chương hoặc danh sách đoạn không hợp lệ")
    position = 0
    values = []
    for order, paragraph in enumerate(paragraphs, 1):
        if not isinstance(paragraph, Mapping):
            raise ValueError("Mỗi đoạn phải là một mapping")
        value = paragraph.get("text")
        if (not isinstance(value, str) or not value or normalize_fulltext_content(value) != value
                or type(paragraph.get("order_no")) is not int or paragraph["order_no"] != order
                or type(paragraph.get("char_start")) is not int or paragraph["char_start"] != position
                or type(paragraph.get("char_end")) is not int or paragraph["char_end"] != position + len(value)
                or paragraph.get("book_id", book_id) != book_id
                or paragraph.get("chapter_id", chapter_id) != chapter_id):
            raise ValueError("Đoạn chưa chuẩn hóa, sai thứ tự, offset hoặc thuộc chương/sách khác")
        values.append(value)
        position += len(value) + 2
    if "\n\n".join(values) != text:
        raise ValueError("Văn bản chương phải bằng các đoạn chuẩn hóa ghép bằng hai LF")


def chunk_chapter(
    book_id: str,
    chapter_id: str,
    chapter_text: str,
    paragraphs: List[Dict[str, Any]],
    tokenizer_helper: TextTokenizerHelper | None = None,
    max_content_tokens: int = 400,
    max_total_tokens: int = 480,
    max_overlap_tokens: int = 60,
) -> List[Dict[str, Any]]:
    """SPEC 11.3: deterministic source slices, exact counts and whole-unit overlap.

    Paragraphs are already normalized and use Unicode code-point offsets. Long
    paragraphs split into sentences, then token-offset fragments if necessary.
    Fragments of an oversized sentence are never carried into an overlap.
    token_count includes passage prefix and encoder special tokens.
    """
    _check_limits(max_content_tokens, max_total_tokens, max_overlap_tokens)
    _check_paragraphs(book_id, chapter_id, chapter_text, paragraphs)
    if not chapter_text:
        return []
    if tokenizer_helper is None:
        raise ValueError("Cần tokenizer_helper với tokenizer E5 thật để chia chunk")
    helper = tokenizer_helper

    @lru_cache(maxsize=4096)
    def counts(start, end):
        value = chapter_text[start:end]
        return helper.count_content_tokens(value), helper.count_tokens(value)

    def fits(start, end):
        content, total = counts(start, end)
        return content <= max_content_tokens and total <= max_total_tokens

    def fragments(start, end, paragraph):
        ends = [start + position for position in helper.token_ends(chapter_text[start:end])]
        while start < end:
            left = bisect_right(ends, start)
            # E5 offset boundaries give a close token-budget bracket. Expand
            # only if needed, then verify every selected prefix by re-encoding.
            right = min(len(ends) - 1, left + max_content_tokens - 1)
            while right < len(ends) - 1 and fits(start, ends[right]):
                right = min(len(ends) - 1, left + 2 * (right - left + 1) - 1)
            best = None
            while left <= right:
                middle = (left + right) // 2
                if fits(start, ends[middle]):
                    best = ends[middle]
                    left = middle + 1
                else:
                    right = middle - 1
            if best is None:
                raise ValueError(f"Không có lát cắt tại offset {start} vừa ngân sách tokenizer")
            yield _Unit(start, best, paragraph, complete=False)
            start = best

    units = []
    for paragraph in paragraphs:
        start, end, order = paragraph["char_start"], paragraph["char_end"], paragraph["order_no"]
        if fits(start, end):
            units.append(_Unit(start, end, order))
            continue
        for relative_start, relative_end in _sentence_spans(paragraph["text"]):
            sentence_start, sentence_end = start + relative_start, start + relative_end
            if fits(sentence_start, sentence_end):
                units.append(_Unit(sentence_start, sentence_end, order))
            else:
                units.extend(fragments(sentence_start, sentence_end, order))

    chunks = []
    previous = []
    position = 0
    while position < len(units):
        overlap = []
        if max_overlap_tokens:
            for unit in reversed(previous):
                if not unit.complete or counts(unit.start, previous[-1].end)[0] > max_overlap_tokens:
                    break
                overlap.insert(0, unit)
            while overlap and not fits(overlap[0].start, units[position].end):
                overlap.pop(0)
        selected = overlap.copy()
        first_new = position
        while position < len(units):
            start = selected[0].start if selected else units[position].start
            if not fits(start, units[position].end):
                break
            selected.append(units[position])
            position += 1
        if position == first_new:
            raise ValueError("Không thể thêm nội dung mới trong giới hạn chunk")
        start, end = selected[0].start, selected[-1].end
        value = chapter_text[start:end]
        chunks.append({
            "chunk_id": generate_chunk_id(book_id, chapter_id, start, end, value),
            "book_id": book_id, "chapter_id": chapter_id,
            "paragraph_start": selected[0].paragraph, "paragraph_end": selected[-1].paragraph,
            "char_start": start, "char_end": end, "text": value,
            "token_count": counts(start, end)[1], "content_hash": compute_sha256(value),
        })
        previous = selected

    validate_chapter_chunks(
        book_id, chapter_id, chapter_text, paragraphs, chunks, helper,
        max_content_tokens=max_content_tokens, max_total_tokens=max_total_tokens,
        max_overlap_tokens=max_overlap_tokens,
    )
    return chunks


def validate_chapter_chunks(
    book_id, chapter_id, chapter_text, paragraphs, chunks, tokenizer_helper, *,
    max_content_tokens=400, max_total_tokens=480, max_overlap_tokens=60,
):
    """Check source identity, coverage, hashes and exact encoder limits."""
    _check_limits(max_content_tokens, max_total_tokens, max_overlap_tokens)
    _check_paragraphs(book_id, chapter_id, chapter_text, paragraphs)
    whole_units = []
    for paragraph in paragraphs:
        start, end = paragraph["char_start"], paragraph["char_end"]
        value = chapter_text[start:end]
        if (tokenizer_helper.count_content_tokens(value) <= max_content_tokens
                and tokenizer_helper.count_tokens(value) <= max_total_tokens):
            whole_units.append((start, end))
        else:
            for a, b in _sentence_spans(value):
                sentence = value[a:b]
                if (tokenizer_helper.count_content_tokens(sentence) <= max_content_tokens
                        and tokenizer_helper.count_tokens(sentence) <= max_total_tokens):
                    whole_units.append((start + a, start + b))
    covered = 0
    previous_start = 0
    seen = set()
    for chunk in chunks:
        start, end = chunk["char_start"], chunk["char_end"]
        if (type(start) is not int or type(end) is not int
                or not 0 <= start < end <= len(chapter_text) or end <= covered
                or chapter_text[covered:start].strip()):
            raise ValueError("Chunk thiếu nội dung, sai offset hoặc không phủ nội dung mới")
        value = chapter_text[start:end]
        source = [p for p in paragraphs if p["char_start"] < end and p["char_end"] > start]
        if (not source or chunk["book_id"] != book_id or chunk["chapter_id"] != chapter_id
                or chunk["paragraph_start"] != source[0]["order_no"]
                or chunk["paragraph_end"] != source[-1]["order_no"]
                or chunk["text"] != value or chunk["content_hash"] != compute_sha256(value)
                or chunk["chunk_id"] != generate_chunk_id(book_id, chapter_id, start, end, value)
                or chunk["chunk_id"] in seen):
            raise ValueError("Chunk không khớp sách/chương, lát cắt, ID hoặc hash")
        total = tokenizer_helper.count_tokens(value)
        overlap = chapter_text[start:covered] if start < covered else ""
        if (tokenizer_helper.count_content_tokens(value) > max_content_tokens
                or not 1 <= total <= max_total_tokens or type(chunk["token_count"]) is not int
                or chunk["token_count"] != total
                or tokenizer_helper.count_content_tokens(overlap) > max_overlap_tokens):
            raise ValueError("Chunk vượt giới hạn token hoặc token_count không đúng")
        if overlap:
            if start < previous_start:
                raise ValueError("Overlap phải là hậu tố của chunk liền trước")
            suffix = [(a, b) for a, b in whole_units if start <= a < b <= covered]
            if (not suffix or suffix[0][0] != start or suffix[-1][1] != covered
                    or any(chapter_text[b:a].strip() for (_, b), (a, _) in zip(suffix, suffix[1:]))):
                raise ValueError("Overlap phải gồm câu/đoạn hoàn chỉnh, không dùng mảnh câu quá dài")
        seen.add(chunk["chunk_id"])
        previous_start = start
        covered = end
    if chapter_text[covered:].strip():
        raise ValueError("Chunk chưa phủ hết nội dung chương")
