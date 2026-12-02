"""Async Gemini Developer API transport for grounded answers."""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import logging
import math
import re
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

from google import genai
from google.genai import errors, types
import httpx
import httpx2
from pydantic import BaseModel, ConfigDict

from src.config import Settings

logger = logging.getLogger(__name__)


class GeminiError(RuntimeError):
    def __init__(self, status_code: int, code: str, message: str, *, retry_after: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.retry_after = retry_after


@dataclass(frozen=True)
class GeminiPrompt:
    system_instruction: str
    book_id: str
    question: str
    context: Sequence[Mapping[str, str | int]]


class GeminiOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["answered", "insufficient_evidence", "out_of_scope"]
    answer: str
    citation_labels: list[str]


@dataclass(frozen=True)
class GeminiResult:
    output: GeminiOutput
    model_version: str | None
    input_tokens: int | None
    output_tokens: int | None
    thinking_tokens: int | None


def _remaining(deadline: float) -> float:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise GeminiError(504, "request_timeout", "Quá thời gian hỏi đáp")
    return remaining


def _quota_retry_after(error: errors.APIError) -> int:
    headers = error.response.headers if error.response is not None else {}
    value = headers.get("Retry-After")
    if value:
        try:
            if value.isascii() and value.isdecimal():
                return int(value)
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is not None:
                return max(0, math.ceil((retry_at - datetime.now(timezone.utc)).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            pass
    payload = error.details
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        details = payload["error"].get("details")
        if isinstance(details, list):
            for detail in details:
                if isinstance(detail, dict) and detail.get("@type") == "type.googleapis.com/google.rpc.RetryInfo":
                    duration = re.fullmatch(r"(\d+(?:\.\d{1,9})?)s", str(detail.get("retryDelay", "")))
                    if duration is not None:
                        return math.ceil(float(duration[1]))
    return 60


class GeminiAdapter:
    def __init__(self, settings: Settings):
        self._base_url = (settings.LLM_BASE_URL or "").strip().rstrip("/")
        self._model = settings.LLM_MODEL.strip().removeprefix("models/")
        self._api_key = (settings.GEMINI_API_KEY or "").strip()
        self._output_reserve = settings.OUTPUT_RESERVE
        try:
            url = urlsplit(self._base_url)
            localhost = url.hostname in {"localhost", "127.0.0.1", "::1"}
            valid_scheme = url.scheme == "https" or (url.scheme == "http" and localhost)
            valid_url = (
                valid_scheme and url.hostname and url.username is None and url.password is None
                and not url.query and not url.fragment and url.port != 0
                and not any(char.isspace() for char in self._base_url)
            )
        except ValueError:
            valid_url = False
        if not valid_url or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", self._model) or not self._api_key:
            raise GeminiError(503, "service_unavailable", "Cấu hình Gemini chưa sẵn sàng")

    def _body(self, prompt: GeminiPrompt) -> dict:
        payload = json.dumps(
            {"book_id": prompt.book_id, "question": prompt.question, "context": list(prompt.context)},
            ensure_ascii=False,
        )
        return {
            "contents": [{"role": "user", "parts": [{"text": payload}]}],
            "systemInstruction": {"parts": [{"text": prompt.system_instruction}]},
            "generationConfig": {
                "maxOutputTokens": self._output_reserve,
                "thinkingConfig": {"thinkingLevel": "MINIMAL"},
                "responseMimeType": "application/json",
                "responseJsonSchema": GeminiOutput.model_json_schema(),
            },
        }

    async def _request(self, operation, *, deadline: float):
        remaining = _remaining(deadline)
        options = types.HttpOptions(
            base_url=self._base_url,
            api_version="v1beta",
            timeout=math.ceil(remaining * 1000),
            retry_options=types.HttpRetryOptions(attempts=1),
            async_client_args={"follow_redirects": False},
        )
        try:
            async with asyncio.timeout(remaining):
                with genai.Client(enterprise=False, api_key=self._api_key, http_options=options) as client:
                    async with client.aio as async_client:
                        response = await operation(async_client.models)
            _remaining(deadline)
            return response
        except (TimeoutError, httpx.TimeoutException, httpx2.TimeoutException):
            raise GeminiError(504, "request_timeout", "Quá thời gian hỏi đáp") from None
        except errors.APIError as error:
            if error.code in (408, 504):
                raise GeminiError(504, "request_timeout", "Quá thời gian hỏi đáp") from None
            if error.code == 429:
                raise GeminiError(
                    503, "service_unavailable", "Dịch vụ Gemini đang hết hạn mức",
                    retry_after=_quota_retry_after(error),
                ) from None
            raise GeminiError(503, "service_unavailable", "Dịch vụ Gemini tạm thời không khả dụng") from None
        except (httpx.RequestError, httpx2.RequestError):
            raise GeminiError(503, "service_unavailable", "Dịch vụ Gemini tạm thời không khả dụng") from None

    async def count_tokens(self, prompt: GeminiPrompt, *, deadline: float) -> int:
        body = {"model": f"models/{self._model}", **self._body(prompt)}
        # The Developer API counts system instructions through the full
        # generateContentRequest form of countTokens.
        config = types.CountTokensConfig(
            http_options=types.HttpOptions(extra_body={"generateContentRequest": body}),
        )
        try:
            response = await self._request(
                lambda models: models.count_tokens(model=self._model, contents=None, config=config),
                deadline=deadline,
            )
        except ValueError:
            raise GeminiError(503, "service_unavailable", "Gemini không đếm được token") from None
        if type(response.total_tokens) is not int or response.total_tokens < 1:
            raise GeminiError(503, "service_unavailable", "Gemini không đếm được token")
        return response.total_tokens

    async def generate(self, prompt: GeminiPrompt, *, deadline: float) -> GeminiResult:
        body = self._body(prompt)
        contents = body.pop("contents")
        config = types.GenerateContentConfig(
            http_options=types.HttpOptions(extra_body=body),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        try:
            response = await self._request(
                lambda models: models.generate_content(model=self._model, contents=contents, config=config),
                deadline=deadline,
            )
            if not response.candidates or response.candidates[0].finish_reason != types.FinishReason.STOP:
                finish_reason = response.candidates[0].finish_reason if response.candidates else None
                logger.warning("gemini invalid_generation=unfinished_candidate finish_reason=%s", finish_reason)
                raise GeminiError(503, "invalid_generation", "Gemini chưa tạo được câu trả lời hợp lệ")
            output = GeminiOutput.model_validate_json(response.text or "")
        except ValueError:
            logger.warning("gemini invalid_generation=invalid_structured_output")
            raise GeminiError(503, "invalid_generation", "Gemini chưa tạo được câu trả lời hợp lệ") from None
        usage = response.usage_metadata
        return GeminiResult(
            output=output,
            model_version=response.model_version,
            input_tokens=usage.prompt_token_count if usage else None,
            output_tokens=usage.candidates_token_count if usage else None,
            thinking_tokens=usage.thoughts_token_count if usage else None,
        )
