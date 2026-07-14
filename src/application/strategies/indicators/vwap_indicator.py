"""
vwap indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator


class VWAPIndicator(Indicator):
    """Volume-Weighted Average Price.

    When `session_column` is provided, VWAP resets at the start of each
    session group (e.g. a UTC calendar day derived from candle timestamps);
    otherwise it accumulates across the entire input DataFrame, which is
    appropriate for intraday-only inputs already pre-sliced by the caller.
    """

    def __init__(self, session_column: str | None = None) -> None:
        self._session_column = session_column

    @property
    def name(self) -> str:
        return "vwap"

    @property
    def min_periods_required(self) -> int:
        return 1

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()

        typical_price = (df["high"] + df["low"] + df["close"]) / 3.0
        price_volume = typical_price * df["volume"]

        if self._session_column is not None and self._session_column in df.columns:
            grouped_pv = price_volume.groupby(df[self._session_column]).cumsum()
            grouped_vol = df["volume"].groupby(df[self._session_column]).cumsum()
            vwap = grouped_pv / grouped_vol.replace(0, pd.NA)
        else:
            cumulative_pv = price_volume.cumsum()
            cumulative_vol = df["volume"].cumsum()
            vwap = cumulative_pv / cumulative_vol.replace(0, pd.NA)

        result[self.name] = vwap.astype("float64")
        return result
