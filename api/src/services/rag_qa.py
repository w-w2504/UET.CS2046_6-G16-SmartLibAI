"""Prepare evidence for one edition, then call the configured QA provider."""

import asyncio
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import logging
from math import ceil
from pathlib import Path
import re
from sqlite3 import Row
from threading import Lock
from time import monotonic

from ai_library.e5_encoder import ModelUnavailableError, TokenLimitError
from ai_library.text_utils import split_sentences_vietnamese
from src.config import settings
from src.schemas.qa import BookMetadataCitation, Citation, QARequest, QAResponse
from src.services.catalog import CatalogError, CatalogValidationCache
from src.services.gemini_adapter import GeminiAdapter, GeminiError, GeminiOutput, GeminiPrompt
from src.services.query_encoder import encode_query
from src.services.rag_prompt import PROMPT_FILE
from src.services.rag_retrieval import chapter_overview, load_chunk_index, rank_chunks, select_chunks
from src.services.search import search_service
from src.services.snapshot import snapshot_service

logger = logging.getLogger(__name__)
INSUFFICIENT = "Chưa tìm được đoạn đủ căn cứ để trả lời"
OUT_OF_SCOPE = "Hãy hỏi về một nhân vật hoặc sự kiện cụ thể trong ấn bản đang đọc"
MARKER = re.compile(r"\[\s*[Cc]\s*\d+[^\[\]\r\n]*\]")
GROUPED_MARKER = re.compile(r"\[\s*(C\d+(?:\s*,\s*C\d+)+)\s*\]")
CURRENT_CHAPTER = re.compile(r"\bchương (?:đang đọc|hiện tại|này)\b")
NUMBERED_CHAPTER = re.compile(r"\bchương (?:thứ )?([0-9]{1,6}|đầu tiên|đầu|cuối)\b")
CHAPTER_TITLE_NUMBER = re.compile(r"^chương\s+([0-9]+|[ivxlcdm]+|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười)\b", re.I)
CHAPTER_RANGE = re.compile(r"\bchương (?:thứ )?[0-9]+\s*(?:đến|tới|và|[-–—])\s*[0-9]+\b")
CHAPTER_OVERVIEW = re.compile(
    r"\b(?:(?:tóm tắt|tóm lược)(?: (?:diễn biến|nội dung)(?: của)?)?|"
    r"tổng quan(?: về)?|(?:các |những )?ý chính(?: cần nhớ)?(?: (?:trong|của))?) chương\b"
)
AUTHOR_QUESTION = re.compile(
    r"(?:tác giả(?: của (?:cuốn )?sách(?: này)?| cuốn sách này)?(?: là ai)?"
    r"|(?:cuốn )?sách(?: này)? (?:do ai viết|do ai sáng tác|của ai)"
    r"|ai (?:là tác giả(?: của (?:cuốn )?sách(?: này)?)?|(?:viết|sáng tác) (?:cuốn )?sách(?: này)?))"
)
SUMMARY_QUESTION = re.compile(
    r"(?:(?:mô tả|giới thiệu)(?:(?: về| của)? (?:cuốn )?sách(?: này)?)?(?: là gì)?"
    r"|(?:cuốn )?sách(?: này)? (?:nói về (?:gì|điều gì)|viết về gì)"
    r"|(?:cho tôi xem |cho tôi biết )?phần (?:mô tả|giới thiệu)(?: (?:cuốn )?sách(?: này)?)?)"
)


def _unavailable():
    return GeminiError(503, "service_unavailable", "Hỏi đáp tạm thời chưa sẵn sàng")


def _deadline(deadline):
    if monotonic() >= deadline:
        raise GeminiError(504, "request_timeout", "Quá thời gian hỏi đáp")


def _result(status, message, sid, request_id):
    return QAResponse(
        status=status, answer="", message=message, citations=[], snapshot_id=sid, request_id=request_id,
    )


