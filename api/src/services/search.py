"""Search eligible editions in one validated snapshot."""

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import PurePosixPath
import re
import sqlite3
from threading import Lock
from time import monotonic
from types import SimpleNamespace
from urllib.parse import urlsplit

import faiss
import numpy as np
from fastapi import HTTPException

from ai_library.book_embeddings import book_text
from ai_library.book_index import BookIndex
from ai_library.classroom_demo import DEMO_KIND, LOCAL_CORE_KIND
from ai_library.snapshot_control import snapshot_lease
from ai_library.e5_encoder import ModelUnavailableError, TokenLimitError, embedding_config, validate_vectors
from src.config import settings
from src.schemas.common import BookSummary, Filters
from src.schemas.search import SearchItem, SearchRequest, SearchResponse
from src.services.catalog import CatalogError, validate_local_core_sources
from src.services.eligibility import eligible_book_ids
from src.services.query_encoder import QueryEncoder, QueryEncoderProvider, encode_query
from src.services.search_ranking import BM25Index, HYBRID_DEPTH, rrf_order
from src.services.snapshot import snapshot_service

ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
HASH = re.compile(r"[0-9a-f]{64}\Z")
BOOK_ARTIFACTS = ("catalog.sqlite", "books.faiss", "mapping.jsonl")
_SNAPSHOT_CACHE_SIZE = 2
_snapshot_cache = OrderedDict()
_snapshot_cache_lock = Lock()


class SearchError(HTTPException):
    def __init__(self, status=503, code="service_unavailable",
                 message="Dữ liệu tìm kiếm chưa sẵn sàng", field=None):
        super().__init__(status, {"code": code, "message": message,
                                  "field": field, "module": "search"})


def check_deadline(deadline):
    if monotonic() >= deadline:
        raise SearchError(504, "timeout", "Tìm kiếm quá thời gian cho phép")


def _artifact(directory, entry):
    name = entry["path"]
    path = PurePosixPath(name)
    if (not name or path.is_absolute() or ".." in path.parts or "\\" in name
            or ":" in name or str(path) != name):
        raise ValueError("Đường dẫn artefact không hợp lệ")
    target = directory / name
    if not target.resolve().is_relative_to(directory.resolve()):
        raise ValueError("Artefact ngoài snapshot")
    for part in (target, *target.parents):
        if part == directory:
            break
        if part.is_symlink():
            raise ValueError("Artefact không được là symlink")
    return target


def _url(value):
    parsed = urlsplit(value)
    return (parsed.scheme in {"http", "https"} and bool(parsed.hostname)
            and parsed.username is None and parsed.password is None)


def _sources_are_approved(conn, sid, book, *, classroom_demo=False, local_core=False):
    rows = conn.execute("SELECT * FROM sources WHERE snapshot_id=? AND book_id=?",
                        (sid, book["book_id"])).fetchall()
    if local_core:
        validate_local_core_sources(book, rows)
        return
    if classroom_demo:
        if (book["has_fulltext"] or book["cover_url"] is not None
                or sorted(row["content_type"] for row in rows) != ["metadata", "summary"]
                or any(row["rights_status"] not in {"approved", "pending"}
                       or not _url(row["source_url"]) or not row["source_note"].strip()
                       or not row["rights_note"].strip() for row in rows)):
            raise ValueError("Nguồn không hợp lệ cho demo lớp học")
        return
    approved = set()
    for row in rows:
        kind = row["content_type"]
        if (row["rights_status"] == "approved" and row["rights_note"].strip()
                and row["reviewed_by"] and row["reviewed_at"] and _url(row["source_url"])):
            approved.add(kind)
    required = {"metadata", "summary"}
    if book["has_fulltext"]:
        required.add("fulltext")
    if book["cover_url"] is not None:
        required.add("cover")
        if not _url(book["cover_url"]):
            raise ValueError("URL ảnh không hợp lệ")
    if not required <= approved:
        raise ValueError("Thiếu nguồn toàn văn/ảnh bìa được duyệt")


def _validate_fulltext(conn, sid, book):
    if not book["has_fulltext"]:
        return
    chapters = conn.execute("SELECT * FROM chapters WHERE snapshot_id=? AND book_id=? ORDER BY order_no",
                            (sid, book["book_id"])).fetchall()
    if not chapters:
        raise ValueError("Sách toàn văn thiếu chương")
    for chapter in chapters:
        paragraphs = conn.execute("SELECT * FROM paragraphs WHERE snapshot_id=? AND chapter_id=? ORDER BY order_no",
                                  (sid, chapter["chapter_id"])).fetchall()
        if (not paragraphs or hashlib.sha256(chapter["text"].encode()).hexdigest() != chapter["text_hash"]
                or "\n\n".join(row["text"] for row in paragraphs) != chapter["text"]):
            raise ValueError("Chương hoặc đoạn toàn văn không hợp lệ")
        offset = 0
        for order, row in enumerate(paragraphs, 1):
            if (row["order_no"] != order or not row["text"]
                    or row["char_start"] != offset or row["char_end"] != offset + len(row["text"])):
                raise ValueError("Offset đoạn không hợp lệ")
            offset = row["char_end"] + 2


