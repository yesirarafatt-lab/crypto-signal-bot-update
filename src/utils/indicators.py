"""
Shared low-level TA math helpers (rolling mean, true range, Wilder smoothing).

These are pure numeric functions operating on plain float sequences /
`pandas.Series`, kept independent of the domain layer so both the
`application/strategies/indicators` implementations and the SMC detectors can
reuse them without coupling to `Candle` entities.
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd


def _require_min_length(values: Sequence[float], minimum: int, name: str) -> None:
    if len(values) < minimum:
        raise ValueError(f"{name} requires at least {minimum} values, got {len(values)}.")


def to_series(values: Sequence[float]) -> pd.Series:
    """Convert a plain float sequence into a float64 pandas Series."""
    return pd.Series(values, dtype="float64")


def sma(values: Sequence[float], period: int) -> pd.Series:
    """Simple moving average over `period` observations."""
    if period < 1:
        raise ValueError("period must be >= 1.")
    return to_series(values).rolling(window=period, min_periods=period).mean()


def ema(values: Sequence[float], period: int) -> pd.Series:
    """Exponential moving average over `period` observations (standard alpha = 2/(period+1))."""
    if period < 1:
        raise ValueError("period must be >= 1.")
    return to_series(values).ewm(span=period, adjust=False, min_periods=period).mean()


def wilder_smoothing(values: Sequence[float], period: int) -> pd.Series:
    """Wilder's smoothing (used by RSI, ATR, ADX): equivalent to an EMA with
    alpha = 1/period rather than the standard 2/(period+1)."""
    if period < 1:
        raise ValueError("period must be >= 1.")
    return to_series(values).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def true_range(high: Sequence[float], low: Sequence[float], close: Sequence[float]) -> pd.Series:
    """True range: max(high-low, |high-prev_close|, |low-prev_close|)."""
    if not (len(high) == len(low) == len(close)):
        raise ValueError("high, low, and close must have the same length.")
    high_s, low_s, close_s = to_series(high), to_series(low), to_series(close)
    prev_close = close_s.shift(1)
    ranges = pd.concat(
        [
            high_s - low_s,
            (high_s - prev_close).abs(),
            (low_s - prev_close).abs(),
        ],
        axis=1,
    )
    return ranges.max(axis=1)


def average_true_range(
    high: Sequence[float], low: Sequence[float], close: Sequence[float], period: int = 14
) -> pd.Series:
    """Wilder-smoothed Average True Range over `period` observations."""
    tr = true_range(high, low, close)
    return wilder_smoothing(tr.to_numpy(), period)


def rolling_std(values: Sequence[float], period: int) -> pd.Series:
    """Rolling (population-style, ddof=0) standard deviation over `period` observations."""
    if period < 1:
        raise ValueError("period must be >= 1.")
    return to_series(values).rolling(window=period, min_periods=period).std(ddof=0)


def highest(values: Sequence[float], period: int) -> pd.Series:
    """Rolling maximum over `period` observations."""
    if period < 1:
        raise ValueError("period must be >= 1.")
    return to_series(values).rolling(window=period, min_periods=period).max()


def lowest(values: Sequence[float], period: int) -> pd.Series:
    """Rolling minimum over `period` observations."""
    if period < 1:
        raise ValueError("period must be >= 1.")
    return to_series(values).rolling(window=period, min_periods=period).min()


def rate_of_change(values: Sequence[float], period: int = 1) -> pd.Series:
    """Percentage rate of change relative to `period` observations ago."""
    if period < 1:
        raise ValueError("period must be >= 1.")
    series = to_series(values)
    return (series - series.shift(period)) / series.shift(period) * 100.0


def crossed_above(fast: Sequence[float], slow: Sequence[float]) -> pd.Series:
    """Boolean series, True at indices where `fast` crosses from at/below to above `slow`."""
    if len(fast) != len(slow):
        raise ValueError("fast and slow must have the same length.")
    fast_s, slow_s = to_series(fast), to_series(slow)
    return (fast_s > slow_s) & (fast_s.shift(1) <= slow_s.shift(1))


def crossed_below(fast: Sequence[float], slow: Sequence[float]) -> pd.Series:
    """Boolean series, True at indices where `fast` crosses from at/above to below `slow`."""
    if len(fast) != len(slow):
        raise ValueError("fast and slow must have the same length.")
    fast_s, slow_s = to_series(fast), to_series(slow)
    return (fast_s < slow_s) & (fast_s.shift(1) >= slow_s.shift(1))


def normalize(values: Sequence[float], *, low: float = 0.0, high: float = 100.0) -> pd.Series:
    """Min-max normalize `values` into the [low, high] range.

    Returns a series of `(low + high) / 2` everywhere when all inputs are
    identical (zero variance), to avoid a divide-by-zero.
    """
    series = to_series(values)
    span = series.max() - series.min()
    if span == 0 or np.isnan(span):
        midpoint = (low + high) / 2.0
        return pd.Series(midpoint, index=series.index)
    return low + (series - series.min()) * (high - low) / span


def last_valid(series: pd.Series) -> float:
    """Return the last non-NaN value of `series`.

    Raises:
        ValueError: if `series` contains no valid (non-NaN) values.
    """
    valid = series.dropna()
    if valid.empty:
        raise ValueError("Series contains no valid (non-NaN) values.")
    return float(valid.iloc[-1])
