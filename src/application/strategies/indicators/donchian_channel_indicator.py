"""
donchian_channel indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator
from src.utils.indicators import highest, lowest


class DonchianChannelIndicator(Indicator):
    """Donchian Channel: rolling highest-high / lowest-low envelope, with a
    midline halfway between them. Used for breakout detection."""

    def __init__(self, period: int = 20) -> None:
        if period < 1:
            raise ValueError("period must be >= 1.")
        self._period = period

    @property
    def name(self) -> str:
        return f"donchian_{self._period}"

    @property
    def min_periods_required(self) -> int:
        return self._period

    @property
    def upper_column(self) -> str:
        return f"{self.name}_upper"

    @property
    def lower_column(self) -> str:
        return f"{self.name}_lower"

    @property
    def middle_column(self) -> str:
        return f"{self.name}_mid"

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()

        upper = highest(df["high"].to_numpy(), self._period)
        lower = lowest(df["low"].to_numpy(), self._period)
        middle = (upper + lower) / 2.0

        result[self.upper_column] = upper.to_numpy()
        result[self.lower_column] = lower.to_numpy()
        result[self.middle_column] = middle.to_numpy()
        return result
