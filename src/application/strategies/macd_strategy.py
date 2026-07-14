"""
MACD-based trading strategy.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from src.application.strategies.base_strategy import BaseIndicatorBackedStrategy
from src.application.strategies.indicators.indicator_engine import candles_to_dataframe
from src.application.strategies.indicators.macd_indicator import MACDIndicator
from src.core.domain.entities.candle import Candle
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.utils.indicators import last_valid


class MACDStrategy(BaseIndicatorBackedStrategy):
    """Trend-following strategy: BUY on a bullish MACD/signal-line
    crossover, SELL on a bearish crossover.

    Confidence scales with the histogram's magnitude relative to its own
    recent volatility, so a crossover accompanied by a strong histogram
    swing scores higher than a marginal one.
    """

    def __init__(self, fast_period: int = 12, slow_period: int = 26, signal_period: int = 9) -> None:
        self._indicator = MACDIndicator(fast_period, slow_period, signal_period)

    @property
    def name(self) -> str:
        return f"macd_strategy_{self._indicator.name}"

    @property
    def min_candles_required(self) -> int:
        return self._indicator.min_periods_required + 1

    def _evaluate_verdict(
        self, candles: Sequence[Candle]
    ) -> tuple[TradeDecision, float, Mapping[str, object]]:
        df = candles_to_dataframe(candles)
        result = self._indicator.calculate(df)

        histogram = result[self._indicator.histogram_column]
        current_hist = last_valid(histogram)
        previous_hist = last_valid(histogram.iloc[:-1])

        recent_hist = histogram.dropna().tail(20)
        typical_swing = float(recent_hist.abs().mean()) if not recent_hist.empty else 0.0

        metadata: dict[str, object] = {
            "macd_line": last_valid(result[self._indicator.line_column]),
            "signal_line": last_valid(result[self._indicator.signal_column]),
            "histogram": current_hist,
        }

        def _confidence() -> float:
            if typical_swing <= 0:
                return 55.0
            return min(100.0, 55.0 + (abs(current_hist) / typical_swing) * 20.0)

        if previous_hist <= 0 < current_hist:
            return TradeDecision.BUY, _confidence(), metadata

        if previous_hist >= 0 > current_hist:
            return TradeDecision.SELL, _confidence(), metadata

        return TradeDecision.NO_TRADE, 0.0, metadata
