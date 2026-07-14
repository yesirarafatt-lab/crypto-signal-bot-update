"""
FastAPI app factory — mounts routers, middleware, Swagger metadata.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.api.dependencies import close_cache_provider, get_cache_provider
from src.api.exception_handlers import register_exception_handlers
from src.api.middleware.auth_middleware import AuthMiddleware
from src.api.middleware.cors_middleware import setup_cors
from src.api.middleware.rate_limit_middleware import RateLimitMiddleware
from src.api.middleware.request_logging_middleware import RequestLoggingMiddleware
from src.api.routers.auth_router import router as auth_router
from src.api.routers.health_router import router as health_router
from src.api.routers.history_router import router as history_router
from src.api.routers.performance_router import router as performance_router
from src.api.routers.signals_router import router as signals_router
from src.api.routers.statistics_router import router as statistics_router
from src.api.routers.subscriptions_router import router as subscriptions_router
from src.api.routers.users_router import router as users_router
from src.config.logger import setup_logging
from src.config.settings import get_settings
from src.infrastructure.database.session import dispose_engine

_API_PREFIX = "/api/v1"


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application startup/shutdown hooks: logging, the shared Redis cache
    connection (consumed by `RateLimitMiddleware` via `app.state`), and
    clean disposal of the database connection pool on shutdown."""
    setup_logging()
    app.state.cache_provider = await get_cache_provider()
    try:
        yield
    finally:
        await close_cache_provider()
        await dispose_engine()


def create_app() -> FastAPI:
    """Build and fully configure the Dashboard API's FastAPI application:
    metadata, middleware stack, routers, and exception handlers.

    Kept as a factory (rather than a single module-level `app` instance) so
    tests can construct isolated app instances and so the ASGI server entry
    point (`src/main.py`, gunicorn/uvicorn) controls exactly when it is
    instantiated.
    """
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Dashboard API for the AI-powered crypto signal generation and "
            "Telegram notification system."
        ),
        debug=settings.debug,
        lifespan=_lifespan,
    )

    # Middleware executes in the order added, each wrapping the next: CORS
    # (outermost, handles preflight before anything else) -> request
    # logging (wraps the full request/response lifecycle) -> auth
    # (rejects unauthenticated requests before they do any work) -> rate
    # limiting (closest to the routes, once identity is known).
    setup_cors(app)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(AuthMiddleware)
    app.add_middleware(RateLimitMiddleware)

    register_exception_handlers(app)

    app.include_router(health_router)
    app.include_router(auth_router, prefix=_API_PREFIX)
    app.include_router(signals_router, prefix=_API_PREFIX)
    app.include_router(history_router, prefix=_API_PREFIX)
    app.include_router(performance_router, prefix=_API_PREFIX)
    app.include_router(statistics_router, prefix=_API_PREFIX)
    app.include_router(subscriptions_router, prefix=_API_PREFIX)
    app.include_router(users_router, prefix=_API_PREFIX)

    return app
