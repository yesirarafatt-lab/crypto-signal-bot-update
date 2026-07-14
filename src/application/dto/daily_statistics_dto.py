"""
Daily statistics rollup data transfer object.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True, slots=True)
class DailyStatisticsDTO:
    """A single day's rollup of signal/trade performance, for the dashboard
    API and Telegram `/stats` command."""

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
    def from_values(cls, values: dict[str, Any]) -> "DailyStatisticsDTO":
        """Build a `DailyStatisticsDTO` from the plain dict shape used by
        `SqlAlchemyStatisticsRepository.upsert_daily`."""
        return cls(**values)

    @classmethod
    def from_model(cls, model: Any) -> "DailyStatisticsDTO":
        """Build a `DailyStatisticsDTO` from a `DailyStatisticsModel` row."""
        return cls(
            trade_date=model.trade_date,
            total_signals=model.total_signals,
            wins=model.wins,
            losses=model.losses,
            win_rate=model.win_rate,
            total_pnl=model.total_pnl,
            total_pnl_percent=model.total_pnl_percent,
            avg_r_multiple=model.avg_r_multiple,
            best_trade_pnl=model.best_trade_pnl,
            worst_trade_pnl=model.worst_trade_pnl,
        )
