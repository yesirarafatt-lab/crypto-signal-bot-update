"""
APScheduler AsyncIOScheduler setup and job registration.
"""

from __future__ import annotations

import asyncio
import logging

from apscheduler.events import EVENT_SCHEDULER_SHUTDOWN
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from src.config.logger import DatabaseLogHandler, setup_logging
from src.config.settings import get_settings
from src.infrastructure.cache.redis_cache import RedisCacheProvider
from src.infrastructure.exchanges.exchange_factory import create_exchange_client
from src.infrastructure.exchanges.liquidation_ws_client import BybitLiquidationStreamClient
from src.infrastructure.exchanges.symbol_normalizer import SymbolNormalizer
from src.scheduler.jobs.cleanup_job import run_cleanup_job
from src.scheduler.jobs.funding_rate_poll_job import (
    DEFAULT_SYMBOLS as FUNDING_RATE_SYMBOLS,
    run_funding_rate_poll_job,
)
from src.scheduler.jobs.liquidation_stream_job import (
    DEFAULT_SYMBOLS as LIQUIDATION_SYMBOLS,
    run_liquidation_stream_job,
)
from src.scheduler.jobs.open_interest_poll_job import (
    DEFAULT_SYMBOLS as OPEN_INTEREST_SYMBOLS,
    run_open_interest_poll_job,
)
from src.scheduler.jobs.position_monitor_job import run_position_monitor_job
from src.scheduler.jobs.signal_scan_job import (
    DEFAULT_SYMBOLS as SIGNAL_SCAN_SYMBOLS,
    DEFAULT_TIMEFRAMES as SIGNAL_SCAN_TIMEFRAMES,
    run_signal_scan_job,
)
from src.scheduler.jobs.signal_status_update_job import run_signal_status_update_job
from src.scheduler.jobs.statistics_rollup_job import run_statistics_rollup_job

logger = logging.getLogger(__name__)

_SIGNAL_SCAN_INTERVAL_SECONDS = 300
_POSITION_MONITOR_INTERVAL_SECONDS = 30
_SIGNAL_STATUS_UPDATE_INTERVAL_SECONDS = 60
_FUNDING_RATE_POLL_INTERVAL_SECONDS = 900
_OPEN_INTEREST_POLL_INTERVAL_SECONDS = 300
_CLEANUP_HOUR_UTC = 3
_STATISTICS_ROLLUP_HOUR_UTC = 0
_JOB_MISFIRE_GRACE_SECONDS = 60


class _SchedulerResources:
    """Process-wide collaborators shared by every scheduled job run.

    Each job function opens its own `UnitOfWork`/database transaction per
    run, but the exchange connection, cache connection, and liquidation
    websocket are comparatively expensive to establish, so a single
    instance of each is kept alive for the scheduler's lifetime and reused
    across runs rather than reconnected every cycle.
    """

    def __init__(self) -> None:
        settings = get_settings()
        self.exchange_client = create_exchange_client(settings.exchange)
        self.cache_provider = RedisCacheProvider(settings.redis)
        self.liquidation_stream = BybitLiquidationStreamClient(
            settings.exchange,
            SymbolNormalizer(market_type=settings.exchange.default_market_type),
        )
        self.db_log_handler: DatabaseLogHandler | None = None
        self._connected = False
        self._liquidation_task: asyncio.Task[None] | None = None

    async def ensure_connected(self) -> None:
        """Lazily (and idempotently) establish the exchange/cache connections
        on first use, rather than blocking scheduler startup on them."""
        if self._connected:
            return
        await self.exchange_client.connect()
        await self.cache_provider.connect()
        self._connected = True

    async def start_liquidation_stream(self) -> None:
        """Launch the long-running liquidation stream consumer as a
        background task, if it isn't already running.

        Unlike the other jobs, `run_liquidation_stream_job` never returns
        under normal operation, so it cannot be scheduled as an ordinary
        periodic/interval job; instead it is started once, here, as its own
        `asyncio.Task` on the scheduler's event loop.
        """
        if self._liquidation_task is not None and not self._liquidation_task.done():
            return
        self._liquidation_task = asyncio.create_task(
            run_liquidation_stream_job(self.liquidation_stream, LIQUIDATION_SYMBOLS),
            name="liquidation-stream",
        )

    async def shutdown(self) -> None:
        """Best-effort teardown of every long-lived resource: cancels the
        background liquidation stream task and closes the exchange/cache
        connections."""
        if self._liquidation_task is not None:
            self._liquidation_task.cancel()
            try:
                await self._liquidation_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._liquidation_task = None

        if self._connected:
            try:
                await self.exchange_client.close()
            except Exception:  # noqa: BLE001 - shutdown must not raise.
                logger.exception("Error closing exchange client during scheduler shutdown.")
            try:
                await self.cache_provider.close()
            except Exception:  # noqa: BLE001
                logger.exception("Error closing cache provider during scheduler shutdown.")
            self._connected = False


