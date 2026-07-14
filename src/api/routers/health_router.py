"""
GET /health, /health/ready.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.settings import get_settings
from src.infrastructure.database.session import get_db_session

router = APIRouter(tags=["health"])


@router.get("/health")
async def get_health() -> dict[str, str]:
    """Liveness probe: the process is up and able to handle requests.

    Deliberately does not touch the database or Redis, so a slow/unhealthy
    dependency doesn't cause the orchestrator to kill an otherwise-healthy
    process; use `/health/ready` for that.
    """
    settings = get_settings()
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}


@router.get("/health/ready")
async def get_readiness(session: AsyncSession = Depends(get_db_session)) -> dict[str, object]:
    """Readiness probe: the process and its critical dependencies
    (PostgreSQL, Redis) are reachable and able to serve traffic."""
    checks: dict[str, str] = {}

    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001 - deliberately broad for a health probe
        checks["database"] = f"error: {exc}"

    try:
        from src.api.dependencies import get_cache_provider

        cache_provider = await get_cache_provider()
        await cache_provider.exists("health:readiness-probe")
        checks["redis"] = "ok"
    except Exception as exc:  # noqa: BLE001 - deliberately broad for a health probe
        checks["redis"] = f"error: {exc}"

    is_ready = all(value == "ok" for value in checks.values())
    return {"status": "ok" if is_ready else "degraded", "checks": checks}
