"""
rsi indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator
from src.utils.indicators import wilder_smoothing


class RSIIndicator(Indicator):
    """Relative Strength Index, using Wilder's smoothing of average gains/losses."""

    def __init__(self, period: int = 14, source_column: str = "close") -> None:
        if period < 1:
            raise ValueError("period must be >= 1.")
        self._period = period
        self._source_column = source_column

    @property
    def name(self) -> str:
        return f"rsi_{self._period}"

    @property
    def min_periods_required(self) -> int:
        return self._period + 1

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        prices = df[self._source_column].to_numpy()
        delta = np.diff(prices, prepend=prices[0])
        gains = np.where(delta > 0, delta, 0.0)
        losses = np.where(delta < 0, -delta, 0.0)

        avg_gain = wilder_smoothing(gains, self._period)
        avg_loss = wilder_smoothing(losses, self._period)

        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        # Where average loss is exactly zero (all-gain window), RSI saturates at 100.
        rsi = rsi.where(avg_loss != 0, 100.0)
        result[self.name] = rsi.to_numpy()
        return result
