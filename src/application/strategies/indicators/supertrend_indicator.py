"""
supertrend indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator
from src.utils.indicators import average_true_range


class SupertrendIndicator(Indicator):
    """Supertrend: an ATR-based trailing stop/trend-following overlay.

    Produces the supertrend line itself plus a `_direction` column
    (`1` for an uptrend / price above the line, `-1` for a downtrend).
    """

    def __init__(self, period: int = 10, multiplier: float = 3.0) -> None:
        if period < 1:
            raise ValueError("period must be >= 1.")
        if multiplier <= 0:
            raise ValueError("multiplier must be > 0.")
        self._period = period
        self._multiplier = multiplier

    @property
    def name(self) -> str:
        return f"supertrend_{self._period}_{self._multiplier}"

    @property
    def min_periods_required(self) -> int:
        return self._period + 1

    @property
    def direction_column(self) -> str:
        return f"{self.name}_direction"

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()

        high = df["high"].to_numpy()
        low = df["low"].to_numpy()
        close = df["close"].to_numpy()
        n = len(df)

        atr = average_true_range(high, low, close, self._period).to_numpy()
        hl2 = (high + low) / 2.0
        basic_upper = hl2 + self._multiplier * atr
        basic_lower = hl2 - self._multiplier * atr

        final_upper = np.full(n, np.nan)
        final_lower = np.full(n, np.nan)
        supertrend = np.full(n, np.nan)
        direction = np.zeros(n, dtype=int)

        first_valid = self._period
        if first_valid >= n:
            result[self.name] = supertrend
            result[self.direction_column] = direction
            return result

        final_upper[first_valid] = basic_upper[first_valid]
        final_lower[first_valid] = basic_lower[first_valid]
        direction[first_valid] = 1 if close[first_valid] >= final_upper[first_valid] else -1
        supertrend[first_valid] = (
            final_lower[first_valid] if direction[first_valid] == 1 else final_upper[first_valid]
        )

        for i in range(first_valid + 1, n):
            final_upper[i] = (
                basic_upper[i]
                if basic_upper[i] < final_upper[i - 1] or close[i - 1] > final_upper[i - 1]
                else final_upper[i - 1]
            )
            final_lower[i] = (
                basic_lower[i]
                if basic_lower[i] > final_lower[i - 1] or close[i - 1] < final_lower[i - 1]
                else final_lower[i - 1]
            )

            if supertrend[i - 1] == final_upper[i - 1]:
                direction[i] = -1 if close[i] <= final_upper[i] else 1
            else:
                direction[i] = 1 if close[i] >= final_lower[i] else -1

            supertrend[i] = final_lower[i] if direction[i] == 1 else final_upper[i]

        result[self.name] = supertrend
        result[self.direction_column] = direction
        return result
