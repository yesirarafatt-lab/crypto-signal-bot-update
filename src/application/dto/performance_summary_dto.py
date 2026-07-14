"""
Performance summary (aggregated over a date range) data transfer object.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from src.application.dto.daily_statistics_dto import DailyStatisticsDTO


@dataclass(frozen=True, slots=True)
class PerformanceSummaryDTO:
    """An aggregated performance rollup across every trading day between
    `start_date` and `end_date`, for the dashboard API and Telegram
    `/performance` command."""

    start_date: date
    end_date: date
    trading_days: int
    total_signals: int
    wins: int
    losses: int
    win_rate: float
    total_pnl: float
    total_pnl_percent: float
    avg_r_multiple: float
    best_day: DailyStatisticsDTO | None
    worst_day: DailyStatisticsDTO | None

    @classmethod
    def from_daily_rollups(
        cls, start_date: date, end_date: date, daily_rollups: list[DailyStatisticsDTO]
    ) -> "PerformanceSummaryDTO":
        """Aggregate a list of per-day rollups into a single range summary."""
        total_signals = sum(day.total_signals for day in daily_rollups)
        wins = sum(day.wins for day in daily_rollups)
        losses = sum(day.losses for day in daily_rollups)
        total_pnl = sum(day.total_pnl for day in daily_rollups)
        total_pnl_percent = sum(day.total_pnl_percent for day in daily_rollups)

        weighted_r_multiple = sum(day.avg_r_multiple * day.total_signals for day in daily_rollups)
        avg_r_multiple = (weighted_r_multiple / total_signals) if total_signals else 0.0

        best_day = max(daily_rollups, key=lambda day: day.total_pnl, default=None)
        worst_day = min(daily_rollups, key=lambda day: day.total_pnl, default=None)

        return cls(
            start_date=start_date,
            end_date=end_date,
            trading_days=len(daily_rollups),
            total_signals=total_signals,
            wins=wins,
            losses=losses,
            win_rate=(wins / total_signals) if total_signals else 0.0,
            total_pnl=total_pnl,
            total_pnl_percent=total_pnl_percent,
            avg_r_multiple=avg_r_multiple,
            best_day=best_day,
            worst_day=worst_day,
        )
