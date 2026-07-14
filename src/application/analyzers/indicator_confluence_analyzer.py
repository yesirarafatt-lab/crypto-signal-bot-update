"""
Aggregates Indicator Engine outputs into a directional score.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Mapping, Sequence

from src.application.analyzers.confluence_weights import ConfluenceWeights
from src.application.strategies.bollinger_bands_strategy import BollingerBandsStrategy
from src.application.strategies.ema_crossover_strategy import EMACrossoverStrategy
from src.application.strategies.macd_strategy import MACDStrategy
from src.application.strategies.rsi_strategy import RSIStrategy
from src.core.domain.entities.candle import Candle
from src.core.domain.value_objects.confidence_score import ConfidenceScore
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.interfaces.indicator_strategy import IndicatorStrategy

logger = logging.getLogger(__name__)

_DEFAULT_MIN_AGREEMENT_RATIO = 0.5


@dataclass(frozen=True, slots=True)
class IndicatorConfluenceResult:
    """The combined verdict of every classic indicator strategy (RSI, MACD,
    Bollinger Bands, EMA crossover) over one candle history."""

    direction: TradeDecision
    confidence: ConfidenceScore
    contributions: Mapping[str, Mapping[str, object]]
    agreement_ratio: float


class IndicatorConfluenceAnalyzer:
    """Runs the classic technical-indicator strategies (RSI, MACD, Bollinger
    Bands, EMA crossover) over the same candle history and combines their
    verdicts, weighted by `ConfluenceWeights`, into a single directional
    score.

    Each strategy's vote is weighted by `weight * confidence`; the side
    (BUY/SELL) with the larger weighted total wins, provided it clears
    `min_agreement_ratio` of the total weighted votes cast. A tie or
    insufficient agreement resolves to NO_TRADE. Strategies that raise
    `ValueError` (e.g. insufficient candle history) are skipped rather than
    failing the whole analysis.
    """

    def __init__(
        self,
        strategies: Sequence[IndicatorStrategy] | None = None,
        weights: ConfluenceWeights | None = None,
        min_agreement_ratio: float = _DEFAULT_MIN_AGREEMENT_RATIO,
    ) -> None:
        if not (0.0 < min_agreement_ratio <= 1.0):
            raise ValueError("min_agreement_ratio must be within (0, 1].")

        if strategies is None:
            rsi = RSIStrategy()
            macd = MACDStrategy()
            bollinger = BollingerBandsStrategy()
            ema_crossover = EMACrossoverStrategy()
            self._strategies: list[IndicatorStrategy] = [rsi, macd, bollinger, ema_crossover]
            self._canonical_keys: dict[str, str] = {
                rsi.name: "rsi",
                macd.name: "macd",
                bollinger.name: "bollinger_bands",
                ema_crossover.name: "ema_crossover",
            }
        else:
            self._strategies = list(strategies)
            self._canonical_keys = {strategy.name: strategy.name for strategy in self._strategies}

        if not self._strategies:
            raise ValueError("IndicatorConfluenceAnalyzer requires at least one strategy.")

        self._weights = weights or ConfluenceWeights.strategy_defaults()
        self._min_agreement_ratio = min_agreement_ratio

    @property
    def min_candles_required(self) -> int:
        return max(strategy.min_candles_required for strategy in self._strategies)

    def _weight_for(self, strategy: IndicatorStrategy) -> float:
        return self._weights.get(self._canonical_keys[strategy.name])

    async def _safe_evaluate(self, strategy: IndicatorStrategy, candles: Sequence[Candle]):
        try:
            return await strategy.evaluate(candles)
        except ValueError as exc:
            logger.warning("Strategy '%s' skipped: %s", strategy.name, exc)
            return None

    async def analyze(self, candles: Sequence[Candle]) -> IndicatorConfluenceResult:
        """Evaluate every configured strategy against `candles` and combine
        their verdicts into a single `IndicatorConfluenceResult`.

        Raises:
            ValueError: if no strategy produced a result (e.g. `candles` is
                too short for every configured strategy).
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
        contributions: dict[str, Mapping[str, object]] = {}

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

        if total_weight <= 0:
            return IndicatorConfluenceResult(
                direction=TradeDecision.NO_TRADE,
                confidence=ConfidenceScore(0.0),
                contributions=contributions,
                agreement_ratio=0.0,
            )

        dominant_weight = max(buy_weight, sell_weight)
        agreement_ratio = dominant_weight / total_weight

        if agreement_ratio < self._min_agreement_ratio or buy_weight == sell_weight:
            return IndicatorConfluenceResult(
                direction=TradeDecision.NO_TRADE,
                confidence=ConfidenceScore(0.0),
                contributions=contributions,
                agreement_ratio=agreement_ratio,
            )

        direction = TradeDecision.BUY if buy_weight > sell_weight else TradeDecision.SELL
        confidence_value = min(100.0, agreement_ratio * 100.0)
        return IndicatorConfluenceResult(
            direction=direction,
            confidence=ConfidenceScore(confidence_value),
            contributions=contributions,
            agreement_ratio=agreement_ratio,
        )