def _rank_candidates(index, candidate_ids, query, k, deadline):
    """Rank only books that passed Search filters and snapshot eligibility."""
    ordered_ids = sorted(candidate_ids)
    if not ordered_ids:
        return []
    vectors = []
    for book_id in ordered_ids:
        check_deadline(deadline)
        vectors.append(index.get_vector(book_id))
    candidate_index = faiss.IndexFlatIP(query.size)
    candidate_index.add(np.ascontiguousarray(np.stack(vectors), dtype=np.float32))
    scores, positions = candidate_index.search(query.reshape(1, -1), len(ordered_ids))
    hits = [SimpleNamespace(book_id=ordered_ids[int(position)], score=float(score))
            for score, position in zip(scores[0], positions[0])]
    hits.sort(key=lambda hit: (-hit.score, hit.book_id))
    return hits[:k]


@dataclass(frozen=True)
class SearchSnapshot:
    snapshot_id: str
    index: BookIndex
    books: dict[str, BookSummary]
    genres: set[str]
    embedding: dict
    threshold: float
    additional_artifacts: tuple[str, ...]
    bm25: BM25Index


@dataclass(frozen=True)
class SearchRanking:
    book_ids: list[str]
    weak_match: bool


EncoderProvider = Callable[[dict], QueryEncoder]
SearchRanker = Callable[[SearchSnapshot, set[str], str, int, float, EncoderProvider], SearchRanking]


def candidate_book_ids(snapshot: SearchSnapshot, filters: Filters) -> set[str]:
    for position, genre in enumerate(filters.genres):
        if genre not in snapshot.genres:
            raise SearchError(422, "invalid_input", "Mã thể loại không tồn tại", f"filters.genres.{position}")
    authors, genres = set(filters.authors), set(filters.genres)
    return {bid for bid, book in snapshot.books.items()
            if (not authors or authors.intersection(book.authors))
            and (not genres or genres.intersection(book.genres))
            and (filters.has_fulltext is None or book.has_fulltext == filters.has_fulltext)}


def rank_e5(snapshot: SearchSnapshot, candidates: set[str], query: str, k: int,
            deadline: float, get_encoder: EncoderProvider) -> SearchRanking:
    try:
        check_deadline(deadline)
        encoder = get_encoder(snapshot.embedding)
        check_deadline(deadline)
        vector = encode_query(encoder, query)
        check_deadline(deadline)
    except TokenLimitError as exc:
        raise SearchError(422, "invalid_input", "Câu tìm kiếm vượt quá 480 token", "q") from exc
    except (ModelUnavailableError, ValueError) as exc:
        raise SearchError(503, message="Không thể nạp encoder phù hợp với phiên bản dữ liệu") from exc
    hits = _rank_candidates(snapshot.index, candidates, vector, k, deadline)
    check_deadline(deadline)
    return SearchRanking([hit.book_id for hit in hits], bool(hits) and hits[0].score < snapshot.threshold)


def rank_bm25(snapshot: SearchSnapshot, candidates: set[str], query: str, k: int,
              deadline: float, _get_encoder: EncoderProvider) -> SearchRanking:
    check_deadline(deadline)
    hits = snapshot.bm25.rank(query, candidates, k)
    check_deadline(deadline)
    return SearchRanking([book_id for book_id, _ in hits], bool(hits) and hits[0][1] == 0)


def rank_hybrid(snapshot: SearchSnapshot, candidates: set[str], query: str, k: int,
                deadline: float, get_encoder: EncoderProvider) -> SearchRanking:
    e5 = rank_e5(snapshot, candidates, query, HYBRID_DEPTH, deadline, get_encoder)
    bm25 = rank_bm25(snapshot, candidates, query, HYBRID_DEPTH, deadline, get_encoder)
    book_ids = rrf_order(e5.book_ids, bm25.book_ids)[:k]
    check_deadline(deadline)
    return SearchRanking(book_ids, e5.weak_match)


