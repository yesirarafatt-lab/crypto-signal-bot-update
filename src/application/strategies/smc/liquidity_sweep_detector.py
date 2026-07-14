"""
Liquidity sweep detection.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.smc.base_smc_detector import SMCDetector
from src.application.strategies.smc.swing_structure_analyzer import SwingStructureAnalyzer

_NONE_LABEL = ""
_BULLISH = "bullish"
_BEARISH = "bearish"


class LiquiditySweepDetector(SMCDetector):
    """Detects liquidity sweeps of confirmed swing points: price wicks
    beyond a prior swing high/low (running the resting stop-loss/breakout
    liquidity presumed to sit there) but closes back within the prior
    range, signalling a rejection rather than a genuine breakout.

    A bullish sweep (of a swing low) suggests downside liquidity was grabbed
    before a reversal upward; a bearish sweep (of a swing high) suggests the
    mirror image. Only the most recently confirmed swing of each kind is
    tested per candle, matching how SMC traders read the chart left-to-right.

    This differs from `LiquidityGrabDetector`, which looks for a *pool* of
    approximately equal highs/lows rather than a single fractal swing point.

    Output columns:
        liquidity_sweep: "bullish", "bearish", or "" per row.
        swept_level: the swing price that was swept, populated only on
            flagged rows.
    """

    def __init__(self, swing_lookback: int = 5, min_wick_ratio: float = 0.0) -> None:
        if not (0.0 <= min_wick_ratio <= 1.0):
            raise ValueError("min_wick_ratio must be within [0, 1].")
        self._swing_analyzer = SwingStructureAnalyzer(lookback=swing_lookback)
        self._min_wick_ratio = min_wick_ratio

    @property
    def name(self) -> str:
        return "liquidity_sweep"

    @property
    def min_candles_required(self) -> int:
        return self._swing_analyzer.min_candles_required

    @property
    def sweep_column(self) -> str:
        return "liquidity_sweep"

    @property
    def swept_level_column(self) -> str:
        return "swept_level"

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        n = len(df)

        swings = self._swing_analyzer.detect(df)
        swing_point = swings[self._swing_analyzer.swing_point_column].to_numpy()
        open_ = df["open"].to_numpy()
        high = df["high"].to_numpy()
        low = df["low"].to_numpy()
        close = df["close"].to_numpy()

        sweep = np.full(n, _NONE_LABEL, dtype=object)
        swept_level = np.full(n, np.nan)

        last_swing_high: float | None = None
        last_swing_low: float | None = None

        for i in range(n):
            candle_range = high[i] - low[i]

            if last_swing_low is not None and low[i] < last_swing_low and close[i] > last_swing_low:
                wick_below_close = min(open_[i], close[i]) - low[i]
                wick_ratio = (wick_below_close / candle_range) if candle_range > 0 else 0.0
                if wick_ratio >= self._min_wick_ratio:
                    sweep[i] = _BULLISH
                    swept_level[i] = last_swing_low

            if last_swing_high is not None and high[i] > last_swing_high and close[i] < last_swing_high:
                wick_above_close = high[i] - max(open_[i], close[i])
                wick_ratio = (wick_above_close / candle_range) if candle_range > 0 else 0.0
                if wick_ratio >= self._min_wick_ratio:
                    sweep[i] = _BEARISH
                    swept_level[i] = last_swing_high

            if swing_point[i] == "swing_high":
                last_swing_high = high[i]
            elif swing_point[i] == "swing_low":
                last_swing_low = low[i]

        result[self.sweep_column] = sweep
        result[self.swept_level_column] = swept_level
        return result
