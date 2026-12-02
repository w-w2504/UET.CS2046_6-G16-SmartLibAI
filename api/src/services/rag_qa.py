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
from threading import Lock
from time import monotonic

from ai_library.e5_encoder import ModelUnavailableError, TokenLimitError
from ai_library.text_utils import split_sentences_vietnamese
from src.config import settings
from src.schemas.qa import Citation, QARequest, QAResponse
from src.services.catalog import CatalogError, CatalogValidationCache
from src.services.gemini_adapter import GeminiAdapter, GeminiError, GeminiOutput, GeminiPrompt
from src.services.query_encoder import encode_query
from src.services.rag_prompt import PROMPT_FILE
from src.services.rag_retrieval import load_chunk_index, rank_chunks, select_chunks
from src.services.search import search_service
from src.services.snapshot import snapshot_service

logger = logging.getLogger(__name__)
INSUFFICIENT = "Chưa tìm được đoạn đủ căn cứ để trả lời"
OUT_OF_SCOPE = "Hãy hỏi về một nhân vật hoặc sự kiện cụ thể trong ấn bản đang đọc"
MARKER = re.compile(r"\[\s*[Cc]\s*\d+[^\[\]\r\n]*\]")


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
    answer = output.answer.strip()
    markers = MARKER.findall(answer)
    if output.status != "answered":
        if output.citation_labels or markers:
            raise invalid
        fallback = INSUFFICIENT if output.status == "insufficient_evidence" else OUT_OF_SCOPE
        return _result(output.status, answer or fallback, sid, request_id)

    by_label = {citation.label: citation for citation in sources}
    labels = output.citation_labels
    if (not answer or not labels or any(label not in by_label for label in labels)
            or list(dict.fromkeys(markers)) != [f"[{label}]" for label in labels]
            or not 1 <= len(split_sentences_vietnamese(MARKER.sub("", answer))) <= 6):
        raise invalid
    return QAResponse(
        status="answered", answer=answer, message=None, citations=[by_label[label] for label in labels],
        snapshot_id=sid, request_id=request_id,
    )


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
            embedding = catalog.manifest["embedding"]
            threshold = catalog.manifest["thresholds"]["rag"]
            qa = catalog.manifest["qa_config"]
            budget = qa["context_budget"] - qa["output_reserve"]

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
                hits = rank_chunks(catalog, _directory(catalog), payload.book_id, vector)
            except (ValueError, OSError, RuntimeError):
                raise _unavailable() from None
        if not hits or (threshold is not None and hits[0].score < threshold):
            return _result("insufficient_evidence", INSUFFICIENT, sid, request_id)
        sources = [
            Citation(
                label=f"C{index}", quote=hit.chunk["text"],
                **{field: hit.chunk[field] for field in (
                    "snapshot_id", "book_id", "chapter_id", "chunk_id",
                    "paragraph_start", "paragraph_end", "char_start", "char_end",
                )},
            ) for index, hit in enumerate(select_chunks(hits), 1)
        ]
        return Evidence(sid, system, sources, adapter, budget)

    async def answer(self, payload: QARequest, request_id: str, ip: str, deadline: float) -> QAResponse:
        evidence = await asyncio.to_thread(self._prepare, payload, request_id, ip, deadline)
        if isinstance(evidence, QAResponse):
            return evidence
        with self._provider_slot():
            while evidence.sources:
                context = [source.model_dump(exclude={"quote"}) | {"text": source.quote}
                           for source in evidence.sources]
                prompt = GeminiPrompt(evidence.system, payload.book_id, payload.question, context)
                count = await evidence.adapter.count_tokens(prompt, deadline=deadline)
                if count <= evidence.input_budget:
                    generated = await evidence.adapter.generate(prompt, deadline=deadline)
                    result = _render(generated.output, evidence.sources, evidence.snapshot_id, request_id)
                    logger.info("qa request_id=%s snapshot=%s input_tokens=%s output_tokens=%s model=%s status=%s",
                                request_id, evidence.snapshot_id, generated.input_tokens,
                                generated.output_tokens, generated.model_version, result.status)
                    return result
                evidence.sources.pop()
        return _result("insufficient_evidence", INSUFFICIENT, evidence.snapshot_id, request_id)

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
