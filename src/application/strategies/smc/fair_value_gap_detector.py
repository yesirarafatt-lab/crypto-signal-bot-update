"""
Fair value gap / imbalance detection.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.smc.base_smc_detector import SMCDetector

_NONE_LABEL = ""
_BULLISH = "bullish"
_BEARISH = "bearish"


class FairValueGapDetector(SMCDetector):
    """Detects three-candle Fair Value Gaps (imbalances): a bullish FVG
    exists when candle 1's high sits below candle 3's low (leaving an
    untraded gap in between); a bearish FVG exists when candle 1's low sits
    above candle 3's high.

    The gap is anchored on the middle candle (index 2 of the 3), since that
    is the displacement candle that created the imbalance.

    Output columns:
        fair_value_gap: "bullish", "bearish", or "" per row.
        fvg_top / fvg_bottom: the gap's upper/lower bound, populated only on
            rows where `fair_value_gap` is non-empty.
    """

    def __init__(self, min_gap_percent: float = 0.0) -> None:
        if min_gap_percent < 0:
            raise ValueError("min_gap_percent must be >= 0.")
        self._min_gap_percent = min_gap_percent

    @property
    def name(self) -> str:
        return "fair_value_gap"

    @property
    def min_candles_required(self) -> int:
        return 3

    @property
    def gap_column(self) -> str:
        return "fair_value_gap"

    @property
    def top_column(self) -> str:
        return "fvg_top"

    @property
    def bottom_column(self) -> str:
        return "fvg_bottom"

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        n = len(df)

        high = df["high"].to_numpy()
        low = df["low"].to_numpy()
        close = df["close"].to_numpy()

        gap = np.full(n, _NONE_LABEL, dtype=object)
        top = np.full(n, np.nan)
        bottom = np.full(n, np.nan)

        for i in range(2, n):
            first_high, first_low = high[i - 2], low[i - 2]
            third_high, third_low = high[i], low[i]
            reference_price = close[i - 1] if close[i - 1] != 0 else 1.0

            if first_high < third_low:
                gap_size_pct = (third_low - first_high) / reference_price * 100.0
                if gap_size_pct >= self._min_gap_percent:
                    gap[i - 1] = _BULLISH
                    bottom[i - 1] = first_high
                    top[i - 1] = third_low
            elif first_low > third_high:
                gap_size_pct = (first_low - third_high) / reference_price * 100.0
                if gap_size_pct >= self._min_gap_percent:
                    gap[i - 1] = _BEARISH
                    top[i - 1] = first_low
                    bottom[i - 1] = third_high

        result[self.gap_column] = gap
        result[self.top_column] = top
        result[self.bottom_column] = bottom
        return result
