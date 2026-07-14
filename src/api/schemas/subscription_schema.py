"""
SubscriptionCreateRequest, SubscriptionResponse.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from src.application.dto.subscription_dto import SubscriptionDTO
from src.core.exceptions.validation_exceptions import ValidationError
from src.utils.validators import normalize_symbol_string


class SubscriptionCreateRequest(BaseModel):
    """A request to subscribe the current user to a symbol/timeframe pair."""

    symbol: str = Field(min_length=2, max_length=25, examples=["BTC/USDT"])
    timeframe: str = Field(min_length=2, max_length=4, examples=["1h"])

    @field_validator("symbol")
    @classmethod
    def _normalize_symbol(cls, value: str) -> str:
        try:
            return normalize_symbol_string(value)
        except ValidationError as exc:
            raise ValueError(str(exc)) from exc


class SubscriptionResponse(BaseModel):
    """A user's subscription to a symbol/timeframe's signal notifications."""

    id: str
    user_id: str
    symbol: str
    timeframe: str
    is_active: bool
    created_at: datetime

    @classmethod
    def from_dto(cls, dto: SubscriptionDTO) -> "SubscriptionResponse":
        """Build a `SubscriptionResponse` from a `SubscriptionDTO`."""
        return cls(
            id=dto.id,
            user_id=dto.user_id,
            symbol=dto.symbol,
            timeframe=dto.timeframe,
            is_active=dto.is_active,
            created_at=dto.created_at,
        )
