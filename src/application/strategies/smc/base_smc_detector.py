"""
ABC: detect(df) -> df contract for all SMC detectors.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd

_REQUIRED_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "volume")


class SMCDetector(ABC):
    """Contract for a Smart Money Concepts pattern detector computed over
    OHLCV data.

    Mirrors `Indicator`'s `calculate(df) -> df` shape: every detector
    consumes a `pandas.DataFrame` with at least `open`, `high`, `low`,
    `close`, `volume` columns (oldest row first) and returns a **new**
    DataFrame with the detector's own boolean/annotation column(s)
    appended, flagging which candle each detected pattern is anchored to.
    Downstream code (e.g. `SMCEngine` or the confluence analyzers) is
    responsible for turning flagged rows into rich domain entities
    (`OrderBlock`, `FairValueGap`, etc.) when persistence or notification
    requires the full entity shape.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """A unique, human-readable identifier for this detector."""
        raise NotImplementedError

    @property
    @abstractmethod
    def min_candles_required(self) -> int:
        """Minimum number of rows needed for this detector to evaluate the
        most recent candle."""
        raise NotImplementedError

    @abstractmethod
    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        """Detect this pattern over `df` and return a new DataFrame with the
        detector's output column(s) appended.

        Raises:
            ValueError: if `df` is missing required OHLCV columns or has
                fewer than `min_candles_required` rows.
        """
        raise NotImplementedError

    def _validate_input(self, df: pd.DataFrame) -> None:
        missing = [col for col in _REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"DataFrame is missing required OHLCV column(s): {missing}.")
        if len(df) < self.min_candles_required:
            raise ValueError(
                f"'{self.name}' requires at least {self.min_candles_required} rows, "
                f"got {len(df)}."
            )
