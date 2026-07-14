"""
Market regime classification (trending/ranging x volatility), reusing the
existing ADX/ATR indicators rather than introducing new indicator math.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Sequence

import pandas as pd

from src.application.strategies.indicators.adx_indicator import ADXIndicator
from src.application.strategies.indicators.atr_indicator import ATRIndicator
from src.application.strategies.indicators.indicator_engine import candles_to_dataframe
from src.core.domain.entities.candle import Candle

_DEFAULT_ADX_TREND_THRESHOLD = 20.0
_DEFAULT_ATR_LOOKBACK = 100
_DEFAULT_HIGH_VOL_PERCENTILE = 0.75
_DEFAULT_LOW_VOL_PERCENTILE = 0.25


class MarketRegime(str, Enum):
    """The four-quadrant regime classification (trend-strength x
    volatility) used to select an `AISignalEngine`/`ConfluenceWeights`
    profile appropriate to current conditions, rather than scoring every
    market condition with one static weight table."""

    TRENDING_HIGH_VOL = "trending_high_vol"
    TRENDING_NORMAL_VOL = "trending_normal_vol"
    RANGING_LOW_VOL = "ranging_low_vol"
    RANGING_NORMAL_VOL = "ranging_normal_vol"

    def __str__(self) -> str:
        return self.value

    @property
    def is_trending(self) -> bool:
        return self in (MarketRegime.TRENDING_HIGH_VOL, MarketRegime.TRENDING_NORMAL_VOL)


@dataclass(frozen=True, slots=True)
class MarketRegimeResult:
    """The outcome of `MarketRegimeAnalyzer.analyze`: the classified regime
    plus the raw ADX/ATR evidence behind it, for reasoning/observability."""

    regime: MarketRegime
    adx_value: float
    atr_value: float
    atr_percentile: float


class MarketRegimeAnalyzer:
    """Classifies the current market regime along two axes — trend
    strength (via `ADXIndicator`, the same indicator `TrendAnalyzer`
    already uses) and relative volatility (via `ATRIndicator`, the same
    indicator the risk-management pipeline already uses for stop sizing).

    Deliberately reuses these two existing, already-tested indicators
    rather than introducing new volatility/trend math: the goal is to
    *interpret* signals the platform already computes, not duplicate them.
    Volatility is judged relative to its own recent history (percentile
    rank over `atr_lookback` candles) rather than an absolute threshold,
    since "high volatility" is inherently relative to an asset's own
    typical range.
    """

    def __init__(
        self,
        adx_period: int = 14,
        atr_period: int = 14,
        adx_trend_threshold: float = _DEFAULT_ADX_TREND_THRESHOLD,
        atr_lookback: int = _DEFAULT_ATR_LOOKBACK,
        high_vol_percentile: float = _DEFAULT_HIGH_VOL_PERCENTILE,
        low_vol_percentile: float = _DEFAULT_LOW_VOL_PERCENTILE,
    ) -> None:
        if not (0.0 <= low_vol_percentile < high_vol_percentile <= 1.0):
            raise ValueError("Require 0 <= low_vol_percentile < high_vol_percentile <= 1.")
        self._adx = ADXIndicator(period=adx_period)
        self._atr = ATRIndicator(period=atr_period)
        self._adx_trend_threshold = adx_trend_threshold
        self._atr_lookback = atr_lookback
        self._high_vol_percentile = high_vol_percentile
        self._low_vol_percentile = low_vol_percentile

    @property
    def min_candles_required(self) -> int:
        return max(self._adx.min_periods_required, self._atr.min_periods_required, 20)

    def analyze(self, candles: Sequence[Candle]) -> MarketRegimeResult:
        """Classify the regime of the most recent candle in `candles`.

        Raises:
            ValueError: if fewer than `min_candles_required` candles are given.
        """
        if len(candles) < self.min_candles_required:
            raise ValueError(
                f"MarketRegimeAnalyzer requires at least {self.min_candles_required} "
                f"candles, got {len(candles)}."
            )
        df = candles_to_dataframe(candles)
        adx_series = self._adx.calculate(df)[self._adx.name]
        atr_series = self._atr.calculate(df)[self._atr.name]

        adx_value = float(adx_series.iloc[-1]) if not pd.isna(adx_series.iloc[-1]) else 0.0
        atr_value = float(atr_series.iloc[-1]) if not pd.isna(atr_series.iloc[-1]) else 0.0

        recent_atr = atr_series.dropna().tail(self._atr_lookback)
        atr_percentile = (
            float((recent_atr <= atr_value).mean()) if len(recent_atr) > 0 else 0.5
        )

        is_trending = adx_value >= self._adx_trend_threshold
        is_high_vol = atr_percentile >= self._high_vol_percentile
        is_low_vol = atr_percentile <= self._low_vol_percentile

        if is_trending:
            regime = MarketRegime.TRENDING_HIGH_VOL if is_high_vol else MarketRegime.TRENDING_NORMAL_VOL
        else:
            regime = MarketRegime.RANGING_LOW_VOL if is_low_vol else MarketRegime.RANGING_NORMAL_VOL

        return MarketRegimeResult(
            regime=regime,
            adx_value=adx_value,
            atr_value=atr_value,
            atr_percentile=atr_percentile,
        )
