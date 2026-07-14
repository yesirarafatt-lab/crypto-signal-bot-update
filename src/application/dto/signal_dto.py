"""
Signal data transfer object.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.core.domain.entities.signal import Signal, SignalStatus
from src.core.domain.value_objects.signal_strength import SignalStrength


@dataclass(frozen=True, slots=True)
class TakeProfitTargetDTO:
    """A flattened, JSON/Telegram-friendly take-profit target."""

    price: float
    size_fraction: float
    label: str


@dataclass(frozen=True, slots=True)
class SignalDTO:
    """A flattened, serialization-friendly view of a `Signal`, for the API
    layer, Telegram notifications, and persistence-facing use cases.

    Unlike the domain `Signal`, every field here is a JSON-native primitive
    (str/float/bool) rather than a value object, so it can cross process
    boundaries (HTTP responses, Telegram message payloads) without callers
    needing to know about the domain layer.
    """

    id: str
    symbol: str
    timeframe: str
    direction: str
    entry_lower: float
    entry_upper: float
    preferred_entry: float
    stop_loss: float
    stop_loss_basis: str
    take_profits: list[TakeProfitTargetDTO]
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
    def from_entity(cls, signal: Signal) -> "SignalDTO":
        """Build a `SignalDTO` from a domain `Signal` entity."""
        grade = signal.trade_grade
        return cls(
            id=signal.id,
            symbol=signal.symbol.value,
            timeframe=signal.timeframe.value,
            direction=signal.direction.value,
            entry_lower=signal.entry_zone.lower_bound.as_float(),
            entry_upper=signal.entry_zone.upper_bound.as_float(),
            preferred_entry=signal.entry_zone.preferred_entry.as_float(),
            stop_loss=signal.stop_loss.price.as_float(),
            stop_loss_basis=signal.stop_loss.basis.value,
            take_profits=[
                TakeProfitTargetDTO(
                    price=tp.price.as_float(),
                    size_fraction=tp.size_fraction,
                    label=tp.label,
                )
                for tp in signal.take_profits
            ],
            confidence=signal.confidence.value,
            strength=signal.strength.value,
            risk_score=signal.risk_score.value,
            risk_reward_ratio=float(signal.risk_reward_ratio.value),
            reasoning=signal.reasoning,
            status=signal.status.value,
            created_at=signal.created_at,
            expires_at=signal.expires_at,
            trade_grade=grade.value if grade is not None else None,
            market_regime=signal.market_regime,
            trend_direction=signal.trend_direction,
            htf_bias=signal.htf_bias,
            risk_notes=list(signal.risk_notes),
        )

    @property
    def is_open(self) -> bool:
        """True while the underlying signal is still pending or active."""
        return SignalStatus(self.status).is_open

    @property
    def is_strong(self) -> bool:
        """True for STRONG or VERY_STRONG classified signals."""
        return SignalStrength(self.strength) in (
            SignalStrength.STRONG,
            SignalStrength.VERY_STRONG,
        )
