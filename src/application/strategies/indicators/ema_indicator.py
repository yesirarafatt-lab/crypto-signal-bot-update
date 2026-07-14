"""
ema indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator
from src.utils.indicators import ema


class EMAIndicator(Indicator):
    """Exponential Moving Average, computed on the closing price by default."""

    def __init__(self, period: int = 20, source_column: str = "close") -> None:
        if period < 1:
            raise ValueError("period must be >= 1.")
        self._period = period
        self._source_column = source_column

    @property
    def name(self) -> str:
        return f"ema_{self._period}"

    @property
    def min_periods_required(self) -> int:
        return self._period

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        result[self.name] = ema(df[self._source_column].to_numpy(), self._period).to_numpy()
        return result
