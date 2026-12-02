"""Apply the QA deadline before reading the request body."""

import asyncio
from time import monotonic

from src.config import settings
from src.middleware.contract import error_response


class QADeadlineMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] != "POST"
                or scope["path"].rstrip("/") != "/api/v1/qa"):
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        state["qa_deadline"] = monotonic() + settings.QA_DEADLINE_SECONDS
        started = False

        async def send_tracked(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        timer = asyncio.timeout(settings.QA_DEADLINE_SECONDS)
        try:
            async with timer:
                await self.app(scope, receive, send_tracked)
        except TimeoutError:
            if not timer.expired():
                raise
            if not started:
                await error_response(
                    state["request_id"], 504, "request_timeout", "Quá thời gian hỏi đáp", module="rag",
                )(scope, receive, send)
