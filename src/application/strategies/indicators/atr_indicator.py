"""
atr indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator
from src.utils.indicators import average_true_range


class ATRIndicator(Indicator):
    """Wilder-smoothed Average True Range, a volatility measure used for
    stop-loss sizing and breakout-threshold calculations."""

    def __init__(self, period: int = 14) -> None:
        if period < 1:
            raise ValueError("period must be >= 1.")
        self._period = period

    @property
    def name(self) -> str:
        return f"atr_{self._period}"

    @property
    def min_periods_required(self) -> int:
        return self._period + 1

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        atr = average_true_range(
            df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy(), self._period
        )
        result[self.name] = atr.to_numpy()
        return result
