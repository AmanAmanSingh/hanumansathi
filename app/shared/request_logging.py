import logging
from collections.abc import Awaitable, Callable
from time import perf_counter

from fastapi import Request, Response

logger = logging.getLogger(__name__)


async def log_requests(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    start_time = perf_counter()
    try:
        response = await call_next(request)
    finally:
        duration_ms = (perf_counter() - start_time) * 1000
        request.state.request_duration_ms = duration_ms

    status = response.status_code
    if status >= 500:
        level = logging.ERROR
    elif status >= 400:
        level = logging.WARNING
    else:
        level = logging.INFO

    logger.log(
        level,
        "API REQUEST | %s | %s | Status: %s | Duration: %.2f ms",
        request.method,
        request.url.path,
        status,
        duration_ms,
    )
    return response
