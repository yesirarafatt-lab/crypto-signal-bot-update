"""
SignalResponse, SignalListResponse.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from src.application.dto.signal_dto import SignalDTO


class TakeProfitTargetResponse(BaseModel):
    """A single flattened take-profit target within a signal's exit plan."""

    price: float
    size_fraction: float
    label: str


class SignalResponse(BaseModel):
    """A generated trading signal, as returned by the /signals endpoints."""

    id: str
    symbol: str
    timeframe: str
    direction: str
    entry_lower: float
    entry_upper: float
    preferred_entry: float
    stop_loss: float
    stop_loss_basis: str
    take_profits: list[TakeProfitTargetResponse]
    confidence: float
    strength: str
    risk_score: float
    risk_reward_ratio: float
    reasoning: str
    status: str
    created_at: datetime
    expires_at: datetime | None
    trade_grade: str | None
    market_regime: str | None
    trend_direction: str | None
    htf_bias: str | None
    risk_notes: list[str]

    @classmethod
    def from_dto(cls, dto: SignalDTO) -> "SignalResponse":
        """Build a `SignalResponse` from a `SignalDTO`."""
        return cls(
            id=dto.id,
            symbol=dto.symbol,
            timeframe=dto.timeframe,
            direction=dto.direction,
            entry_lower=dto.entry_lower,
            entry_upper=dto.entry_upper,
            preferred_entry=dto.preferred_entry,
            stop_loss=dto.stop_loss,
            stop_loss_basis=dto.stop_loss_basis,
            take_profits=[
                TakeProfitTargetResponse(
                    price=tp.price, size_fraction=tp.size_fraction, label=tp.label
                )
                for tp in dto.take_profits
            ],
            confidence=dto.confidence,
            strength=dto.strength,
            risk_score=dto.risk_score,
            risk_reward_ratio=dto.risk_reward_ratio,
            reasoning=dto.reasoning,
            status=dto.status,
            created_at=dto.created_at,
            expires_at=dto.expires_at,
            trade_grade=dto.trade_grade,
            market_regime=dto.market_regime,
            trend_direction=dto.trend_direction,
            htf_bias=dto.htf_bias,
            risk_notes=dto.risk_notes,
        )


class SignalListResponse(BaseModel):
    """A paginated collection of signals."""

    items: list[SignalResponse]
    total: int
    limit: int
    offset: int
