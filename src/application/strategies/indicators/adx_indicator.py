"""
adx indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator
from src.utils.indicators import true_range, wilder_smoothing


class ADXIndicator(Indicator):
    """Average Directional Index, plus the +DI/-DI directional indicators,
    measuring trend strength independent of direction."""

    def __init__(self, period: int = 14) -> None:
        if period < 1:
            raise ValueError("period must be >= 1.")
        self._period = period

    @property
    def name(self) -> str:
        return f"adx_{self._period}"

    @property
    def min_periods_required(self) -> int:
        return self._period * 2

    @property
    def plus_di_column(self) -> str:
        return f"plus_di_{self._period}"

    @property
    def minus_di_column(self) -> str:
        return f"minus_di_{self._period}"

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()

        high = df["high"].to_numpy()
        low = df["low"].to_numpy()
        close = df["close"].to_numpy()

        up_move = np.diff(high, prepend=high[0])
        down_move = -np.diff(low, prepend=low[0])

        plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
        minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
        # The first element has no prior bar to compare against.
        plus_dm[0] = 0.0
        minus_dm[0] = 0.0

        tr = true_range(high, low, close).to_numpy()
        smoothed_tr = wilder_smoothing(tr, self._period)
        smoothed_plus_dm = wilder_smoothing(plus_dm, self._period)
        smoothed_minus_dm = wilder_smoothing(minus_dm, self._period)

        plus_di = 100 * (smoothed_plus_dm / smoothed_tr.replace(0, np.nan))
        minus_di = 100 * (smoothed_minus_dm / smoothed_tr.replace(0, np.nan))

        di_sum = (plus_di + minus_di).replace(0, np.nan)
        dx = 100 * (plus_di - minus_di).abs() / di_sum
        adx = wilder_smoothing(dx.to_numpy(), self._period)

        result[self.plus_di_column] = plus_di.to_numpy()
        result[self.minus_di_column] = minus_di.to_numpy()
        result[self.name] = adx.to_numpy()
        return result
