"""
Purges expired/old data.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from src.config.logger import DatabaseLogHandler
from src.infrastructure.database.unit_of_work import UnitOfWork

logger = logging.getLogger(__name__)

_DEFAULT_CANDLE_RETENTION_DAYS = 90
_DEFAULT_LIQUIDATION_RETENTION_DAYS = 7
_DEFAULT_LOG_RETENTION_DAYS = 30


@dataclass(frozen=True, slots=True)
class CleanupResult:
    """The number of rows purged from each retention-bound table, plus how
    many buffered `DatabaseLogHandler` records were flushed to storage."""

    candles_deleted: int
    liquidations_deleted: int
    logs_deleted: int
    logs_drained: int


async def run_cleanup_job(
    candle_retention_days: int = _DEFAULT_CANDLE_RETENTION_DAYS,
    liquidation_retention_days: int = _DEFAULT_LIQUIDATION_RETENTION_DAYS,
    log_retention_days: int = _DEFAULT_LOG_RETENTION_DAYS,
    db_log_handler: DatabaseLogHandler | None = None,
) -> CleanupResult:
    """Purge data past its retention window and drain buffered log records.

    Candles and liquidation events are high-volume time-series data that
    only need to be retained long enough to serve the indicator/analysis
    lookback windows; log entries are retained for operational debugging.

    `db_log_handler` is the `DatabaseLogHandler` returned by
    `setup_logging()` when `LOG_PERSIST_TO_DATABASE=true`; its buffered
    ERROR+ records are drained and persisted via the log repository before
    the retention purge runs, so nothing is lost between drains. Pass None
    (the default) to skip draining, e.g. when database log persistence is
    disabled.
    """
    now = datetime.now(timezone.utc)
    candle_cutoff = now - timedelta(days=candle_retention_days)
    liquidation_cutoff = now - timedelta(days=liquidation_retention_days)
    log_cutoff = now - timedelta(days=log_retention_days)

    logs_drained = 0

    async with UnitOfWork() as uow:
        if db_log_handler is not None:
            buffered = db_log_handler.drain()
            for record in buffered:
                await uow.logs.save(
                    level=record["level"],
                    logger_name=record["logger"],
                    message=record["message"],
                    context={"exception": record["exception"]} if record["exception"] else None,
                    created_at=record["timestamp"],
                )
            logs_drained = len(buffered)

        candles_deleted = await uow.candles.delete_older_than(candle_cutoff)
        liquidations_deleted = await uow.liquidations.delete_older_than(liquidation_cutoff)
        logs_deleted = await uow.logs.delete_older_than(log_cutoff)

    logger.info(
        "Cleanup job complete: %d candle(s), %d liquidation event(s), %d log entrie(s) "
        "purged; %d log record(s) drained to storage.",
        candles_deleted,
        liquidations_deleted,
        logs_deleted,
        logs_drained,
    )

    return CleanupResult(
        candles_deleted=candles_deleted,
        liquidations_deleted=liquidations_deleted,
        logs_deleted=logs_deleted,
        logs_drained=logs_drained,
    )