def _render(output: GeminiOutput, sources: list[Citation], sid: str, request_id: str) -> QAResponse:
    invalid = GeminiError(503, "invalid_generation", "Câu trả lời hoặc dẫn chứng của Gemini không hợp lệ")
    answer = GROUPED_MARKER.sub(
        lambda match: " ".join(f"[{label.strip()}]" for label in match.group(1).split(",")),
        output.answer.strip(),
    )
    markers = MARKER.findall(answer)
    if output.status != "answered":
        if output.citation_labels or markers:
            logger.warning("qa request_id=%s invalid_generation=refusal_contains_citations", request_id)
            raise invalid
        fallback = INSUFFICIENT if output.status == "insufficient_evidence" else OUT_OF_SCOPE
        return _result(output.status, answer or fallback, sid, request_id)

    by_label = {citation.label: citation for citation in sources}
    labels = output.citation_labels
    if (not answer or not labels or any(label not in by_label for label in labels)
            or list(dict.fromkeys(markers)) != [f"[{label}]" for label in labels]):
        logger.warning("qa request_id=%s invalid_generation=citation_mismatch", request_id)
        raise invalid
    if not 1 <= len(split_sentences_vietnamese(MARKER.sub("", answer))) <= 6:
        logger.warning("qa request_id=%s invalid_generation=sentence_count", request_id)
        raise invalid
    return QAResponse(
        status="answered", answer=answer, message=None, citations=[by_label[label] for label in labels],
        snapshot_id=sid, request_id=request_id,
    )


def _book_metadata_answer(catalog, payload: QARequest, request_id: str) -> QAResponse | None:
    question = " ".join(payload.question.casefold().rstrip("?!.,").split())
    if AUTHOR_QUESTION.fullmatch(question):
        field, content_type = "authors", "metadata"
    elif SUMMARY_QUESTION.fullmatch(question):
        field, content_type = "summary", "summary"
    else:
        return None

    key = (catalog.snapshot_id, payload.book_id)
    # The catalog has already validated source rights for this snapshot's
    # scope. Local core supports batch approvals without a per-source date.
    sources = catalog.rows(
        "SELECT source_id FROM sources WHERE snapshot_id=? AND book_id=? "
        "AND content_type=? AND rights_status='approved' ORDER BY source_id LIMIT 1",
        (*key, content_type),
    )
    if field == "authors":
        authors = catalog.rows("SELECT author_name FROM book_authors WHERE snapshot_id=? AND book_id=? ORDER BY order_no", key)
        quote = ", ".join(row["author_name"] for row in authors)
    else:
        quote = catalog.book(payload.book_id)["summary"]
    if not sources or not quote.strip():
        return _result("insufficient_evidence", "Chưa có thông tin đã duyệt để trả lời", catalog.snapshot_id, request_id)

    citation = BookMetadataCitation(
        source_type="book_metadata", label="C1", snapshot_id=catalog.snapshot_id, book_id=payload.book_id,
        source_id=sources[0]["source_id"], field=field, quote=quote,
    )
    answer = f"Sách do {quote} viết. [C1]" if field == "authors" else f"{quote} [C1]"
    return QAResponse(status="answered", answer=answer, message=None, citations=[citation],
                      snapshot_id=catalog.snapshot_id, request_id=request_id)


def _outside_scope(catalog, question: str) -> bool:
    folded = question.casefold()
    if "tóm tắt" in folded and any(
        phrase in folded for phrase in ("cả sách", "toàn bộ sách", "toàn bộ tác phẩm", "cả cuốn")
    ):
        return True
    if "so sánh" not in folded:
        return False
    words = set(re.findall(r"[a-z0-9_-]+", folded))
    books = catalog.rows("SELECT book_id,title FROM books WHERE snapshot_id=?", (catalog.snapshot_id,))
    if sum(book["book_id"].casefold() in words for book in books) >= 2:
        return True
    titles = sorted({book["title"].casefold() for book in books}, key=len, reverse=True)
    matches = 0
    for title in titles:
        remaining, found = re.subn(r"(?<!\w)" + re.escape(title) + r"(?!\w)", " ", folded)
        if found:
            matches += 1
            folded = remaining
            if matches == 2:
                return True
    return False


