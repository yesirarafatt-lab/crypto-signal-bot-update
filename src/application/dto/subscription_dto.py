"""
Subscription data transfer object.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.core.domain.entities.subscription import Subscription


@dataclass(frozen=True, slots=True)
class SubscriptionDTO:
    """A flattened, serialization-friendly view of a `Subscription`, for the
    API layer and Telegram settings/history handlers."""

    id: str
    user_id: str
    symbol: str
    timeframe: str
    is_active: bool
    created_at: datetime

    @classmethod
    def from_entity(cls, subscription: Subscription) -> "SubscriptionDTO":
        """Build a `SubscriptionDTO` from a domain `Subscription` entity."""
        return cls(
            id=subscription.id,
            user_id=subscription.user_id,
            symbol=subscription.symbol.value,
            timeframe=subscription.timeframe.value,
            is_active=subscription.is_active,
            created_at=subscription.created_at,
        )
