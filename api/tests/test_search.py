import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
from threading import Barrier, Event
from uuid import UUID

import faiss
import numpy as np
import pytest
from fastapi.testclient import TestClient

from ai_library.e5_encoder import ModelUnavailableError, TokenLimitError
from src.config import settings
from src.main import app
from src.middleware import search_deadline
from src.services import search as search_module
from src.services.search import search_service
from search_fixture import create_snapshot, refresh_manifest


class FakeEncoder:
    def __init__(self):
        self.calls = []

    def encode_queries(self, texts):
        self.calls.append(list(texts))
        result = np.zeros((1, 384), dtype=np.float32)
        result[0, 0] = 1
        return result


@pytest.fixture
def configured_search(tmp_path, monkeypatch):
    directory = create_snapshot(tmp_path)
    monkeypatch.setattr(settings, "SNAPSHOT_ROOT", str(tmp_path / "snapshots"))
    monkeypatch.setattr(settings, "CONTROL_ROOT", str(tmp_path / "control"))
    encoder = FakeEncoder()
    monkeypatch.setattr(search_service, "get_encoder", lambda config: encoder)
    return tmp_path, directory, encoder


@pytest.fixture
def fixture(configured_search, monkeypatch):
    monkeypatch.setattr(search_service, "_ranker", search_module.rank_e5)
    return configured_search


def post(**body):
    return TestClient(app).post("/api/v1/search", json={"q": "sách", **body})


def test_ranking_keeps_editions_and_contract(fixture):
    response = post(k=4)
    assert response.status_code == 200
    body = response.json()
    assert [book["book_id"] for book in body["items"]] == ["B_a", "B_z", "B_x", "B_m"]
    assert [book["rank"] for book in body["items"]] == [1, 2, 3, 4]
    assert body["items"][0]["work_id"] == body["items"][1]["work_id"]
    assert "score" not in body["items"][0]
    assert UUID(body["request_id"]).version == 4
    assert response.headers["X-Request-ID"] == body["request_id"]
    assert response.headers["Cache-Control"] == "no-store"


def test_tie_at_k_boundary(fixture):
    assert post(k=1).json()["items"][0]["book_id"] == "B_a"


def test_default_search_uses_hybrid(configured_search):
    response = post(q="X", k=2)
    assert response.status_code == 200
    assert [book["book_id"] for book in response.json()["items"]] == ["B_a", "B_x"]


@pytest.mark.parametrize(("ranker", "expected", "encoded"), [
    (search_module.rank_e5, ["B_a", "B_z"], [["X"]]),
    (search_module.rank_bm25, ["B_x", "B_a"], []),
    (search_module.rank_hybrid, ["B_a", "B_x"], [["X"]]),
])
def test_ranker_selection_through_search_endpoint(fixture, monkeypatch, ranker, expected, encoded):
    monkeypatch.setattr(search_service, "_ranker", ranker)
    response = post(q="X", k=2)
    assert response.status_code == 200
    result = response.json()
    assert [book["book_id"] for book in result["items"]] == expected
    assert [book["rank"] for book in result["items"]] == [1, 2]
    assert fixture[2].calls == encoded


def test_bm25_reports_no_matching_terms_as_weak(fixture, monkeypatch):
    monkeypatch.setattr(search_service, "_ranker", search_module.rank_bm25)
    response = post(q="zzyyqq", k=1)
    assert response.status_code == 200
    assert response.json()["status"] == "weak_match"
    assert response.json()["items"][0]["book_id"] == "B_a"
    assert fixture[2].calls == []


def test_hybrid_uses_snapshot_cosine_threshold_after_filtering(fixture, monkeypatch):
    directory = fixture[1]
    path = directory / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["thresholds"]["search"] = 0.81
    path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(search_service, "_ranker", search_module.rank_hybrid)
    response = post(q="X", k=2, filters={"has_fulltext": True})
    assert response.status_code == 200
    assert response.json()["status"] == "weak_match"
    assert [book["book_id"] for book in response.json()["items"]] == ["B_x"]


