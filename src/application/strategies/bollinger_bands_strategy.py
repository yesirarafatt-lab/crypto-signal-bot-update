"""
Bollinger Bands trading strategy.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from src.application.strategies.base_strategy import BaseIndicatorBackedStrategy
from src.application.strategies.indicators.bollinger_bands_indicator import BollingerBandsIndicator
from src.application.strategies.indicators.indicator_engine import candles_to_dataframe
from src.core.domain.entities.candle import Candle
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.utils.indicators import last_valid


class BollingerBandsStrategy(BaseIndicatorBackedStrategy):
    """Mean-reversion strategy: BUY when price closes back inside the lower
    band after having pierced it, SELL when it closes back inside the upper
    band after having pierced it.

    Confidence scales with how far outside the band the prior close was,
    relative to the band's own width, as a proxy for how "stretched" the
    reversion setup is.
    """

    def __init__(self, period: int = 20, std_dev: float = 2.0) -> None:
        self._indicator = BollingerBandsIndicator(period=period, std_dev=std_dev)

    @property
    def name(self) -> str:
        return f"bollinger_bands_strategy_{self._indicator.name}"

    @property
    def min_candles_required(self) -> int:
        return self._indicator.min_periods_required + 1

    def _evaluate_verdict(
        self, candles: Sequence[Candle]
    ) -> tuple[TradeDecision, float, Mapping[str, object]]:
        df = candles_to_dataframe(candles)
        result = self._indicator.calculate(df)

        close = df["close"]
        upper = result[self._indicator.upper_column]
        lower = result[self._indicator.lower_column]
        middle = result[self._indicator.middle_column]

        current_close = last_valid(close)
        previous_close = last_valid(close.iloc[:-1])
        current_upper, previous_upper = last_valid(upper), last_valid(upper.iloc[:-1])
        current_lower, previous_lower = last_valid(lower), last_valid(lower.iloc[:-1])
        band_width = last_valid(upper) - last_valid(lower)

        metadata: dict[str, object] = {
            "close": current_close,
            "upper_band": current_upper,
            "lower_band": current_lower,
            "middle_band": last_valid(middle),
        }

        if previous_close < previous_lower and current_close >= current_lower:
            overshoot = (previous_lower - previous_close) / band_width if band_width else 0.0
            confidence = min(100.0, 55.0 + overshoot * 200.0)
            return TradeDecision.BUY, confidence, metadata

        if previous_close > previous_upper and current_close <= current_upper:
            overshoot = (previous_close - previous_upper) / band_width if band_width else 0.0
            confidence = min(100.0, 55.0 + overshoot * 200.0)
            return TradeDecision.SELL, confidence, metadata

        return TradeDecision.NO_TRADE, 0.0, metadata
