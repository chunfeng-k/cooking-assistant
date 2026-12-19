from collections.abc import Awaitable, Callable

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from app.api.errors import error_payload
from app.core.rate_limit import SlidingWindowRateLimiter


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Apply an in-process per-client rate limit to API routes."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        limiter: SlidingWindowRateLimiter,
    ) -> None:
        super().__init__(app)
        self._limiter = limiter

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if not request.url.path.startswith("/api/"):
            return await call_next(request)

        client_host = request.client.host if request.client else "unknown"
        decision = self._limiter.check(client_host)
        if not decision.allowed:
            return JSONResponse(
                status_code=429,
                content=error_payload(
                    code="RATE_LIMITED",
                    message="请求过于频繁，请稍后重试",
                ),
                headers={"Retry-After": str(decision.retry_after_seconds)},
            )
        return await call_next(request)