@pytest.mark.parametrize(("filters", "expected"), [
    ({"has_fulltext": True}, ["B_x"]),
    ({"has_fulltext": False}, ["B_a", "B_z", "B_m"]),
    ({"authors": ["An", "Bình"], "genres": ["fiction", "history"]}, ["B_x", "B_m"]),
    ({"authors": ["Nobody"]}, []),
    (None, ["B_a", "B_z", "B_x", "B_m"]),
])
def test_or_and_filters_over_full_index(fixture, filters, expected):
    response = post(k=4, filters=filters)
    assert response.status_code == 200
    assert [book["book_id"] for book in response.json()["items"]] == expected
    if not expected:
        assert response.json()["status"] == "no_candidates"
        assert fixture[2].calls == []


def test_filter_does_not_lose_lower_ranked_candidate(fixture):
    assert post(k=1, filters={"has_fulltext": True}).json()["items"][0]["book_id"] == "B_x"


@pytest.mark.parametrize("change", ["pending", "rejected", "missing", "other_snapshot"])
def test_search_requires_both_sources_approved_in_the_requested_snapshot(fixture, change):
    directory = fixture[1]
    target = post(k=4).json()["items"][0]["book_id"]
    with sqlite3.connect(directory / "catalog.sqlite") as conn:
        if change == "pending":
            conn.execute("UPDATE sources SET rights_status='pending' WHERE book_id=? AND content_type='summary'", (target,))
        elif change == "rejected":
            conn.execute("UPDATE sources SET rights_status='rejected' WHERE book_id=? AND content_type='metadata'", (target,))
        elif change == "missing":
            conn.execute("DELETE FROM sources WHERE book_id=? AND content_type='summary'", (target,))
        else:
            # Keep the source table readable while modeling approval that exists
            # only for another snapshot; eligibility must query the request SID.
            conn.execute("ALTER TABLE sources RENAME TO sources_with_fk")
            conn.execute("""CREATE TABLE sources (
                snapshot_id TEXT NOT NULL, source_id TEXT NOT NULL, book_id TEXT NOT NULL,
                content_type TEXT NOT NULL, source_url TEXT NOT NULL, source_note TEXT NOT NULL,
                rights_status TEXT NOT NULL, rights_note TEXT NOT NULL,
                reviewed_at TEXT, reviewed_by TEXT, PRIMARY KEY (snapshot_id, source_id)
            )""")
            conn.execute("""INSERT INTO sources
                SELECT snapshot_id,source_id,book_id,content_type,source_url,source_note,
                       rights_status,rights_note,reviewed_at,reviewed_by
                FROM sources_with_fk WHERE NOT (book_id=? AND content_type='summary')""", (target,))
            conn.execute("""INSERT INTO sources VALUES
                ('other-snapshot','summary_other_snapshot',?,'summary','https://fixture.example.test',
                 'Fixture source','approved','Fictional test approval','2026-11-17T00:00:00Z','fixture-reviewer')""", (target,))
            conn.execute("DROP TABLE sources_with_fk")
    refresh_manifest(directory)
    response = post(k=4)
    assert response.status_code == 200
    assert target not in [item["book_id"] for item in response.json()["items"]]
    assert len(response.json()["items"]) == 3


def test_pending_high_ranked_books_do_not_crowd_eligible_top_k(fixture):
    directory = fixture[1]
    baseline_ids = [item["book_id"] for item in post(k=4).json()["items"]]
    with sqlite3.connect(directory / "catalog.sqlite") as conn:
        conn.executemany(
            "UPDATE sources SET rights_status='pending' WHERE book_id=? AND content_type='metadata'",
            [(book_id,) for book_id in baseline_ids[:2]],
        )
    refresh_manifest(directory)
    response = post(k=2)
    assert response.status_code == 200
    assert [item["book_id"] for item in response.json()["items"]] == baseline_ids[2:4]
    assert [item["rank"] for item in response.json()["items"]] == [1, 2]


