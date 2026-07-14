"""
volume_profile indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator


class VolumeProfileIndicator(Indicator):
    """Volume Profile over a trailing lookback window: buckets the price
    range into `num_bins` levels and sums traded volume in each, exposing
    the Point of Control (POC — the price level with the most volume) and a
    value-area band containing `value_area_percent` of total volume.

    Because a volume profile is a distribution over an entire window rather
    than a single running series, POC/value-area columns are recomputed
    per-row over the trailing `lookback` candles and therefore only fill in
    once `lookback` rows are available.
    """

    def __init__(self, lookback: int = 100, num_bins: int = 24, value_area_percent: float = 70.0) -> None:
        if lookback < 2:
            raise ValueError("lookback must be >= 2.")
        if num_bins < 2:
            raise ValueError("num_bins must be >= 2.")
        if not (0 < value_area_percent <= 100):
            raise ValueError("value_area_percent must be within (0, 100].")
        self._lookback = lookback
        self._num_bins = num_bins
        self._value_area_percent = value_area_percent

    @property
    def name(self) -> str:
        return f"volume_profile_{self._lookback}"

    @property
    def min_periods_required(self) -> int:
        return self._lookback

    @property
    def poc_column(self) -> str:
        return f"{self.name}_poc"

    @property
    def value_area_high_column(self) -> str:
        return f"{self.name}_va_high"

    @property
    def value_area_low_column(self) -> str:
        return f"{self.name}_va_low"

    def _profile_for_window(self, window: pd.DataFrame) -> tuple[float, float, float]:
        low, high = window["low"].min(), window["high"].max()
        if high <= low:
            mid = float((high + low) / 2.0)
            return mid, mid, mid

        bin_edges = np.linspace(low, high, self._num_bins + 1)
        bin_volumes = np.zeros(self._num_bins)

        typical_price = ((window["high"] + window["low"] + window["close"]) / 3.0).to_numpy()
        volume = window["volume"].to_numpy()
        bin_indices = np.clip(
            np.digitize(typical_price, bin_edges[1:-1]), 0, self._num_bins - 1
        )
        for idx, vol in zip(bin_indices, volume):
            bin_volumes[idx] += vol

        poc_index = int(np.argmax(bin_volumes))
        poc_price = float((bin_edges[poc_index] + bin_edges[poc_index + 1]) / 2.0)

        total_volume = bin_volumes.sum()
        target_volume = total_volume * (self._value_area_percent / 100.0)
        included = {poc_index}
        accumulated = bin_volumes[poc_index]
        low_idx, high_idx = poc_index, poc_index
        while accumulated < target_volume and (low_idx > 0 or high_idx < self._num_bins - 1):
            expand_down_volume = bin_volumes[low_idx - 1] if low_idx > 0 else -1.0
            expand_up_volume = bin_volumes[high_idx + 1] if high_idx < self._num_bins - 1 else -1.0
            if expand_up_volume >= expand_down_volume:
                high_idx += 1
                accumulated += bin_volumes[high_idx]
                included.add(high_idx)
            else:
                low_idx -= 1
                accumulated += bin_volumes[low_idx]
                included.add(low_idx)

        value_area_low = float(bin_edges[low_idx])
        value_area_high = float(bin_edges[high_idx + 1])
        return poc_price, value_area_high, value_area_low

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        n = len(df)

        poc = np.full(n, np.nan)
        va_high = np.full(n, np.nan)
        va_low = np.full(n, np.nan)

        for i in range(self._lookback - 1, n):
            window = df.iloc[i - self._lookback + 1 : i + 1]
            poc[i], va_high[i], va_low[i] = self._profile_for_window(window)

        result[self.poc_column] = poc
        result[self.value_area_high_column] = va_high
        result[self.value_area_low_column] = va_low
        return result