def _number_in_chapter_title(title: str) -> int | None:
    match = CHAPTER_TITLE_NUMBER.match(title.casefold())
    if match is None:
        return None
    token = match.group(1)
    if token.isdigit():
        return int(token)
    spelled = {'một': 1, 'hai': 2, 'ba': 3, 'bốn': 4, 'năm': 5,
               'sáu': 6, 'bảy': 7, 'tám': 8, 'chín': 9, 'mười': 10}
    if token in spelled:
        return spelled[token]
    values = {'i': 1, 'v': 5, 'x': 10, 'l': 50, 'c': 100, 'd': 500, 'm': 1000}
    total = 0
    for position, char in enumerate(token):
        current = values[char]
        total += -current if position + 1 < len(token) and current < values[token[position + 1]] else current
    return total


def _chapter_scope(catalog, payload: QARequest) -> tuple[Row | None, str | None]:
    question = " ".join(payload.question.casefold().split())
    if not re.search(r"\bchương\b(?! trình\b)", question):
        return None, None
    chapters = catalog.rows(
        "SELECT chapter_id, order_no, title FROM chapters WHERE snapshot_id=? AND book_id=? ORDER BY order_no",
        (catalog.snapshot_id, payload.book_id),
    )
    if CHAPTER_RANGE.search(question):
        return None, "Hãy chọn một chương để mình tìm dẫn chứng."
    matches = []
    remaining = question
    # Match named chapters before interpreting a numeral within a longer title.
    titles = {row["title"].casefold() for row in chapters if len(row["title"]) >= 4}
    for title in sorted(titles, key=lambda item: (-len(item), item)):
        if NUMBERED_CHAPTER.fullmatch(title):
            continue
        prefix = "" if title.startswith("chương ") else r'chương (?:có tên )?["“]?'
        remaining, found = re.subn(r"(?<!\w)" + prefix + re.escape(title) + r"(?!\w)", " ", remaining)
        if found:
            matches.extend(row for row in chapters if row["title"].casefold() == title)
    numbered = [(row, _number_in_chapter_title(row['title'])) for row in chapters]
    for match in NUMBERED_CHAPTER.finditer(remaining):
        number = match.group(1)
        target = max((value for _, value in numbered if value is not None), default=None) if number == 'cuối' else (int(number) if number.isdigit() else 1)
        candidates = [row for row, value in numbered if value == target and target is not None]
        if len(candidates) != 1:
            return None, f"Không tìm thấy chương {number} trong mục lục của sách này."
        matches.append(candidates[0])
    if CURRENT_CHAPTER.search(remaining):
        current = next((row for row in chapters if row["chapter_id"] == payload.current_chapter_id), None)
        if current is None and (not matches or payload.current_chapter_id is not None):
            return None, "Hãy mở chương cần hỏi hoặc ghi rõ số chương trong câu hỏi."
        if current is not None:
            matches.append(current)
    distinct = {chapter["chapter_id"]: chapter for chapter in matches}
    if len(distinct) > 1:
        return None, "Câu hỏi nhắc tới nhiều chương. Hãy chọn một chương để tìm dẫn chứng."
    if not distinct and CHAPTER_OVERVIEW.search(question):
        return None, "Bạn muốn hỏi chương nào? Hãy cho biết số chương hoặc tên trong mục lục."
    return next(iter(distinct.values()), None), None


def _directory(catalog) -> Path:
    return Path(catalog.conn.execute("PRAGMA database_list").fetchone()["file"]).parent


def _snapshot_prompt(catalog, directory: Path) -> str:
    manifest = catalog.manifest
    config = manifest["qa_config"]
    preview = settings.local_core_enabled and catalog.local_core
    if (settings.demo_snapshot is not None
            or (manifest["thresholds"]["rag"] is None and not preview)
            or (not preview and config["model"] != settings.LLM_MODEL.strip().removeprefix("models/"))
            or config["provider"] != "gemini_developer" or config["thinking_level"] != "minimal"
            or config["output_reserve"] != settings.OUTPUT_RESERVE
            or config["context_budget"] != settings.APP_CONTEXT_BUDGET):
        raise _unavailable()
    entry = next((file for file in manifest["files"] if file["path"] == PROMPT_FILE), None)
    if entry is None:
        raise _unavailable()
    try:
        content = (directory / PROMPT_FILE).read_bytes()
        if len(content) != entry["size_bytes"] or hashlib.sha256(content).hexdigest() != entry["sha256"]:
            raise _unavailable()
        if entry["sha256"] != config["prompt_hash"]:
            raise _unavailable()
        return content.decode("utf-8")
    except (OSError, UnicodeError):
        raise _unavailable() from None