def test_search_filters_apply_to_eligible_books(fixture):
    directory = fixture[1]
    target = post(k=4, filters={"has_fulltext": True}).json()["items"][0]["book_id"]
    with sqlite3.connect(directory / "catalog.sqlite") as conn:
        conn.execute("UPDATE sources SET rights_status='rejected' WHERE book_id=? AND content_type='summary'", (target,))
    refresh_manifest(directory)
    fulltext_response = post(k=4, filters={"has_fulltext": True})
    assert fulltext_response.status_code == 200
    assert fulltext_response.json()["status"] == "no_candidates"
    filtered = post(k=4, filters={"has_fulltext": False})
    assert filtered.status_code == 200
    assert filtered.json()["status"] == "ok"
    assert target not in [item["book_id"] for item in filtered.json()["items"]]


def test_no_eligible_sources_returns_contract_no_candidates(fixture):
    directory = fixture[1]
    with sqlite3.connect(directory / "catalog.sqlite") as conn:
        conn.execute("UPDATE sources SET rights_status='pending'")
    refresh_manifest(directory)
    response = post(k=4)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "no_candidates"
    assert body["message"] == "Không có sách thỏa bộ lọc"
    assert body["items"] == []
    assert body["snapshot_id"] == "search-v1"
    assert set(body) == {"status", "message", "items", "snapshot_id", "request_id"}


def test_missing_sources_table_returns_no_candidates(fixture):
    directory = fixture[1]
    with sqlite3.connect(directory / "catalog.sqlite") as conn:
        conn.execute("DROP TABLE sources")
    refresh_manifest(directory)
    response = post(k=4)
    assert response.status_code == 200
    assert response.json()["status"] == "no_candidates"
    assert response.json()["items"] == []


def test_unicode_and_internal_spaces_are_preserved(fixture):
    result = post(q="  La\u0303o  Hạc  ", filters={"authors": ["  La\u0303o  Hạc "]})
    assert result.status_code == 200
    assert [book["book_id"] for book in result.json()["items"]] == ["B_a"]
    assert fixture[2].calls == [["Lão  Hạc"]]


@pytest.mark.parametrize(("q", "valid"), [
    ("a" * 500, True),
    ("a" * 501, False),
    ("  a  ", True),
    ("   ", False),
    ("e\u0301" * 500, True),  # NFC reduces 1000 code points to 500.
])
def test_query_character_limit_applies_after_nfc_and_trim(fixture, q, valid):
    response = post(q=q)
    assert response.status_code == (200 if valid else 422)
    if valid:
        assert fixture[2].calls == [[q.strip() if q != "e\u0301" * 500 else "é" * 500]]
    else:
        assert fixture[2].calls == []


@pytest.mark.parametrize("k", [0, 21, True, 1.0, "2"])
def test_invalid_k_types_and_bounds_are_rejected(fixture, k):
    response = post(k=k)
    assert response.status_code == 422
    assert fixture[2].calls == []


def test_empty_filter_arrays_are_no_filter_and_filters_are_strict(fixture):
    response = post(k=4, filters={"authors": [], "genres": [], "has_fulltext": None})
    assert response.status_code == 200
    assert [book["book_id"] for book in response.json()["items"]] == ["B_a", "B_z", "B_x", "B_m"]
    assert post(filters={"unknown": "value"}).status_code == 422
    assert post(filters={"genres": "fiction"}).status_code == 422


def test_search_response_status_message_items_and_public_schema(fixture):
    path = fixture[1] / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["thresholds"]["search"] = 0.81
    path.write_text(json.dumps(manifest))
    cases = [
        ({}, "ok", None, ["B_a", "B_z", "B_x", "B_m"]),
        ({"filters": {"authors": ["Nobody"]}}, "no_candidates", "Không có sách thỏa bộ lọc", []),
        ({"filters": {"has_fulltext": True}}, "weak_match", "Kết quả có thể chưa sát nhu cầu", ["B_x"]),
    ]
    for body, status, message, book_ids in cases:
        response = post(**body)
        assert response.status_code == 200
        payload = response.json()
        assert (payload["status"], payload["message"]) == (status, message)
        assert [item["book_id"] for item in payload["items"]] == book_ids
        assert [item["rank"] for item in payload["items"]] == list(range(1, len(book_ids) + 1))
        assert set(payload) == {"status", "message", "items", "snapshot_id", "request_id"}
        assert all("score" not in item for item in payload["items"])