_resources: _SchedulerResources | None = None


def _get_resources() -> _SchedulerResources:
    global _resources
    if _resources is None:
        _resources = _SchedulerResources()
    return _resources


async def _job_signal_scan() -> None:
    resources = _get_resources()
    await resources.ensure_connected()
    await run_signal_scan_job(
        resources.exchange_client,
        symbols=SIGNAL_SCAN_SYMBOLS,
        timeframes=SIGNAL_SCAN_TIMEFRAMES,
        cache_provider=resources.cache_provider,
    )


async def _job_position_monitor() -> None:
    resources = _get_resources()
    await resources.ensure_connected()
    await run_position_monitor_job(resources.exchange_client)


async def _job_signal_status_update() -> None:
    resources = _get_resources()
    await resources.ensure_connected()
    await run_signal_status_update_job(resources.exchange_client)


async def _job_funding_rate_poll() -> None:
    resources = _get_resources()
    await resources.ensure_connected()
    await run_funding_rate_poll_job(resources.exchange_client, symbols=FUNDING_RATE_SYMBOLS)


async def _job_open_interest_poll() -> None:
    resources = _get_resources()
    await resources.ensure_connected()
    await run_open_interest_poll_job(resources.exchange_client, symbols=OPEN_INTEREST_SYMBOLS)


async def _job_statistics_rollup() -> None:
    await run_statistics_rollup_job()


async def _job_cleanup() -> None:
    resources = _get_resources()
    await run_cleanup_job(db_log_handler=resources.db_log_handler)


async def _job_start_liquidation_stream() -> None:
    resources = _get_resources()
    await resources.ensure_connected()
    await resources.start_liquidation_stream()


def create_scheduler() -> AsyncIOScheduler:
    """Build a configured, not-yet-started `AsyncIOScheduler` with every
    scheduler job registered.

    All jobs share one `_SchedulerResources` instance (exchange client,
    cache provider, liquidation stream) lazily connected on first use, so
    building the scheduler itself never performs network I/O; `main.py`
    calling `scheduler.start()` is what begins triggering job runs.

    Every periodic job is registered with `max_instances=1` and
    `coalesce=True`, so a slow run (e.g. a sluggish exchange response)
    skips any runs it would otherwise have overlapped with rather than
    piling up concurrent executions of the same job.
    """
    settings = get_settings()
    resources = _get_resources()
    resources.db_log_handler = setup_logging()

    scheduler = AsyncIOScheduler(timezone="UTC")

    common_kwargs = dict(
        max_instances=1, coalesce=True, misfire_grace_time=_JOB_MISFIRE_GRACE_SECONDS
    )

    scheduler.add_job(
        _job_signal_scan,
        IntervalTrigger(seconds=_SIGNAL_SCAN_INTERVAL_SECONDS),
        id="signal_scan",
        name="Signal scan",
        **common_kwargs,
    )
    scheduler.add_job(
        _job_position_monitor,
        IntervalTrigger(seconds=_POSITION_MONITOR_INTERVAL_SECONDS),
        id="position_monitor",
        name="Position monitor",
        **common_kwargs,
    )
    scheduler.add_job(
        _job_signal_status_update,
        IntervalTrigger(seconds=_SIGNAL_STATUS_UPDATE_INTERVAL_SECONDS),
        id="signal_status_update",
        name="Signal status update",
        **common_kwargs,
    )
    scheduler.add_job(
        _job_funding_rate_poll,
        IntervalTrigger(seconds=_FUNDING_RATE_POLL_INTERVAL_SECONDS),
        id="funding_rate_poll",
        name="Funding rate poll",
        **common_kwargs,
    )
    scheduler.add_job(
        _job_open_interest_poll,
        IntervalTrigger(seconds=_OPEN_INTEREST_POLL_INTERVAL_SECONDS),
        id="open_interest_poll",
        name="Open interest poll",
        **common_kwargs,
    )
    scheduler.add_job(
        _job_statistics_rollup,
        CronTrigger(hour=_STATISTICS_ROLLUP_HOUR_UTC, minute=0),
        id="statistics_rollup",
        name="Statistics rollup",
        **common_kwargs,
    )
    scheduler.add_job(
        _job_cleanup,
        CronTrigger(hour=_CLEANUP_HOUR_UTC, minute=0),
        id="cleanup",
        name="Cleanup",
        **common_kwargs,
    )
    scheduler.add_job(
        _job_start_liquidation_stream,
        DateTrigger(),
        id="liquidation_stream_starter",
        name="Liquidation stream starter",
        max_instances=1,
    )

    def _on_shutdown(_event: object) -> None:
        asyncio.get_event_loop().create_task(resources.shutdown())

    scheduler.add_listener(_on_shutdown, EVENT_SCHEDULER_SHUTDOWN)

    logger.info(
        "Job scheduler configured with %d job(s) (environment=%s).",
        len(scheduler.get_jobs()),
        settings.environment,
    )
    return scheduler
