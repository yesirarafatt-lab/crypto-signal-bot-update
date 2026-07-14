"""
Order book depth analysis (imbalance, walls, spread).
"""

from __future__ import annotations

from datetime import datetime, timezone

from src.application.dto.order_book_analysis_dto import OrderBookAnalysisDTO
from src.core.domain.entities.order_book import OrderBook, OrderBookLevel
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.exceptions.validation_exceptions import InvalidValueError

_DEFAULT_DEPTH_LEVELS = 20
_DEFAULT_WALL_MULTIPLIER = 3.0
_NEUTRAL_IMBALANCE_BAND = 0.1


class OrderBookService:
    """Analyzes a single `OrderBook` snapshot for depth imbalance and
    liquidity walls, used as a confluence signal alongside the candle-based
    analyzers (a heavy bid wall just under price, for instance, supports a
    bullish bias; a thin, ask-heavy book supports a bearish one).

    This is pure analysis: the `OrderBook` itself must already have been
    obtained by the caller (there is no order-book fetch/persistence in
    this project; see `MarketDataService`'s docstring).
    """

    def __init__(
        self,
        depth_levels: int = _DEFAULT_DEPTH_LEVELS,
        wall_multiplier: float = _DEFAULT_WALL_MULTIPLIER,
        neutral_imbalance_band: float = _NEUTRAL_IMBALANCE_BAND,
    ) -> None:
        if depth_levels < 1:
            raise InvalidValueError("depth_levels must be at least 1.")
        if wall_multiplier <= 1.0:
            raise InvalidValueError("wall_multiplier must be greater than 1.0.")
        if not (0.0 <= neutral_imbalance_band < 1.0):
            raise InvalidValueError("neutral_imbalance_band must be within [0, 1).")

        self._depth_levels = depth_levels
        self._wall_multiplier = wall_multiplier
        self._neutral_imbalance_band = neutral_imbalance_band

    def analyze(self, order_book: OrderBook) -> OrderBookAnalysisDTO:
        """Analyze `order_book`'s top `depth_levels` on each side, returning
        depth imbalance, detected walls, and spread stats.

        Raises:
            InvalidValueError: if `order_book` has empty bids and asks (an
                unusable, empty snapshot).
        """
        if not order_book.bids and not order_book.asks:
            raise InvalidValueError(
                f"Cannot analyze an empty order book for {order_book.symbol}."
            )

        bid_levels = order_book.bids[: self._depth_levels]
        ask_levels = order_book.asks[: self._depth_levels]

        bid_depth = sum(quantity for _, quantity in bid_levels)
        ask_depth = sum(quantity for _, quantity in ask_levels)

        imbalance_ratio = self._imbalance_ratio(bid_depth, ask_depth)
        imbalance_bias = self._imbalance_bias(imbalance_ratio)

        mid_price = order_book.mid_price
        spread = order_book.spread
        spread_percent = (
            (spread / mid_price) * 100.0 if spread is not None and mid_price else None
        )

        return OrderBookAnalysisDTO(
            symbol=order_book.symbol,
            analyzed_at=order_book.timestamp
            if order_book.timestamp.tzinfo
            else order_book.timestamp.replace(tzinfo=timezone.utc),
            bid_depth=bid_depth,
            ask_depth=ask_depth,
            imbalance_ratio=imbalance_ratio,
            imbalance_bias=imbalance_bias,
            spread=spread,
            spread_percent=spread_percent,
            mid_price=mid_price,
            bid_walls=self._detect_walls(bid_levels),
            ask_walls=self._detect_walls(ask_levels),
        )

    @staticmethod
    def _imbalance_ratio(bid_depth: float, ask_depth: float) -> float:
        """Return the bid/ask depth imbalance in [-1, 1]: positive favors
        bids (buy pressure), negative favors asks (sell pressure)."""
        total = bid_depth + ask_depth
        if total <= 0:
            return 0.0
        return (bid_depth - ask_depth) / total

    def _imbalance_bias(self, imbalance_ratio: float) -> TradeDecision:
        if imbalance_ratio > self._neutral_imbalance_band:
            return TradeDecision.BUY
        if imbalance_ratio < -self._neutral_imbalance_band:
            return TradeDecision.SELL
        return TradeDecision.NO_TRADE

    def _detect_walls(self, levels: list[OrderBookLevel]) -> list[OrderBookLevel]:
        """Return the levels whose quantity exceeds `wall_multiplier` times
        the average quantity across `levels` -- a large resting order (or
        cluster) likely to act as support/resistance."""
        if len(levels) < 2:
            return []

        average_quantity = sum(quantity for _, quantity in levels) / len(levels)
        if average_quantity <= 0:
            return []

        threshold = average_quantity * self._wall_multiplier
        return [level for level in levels if level[1] >= threshold]
