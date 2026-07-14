"""
Order book depth-analysis result bundle.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from src.core.domain.entities.order_book import OrderBookLevel
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.trade_decision import TradeDecision


@dataclass(frozen=True, slots=True)
class OrderBookAnalysisDTO:
    """The result of `OrderBookService.analyze` over a single `OrderBook`
    snapshot: depth imbalance, detected walls, and spread stats, used as
    an extra confluence signal alongside the candle-based analyzers."""

    symbol: Symbol
    analyzed_at: datetime
    bid_depth: float
    ask_depth: float
    imbalance_ratio: float
    imbalance_bias: TradeDecision
    spread: float | None
    spread_percent: float | None
    mid_price: float | None
    bid_walls: list[OrderBookLevel] = field(default_factory=list)
    ask_walls: list[OrderBookLevel] = field(default_factory=list)

    @property
    def has_wall(self) -> bool:
        """True if a significant liquidity wall was detected on either side."""
        return bool(self.bid_walls or self.ask_walls)
