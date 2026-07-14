"""
Facade: runs the configured indicator set and merges results.
"""

from __future__ import annotations

from typing import Sequence

import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator
from src.core.domain.entities.candle import Candle


def candles_to_dataframe(candles: Sequence[Candle]) -> pd.DataFrame:
    """Convert an oldest-first sequence of `Candle` entities into the OHLCV
    DataFrame shape every `Indicator` expects."""
    if not candles:
        raise ValueError("candles must not be empty.")
    return pd.DataFrame(
        {
            "timestamp": [c.timestamp for c in candles],
            "open": [c.open for c in candles],
            "high": [c.high for c in candles],
            "low": [c.low for c in candles],
            "close": [c.close for c in candles],
            "volume": [c.volume for c in candles],
        }
    )


class IndicatorEngine:
    """Runs a configured set of `Indicator` instances over shared OHLCV data
    and merges their output columns into a single DataFrame.

    Each indicator receives the *original* input DataFrame (not the
    progressively-merged one), so indicators never see each other's output
    columns and remain independent/order-insensitive; this engine's only job
    is to fan the input out and stitch the outputs back together.
    """

    def __init__(self, indicators: Sequence[Indicator]) -> None:
        if not indicators:
            raise ValueError("IndicatorEngine requires at least one indicator.")
        names = [indicator.name for indicator in indicators]
        if len(names) != len(set(names)):
            raise ValueError(f"Indicator names must be unique, got duplicates in: {names}.")
        self._indicators = list(indicators)

    @property
    def indicators(self) -> Sequence[Indicator]:
        return tuple(self._indicators)

    @property
    def min_periods_required(self) -> int:
        """The minimum row count needed for every configured indicator to
        produce a non-NaN result on its most recent row."""
        return max(indicator.min_periods_required for indicator in self._indicators)

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        """Run every configured indicator over `df` and return the base
        OHLCV columns plus every indicator's output columns merged in.

        Raises:
            ValueError: if `df` has fewer rows than `min_periods_required`.
        """
        if len(df) < self.min_periods_required:
            raise ValueError(
                f"IndicatorEngine requires at least {self.min_periods_required} rows, "
                f"got {len(df)}."
            )

        base_columns = list(df.columns)
        merged = df.copy()
        for indicator in self._indicators:
            indicator_output = indicator.calculate(df)
            new_columns = [col for col in indicator_output.columns if col not in base_columns]
            merged[new_columns] = indicator_output[new_columns]
        return merged

    def run_on_candles(self, candles: Sequence[Candle]) -> pd.DataFrame:
        """Convenience wrapper: convert `candles` to a DataFrame and run all
        configured indicators over it."""
        return self.run(candles_to_dataframe(candles))

    def latest(self, df: pd.DataFrame) -> dict[str, float | None]:
        """Run all indicators over `df` and return only the most recent row
        as a plain dict, with NaN values converted to `None`."""
        result = self.run(df)
        last_row = result.iloc[-1]
        return {
            column: (None if pd.isna(value) else float(value))
            for column, value in last_row.items()
            if column not in ("timestamp",)
        }
