"""
bollinger_bands indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator
from src.utils.indicators import rolling_std, sma


class BollingerBandsIndicator(Indicator):
    """Bollinger Bands: an SMA basis with upper/lower bands at `std_dev`
    standard deviations from the mean."""

    def __init__(self, period: int = 20, std_dev: float = 2.0, source_column: str = "close") -> None:
        if period < 1:
            raise ValueError("period must be >= 1.")
        if std_dev <= 0:
            raise ValueError("std_dev must be > 0.")
        self._period = period
        self._std_dev = std_dev
        self._source_column = source_column

    @property
    def name(self) -> str:
        return f"bb_{self._period}_{self._std_dev}"

    @property
    def min_periods_required(self) -> int:
        return self._period

    @property
    def middle_column(self) -> str:
        return f"{self.name}_mid"

    @property
    def upper_column(self) -> str:
        return f"{self.name}_upper"

    @property
    def lower_column(self) -> str:
        return f"{self.name}_lower"

    @property
    def bandwidth_column(self) -> str:
        return f"{self.name}_bandwidth"

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        source = df[self._source_column].to_numpy()

        middle = sma(source, self._period)
        std = rolling_std(source, self._period)
        upper = middle + self._std_dev * std
        lower = middle - self._std_dev * std
        bandwidth = (upper - lower) / middle

        result[self.middle_column] = middle.to_numpy()
        result[self.upper_column] = upper.to_numpy()
        result[self.lower_column] = lower.to_numpy()
        result[self.bandwidth_column] = bandwidth.to_numpy()
        return result
