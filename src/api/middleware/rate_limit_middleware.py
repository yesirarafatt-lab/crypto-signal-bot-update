"""
Redis-backed per-key rate limiting.
"""

from __future__ import annotations

import time

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from src.infrastructure.cache.redis_cache import CacheError, RedisCacheProvider

_DEFAULT_LIMIT = 100
_DEFAULT_WINDOW_SECONDS = 60
_EXEMPT_PREFIXES: tuple[str, ...] = ("/health", "/docs", "/redoc", "/openapi.json")


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window rate limiter backed by Redis.

    Keyed by the authenticated user id (once `AuthMiddleware` has attached
    one to `request.state`) or, failing that, the client's IP address, plus
    the request path's first segment, so noisy clients are throttled
    per-endpoint-group rather than globally.

    The connected `RedisCacheProvider` is read lazily from
    `request.app.state.cache_provider` on every dispatch (rather than being
    injected at `add_middleware` time) because it is only established once
    the application's `lifespan` startup has run, which happens after
    middleware construction.
    """

    def __init__(
        self,
        app: ASGIApp,
        limit: int = _DEFAULT_LIMIT,
        window_seconds: int = _DEFAULT_WINDOW_SECONDS,
    ) -> None:
        super().__init__(app)
        self._limit = limit
        self._window_seconds = window_seconds

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if any(request.url.path.startswith(prefix) for prefix in _EXEMPT_PREFIXES):
            return await call_next(request)

        cache_provider: RedisCacheProvider | None = getattr(
            request.app.state, "cache_provider", None
        )
        if cache_provider is None:
            # No cache backend configured/connected yet: fail open rather
            # than blocking every request before startup has completed.
            return await call_next(request)

        identity = getattr(request.state, "user_id", None) or (
            request.client.host if request.client else "unknown"
        )
        path_segments = request.url.path.strip("/").split("/")
        path_group = path_segments[0] if path_segments and path_segments[0] else "root"
        window = int(time.time()) // self._window_seconds
        key = f"ratelimit:{identity}:{path_group}:{window}"

        try:
            count = await cache_provider.increment(key)
            if count == 1:
                await cache_provider.set(key, count, ttl_seconds=self._window_seconds)
        except CacheError:
            # An unavailable rate-limit backend must not take down the API.
            return await call_next(request)

        if count > self._limit:
            return Response(
                content=(
                    b'{"error":"rate_limited","message":'
                    b'"Too many requests. Please try again later.","detail":null}'
                ),
                status_code=429,
                media_type="application/json",
                headers={"Retry-After": str(self._window_seconds)},
            )

        return await call_next(request)
