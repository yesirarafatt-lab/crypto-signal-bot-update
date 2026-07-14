"""
TradeResultResponse, HistoryFilterParams.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from src.core.domain.entities.trade_result import TradeResult


class TradeResultResponse(BaseModel):
    """A closed trade's realized outcome, as returned by /history/trades."""

    id: str
    signal_id: str
    position_id: str
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    quantity: float
    pnl: float
    pnl_percent: float
    r_multiple: float
    exit_reason: str
    is_win: bool
    opened_at: datetime
    closed_at: datetime

    @classmethod
    def from_entity(cls, trade_result: TradeResult) -> "TradeResultResponse":
        """Build a `TradeResultResponse` from a domain `TradeResult` entity."""
        return cls(
            id=trade_result.id,
            signal_id=trade_result.signal_id,
            position_id=trade_result.position_id,
            symbol=trade_result.symbol.value,
            direction=trade_result.direction.value,
            entry_price=trade_result.entry_price.as_float(),
            exit_price=trade_result.exit_price.as_float(),
            quantity=trade_result.quantity,
            pnl=trade_result.pnl,
            pnl_percent=trade_result.pnl_percent,
            r_multiple=trade_result.r_multiple,
            exit_reason=trade_result.exit_reason.value,
            is_win=trade_result.is_win,
            opened_at=trade_result.opened_at,
            closed_at=trade_result.closed_at,
        )


class HistoryFilterParams(BaseModel):
    """Common query filters for /history endpoints."""

    symbol: str | None = Field(default=None, examples=["BTC/USDT"])
    since: datetime | None = Field(default=None, description="Only include records at or after this time.")
    limit: int = Field(default=50, ge=1, le=500)
    offset: int = Field(default=0, ge=0)