def test_unknown_genre_rejected_without_encoding(fixture):
    response = post(filters={"genres": ["fiction", "unknown"]})
    assert response.status_code == 422
    assert response.json()["field"] == "filters.genres.1"
    assert fixture[2].calls == []


def test_explicit_snapshot_and_removed_snapshot(fixture):
    root, directory, _ = fixture
    create_snapshot(root, "new-v2", threshold=1)
    result = post(snapshot_id="search-v1", filters={"has_fulltext": True})
    assert result.status_code == 200 and result.json()["snapshot_id"] == "search-v1"
    assert result.json()["status"] == "ok"
    assert post(filters={"has_fulltext": True}).json()["status"] == "weak_match"
    assert post(snapshot_id="removed-v0").status_code == 404


def test_active_is_selected_once(fixture, monkeypatch):
    root, _, encoder = fixture
    create_snapshot(root, "next-v2", activate=False)
    original = encoder.encode_queries

    def encode(texts):
        (root / "control/active.json").write_text(json.dumps({"snapshot_id": "next-v2"}))
        return original(texts)
    monkeypatch.setattr(encoder, "encode_queries", encode)
    assert post().json()["snapshot_id"] == "search-v1"


def test_concurrent_cold_snapshot_loads_validate_once(fixture, monkeypatch):
    ready = Barrier(5)
    validations = []
    validate = search_module._validate_snapshot

    def tracked_validation(*args):
        validations.append(args[1])
        return validate(*args)

    def load():
        ready.wait(timeout=5)
        return search_module.load_snapshot(None)

    monkeypatch.setattr(search_module, "_validate_snapshot", tracked_validation)
    with ThreadPoolExecutor(max_workers=5) as pool:
        pending = [pool.submit(load) for _ in range(5)]
        snapshots = [future.result(timeout=10) for future in pending]

    assert validations == ["search-v1"]
    assert all(snapshot is snapshots[0] for snapshot in snapshots)


def test_warm_snapshot_fingerprints_run_concurrently(fixture, monkeypatch):
    cached = search_module.load_snapshot(None)
    ready = Barrier(5)
    fingerprint = search_module._snapshot_fingerprint

    def synchronized_fingerprint(directory):
        ready.wait(timeout=5)
        return fingerprint(directory)

    monkeypatch.setattr(search_module, "_snapshot_fingerprint", synchronized_fingerprint)
    with ThreadPoolExecutor(max_workers=5) as pool:
        pending = [pool.submit(search_module.load_snapshot, None) for _ in range(5)]
        assert all(future.result(timeout=10) is cached for future in pending)


def test_cached_snapshot_switch_and_removal_preserve_inflight_request(fixture, monkeypatch):
    root, directory, encoder = fixture
    create_snapshot(root, "next-v2", activate=False)
    search_module.load_snapshot(None)
    encoding_old = Event()
    resume_old = Event()
    original = encoder.encode_queries

    def encode(texts):
        if texts == ["sách cũ"]:
            encoding_old.set()
            assert resume_old.wait(timeout=5)
        return original(texts)

    monkeypatch.setattr(encoder, "encode_queries", encode)
    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(post, q="sách cũ")
        try:
            assert encoding_old.wait(timeout=5)
            active = root / "control/active.json"
            replacement = active.with_name("active.tmp")
            replacement.write_text(json.dumps({"active_snapshot_id": "next-v2"}), encoding="utf-8")
            replacement.replace(active)
            assert post().json()["snapshot_id"] == "next-v2"
            assert post(snapshot_id="search-v1").json()["snapshot_id"] == "search-v1"
            directory.rename(root / "removed-v1")
            missing = post(snapshot_id="search-v1")
            assert missing.status_code == 404
            assert missing.json()["code"] == "resource_not_found"
        finally:
            resume_old.set()
        result = old.result(timeout=10)

    assert result.status_code == 200
    assert result.json()["snapshot_id"] == "search-v1"


