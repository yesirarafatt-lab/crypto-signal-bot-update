"""
Liquidation cluster data transfer object.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.trade_decision import TradeDecision


@dataclass(frozen=True, slots=True)
class LiquidationClusterDTO:
    """A window of same-side liquidation events grouped together, with the
    aggregate stats used for liquidation-cluster and cascade detection."""

    symbol: Symbol
    side: TradeDecision
    event_count: int
    total_notional: float
    average_price: float
    started_at: datetime
    ended_at: datetime
    is_cascade: bool
