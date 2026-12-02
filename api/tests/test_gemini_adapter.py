import asyncio
import json
from time import monotonic

import httpx2
import pytest

from src.config import Settings
from src.services import gemini_adapter
from src.services.gemini_adapter import GeminiAdapter, GeminiError, GeminiPrompt


@pytest.fixture
def adapter(tmp_path, monkeypatch):
    for name in ("LLM_BASE_URL", "LLM_MODEL", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GOOGLE_GENAI_HTTP_CLIENT", "httpx2")
    env = tmp_path / ".env"
    env.write_text(
        "LLM_BASE_URL=https://gemini-gateway.example/proxy/\n"
        "LLM_MODEL=models/gateway-model\n"
        "GEMINI_API_KEY=test-only-key\n",
        encoding="utf-8",
    )
    return GeminiAdapter(Settings(_env_file=env))


@pytest.fixture
def mock_transport(monkeypatch):
    client = gemini_adapter.genai.Client

    def install(handler):
        def create_client(*, http_options, **kwargs):
            http_options.async_client_args["transport"] = httpx2.MockTransport(handler)
            return client(http_options=http_options, **kwargs)

        monkeypatch.setattr(gemini_adapter.genai, "Client", create_client)

    return install


PROMPT = GeminiPrompt(
    "Chỉ dùng đoạn trích kèm nhãn.",
    "B_test",
    "Nhân vật nói gì?",
    [{"label": "C1", "text": 'Cô nói: "Chào bạn".', "char_start": 7}],
)


def test_env_routes_both_calls_and_counts_full_generation_prompt(adapter, mock_transport):
    requests = []

    def respond(request):
        requests.append((str(request.url), request.headers["x-goog-api-key"], json.loads(request.content)))
        if request.url.path.endswith(":countTokens"):
            return httpx2.Response(200, json={"totalTokens": 123})
        return httpx2.Response(200, json={
            "candidates": [{
                "finishReason": "STOP",
                "content": {"role": "model", "parts": [{"text": json.dumps({
                    "status": "answered", "answer": "Cô chào bạn. [C1]", "citation_labels": ["C1"],
                })}]},
            }],
            "modelVersion": "gateway-model-release",
            "usageMetadata": {"promptTokenCount": 123, "candidatesTokenCount": 24, "thoughtsTokenCount": 8},
        })

    mock_transport(respond)

    async def run():
        deadline = monotonic() + 10
        assert await adapter.count_tokens(PROMPT, deadline=deadline) == 123
        return await adapter.generate(PROMPT, deadline=deadline)

    result = asyncio.run(run())
    count_url, count_key, token_request = requests[0]
    generate_url, generate_key, generation_request = requests[1]
    expected_url = "https://gemini-gateway.example/proxy/v1beta/models/gateway-model"
    assert (count_url, generate_url) == (expected_url + ":countTokens", expected_url + ":generateContent")
    assert count_key == generate_key == "test-only-key"
    assert token_request == {
        "generateContentRequest": {"model": "models/gateway-model", **generation_request},
    }
    assert generation_request["systemInstruction"]["parts"][0]["text"] == PROMPT.system_instruction
    data = json.loads(generation_request["contents"][0]["parts"][0]["text"])
    assert data == {"book_id": PROMPT.book_id, "question": PROMPT.question, "context": PROMPT.context}
    config = generation_request["generationConfig"]
    assert config["thinkingConfig"]["thinkingLevel"] == "MINIMAL"
    assert config["responseMimeType"] == "application/json"
    assert config["maxOutputTokens"] == 2048
    assert set(config["responseJsonSchema"]["required"]) == {"status", "answer", "citation_labels"}
    assert result.output.citation_labels == ["C1"]
    assert result.model_version == "gateway-model-release"
    assert (result.input_tokens, result.output_tokens, result.thinking_tokens) == (123, 24, 8)


@pytest.mark.parametrize("method", ["count_tokens", "generate"])
def test_quota_returns_retry_hint_without_retries(adapter, mock_transport, method):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx2.Response(429, json={"error": {"code": 429, "message": "private details"}},
                               headers={"Retry-After": "17"})

    mock_transport(respond)
    with pytest.raises(GeminiError) as failure:
        asyncio.run(getattr(adapter, method)(PROMPT, deadline=monotonic() + 10))
    assert (failure.value.status_code, failure.value.code, failure.value.retry_after) == (503, "service_unavailable", 17)
    assert "private details" not in str(failure.value)
    assert len(requests) == 1


def test_expired_deadline_and_network_timeout(adapter, mock_transport):
    requests = []

    def respond(request):
        requests.append(request)
        raise httpx2.ReadTimeout("timeout", request=request)

    mock_transport(respond)
    with pytest.raises(GeminiError) as expired:
        asyncio.run(adapter.generate(PROMPT, deadline=monotonic() - 1))
    assert (expired.value.status_code, expired.value.code) == (504, "request_timeout")
    assert not requests
    with pytest.raises(GeminiError) as timeout:
        asyncio.run(adapter.generate(PROMPT, deadline=monotonic() + 10))
    assert (timeout.value.status_code, timeout.value.code) == (504, "request_timeout")
    assert len(requests) == 1


@pytest.mark.parametrize("finish_reason,output", [("SAFETY", "{}"), ("STOP", "invalid json")])
def test_blocked_and_malformed_outputs_are_generation_errors(adapter, mock_transport, finish_reason, output):
    mock_transport(lambda _: httpx2.Response(200, json={
        "candidates": [{
            "finishReason": finish_reason,
            "content": {"role": "model", "parts": [{"text": output}]},
        }],
    }))
    with pytest.raises(GeminiError) as failure:
        asyncio.run(adapter.generate(PROMPT, deadline=monotonic() + 10))
    assert (failure.value.status_code, failure.value.code) == (503, "invalid_generation")


@pytest.mark.parametrize("url,key", [("", "key"), ("http://gateway.example", "key"), ("https://gateway.example", "")])
def test_missing_or_invalid_environment_configuration(url, key):
    with pytest.raises(GeminiError) as failure:
        GeminiAdapter(Settings(LLM_BASE_URL=url, LLM_MODEL="test-model", GEMINI_API_KEY=key, _env_file=None))
    assert (failure.value.status_code, failure.value.code) == (503, "service_unavailable")
