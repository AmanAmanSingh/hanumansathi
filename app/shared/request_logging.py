import logging
import re
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from time import perf_counter
from uuid import uuid4

from fastapi import Request, Response

logger = logging.getLogger(__name__)
_request_id: ContextVar[str] = ContextVar("request_log_id", default="unavailable")
_uuid_path = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")


class AccessLogPrivacyFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # Uvicorn's access formatter expects its original five arguments.
        if isinstance(record.args, tuple) and len(record.args) == 5 and isinstance(record.args[2], str):
            client, method, path, version, status = record.args
            path = _uuid_path.sub("{id}", path.split("?", 1)[0])
            record.args = (client, method, path, version, status)
        return True


def get_request_id() -> str:
    return _request_id.get()


def log_chat_result(start_time: float, status: str, *, streamed: bool) -> None:
    logger.info(
        "CHAT_RESULT request_id=%s streamed=%s status=%s duration_ms=%.2f",
        get_request_id(), streamed, status, (perf_counter() - start_time) * 1000,
    )


async def log_requests(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    start_time = perf_counter()
    request.state.request_started_at = start_time
    request_id = uuid4().hex
    request.state.log_request_id = request_id
    context_token = _request_id.set(request_id)
    try:
        response = await call_next(request)
    finally:
        duration_ms = (perf_counter() - start_time) * 1000
        request.state.request_duration_ms = duration_ms
        _request_id.reset(context_token)

    status = response.status_code
    if status >= 500:
        level = logging.ERROR
    elif status >= 400:
        level = logging.WARNING
    else:
        level = logging.INFO

    logger.log(
        level,
        "API REQUEST | request_id=%s | %s | %s | Status: %s | Duration: %.2f ms",
        request_id,
        request.method,
        getattr(request.scope.get("route"), "path", "<unmatched>"),
        status,
        duration_ms,
    )
    return response
