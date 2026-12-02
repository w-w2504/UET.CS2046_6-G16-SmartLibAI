from fastapi.testclient import TestClient
import pytest
from src.config import settings
from src.main import app
from src.services.snapshot import snapshot_service

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert "catalog_ready" in data
    assert "search_ready" in data
    assert "recommend_ready" in data
    assert "rag_ready" in data
    assert "request_id" in data
    assert "X-Request-ID" in response.headers
    assert response.headers["X-Request-ID"] == data["request_id"]


def test_rag_without_gemini_key_skips_catalog_validation(monkeypatch):
    monkeypatch.setattr(settings, "SMARTLIBAI_DEMO_SNAPSHOT", None)
    monkeypatch.setattr(settings, "CLASSROOM_DEMO_SNAPSHOT", None)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")

    def unexpected_catalog_probe():
        raise AssertionError("RAG cannot be ready without a Gemini key")

    monkeypatch.setattr(snapshot_service, "is_catalog_ready", unexpected_catalog_probe)
    assert snapshot_service.is_rag_ready() is False


@pytest.mark.parametrize("catalog_ready,has_chunks,expected", [
    (False, True, False),
    (True, False, False),
    (True, True, True),
])
def test_rag_with_gemini_key_checks_catalog_and_chunks(
    monkeypatch, tmp_path, catalog_ready, has_chunks, expected,
):
    monkeypatch.setattr(settings, "SMARTLIBAI_DEMO_SNAPSHOT", None)
    monkeypatch.setattr(settings, "CLASSROOM_DEMO_SNAPSHOT", None)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only")
    monkeypatch.setattr(snapshot_service, "get_snapshot_dir", lambda: tmp_path)
    checks = []

    def check_catalog():
        checks.append(True)
        return catalog_ready

    monkeypatch.setattr(snapshot_service, "is_catalog_ready", check_catalog)
    if has_chunks:
        directory = tmp_path / "chunks"
        directory.mkdir()
        (directory / "fixture.faiss").touch()

    assert snapshot_service.is_rag_ready() is expected
    assert checks == [True]


def test_404_error_envelope():
    response = client.get("/api/v1/non_existent_route")
    assert response.status_code == 404
    data = response.json()
    assert data["code"] == "resource_not_found"
    assert "request_id" in data
    assert "X-Request-ID" in response.headers

