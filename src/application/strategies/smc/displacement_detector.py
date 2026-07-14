"""
Displacement (impulsive move) detection.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.smc.base_smc_detector import SMCDetector
from src.utils.indicators import average_true_range

_NONE_LABEL = ""
_BULLISH = "bullish"
_BEARISH = "bearish"


class DisplacementDetector(SMCDetector):
    """Detects displacement candles: single candles whose range and
    directional body both substantially exceed local volatility, signalling
    an impulsive, likely institutionally-driven move rather than routine
    price action.

    A candle qualifies as bullish/bearish displacement when its range is at
    least `atr_multiple` times the ATR *and* its body makes up at least
    `min_body_ratio` of that range (filtering out large-range doji/wick
    candles that aren't genuine directional impulses).

    Output columns:
        displacement: "bullish", "bearish", or "" per row.
        displacement_strength: the candle's range expressed as a multiple
            of ATR, populated only on flagged rows.
    """

    def __init__(
        self,
        atr_period: int = 14,
        atr_multiple: float = 1.5,
        min_body_ratio: float = 0.6,
    ) -> None:
        if atr_period < 1:
            raise ValueError("atr_period must be >= 1.")
        if atr_multiple <= 0:
            raise ValueError("atr_multiple must be > 0.")
        if not (0.0 < min_body_ratio <= 1.0):
            raise ValueError("min_body_ratio must be within (0, 1].")
        self._atr_period = atr_period
        self._atr_multiple = atr_multiple
        self._min_body_ratio = min_body_ratio

    @property
    def name(self) -> str:
        return "displacement"

    @property
    def min_candles_required(self) -> int:
        return self._atr_period + 1

    @property
    def displacement_column(self) -> str:
        return "displacement"

    @property
    def strength_column(self) -> str:
        return "displacement_strength"

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        n = len(df)

        open_ = df["open"].to_numpy()
        high = df["high"].to_numpy()
        low = df["low"].to_numpy()
        close = df["close"].to_numpy()
        atr = average_true_range(high, low, close, self._atr_period).to_numpy()

        displacement = np.full(n, _NONE_LABEL, dtype=object)
        strength = np.full(n, np.nan)

        for i in range(self._atr_period, n):
            if np.isnan(atr[i]) or atr[i] == 0:
                continue
            candle_range = high[i] - low[i]
            if candle_range == 0:
                continue
            body = abs(close[i] - open_[i])
            body_ratio = body / candle_range
            range_multiple = candle_range / atr[i]

            if range_multiple >= self._atr_multiple and body_ratio >= self._min_body_ratio:
                displacement[i] = _BULLISH if close[i] > open_[i] else _BEARISH
                strength[i] = range_multiple

        result[self.displacement_column] = displacement
        result[self.strength_column] = strength
        return result
