"""
EMA crossover trading strategy.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from src.application.strategies.base_strategy import BaseIndicatorBackedStrategy
from src.application.strategies.indicators.ema_indicator import EMAIndicator
from src.application.strategies.indicators.indicator_engine import candles_to_dataframe
from src.core.domain.entities.candle import Candle
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.utils.indicators import crossed_above, crossed_below, last_valid


class EMACrossoverStrategy(BaseIndicatorBackedStrategy):
    """Trend-following strategy: BUY when the fast EMA crosses above the
    slow EMA, SELL when it crosses below.

    Confidence scales with the percentage separation between the two EMAs
    at the moment of crossover, as a proxy for crossover conviction.
    """

    def __init__(self, fast_period: int = 9, slow_period: int = 21) -> None:
        if fast_period >= slow_period:
            raise ValueError("fast_period must be smaller than slow_period.")
        self._fast = EMAIndicator(fast_period)
        self._slow = EMAIndicator(slow_period)

    @property
    def name(self) -> str:
        return f"ema_crossover_strategy_{self._fast.name}_{self._slow.name}"

    @property
    def min_candles_required(self) -> int:
        return max(self._fast.min_periods_required, self._slow.min_periods_required) + 1

    def _evaluate_verdict(
        self, candles: Sequence[Candle]
    ) -> tuple[TradeDecision, float, Mapping[str, object]]:
        df = candles_to_dataframe(candles)
        fast_series = self._fast.calculate(df)[self._fast.name]
        slow_series = self._slow.calculate(df)[self._slow.name]

        bullish_cross = crossed_above(fast_series.to_numpy(), slow_series.to_numpy())
        bearish_cross = crossed_below(fast_series.to_numpy(), slow_series.to_numpy())

        current_fast = last_valid(fast_series)
        current_slow = last_valid(slow_series)
        separation_pct = abs(current_fast - current_slow) / current_slow * 100.0

        metadata: dict[str, object] = {
            "fast_ema": current_fast,
            "slow_ema": current_slow,
            "separation_pct": separation_pct,
        }
        confidence = min(100.0, 55.0 + separation_pct * 15.0)

        if bool(bullish_cross.iloc[-1]):
            return TradeDecision.BUY, confidence, metadata
        if bool(bearish_cross.iloc[-1]):
            return TradeDecision.SELL, confidence, metadata
        return TradeDecision.NO_TRADE, 0.0, metadata
