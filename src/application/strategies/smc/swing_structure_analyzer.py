"""
Identifies swing highs/lows (HH/HL/LH/LL) — foundation for all SMC detectors.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.smc.base_smc_detector import SMCDetector

_NONE_LABEL = ""
_SWING_HIGH_LABEL = "swing_high"
_SWING_LOW_LABEL = "swing_low"


class SwingStructureAnalyzer(SMCDetector):
    """Identifies fractal swing highs/lows (a candle whose high/low is the
    most extreme within `lookback` candles on either side) and classifies
    each confirmed swing relative to the prior swing of the same kind as a
    Higher High, Higher Low, Lower High, or Lower Low.

    Because a swing point can only be confirmed once `lookback` candles have
    formed on its right side, the most recent `lookback` rows are never
    flagged as swings — this is an inherent confirmation lag, not a defect.

    Output columns:
        swing_point: "swing_high", "swing_low", or "" for each row.
        structure_point_type: one of `StructurePointType` values, or "",
            populated only on rows where `swing_point` is non-empty and a
            prior swing of the same kind exists to compare against.
    """

    def __init__(self, lookback: int = 5) -> None:
        if lookback < 1:
            raise ValueError("lookback must be >= 1.")
        self._lookback = lookback

    @property
    def name(self) -> str:
        return f"swing_structure_{self._lookback}"

    @property
    def min_candles_required(self) -> int:
        return self._lookback * 2 + 1

    @property
    def swing_point_column(self) -> str:
        return "swing_point"

    @property
    def structure_point_type_column(self) -> str:
        return "structure_point_type"

    def _is_fractal_high(self, high: np.ndarray, i: int) -> bool:
        window = high[i - self._lookback : i + self._lookback + 1]
        return bool(high[i] == window.max() and (window == window.max()).sum() == 1)

    def _is_fractal_low(self, low: np.ndarray, i: int) -> bool:
        window = low[i - self._lookback : i + self._lookback + 1]
        return bool(low[i] == window.min() and (window == window.min()).sum() == 1)

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        n = len(df)

        high = df["high"].to_numpy()
        low = df["low"].to_numpy()

        swing_point = np.full(n, _NONE_LABEL, dtype=object)
        structure_point_type = np.full(n, _NONE_LABEL, dtype=object)

        last_swing_high: float | None = None
        last_swing_low: float | None = None

        for i in range(self._lookback, n - self._lookback):
            if self._is_fractal_high(high, i):
                swing_point[i] = _SWING_HIGH_LABEL
                if last_swing_high is not None:
                    structure_point_type[i] = (
                        "higher_high" if high[i] > last_swing_high else "lower_high"
                    )
                last_swing_high = high[i]
            elif self._is_fractal_low(low, i):
                swing_point[i] = _SWING_LOW_LABEL
                if last_swing_low is not None:
                    structure_point_type[i] = (
                        "higher_low" if low[i] > last_swing_low else "lower_low"
                    )
                last_swing_low = low[i]

        result[self.swing_point_column] = swing_point
        result[self.structure_point_type_column] = structure_point_type
        return result
