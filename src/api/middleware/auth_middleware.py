"""
JWT extraction/validation on protected routes.
"""

from __future__ import annotations

import orjson
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from src.config.settings import get_settings
from src.infrastructure.security.jwt_handler import JWTHandler, TokenError, TokenType

_PUBLIC_PATH_PREFIXES: tuple[str, ...] = (
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
    "/api/v1/webhooks/",
)


def _is_public(path: str) -> bool:
    return any(path == prefix or path.startswith(prefix) for prefix in _PUBLIC_PATH_PREFIXES)


class AuthMiddleware(BaseHTTPMiddleware):
    """Validates the bearer access token on every non-public HTTP route
    before the request reaches a router.

    This is a fast, database-free check (signature, expiry, and token-type
    only); it does not confirm the user still exists or hasn't since been
    banned. `request.state.user_id`/`request.state.user_role` are attached
    for logging/telemetry, but routers that need the authoritative,
    DB-backed user must still depend on `dependencies.get_current_user`,
    which re-verifies against the database on every call.

    Only applies to HTTP requests: `BaseHTTPMiddleware` does not run for
    the websocket ASGI scope, so `/signals/stream` is unaffected here.
    """

    def __init__(self, app: ASGIApp, jwt_handler: JWTHandler | None = None) -> None:
        super().__init__(app)
        self._jwt_handler = jwt_handler or JWTHandler(get_settings().auth)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method == "OPTIONS" or _is_public(request.url.path):
            return await call_next(request)

        header = request.headers.get("Authorization")
        if not header or not header.lower().startswith("bearer "):
            return self._unauthorized("Missing or malformed Authorization header.")

        token = header.split(" ", 1)[1].strip()
        try:
            decoded = self._jwt_handler.decode(token, expected_type=TokenType.ACCESS)
        except TokenError as exc:
            return self._unauthorized(str(exc))

        request.state.user_id = decoded.user_id
        request.state.user_role = decoded.role
        return await call_next(request)

    @staticmethod
    def _unauthorized(message: str) -> Response:
        payload = orjson.dumps({"error": "unauthorized", "message": message, "detail": None})
        return Response(content=payload, status_code=401, media_type="application/json")
