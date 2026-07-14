"""
Liquidity grab detection.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.smc.base_smc_detector import SMCDetector

_NONE_LABEL = ""
_BULLISH = "bullish"
_BEARISH = "bearish"


class LiquidityGrabDetector(SMCDetector):
    """Detects liquidity grabs of equal-highs/equal-lows pools: two or more
    prior highs (or lows) within `equal_tolerance_percent` of one another
    build up a resting-liquidity pool (retail stop-losses/breakout orders
    cluster just beyond the shared level); a subsequent candle that trades
    through the pool and closes back inside it signals that liquidity was
    grabbed before a likely reversal.

    This differs from `LiquiditySweepDetector`, which tests single fractal
    swing points; here the trigger is a *pool* of approximately equal levels
    within the trailing `pool_lookback` candles, mirroring how SMC traders
    identify "equal highs"/"equal lows" liquidity.

    Output columns:
        liquidity_grab: "bullish", "bearish", or "" per row.
        grabbed_level: the average pool price that was grabbed, populated
            only on flagged rows.
    """

    def __init__(
        self,
        pool_lookback: int = 20,
        equal_tolerance_percent: float = 0.1,
        min_pool_size: int = 2,
    ) -> None:
        if pool_lookback < 2:
            raise ValueError("pool_lookback must be >= 2.")
        if equal_tolerance_percent < 0:
            raise ValueError("equal_tolerance_percent must be >= 0.")
        if min_pool_size < 2:
            raise ValueError("min_pool_size must be >= 2.")
        self._pool_lookback = pool_lookback
        self._equal_tolerance_percent = equal_tolerance_percent
        self._min_pool_size = min_pool_size

    @property
    def name(self) -> str:
        return "liquidity_grab"

    @property
    def min_candles_required(self) -> int:
        return self._pool_lookback + 1

    @property
    def grab_column(self) -> str:
        return "liquidity_grab"

    @property
    def grabbed_level_column(self) -> str:
        return "grabbed_level"

    def _find_pool(self, levels: np.ndarray, reference: float) -> list[float]:
        tolerance = abs(reference) * self._equal_tolerance_percent / 100.0
        return [float(level) for level in levels if abs(level - reference) <= tolerance]

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        n = len(df)

        high = df["high"].to_numpy()
        low = df["low"].to_numpy()
        close = df["close"].to_numpy()

        grab = np.full(n, _NONE_LABEL, dtype=object)
        grabbed_level = np.full(n, np.nan)

        for i in range(self._pool_lookback, n):
            window_high = high[i - self._pool_lookback : i]
            window_low = low[i - self._pool_lookback : i]

            high_pool = self._find_pool(window_high, float(window_high.max()))
            if len(high_pool) >= self._min_pool_size:
                pool_level = float(np.mean(high_pool))
                if high[i] > pool_level and close[i] < pool_level:
                    grab[i] = _BEARISH
                    grabbed_level[i] = pool_level
                    continue

            low_pool = self._find_pool(window_low, float(window_low.min()))
            if len(low_pool) >= self._min_pool_size:
                pool_level = float(np.mean(low_pool))
                if low[i] < pool_level and close[i] > pool_level:
                    grab[i] = _BULLISH
                    grabbed_level[i] = pool_level

        result[self.grab_column] = grab
        result[self.grabbed_level_column] = grabbed_level
        return result
