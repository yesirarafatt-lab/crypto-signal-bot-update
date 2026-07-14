"""
macd indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator
from src.utils.indicators import ema


class MACDIndicator(Indicator):
    """Moving Average Convergence Divergence: macd line, signal line, and histogram."""

    def __init__(
        self,
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9,
        source_column: str = "close",
    ) -> None:
        if fast_period < 1 or slow_period < 1 or signal_period < 1:
            raise ValueError("fast_period, slow_period, and signal_period must all be >= 1.")
        if fast_period >= slow_period:
            raise ValueError("fast_period must be smaller than slow_period.")
        self._fast_period = fast_period
        self._slow_period = slow_period
        self._signal_period = signal_period
        self._source_column = source_column

    @property
    def name(self) -> str:
        return f"macd_{self._fast_period}_{self._slow_period}_{self._signal_period}"

    @property
    def min_periods_required(self) -> int:
        return self._slow_period + self._signal_period

    @property
    def line_column(self) -> str:
        return f"{self.name}_line"

    @property
    def signal_column(self) -> str:
        return f"{self.name}_signal"

    @property
    def histogram_column(self) -> str:
        return f"{self.name}_hist"

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        source = df[self._source_column].to_numpy()

        fast_ema = ema(source, self._fast_period)
        slow_ema = ema(source, self._slow_period)
        macd_line = fast_ema - slow_ema
        signal_line = ema(macd_line.to_numpy(), self._signal_period)
        histogram = macd_line - signal_line

        result[self.line_column] = macd_line.to_numpy()
        result[self.signal_column] = signal_line.to_numpy()
        result[self.histogram_column] = histogram.to_numpy()
        return result
