"""
CORS configuration for the web dashboard origin.
"""

from __future__ import annotations

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

from src.config.settings import get_settings


def setup_cors(app: FastAPI) -> None:
    """Attach CORS middleware to `app`, allowing the configured web
    dashboard origin(s) (`CORS_ALLOWED_ORIGINS`) to make credentialed
    cross-origin requests against the Dashboard API."""
    cors_settings = get_settings().cors
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Correlation-ID"],
    )
