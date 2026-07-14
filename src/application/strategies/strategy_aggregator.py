"""
Combines/weighs all strategy outputs into one confluence score.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Mapping, Sequence

from src.core.domain.entities.candle import Candle
from src.core.domain.entities.indicator_result import IndicatorResult
from src.core.domain.value_objects.confidence_score import ConfidenceScore
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.interfaces.indicator_strategy import IndicatorStrategy

logger = logging.getLogger(__name__)


class StrategyAggregator:
    """Runs a weighted set of `IndicatorStrategy` instances over the same
    candle history and combines their verdicts into a single confluence
    result.

    Each strategy's vote is weighted by `weight * confidence`; BUY votes and
    SELL votes are tallied separately and the side with the larger weighted
    total wins, provided it clears `min_agreement_ratio` of the total
    weighted votes cast (including NO_TRADE strategies' absence of a vote).
    A tie, or insufficient agreement, resolves to NO_TRADE.
    """

    def __init__(
        self,
        strategies: Sequence[IndicatorStrategy],
        weights: Mapping[str, float] | None = None,
        min_agreement_ratio: float = 0.5,
    ) -> None:
        if not strategies:
            raise ValueError("StrategyAggregator requires at least one strategy.")
        if not (0.0 < min_agreement_ratio <= 1.0):
            raise ValueError("min_agreement_ratio must be within (0, 1].")
        self._strategies = list(strategies)
        self._weights = dict(weights) if weights is not None else {}
        self._min_agreement_ratio = min_agreement_ratio

    def _weight_for(self, strategy: IndicatorStrategy) -> float:
        return self._weights.get(strategy.name, 1.0)

    async def _safe_evaluate(
        self, strategy: IndicatorStrategy, candles: Sequence[Candle]
    ) -> IndicatorResult | None:
        try:
            return await strategy.evaluate(candles)
        except ValueError as exc:
            logger.warning("Strategy '%s' skipped: %s", strategy.name, exc)
            return None

    async def aggregate(self, candles: Sequence[Candle]) -> IndicatorResult:
        """Evaluate every configured strategy against `candles` and return
        a single combined `IndicatorResult` representing their confluence.

        Strategies that raise `ValueError` (e.g. insufficient candle
        history) are skipped rather than failing the whole aggregation.
        """
        results = await asyncio.gather(
            *(self._safe_evaluate(strategy, candles) for strategy in self._strategies)
        )
        valid_results = [
            (strategy, result)
            for strategy, result in zip(self._strategies, results)
            if result is not None
        ]
        if not valid_results:
            raise ValueError("No strategy produced a result for the given candles.")

        buy_weight = 0.0
        sell_weight = 0.0
        total_weight = 0.0
        contributions: dict[str, object] = {}

        for strategy, result in valid_results:
            weight = self._weight_for(strategy)
            weighted_vote = weight * (result.confidence.value / 100.0)
            total_weight += weight
            contributions[strategy.name] = {
                "direction": result.direction.value,
                "confidence": result.confidence.value,
                "weight": weight,
            }
            if result.direction is TradeDecision.BUY:
                buy_weight += weighted_vote
            elif result.direction is TradeDecision.SELL:
                sell_weight += weighted_vote

        metadata = MappingProxyType(
            {
                "contributions": contributions,
                "buy_weight": buy_weight,
                "sell_weight": sell_weight,
                "total_weight": total_weight,
            }
        )

        if total_weight <= 0:
            return IndicatorResult(
                name="strategy_aggregator",
                direction=TradeDecision.NO_TRADE,
                confidence=ConfidenceScore(0.0),
                timestamp=datetime.now(timezone.utc),
                metadata=metadata,
            )

        dominant_weight = max(buy_weight, sell_weight)
        agreement_ratio = dominant_weight / total_weight

        if agreement_ratio < self._min_agreement_ratio or buy_weight == sell_weight:
            direction = TradeDecision.NO_TRADE
            confidence_value = 0.0
        elif buy_weight > sell_weight:
            direction = TradeDecision.BUY
            confidence_value = min(100.0, agreement_ratio * 100.0)
        else:
            direction = TradeDecision.SELL
            confidence_value = min(100.0, agreement_ratio * 100.0)

        return IndicatorResult(
            name="strategy_aggregator",
            direction=direction,
            confidence=ConfidenceScore(confidence_value),
            timestamp=datetime.now(timezone.utc),
            metadata=metadata,
        )
