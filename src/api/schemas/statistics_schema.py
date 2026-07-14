"""
DailyStatisticsResponse, EquityCurvePoint.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from src.application.dto.daily_statistics_dto import DailyStatisticsDTO


class DailyStatisticsResponse(BaseModel):
    """A single day's rollup of signal/trade performance."""

    trade_date: date
    total_signals: int
    wins: int
    losses: int
    win_rate: float
    total_pnl: float
    total_pnl_percent: float
    avg_r_multiple: float
    best_trade_pnl: float
    worst_trade_pnl: float

    @classmethod
    def from_dto(cls, dto: DailyStatisticsDTO) -> "DailyStatisticsResponse":
        """Build a `DailyStatisticsResponse` from a `DailyStatisticsDTO`."""
        return cls(
            trade_date=dto.trade_date,
            total_signals=dto.total_signals,
            wins=dto.wins,
            losses=dto.losses,
            win_rate=dto.win_rate,
            total_pnl=dto.total_pnl,
            total_pnl_percent=dto.total_pnl_percent,
            avg_r_multiple=dto.avg_r_multiple,
            best_trade_pnl=dto.best_trade_pnl,
            worst_trade_pnl=dto.worst_trade_pnl,
        )


class EquityCurvePoint(BaseModel):
    """A single point on the cumulative-PnL equity curve."""

    trade_date: date
    daily_pnl: float
    cumulative_pnl: float
    cumulative_pnl_percent: float
