"""
Multi-timeframe trend bias analysis (HTF/LTF alignment, ADX strength).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import pandas as pd

from src.application.strategies.indicators.adx_indicator import ADXIndicator
from src.application.strategies.indicators.ema_indicator import EMAIndicator
from src.application.strategies.indicators.indicator_engine import candles_to_dataframe
from src.core.domain.entities.candle import Candle
from src.core.domain.value_objects.confidence_score import ConfidenceScore
from src.core.domain.value_objects.trade_decision import TradeDecision

# Wilder's classic threshold above which ADX indicates a genuinely trending
# (rather than ranging/choppy) market.
_DEFAULT_ADX_TREND_THRESHOLD = 20.0
_HTF_ALIGNMENT_BONUS = 20.0
_HTF_DISAGREEMENT_PENALTY_RATIO = 0.7


@dataclass(frozen=True, slots=True)
class TrendAnalysisResult:
    """The outcome of `TrendAnalyzer.analyze`: a directional bias plus the
    supporting evidence (per-timeframe trend, trend strength, alignment)."""

    direction: TradeDecision
    confidence: ConfidenceScore
    ltf_trend: TradeDecision
    adx_value: float
    is_trending: bool
    htf_trend: TradeDecision | None = None
    htf_aligned: bool | None = None


class TrendAnalyzer:
    """Determines directional trend bias from the EMA(fast)/EMA(slow)
    relationship and ADX trend strength on the primary (lower) timeframe,
    optionally cross-checked against a higher timeframe's trend for
    alignment.

    EMA(fast) > EMA(slow) is read as bullish, the reverse as bearish. ADX
    below `adx_trend_threshold` indicates a ranging/choppy market, in which
    case the bias is downgraded to NO_TRADE regardless of the EMA
    relationship, since trend-following signals are unreliable when there
    is no established trend. When higher-timeframe candles are supplied and
    its trend agrees with the lower timeframe, confidence is boosted; a
    disagreement discounts confidence rather than flipping the verdict,
    since the lower timeframe is the one actually being traded.
    """

    def __init__(
        self,
        fast_ema_period: int = 20,
        slow_ema_period: int = 50,
        adx_period: int = 14,
        adx_trend_threshold: float = _DEFAULT_ADX_TREND_THRESHOLD,
    ) -> None:
        if fast_ema_period >= slow_ema_period:
            raise ValueError("fast_ema_period must be < slow_ema_period.")
        if adx_trend_threshold < 0:
            raise ValueError("adx_trend_threshold must be >= 0.")
        self._fast_ema = EMAIndicator(period=fast_ema_period)
        self._slow_ema = EMAIndicator(period=slow_ema_period)
        self._adx = ADXIndicator(period=adx_period)
        self._adx_trend_threshold = adx_trend_threshold

    @property
    def min_candles_required(self) -> int:
        return max(
            self._fast_ema.min_periods_required,
            self._slow_ema.min_periods_required,
            self._adx.min_periods_required,
        )

    def _timeframe_trend(self, candles: Sequence[Candle]) -> tuple[TradeDecision, float]:
        df = candles_to_dataframe(candles)
        fast = self._fast_ema.calculate(df)[self._fast_ema.name].iloc[-1]
        slow = self._slow_ema.calculate(df)[self._slow_ema.name].iloc[-1]
        adx_value = self._adx.calculate(df)[self._adx.name].iloc[-1]
        adx_value = 0.0 if pd.isna(adx_value) else float(adx_value)

        if pd.isna(fast) or pd.isna(slow) or fast == slow:
            return TradeDecision.NO_TRADE, adx_value
        return (TradeDecision.BUY if fast > slow else TradeDecision.SELL), adx_value

    def analyze(
        self,
        candles: Sequence[Candle],
        higher_timeframe_candles: Sequence[Candle] | None = None,
    ) -> TrendAnalysisResult:
        """Analyze `candles` (the timeframe actually being traded) for trend
        bias, optionally cross-checking against `higher_timeframe_candles`.

        Raises:
            ValueError: if fewer than `min_candles_required` candles are given.
        """
        if len(candles) < self.min_candles_required:
            raise ValueError(
                f"TrendAnalyzer requires at least {self.min_candles_required} candles, "
                f"got {len(candles)}."
            )
        ltf_trend, adx_value = self._timeframe_trend(candles)
        is_trending = adx_value >= self._adx_trend_threshold

        if not is_trending:
            return TrendAnalysisResult(
                direction=TradeDecision.NO_TRADE,
                confidence=ConfidenceScore(0.0),
                ltf_trend=ltf_trend,
                adx_value=adx_value,
                is_trending=False,
            )

        base_confidence = min(100.0, adx_value * 2.0)

        if higher_timeframe_candles is None or len(higher_timeframe_candles) < self.min_candles_required:
            return TrendAnalysisResult(
                direction=ltf_trend,
                confidence=ConfidenceScore(base_confidence),
                ltf_trend=ltf_trend,
                adx_value=adx_value,
                is_trending=True,
            )

        htf_trend, _ = self._timeframe_trend(higher_timeframe_candles)
        aligned = htf_trend == ltf_trend and ltf_trend is not TradeDecision.NO_TRADE
        confidence_value = (
            min(100.0, base_confidence + _HTF_ALIGNMENT_BONUS)
            if aligned
            else base_confidence * _HTF_DISAGREEMENT_PENALTY_RATIO
        )

        return TrendAnalysisResult(
            direction=ltf_trend,
            confidence=ConfidenceScore(confidence_value),
            ltf_trend=ltf_trend,
            adx_value=adx_value,
            is_trending=True,
            htf_trend=htf_trend,
            htf_aligned=aligned,
        )
