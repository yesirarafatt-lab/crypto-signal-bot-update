"""
Composite market data bundle per symbol.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from src.core.domain.entities.candle import Candle
from src.core.domain.entities.funding_rate import FundingRate
from src.core.domain.entities.open_interest import OpenInterest
from src.core.domain.entities.order_book import OrderBook
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe
from src.core.exceptions.validation_exceptions import InvalidValueError


@dataclass(slots=True)
class MarketSnapshotDTO:
    """A composite bundle of everything the signal-generation pipeline needs
    for one symbol/timeframe at a point in time.

    Assembled by `MarketDataService` from multiple providers/repositories
    (exchange OHLCV, order book, funding, open interest) so that analyzers,
    strategies, and the AI signal engine can be handed a single, self
    contained snapshot rather than each fetching data independently.
    """

    symbol: Symbol
    timeframe: Timeframe
    candles: list[Candle]
    snapshot_at: datetime
    order_book: OrderBook | None = None
    funding_rate: FundingRate | None = None
    open_interest: OpenInterest | None = None
    metadata: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.candles:
            raise InvalidValueError(
                f"MarketSnapshotDTO for {self.symbol}/{self.timeframe} requires at "
                "least one candle."
            )

    @property
    def latest_candle(self) -> Candle:
        """The most recent candle in the snapshot (assumes oldest-first ordering)."""
        return self.candles[-1]

    @property
    def candle_count(self) -> int:
        """The number of candles included in this snapshot."""
        return len(self.candles)

    def has_full_market_data(self) -> bool:
        """True if order book, funding rate, and open interest were all
        successfully attached (some symbols/markets may lack derivatives data)."""
        return (
            self.order_book is not None
            and self.funding_rate is not None
            and self.open_interest is not None
        )
