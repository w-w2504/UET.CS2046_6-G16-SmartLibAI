from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import faiss
from fastapi.testclient import TestClient
import numpy as np
import pytest

from ai_library.e5_encoder import DIMENSION
from catalog_fixture import BOOK_ID, CHAPTER_IDS, CHUNK_ID, METADATA_BOOK_ID, create_snapshot, digest, refresh_manifest
from src.config import settings
from src.main import app
from src.services.catalog import dataset_hash
from src.services.gemini_adapter import GeminiOutput, GeminiResult
from src.services import rag_qa
from src.services.rag_prompt import PROMPT_FILE, release_prompt_bytes


@pytest.fixture
def qa(tmp_path, monkeypatch):
    fixture = create_snapshot(tmp_path, "qa-v1")
    sid, directory = fixture["snapshot_id"], fixture["snapshot_dir"]
    with closing(sqlite3.connect(directory / "catalog.sqlite")) as conn, conn:
        first_hash = conn.execute("SELECT content_hash FROM chunks WHERE chunk_id=?", (CHUNK_ID,)).fetchone()[0]
        text = conn.execute("SELECT text FROM paragraphs WHERE chapter_id=? AND order_no=1", (CHAPTER_IDS[1],)).fetchone()[0]
        second_hash = digest(text.encode())
        conn.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (sid, "K_second", BOOK_ID, CHAPTER_IDS[1], 1, 1, 0, len(text), text, 20, second_hash))
        conn.executemany("INSERT INTO vector_mapping VALUES (?,?,?,?,?)", [
            (sid, f"chunks:{BOOK_ID}", 0, CHUNK_ID, first_hash),
            (sid, f"chunks:{BOOK_ID}", 1, "K_second", second_hash),
        ])
    manifest = refresh_manifest(directory)
    index_name = f"chunks/{BOOK_ID}.faiss"
    (directory / "chunks").mkdir()
    index = faiss.IndexFlatIP(DIMENSION)
    index.add(np.eye(2, DIMENSION, dtype=np.float32))
    faiss.write_index(index, str(directory / index_name))
    (directory / PROMPT_FILE).write_bytes(release_prompt_bytes())
    for name in (index_name, PROMPT_FILE):
        data = (directory / name).read_bytes()
        manifest["files"].append({"path": name, "sha256": digest(data), "size_bytes": len(data)})
    manifest["qa_config"]["prompt_hash"] = digest(release_prompt_bytes())
    manifest["thresholds"]["rag"] = 0.5
    manifest["counts"]["vector_count"][f"chunks:{BOOK_ID}"] = 2
    manifest["dataset_hash"] = dataset_hash(manifest["files"])
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for name, value in {
        "SNAPSHOT_ROOT": str(fixture["snapshot_root"]), "CONTROL_ROOT": str(fixture["control_root"]),
        "SMARTLIBAI_DEMO_SNAPSHOT": None, "CLASSROOM_DEMO_SNAPSHOT": None, "SMARTLIBAI_LOCAL_CORE": False,
        "GEMINI_API_KEY": "test-key", "LLM_BASE_URL": "https://example.invalid", "LLM_MODEL": manifest["qa_config"]["model"],
        "QA_DEADLINE_SECONDS": 30, "QA_IP_RPM": 5, "OUTPUT_RESERVE": 2048, "APP_CONTEXT_BUDGET": 8192,
    }.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(rag_qa, "qa_service", rag_qa.QAService())
    encoder = SimpleNamespace(encode_queries=lambda _: np.eye(1, DIMENSION, dtype=np.float32))
    monkeypatch.setattr(rag_qa.search_service, "get_encoder", lambda _: encoder)
    state = SimpleNamespace(client=TestClient(app), counts=[], generations=[], label="C1", directory=directory)

    class FakeGemini:
        def __init__(self, _settings):
            pass

        async def count_tokens(self, prompt, *, deadline):
            state.counts.append(prompt)
            return 7000 if len(prompt.context) > 1 else 400

        async def generate(self, prompt, *, deadline):
            state.generations.append(prompt)
            output = GeminiOutput(status="answered", answer=f"Nội dung ở chương một. [{state.label}]",
                                  citation_labels=[state.label])
            return GeminiResult(output, "mock-model", 400, 10, 0)

    monkeypatch.setattr(rag_qa, "GeminiAdapter", FakeGemini)
    return state


def _ask(qa, **overrides):
    return qa.client.post("/api/v1/qa", json={
        "book_id": BOOK_ID, "question": "Chương đầu kể gì?", "snapshot_id": "qa-v1",
    } | overrides)


def test_qa_trims_whole_chunk_and_opens_exact_citation(qa):
    response = _ask(qa)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "answered"
    assert [len(prompt.context) for prompt in qa.counts] == [2, 1]
    assert qa.generations == [qa.counts[-1]]
    citation, = result["citations"]
    assert citation["book_id"] == BOOK_ID and citation["chunk_id"] == CHUNK_ID
    assert citation["quote"] == qa.generations[0].context[0]["text"]
    chapter = qa.client.get(f"/api/v1/chapters/{citation['chapter_id']}",
                            params={"snapshot_id": citation["snapshot_id"], "chunk_id": citation["chunk_id"]})
    assert chapter.status_code == 200
    assert chapter.json()["highlight"]["chunk_id"] == CHUNK_ID


def test_qa_rejects_unselected_label(qa):
    qa.label = "C2"
    response = _ask(qa)
    assert response.status_code == 503
    assert response.json()["code"] == "invalid_generation"
    assert len(qa.generations) == 1


def test_qa_checks_snapshot_and_edition_before_provider(qa):
    assert _ask(qa, snapshot_id="gone").status_code == 404
    assert _ask(qa, book_id=METADATA_BOOK_ID).status_code == 409
    summary = _ask(qa, question="Tóm tắt toàn bộ sách giúp tôi")
    assert summary.json()["status"] == "out_of_scope"
    assert not qa.counts and not qa.generations


def test_corrupted_index_disables_qa_without_affecting_reader(qa):
    (qa.directory / "chunks" / f"{BOOK_ID}.faiss").write_bytes(b"")
    assert _ask(qa).status_code == 503
    assert qa.client.get("/api/v1/health").json()["rag_ready"] is False
    assert qa.client.get(f"/api/v1/books/{BOOK_ID}/chapters", params={"snapshot_id": "qa-v1"}).status_code == 200
    assert not qa.counts