def _snapshot_fingerprint(directory):
    hashes = []
    for name in ("manifest.json", *BOOK_ARTIFACTS):
        with _artifact(directory, {"path": name}).open("rb") as artifact:
            hashes.append(hashlib.file_digest(artifact, "sha256").digest())
    return tuple(hashes)


def _cached_snapshot(directory, sid, classroom_demo, deadline):
    """Reuse parsed data after matching the bytes of a validated snapshot."""
    key = (directory, sid, classroom_demo, settings.local_core_enabled)
    try:
        check_deadline(deadline)
        # Each request checks the files independently. The lock serializes cache
        # updates and full validation, without serializing reads on cache hits.
        fingerprint = _snapshot_fingerprint(directory)
        check_deadline(deadline)
        wait = -1 if deadline == float("inf") else max(0, deadline - monotonic())
        if not _snapshot_cache_lock.acquire(timeout=wait):
            raise SearchError(504, "timeout", "Tìm kiếm quá thời gian cho phép")
        try:
            check_deadline(deadline)
            cached = _snapshot_cache.get(key)
            if cached is not None and cached[0] == fingerprint:
                snapshot = cached[1]
            else:
                _snapshot_cache.pop(key, None)
                snapshot = _validate_snapshot(directory, sid, classroom_demo, deadline)
                if fingerprint != _snapshot_fingerprint(directory):
                    raise ValueError("Snapshot thay đổi trong lúc nạp")
                _snapshot_cache[key] = (fingerprint, snapshot)
                if len(_snapshot_cache) > _SNAPSHOT_CACHE_SIZE:
                    _snapshot_cache.popitem(last=False)
            _snapshot_cache.move_to_end(key)
        finally:
            _snapshot_cache_lock.release()
        for name in snapshot.additional_artifacts:
            _artifact(directory, {"path": name})
        check_deadline(deadline)
        return snapshot
    except (OSError, ValueError, RuntimeError) as exc:
        check_deadline(deadline)
        raise SearchError() from exc


def load_snapshot(snapshot_id, deadline=float("inf")):
    """Validate serving artefacts; an internal C11/C14 bundle is not a snapshot."""
    demo_path = settings.demo_snapshot
    classroom_demo = demo_path is not None
    if classroom_demo:
        try:
            directory = snapshot_service.demo_snapshot_dir(snapshot_id)
        except CatalogError as exc:
            if exc.status == 404:
                raise SearchError(exc.status, exc.code, exc.message) from exc
            raise SearchError() from exc
        sid = directory.name
    else:
        sid = snapshot_id if snapshot_id is not None else snapshot_service.active_snapshot_id
    if sid is None:
        raise SearchError()
    if not isinstance(sid, str) or ID.fullmatch(sid) is None:
        raise SearchError()
    if not classroom_demo:
        directory = settings.snapshot_path.resolve() / sid
    if directory.is_symlink() or (not classroom_demo
            and not directory.resolve().is_relative_to(settings.snapshot_path.resolve())):
        raise SearchError()
    if not directory.is_dir():
        if snapshot_id is not None:
            raise SearchError(404, "resource_not_found", "Phiên bản dữ liệu không còn được phục vụ")
        raise SearchError()
    if classroom_demo:
        return _cached_snapshot(directory, sid, classroom_demo, deadline)
    try:
        with snapshot_lease(settings.control_path, sid):
            return _cached_snapshot(directory, sid, classroom_demo, deadline)
    except TimeoutError as error:
        raise SearchError() from error


