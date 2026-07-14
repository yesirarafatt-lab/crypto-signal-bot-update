"""
Institutional/anomaly candle detection.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.smc.base_smc_detector import SMCDetector
from src.utils.indicators import average_true_range

_NONE_LABEL = ""
_BULLISH = "bullish"
_BEARISH = "bearish"


class InstitutionalCandleDetector(SMCDetector):
    """Detects anomalous "institutional" candles: candles whose range and
    trading volume both substantially exceed their recent local averages, a
    footprint commonly associated with large (institutional) order flow
    entering the market.

    Unlike `DisplacementDetector` (which looks at range/body alone), this
    detector requires a volume anomaly *in addition to* a range anomaly, so
    it is more selective and does not require the candle to close with a
    strong directional body.

    Output columns:
        institutional_candle: "bullish", "bearish", or "" per row.
        volume_multiple: the candle's volume as a multiple of its rolling
            average, populated only on flagged rows.
    """

    def __init__(
        self,
        lookback: int = 20,
        volume_multiple: float = 2.0,
        range_atr_multiple: float = 1.2,
        atr_period: int = 14,
    ) -> None:
        if lookback < 1:
            raise ValueError("lookback must be >= 1.")
        if volume_multiple <= 0:
            raise ValueError("volume_multiple must be > 0.")
        if range_atr_multiple <= 0:
            raise ValueError("range_atr_multiple must be > 0.")
        if atr_period < 1:
            raise ValueError("atr_period must be >= 1.")
        self._lookback = lookback
        self._volume_multiple = volume_multiple
        self._range_atr_multiple = range_atr_multiple
        self._atr_period = atr_period

    @property
    def name(self) -> str:
        return "institutional_candle"

    @property
    def min_candles_required(self) -> int:
        return max(self._lookback, self._atr_period) + 1

    @property
    def candle_column(self) -> str:
        return "institutional_candle"

    @property
    def volume_multiple_column(self) -> str:
        return "volume_multiple"

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        n = len(df)

        open_ = df["open"].to_numpy()
        high = df["high"].to_numpy()
        low = df["low"].to_numpy()
        close = df["close"].to_numpy()
        volume = df["volume"].to_numpy()
        atr = average_true_range(high, low, close, self._atr_period).to_numpy()
        avg_volume = (
            pd.Series(volume)
            .rolling(window=self._lookback, min_periods=self._lookback)
            .mean()
            .to_numpy()
        )

        flag = np.full(n, _NONE_LABEL, dtype=object)
        vol_multiple = np.full(n, np.nan)

        start = max(self._lookback, self._atr_period)
        for i in range(start, n):
            if np.isnan(atr[i]) or atr[i] == 0 or np.isnan(avg_volume[i]) or avg_volume[i] == 0:
                continue
            candle_range = high[i] - low[i]
            is_range_anomaly = candle_range >= self._range_atr_multiple * atr[i]
            multiple = volume[i] / avg_volume[i]
            is_volume_anomaly = multiple >= self._volume_multiple

            if is_range_anomaly and is_volume_anomaly:
                flag[i] = _BULLISH if close[i] > open_[i] else _BEARISH
                vol_multiple[i] = multiple

        result[self.candle_column] = flag
        result[self.volume_multiple_column] = vol_multiple
        return result
