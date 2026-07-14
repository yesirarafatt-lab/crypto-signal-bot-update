"""
ABC: calculate(df) -> df contract for all indicators.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd

_REQUIRED_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "volume")


class Indicator(ABC):
    """Contract for a stateless technical indicator computed over OHLCV data.

    Every concrete indicator consumes a `pandas.DataFrame` with at least the
    columns `open`, `high`, `low`, `close`, `volume` (oldest row first) and
    returns a **new** DataFrame — the original plus the indicator's own
    output column(s) — so indicators can be chained/composed by
    `IndicatorEngine` without one indicator's output ever mutating another's
    input in place.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """A unique, human-readable identifier for this indicator (e.g. 'rsi_14')."""
        raise NotImplementedError

    @property
    @abstractmethod
    def min_periods_required(self) -> int:
        """Minimum number of rows needed for this indicator to produce a
        non-NaN result on its most recent row."""
        raise NotImplementedError

    @abstractmethod
    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute this indicator over `df` and return a new DataFrame with
        the indicator's output column(s) appended.

        Raises:
            ValueError: if `df` is missing required OHLCV columns or has
                fewer than `min_periods_required` rows.
        """
        raise NotImplementedError

    def _validate_input(self, df: pd.DataFrame) -> None:
        missing = [col for col in _REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"DataFrame is missing required OHLCV column(s): {missing}.")
        if len(df) < self.min_periods_required:
            raise ValueError(
                f"'{self.name}' requires at least {self.min_periods_required} rows, "
                f"got {len(df)}."
            )