def _validate_snapshot(directory, sid, classroom_demo, deadline):
    try:
        check_deadline(deadline)
        manifest_path = directory / "manifest.json"
        if manifest_path.is_symlink():
            raise ValueError("Manifest symlink")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        local_core = manifest.get("data_kind") == LOCAL_CORE_KIND
        if local_core and (not settings.local_core_enabled or manifest.get("access_scope") != "localhost_vietnam"):
            raise ValueError("Snapshot này chỉ dùng trong demo localhost")
        if classroom_demo:
            if (manifest.get("data_kind") != DEMO_KIND
                    or manifest["demo"]["scope"] != DEMO_KIND
                    or manifest["demo"]["content"] != ["metadata", "summary"]):
                raise ValueError("Manifest không đúng phạm vi demo")
        elif manifest.get("data_kind") == DEMO_KIND or "demo" in manifest:
            raise ValueError("Snapshot demo cần cấu hình riêng")
        if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1 or manifest["snapshot_id"] != sid:
            raise ValueError("Manifest sai snapshot/schema")
        if manifest["embedding"] != embedding_config() or type(manifest["embedding"]["dimension"]) is not int:
            raise ValueError("Cấu hình embedding không tương thích C08")
        threshold = manifest["thresholds"]["search"]
        if type(threshold) not in {float, int} or not math.isfinite(threshold) or not -1 <= threshold <= 1:
            raise ValueError("Ngưỡng không hợp lệ")
        entries = manifest["files"]
        files = {}
        for entry in entries:
            name = entry["path"]
            _artifact(directory, entry)
            if name in files or not HASH.fullmatch(entry["sha256"]) or type(entry["size_bytes"]) is not int:
                raise ValueError("Danh sách artefact không hợp lệ")
            files[name] = entry
        if classroom_demo and set(files) != set(BOOK_ARTIFACTS):
            raise ValueError("Snapshot demo chỉ nhận SQLite và index sách")
        data = {}
        for name in BOOK_ARTIFACTS:
            payload = _artifact(directory, files[name]).read_bytes()
            if len(payload) != files[name]["size_bytes"] or hashlib.sha256(payload).hexdigest() != files[name]["sha256"]:
                raise ValueError("Hash/size không khớp")
            data[name] = payload
            check_deadline(deadline)
        rows = [json.loads(line) for line in data["mapping.jsonl"].decode("utf-8").splitlines()]
        fields = {"snapshot_id", "index_name", "row_id", "object_id", "content_hash"}
        for row in rows:
            if (set(row) != fields or row["snapshot_id"] != sid
                    or not isinstance(row["index_name"], str)
                    or not isinstance(row["object_id"], str) or not ID.fullmatch(row["object_id"])
                    or type(row["row_id"]) is not int or row["row_id"] < 0
                    or not HASH.fullmatch(row["content_hash"])):
                raise ValueError("Mapping không hợp lệ")
        book_rows = [row for row in rows if row["index_name"] == "books"]
        if classroom_demo and len(book_rows) != len(rows):
            raise ValueError("Snapshot demo không nhận index khác index sách")
        count = len(book_rows)
        max_books = 300 if classroom_demo else manifest["counts"]["book_count"]
        if (type(max_books) is not int or not 1 <= count <= max_books
                or [row["row_id"] for row in book_rows] != list(range(count))):
            raise ValueError("Sai row_id hoặc số vector")
        if len({row["object_id"] for row in book_rows}) != count:
            raise ValueError("Trùng book_id trong mapping")
        index = faiss.deserialize_index(np.frombuffer(data["books.faiss"], dtype=np.uint8).copy())
        if not isinstance(index, faiss.IndexFlatIP) or index.d != 384 or index.ntotal != count:
            raise ValueError("Sai loại, chiều hoặc số vector")
        validate_vectors(index.reconstruct_n(0, count), count)
        conn = sqlite3.connect((directory / "catalog.sqlite").as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA query_only=ON")
            conn.set_progress_handler(lambda: int(monotonic() >= deadline), 1000)
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Khóa ngoại không hợp lệ")
            eligible_ids = eligible_book_ids(conn, sid)
            if classroom_demo and any(conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                                      for table in ("chapters", "paragraphs", "chunks")):
                raise ValueError("Snapshot demo không nhận dữ liệu toàn văn")
            if classroom_demo:
                rights = {"approved": 0, "pending": 0}
                try:
                    rights.update(dict(conn.execute("SELECT rights_status,count(*) FROM sources GROUP BY rights_status")))
                except sqlite3.Error:
                    rights = None
                if (rights is not None and (rights != manifest["demo"]["source_rights_status_counts"]
                        or manifest["demo"]["unverified_rights"] is not bool(rights["pending"]))):
                    raise ValueError("Trạng thái quyền của snapshot demo không khớp")
            sql_rows = conn.execute("SELECT * FROM vector_mapping WHERE index_name='books' ORDER BY row_id").fetchall()
            if [dict(row) for row in sql_rows] != book_rows:
                raise ValueError("Mapping SQLite không khớp JSONL")
            raw_books = conn.execute("SELECT * FROM books ORDER BY book_id COLLATE BINARY").fetchall()
            counts = manifest["counts"]
            if (type(counts["book_count"]) is not int or type(counts["vector_count"]["books"]) is not int
                    or counts["book_count"] != len(raw_books) or counts["vector_count"]["books"] != count
                    or len(raw_books) < count):
                raise ValueError("Counts không khớp")
            if type(counts["work_count"]) is not int or counts["work_count"] != conn.execute("SELECT count(*) FROM works WHERE snapshot_id=?", (sid,)).fetchone()[0]:
                raise ValueError("Số tác phẩm không khớp")
            if type(counts["fulltext_work_count"]) is not int or counts["fulltext_work_count"] != conn.execute("SELECT count(DISTINCT work_id) FROM books WHERE snapshot_id=? AND has_fulltext=1", (sid,)).fetchone()[0]:
                raise ValueError("Số tác phẩm toàn văn không khớp")
            labels = {kind: {} for kind in ("genre", "topic")}
            for row in conn.execute("SELECT * FROM taxonomy"):
                if row["snapshot_id"] != sid:
                    raise ValueError("Taxonomy sai snapshot")
                labels[row["kind"]][row["code"]] = row["label"]
            books = {}
            book_texts = {}
            mapped_ids = set()
            hashes = {row["object_id"]: row["content_hash"] for row in book_rows}
            for row in raw_books:
                if row["snapshot_id"] != sid or row["language"] != "vi" or row["has_fulltext"] not in (0, 1):
                    raise ValueError("Book sai snapshot hoặc schema")
                bid = row["book_id"]
                authors = [x[0] for x in conn.execute("SELECT author_name FROM book_authors WHERE snapshot_id=? AND book_id=? ORDER BY order_no", (sid, bid))]
                kinds = {kind: [x[0] for x in conn.execute("SELECT code FROM book_labels WHERE snapshot_id=? AND book_id=? AND kind=? ORDER BY code COLLATE BINARY", (sid, bid, kind))] for kind in labels}
                if not row["title"].strip() or not row["summary"].strip() or not authors:
                    raise ValueError("Metadata thiếu nội dung")
                _validate_fulltext(conn, sid, row)
                if bid not in hashes:
                    # A valid catalog entry without an embedding is not a
                    # Search candidate (SPEC 10.2), but can remain in catalog.
                    continue
                mapped_ids.add(bid)
                representation = book_text(SimpleNamespace(title=row["title"], authors=authors,
                    genres=kinds["genre"], topics=kinds["topic"], summary=row["summary"]), labels["genre"], labels["topic"])
                if hashlib.sha256(representation.encode()).hexdigest() != hashes[bid]:
                    raise ValueError("content_hash sai metadata")
                if bid not in eligible_ids:
                    continue
                _sources_are_approved(conn, sid, row, classroom_demo=classroom_demo, local_core=local_core)
                book_texts[bid] = representation
                books[bid] = BookSummary(book_id=bid, work_id=row["work_id"], title=row["title"],
                    authors=authors, genres=kinds["genre"], summary=row["summary"],
                    has_fulltext=bool(row["has_fulltext"]), cover_url=row["cover_url"])
                check_deadline(deadline)
            if len(mapped_ids) != count:
                raise ValueError("Mapping trỏ tới sách không tồn tại")
        finally:
            conn.close()
        bm25 = BM25Index(book_texts)
        check_deadline(deadline)
        return SearchSnapshot(sid, BookIndex(index, book_rows, manifest), books,
                              set(labels["genre"]), manifest["embedding"], float(threshold),
                              tuple(name for name in files if name not in BOOK_ARTIFACTS), bm25)
    except SearchError:
        raise
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, sqlite3.Error, RuntimeError) as exc:
        check_deadline(deadline)
        raise SearchError() from exc


