"""
Computes performance summary metrics.
"""

from __future__ import annotations

from datetime import date

from src.application.dto.performance_summary_dto import PerformanceSummaryDTO
from src.application.services.statistics_aggregation_service import (
    StatisticsAggregationService,
)


class GetPerformanceSummaryUseCase:
    """Aggregates precomputed daily rollups into a single performance
    summary over a date range, for the dashboard API and Telegram
    `/performance` command.
    """

    def __init__(self, statistics_aggregation_service: StatisticsAggregationService) -> None:
        self._statistics = statistics_aggregation_service

    async def execute(self, start_date: date, end_date: date) -> PerformanceSummaryDTO:
        """Return the aggregated performance summary for [start_date, end_date].

        Only dates that have already been aggregated by the scheduler's
        statistics-rollup job are included; a range covering today should
        not assume today's rollup exists yet.
        """
        daily_rollups = await self._statistics.get_range(start_date, end_date)
        return PerformanceSummaryDTO.from_daily_rollups(
            start_date=start_date, end_date=end_date, daily_rollups=list(daily_rollups)
        )
