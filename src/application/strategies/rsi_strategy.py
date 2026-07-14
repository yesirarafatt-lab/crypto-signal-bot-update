"""
RSI-based trading strategy.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from src.application.strategies.base_strategy import BaseIndicatorBackedStrategy
from src.application.strategies.indicators.indicator_engine import candles_to_dataframe
from src.application.strategies.indicators.rsi_indicator import RSIIndicator
from src.core.domain.entities.candle import Candle
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.utils.indicators import last_valid


class RSIStrategy(BaseIndicatorBackedStrategy):
    """Mean-reversion strategy: BUY when RSI exits oversold territory back
    upward, SELL when it exits overbought territory back downward.

    Confidence scales with how far RSI has moved into the extreme zone
    relative to `oversold`/`overbought`, so a deeper extreme yields a
    stronger verdict than a marginal breach.
    """

    def __init__(self, period: int = 14, oversold: float = 30.0, overbought: float = 70.0) -> None:
        if not (0 < oversold < overbought < 100):
            raise ValueError("Require 0 < oversold < overbought < 100.")
        self._indicator = RSIIndicator(period=period)
        self._oversold = oversold
        self._overbought = overbought

    @property
    def name(self) -> str:
        return f"rsi_strategy_{self._indicator.name}"

    @property
    def min_candles_required(self) -> int:
        return self._indicator.min_periods_required + 1

    def _evaluate_verdict(
        self, candles: Sequence[Candle]
    ) -> tuple[TradeDecision, float, Mapping[str, object]]:
        df = candles_to_dataframe(candles)
        result = self._indicator.calculate(df)
        rsi_series = result[self._indicator.name]

        current_rsi = last_valid(rsi_series)
        previous_rsi = last_valid(rsi_series.iloc[:-1])

        metadata: dict[str, object] = {"rsi": current_rsi, "previous_rsi": previous_rsi}

        if previous_rsi <= self._oversold < current_rsi:
            depth = max(0.0, self._oversold - previous_rsi)
            confidence = min(100.0, 55.0 + depth * 3.0)
            return TradeDecision.BUY, confidence, metadata

        if previous_rsi >= self._overbought > current_rsi:
            depth = max(0.0, previous_rsi - self._overbought)
            confidence = min(100.0, 55.0 + depth * 3.0)
            return TradeDecision.SELL, confidence, metadata

        return TradeDecision.NO_TRADE, 0.0, metadata