class SearchService:
    def __init__(self, ranker: SearchRanker = rank_e5):
        self._ranker = ranker
        self._providers = {}
        self._lock = Lock()

    def get_encoder(self, config):
        root = settings.model_path.resolve()
        with self._lock:
            if root not in self._providers:
                self._providers[root] = QueryEncoderProvider(root)
            provider = self._providers[root]
        return provider.get(config)

    def is_ready(self):
        try:
            snapshot = load_snapshot(None)
            self.get_encoder(snapshot.embedding)
            return True
        except (SearchError, ModelUnavailableError):
            return False

    def search(self, payload: SearchRequest, request_id: str, deadline: float):
        snapshot = load_snapshot(payload.snapshot_id, deadline)
        candidates = candidate_book_ids(snapshot, payload.filters or Filters())
        if not candidates:
            return SearchResponse(status="no_candidates", message="Không có sách thỏa bộ lọc",
                                  items=[], snapshot_id=snapshot.snapshot_id, request_id=request_id)
        ranking = self._ranker(snapshot, candidates, payload.q, payload.k, deadline, self.get_encoder)
        return SearchResponse(status="weak_match" if ranking.weak_match else "ok",
            message="Kết quả có thể chưa sát nhu cầu" if ranking.weak_match else None,
            items=[SearchItem(**snapshot.books[book_id].model_dump(), rank=rank)
                   for rank, book_id in enumerate(ranking.book_ids, 1)],
            snapshot_id=snapshot.snapshot_id, request_id=request_id)


search_service = SearchService(rank_hybrid)