@pytest.mark.parametrize(("threshold", "weak"), [(0.81, True), (0.8, False), (-1, False)])
def test_manifest_threshold_and_no_public_score(fixture, threshold, weak, monkeypatch):
    path = fixture[1] / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["thresholds"]["search"] = threshold
    path.write_text(json.dumps(manifest))
    monkeypatch.setenv("SEARCH_THRESHOLD", "-1")
    result = post(filters={"has_fulltext": True}).json()
    assert result["status"] == ("weak_match" if weak else "ok")


@pytest.mark.parametrize("broken", ["mapping_missing", "mapping_hash", "mapping_id", "mapping_sql", "metadata_hash",
    "index_bytes", "index_dimension", "index_metric", "index_norm", "index_nan", "threshold", "revision", "counts", "source", "chapter"])
def test_corrupt_snapshot_is_503_without_synthetic_ids(fixture, broken):
    root, directory, encoder = fixture
    search_module.load_snapshot(None)
    update_hashes = True
    if broken == "mapping_missing":
        (directory / "mapping.jsonl").unlink()
        update_hashes = False
    elif broken in {"mapping_hash", "mapping_id"}:
        path = directory / "mapping.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[0]["object_id"] = "B_unknown"
        path.write_text("\n".join(map(json.dumps, rows)))
        update_hashes = broken != "mapping_hash"
    elif broken in {"mapping_sql", "metadata_hash", "source", "chapter"}:
        with sqlite3.connect(directory / "catalog.sqlite") as conn:
            if broken == "mapping_sql":
                conn.execute("UPDATE vector_mapping SET content_hash=? WHERE row_id=0", ("0" * 64,))
            elif broken == "source":
                conn.execute("UPDATE sources SET reviewed_by=NULL")
            elif broken == "chapter":
                conn.execute("UPDATE paragraphs SET char_start=1")
            else:
                conn.execute("UPDATE books SET summary='changed'")
    elif broken.startswith("index_"):
        if broken == "index_bytes":
            (directory / "books.faiss").write_bytes(b"corrupt")
        else:
            dim = 383 if broken == "index_dimension" else 384
            index = faiss.IndexFlatL2(dim) if broken == "index_metric" else faiss.IndexFlatIP(dim)
            vectors = np.zeros((4, dim), dtype=np.float32)
            vectors[:, 0] = np.nan if broken == "index_nan" else (2 if broken == "index_norm" else 1)
            index.add(vectors)
            faiss.write_index(index, str(directory / "books.faiss"))
    else:
        path = directory / "manifest.json"
        manifest = json.loads(path.read_text())
        if broken == "threshold": manifest["thresholds"]["search"] = None
        if broken == "revision": manifest["embedding"]["revision"] = "wrong"
        if broken == "counts": manifest["counts"]["book_count"] = 9
        path.write_text(json.dumps(manifest))
    if update_hashes:
        refresh_manifest(directory)
    response = post()
    assert response.status_code == 503
    assert response.json()["module"] == "search"
    assert "items" not in response.json()
    assert encoder.calls == []
    assert TestClient(app).get("/api/v1/health").json()["search_ready"] is False


@pytest.mark.parametrize(("error", "status", "field"), [
    (TokenLimitError(0, 481), 422, "q"),
    (ModelUnavailableError("missing local model"), 503, None),
    (ValueError("wrong vector"), 503, None),
])
def test_encoder_error_types(fixture, monkeypatch, error, status, field):
    def fail(_):
        raise error
    monkeypatch.setattr(fixture[2], "encode_queries", fail)
    response = post()
    assert response.status_code == status
    assert response.json()["field"] == field


def test_timeout_has_no_retry_and_does_not_block_event_loop(fixture, monkeypatch):
    entered, release = Event(), Event()
    def slow(texts):
        fixture[2].calls.append(list(texts))
        entered.set()
        assert release.wait(5)
        return np.eye(1, 384, dtype=np.float32)
    monkeypatch.setattr(fixture[2], "encode_queries", slow)
    monkeypatch.setattr(search_deadline, "SEARCH_DEADLINE_SECONDS", 0.05)
    try:
        with TestClient(app) as client:
            result = client.post("/api/v1/search", json={"q": "sách"})
            assert entered.is_set()
            assert result.status_code == 504
            assert result.json()["code"] == "timeout"
            assert result.json()["module"] == "search"
            release.set()
    finally:
        release.set()
    assert fixture[2].calls == [["sách"]]