@dataclass(frozen=True)
class Evidence:
    snapshot_id: str
    system: str
    sources: list[Citation]
    adapter: GeminiAdapter
    input_budget: int
    chapter_title: str | None = None
    overview_size: int = 0


class QAService:
    def __init__(self):
        self._catalog_cache = CatalogValidationCache()
        self._lock = Lock()
        self._requests = {}
        self._busy = False
        self._cooldown_until = 0.0
        self._provider_failed = False

    def _register_request(self, ip):
        now = monotonic()
        with self._lock:
            self._requests = {key: times for key, times in self._requests.items() if times[-1] > now - 60}
            times = self._requests.setdefault(ip, deque())
            while times and times[0] <= now - 60:
                times.popleft()
            if len(times) >= max(1, settings.QA_IP_RPM):
                raise GeminiError(
                    429, "rate_limited", "Đã vượt giới hạn tần suất hỏi đáp",
                    retry_after=ceil(times[0] + 60 - now),
                )
            times.append(now)

    @contextmanager
    def _provider_slot(self):
        with self._lock:
            if self._cooldown_until > monotonic():
                raise GeminiError(503, "service_unavailable", "Dịch vụ Gemini đang hết hạn mức",
                                  retry_after=ceil(self._cooldown_until - monotonic()))
            if self._busy:
                raise GeminiError(503, "service_unavailable", "Hệ thống hỏi đáp đang bận, vui lòng thử lại")
            self._busy = True
        try:
            yield
        except GeminiError as error:
            with self._lock:
                self._provider_failed = error.retry_after is None and error.code == "service_unavailable"
                if error.retry_after is not None:
                    self._cooldown_until = monotonic() + error.retry_after
            raise
        else:
            with self._lock:
                self._provider_failed = False
        finally:
            with self._lock:
                self._busy = False

    def _prepare(self, payload: QARequest, request_id: str, ip: str, deadline: float) -> Evidence | QAResponse:
        options = {"allow_demo": False, "validation_cache": self._catalog_cache, "deadline": deadline}
        overview_size = 0
        chunks = None
        with snapshot_service.open_catalog(payload.snapshot_id, **options) as catalog:
            sid = catalog.snapshot_id
            if not catalog.book(payload.book_id)["has_fulltext"]:
                raise GeminiError(409, "fulltext_unavailable", "Sách chưa có toàn văn được duyệt")
            system = _snapshot_prompt(catalog, _directory(catalog))
            adapter = GeminiAdapter(settings)
            if not catalog.manifest["counts"]["vector_count"].get(f"chunks:{payload.book_id}"):
                raise _unavailable()
            self._register_request(ip)
            if _outside_scope(catalog, payload.question):
                return _result("out_of_scope", OUT_OF_SCOPE, sid, request_id)
            metadata_answer = _book_metadata_answer(catalog, payload, request_id)
            if metadata_answer is not None:
                return metadata_answer
            chapter, scope_error = _chapter_scope(catalog, payload)
            if scope_error:
                return _result("out_of_scope", scope_error, sid, request_id)
            chapter_id = chapter["chapter_id"] if chapter else None
            chapter_title = chapter["title"] if chapter else None
            if chapter_id is not None and CHAPTER_OVERVIEW.search(" ".join(payload.question.casefold().split())):
                try:
                    chunks, overview_size = chapter_overview(catalog, _directory(catalog), payload.book_id, chapter_id)
                except (ValueError, OSError, RuntimeError):
                    raise _unavailable() from None
            embedding = catalog.manifest["embedding"]
            threshold = catalog.manifest["thresholds"]["rag"]
            qa = catalog.manifest["qa_config"]
            budget = qa["context_budget"] - qa["output_reserve"]

        if chunks is None:
            try:
                _deadline(deadline)
                encoder = search_service.get_encoder(embedding)
                _deadline(deadline)
                vector = encode_query(encoder, payload.question).reshape(1, -1)
                _deadline(deadline)
            except TokenLimitError:
                raise CatalogError(422, "invalid_input", "Câu hỏi vượt quá 480 token", field="question") from None
            except (ModelUnavailableError, ValueError):
                raise _unavailable() from None

            with snapshot_service.open_catalog(sid, **options) as catalog:
                try:
                    hits = rank_chunks(catalog, _directory(catalog), payload.book_id, vector, chapter_id=chapter_id)
                except (ValueError, OSError, RuntimeError):
                    raise _unavailable() from None
            if hits and (threshold is None or hits[0].score >= threshold):
                chunks = [hit.chunk for hit in select_chunks(hits)]
        if not chunks:
            return _result("insufficient_evidence", INSUFFICIENT, sid, request_id)
        sources = [
            Citation(
                label=f"C{index}", quote=chunk["text"],
                **{field: chunk[field] for field in (
                    "snapshot_id", "book_id", "chapter_id", "chunk_id",
                    "paragraph_start", "paragraph_end", "char_start", "char_end",
                )},
            ) for index, chunk in enumerate(chunks, 1)
        ]
        return Evidence(sid, system, sources, adapter, budget, chapter_title, overview_size)

    async def answer(self, payload: QARequest, request_id: str, ip: str, deadline: float) -> QAResponse:
        evidence = await asyncio.to_thread(self._prepare, payload, request_id, ip, deadline)
        if isinstance(evidence, QAResponse):
            return evidence
        question = payload.question
        if evidence.overview_size:
            question += "\nTóm lược các ý chính trong những đoạn trích theo thứ tự đọc và dẫn nguồn cho từng ý."
        with self._provider_slot():
            while evidence.sources:
                sources = [source.model_copy(update={"label": f"C{index}"})
                           for index, source in enumerate(evidence.sources, 1)]
                context = [source.model_dump(exclude={"quote"}) | {"text": source.quote}
                           for source in sources]
                if evidence.chapter_title:
                    for excerpt in context:
                        excerpt["chapter_title"] = evidence.chapter_title
                prompt = GeminiPrompt(evidence.system, payload.book_id, question, context)
                count = await evidence.adapter.count_tokens(prompt, deadline=deadline)
                if count <= evidence.input_budget:
                    generated = await evidence.adapter.generate(prompt, deadline=deadline)
                    result = _render(generated.output, sources, evidence.snapshot_id, request_id)
                    if result.status == "answered" and evidence.overview_size > len(evidence.sources):
                        result.answer = "Các ý chính từ những đoạn được chọn\n\n" + result.answer
                    logger.info("qa request_id=%s snapshot=%s input_tokens=%s output_tokens=%s model=%s status=%s",
                                request_id, evidence.snapshot_id, generated.input_tokens,
                                generated.output_tokens, generated.model_version, result.status)
                    return result
                if evidence.overview_size and len(evidence.sources) > 2:
                    evidence.sources.pop(-2)
                else:
                    evidence.sources.pop()
        return _result("insufficient_evidence", INSUFFICIENT, evidence.snapshot_id, request_id)

    def is_book_available(self, catalog, book_id: str) -> bool:
        """Check local prerequisites for an edition without making a provider request."""
        try:
            GeminiAdapter(settings)
            directory = _directory(catalog)
            _snapshot_prompt(catalog, directory)
            load_chunk_index(catalog, directory, book_id)
        except (CatalogError, GeminiError, ValueError, OSError, RuntimeError):
            return False
        return True

    def is_ready(self) -> bool:
        with self._lock:
            if self._provider_failed or self._cooldown_until > monotonic():
                return False
        try:
            GeminiAdapter(settings)
            with snapshot_service.open_catalog(allow_demo=False, validation_cache=self._catalog_cache) as catalog:
                directory = _directory(catalog)
                _snapshot_prompt(catalog, directory)
                embedding = catalog.manifest["embedding"]
                for name in catalog.manifest["counts"]["vector_count"]:
                    if name.startswith("chunks:"):
                        try:
                            load_chunk_index(catalog, directory, name[7:])
                        except (CatalogError, ValueError, OSError, RuntimeError):
                            continue
                        break
                else:
                    return False
            search_service.get_encoder(embedding)
        except (CatalogError, GeminiError, ModelUnavailableError):
            return False
        return True


qa_service = QAService()
