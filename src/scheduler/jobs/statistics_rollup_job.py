"""
Nightly aggregation into daily_statistics.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from src.application.dto.daily_statistics_dto import DailyStatisticsDTO
from src.application.services.statistics_aggregation_service import (
    StatisticsAggregationService,
)
from src.infrastructure.database.unit_of_work import UnitOfWork

logger = logging.getLogger(__name__)


async def run_statistics_rollup_job(trade_date: date | None = None) -> DailyStatisticsDTO:
    """Recompute and persist the `daily_statistics` rollup for `trade_date`.

    Defaults to "yesterday" (UTC): this job is intended to run shortly after
    midnight UTC, once every trade closed the prior day is final, rather
    than aggregating the still-in-progress current day.
    """
    resolved_date = trade_date or (datetime.now(timezone.utc) - timedelta(days=1)).date()

    async with UnitOfWork() as uow:
        service = StatisticsAggregationService(uow.trade_results, uow.statistics)
        result = await service.aggregate_day(resolved_date)

    logger.info(
        "Statistics rollup complete for %s: %d signal(s), win_rate=%.1f%%, total_pnl=%.2f.",
        resolved_date.isoformat(),
        result.total_signals,
        result.win_rate * 100,
        result.total_pnl,
    )
    return result