def test_deadline_includes_slow_body(monkeypatch):
    from src.middleware.search_deadline import SearchDeadlineMiddleware
    monkeypatch.setattr(search_deadline, "SEARCH_DEADLINE_SECONDS", 0.01)
    messages = []
    async def receive():
        await asyncio.sleep(0.1)
        return {"type": "http.request", "body": b"{}"}
    async def downstream(scope, receive, send):
        await receive()
    async def send(message):
        messages.append(message)
    asyncio.run(SearchDeadlineMiddleware(downstream)({"type": "http", "method": "POST",
        "path": "/api/v1/search", "state": {"request_id": "00000000-0000-4000-8000-000000000001"}}, receive, send))
    assert messages[0]["status"] == 504


def test_no_active_is_503_and_invalid_input_still_422(fixture):
    (fixture[0] / "control/active.json").unlink()
    assert post().status_code == 503
    assert post(q="   ").status_code == 422
    assert post(k=True).status_code == 422
    assert post(snapshot_id=None).status_code == 422
    assert TestClient(app).post("/api/v1/search?unknown=1", json={"q": "sách"}).status_code == 422


def test_readiness_checks_encoder_and_index(fixture, monkeypatch):
    assert TestClient(app).get("/api/v1/health").json()["search_ready"] is True
    def unavailable(config):
        raise ModelUnavailableError("offline cache missing")
    monkeypatch.setattr(search_service, "get_encoder", unavailable)
    assert TestClient(app).get("/api/v1/health").json()["search_ready"] is False
    assert post().status_code == 503


@pytest.mark.parametrize("threshold", [True, "0.5", 1.1, float("nan")])
def test_invalid_threshold_is_not_silently_replaced(fixture, threshold):
    path = fixture[1] / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["thresholds"]["search"] = threshold
    path.write_text(json.dumps(manifest))
    assert post().status_code == 503


def test_catalog_book_without_vector_is_not_a_search_candidate(fixture):
    directory = fixture[1]
    with sqlite3.connect(directory / "catalog.sqlite") as conn:
        conn.execute("DELETE FROM vector_mapping WHERE object_id='B_m'")
    mapping = directory / "mapping.jsonl"
    mapping.write_bytes(b"\n".join(mapping.read_bytes().splitlines()[:3]) + b"\n")
    index = faiss.read_index(str(directory / "books.faiss"))
    subset = faiss.IndexFlatIP(384)
    subset.add(index.reconstruct_n(0, 3))
    faiss.write_index(subset, str(directory / "books.faiss"))
    path = directory / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["counts"]["vector_count"]["books"] = 3
    path.write_text(json.dumps(manifest))
    refresh_manifest(directory)
    response = post(k=4)
    assert response.status_code == 200
    assert [item["book_id"] for item in response.json()["items"]] == ["B_a", "B_z", "B_x"]
    assert post(filters={"genres": ["history"]}).json()["status"] == "no_candidates"


def test_unrelated_chunk_index_does_not_disable_search(fixture):
    path = fixture[1] / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["files"].append({"path": "chunks/B_x.faiss", "sha256": "0" * 64, "size_bytes": 123})
    path.write_text(json.dumps(manifest))
    assert post().status_code == 200


def test_search_does_not_modify_sqlite(fixture):
    path = fixture[1] / "catalog.sqlite"
    original = path.read_bytes()
    assert post().status_code == 200
    assert path.read_bytes() == original
    assert not path.with_name("catalog.sqlite-wal").exists()


def test_health_stays_responsive_during_encoder_warmup(fixture, monkeypatch):
    from src.routes import health
    from src.services.snapshot import snapshot_service
    release = Event()
    def warming():
        assert release.wait(5)
        return True
    monkeypatch.setattr(snapshot_service, "is_search_ready", warming)
    monkeypatch.setattr(health, "HEALTH_DEADLINE_SECONDS", 0.03)
    try:
        with TestClient(app) as client:
            result = client.get("/api/v1/health")
            assert result.status_code == 200 and result.json()["search_ready"] is False
            release.set()
    finally:
        release.set()
