"""
PerformanceSummaryResponse, SymbolPerformanceResponse.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from src.api.schemas.statistics_schema import DailyStatisticsResponse
from src.application.dto.performance_summary_dto import PerformanceSummaryDTO


class PerformanceSummaryResponse(BaseModel):
    """An aggregated performance rollup across a date range."""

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
    best_day: DailyStatisticsResponse | None
    worst_day: DailyStatisticsResponse | None

    @classmethod
    def from_dto(cls, dto: PerformanceSummaryDTO) -> "PerformanceSummaryResponse":
        """Build a `PerformanceSummaryResponse` from a `PerformanceSummaryDTO`."""
        return cls(
            start_date=dto.start_date,
            end_date=dto.end_date,
            trading_days=dto.trading_days,
            total_signals=dto.total_signals,
            wins=dto.wins,
            losses=dto.losses,
            win_rate=dto.win_rate,
            total_pnl=dto.total_pnl,
            total_pnl_percent=dto.total_pnl_percent,
            avg_r_multiple=dto.avg_r_multiple,
            best_day=DailyStatisticsResponse.from_dto(dto.best_day) if dto.best_day else None,
            worst_day=DailyStatisticsResponse.from_dto(dto.worst_day) if dto.worst_day else None,
        )


class SymbolPerformanceResponse(BaseModel):
    """Aggregated performance metrics for a single trading symbol over a date range."""

    symbol: str
    total_trades: int
    wins: int
    losses: int
    win_rate: float
    total_pnl: float
    avg_r_multiple: float
