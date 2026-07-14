"""
Order block detection.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.smc.base_smc_detector import SMCDetector
from src.utils.indicators import average_true_range

_NONE_LABEL = ""
_BULLISH = "bullish"
_BEARISH = "bearish"


class OrderBlockDetector(SMCDetector):
    """Detects order blocks: the last opposite-direction candle immediately
    preceding a strong "displacement" move.

    A bearish (down-close) candle immediately followed by a bullish
    displacement move (a subsequent candle's range and directional close
    exceeding `displacement_atr_multiple` times the local ATR) marks a
    bullish order block at that bearish candle's range — institutional
    buying is presumed to have originated there. The mirror case (a
    bullish candle followed by a bearish displacement) marks a bearish
    order block.

    Output columns:
        order_block: "bullish", "bearish", or "" — anchored on the
            origin candle (the one *before* the displacement move).
        order_block_top / order_block_low: the origin candle's high/low,
            populated only on rows where `order_block` is non-empty.
    """

    def __init__(self, atr_period: int = 14, displacement_atr_multiple: float = 1.5) -> None:
        if atr_period < 1:
            raise ValueError("atr_period must be >= 1.")
        if displacement_atr_multiple <= 0:
            raise ValueError("displacement_atr_multiple must be > 0.")
        self._atr_period = atr_period
        self._displacement_atr_multiple = displacement_atr_multiple

    @property
    def name(self) -> str:
        return "order_block"

    @property
    def min_candles_required(self) -> int:
        return self._atr_period + 2

    @property
    def order_block_column(self) -> str:
        return "order_block"

    @property
    def top_column(self) -> str:
        return "order_block_top"

    @property
    def bottom_column(self) -> str:
        return "order_block_bottom"

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        n = len(df)

        open_ = df["open"].to_numpy()
        high = df["high"].to_numpy()
        low = df["low"].to_numpy()
        close = df["close"].to_numpy()
        atr = average_true_range(high, low, close, self._atr_period).to_numpy()

        order_block = np.full(n, _NONE_LABEL, dtype=object)
        top = np.full(n, np.nan)
        bottom = np.full(n, np.nan)

        for i in range(self._atr_period + 1, n):
            origin = i - 1
            if np.isnan(atr[origin]):
                continue

            displacement_range = high[i] - low[i]
            is_displacement_candle = displacement_range >= self._displacement_atr_multiple * atr[origin]
            if not is_displacement_candle:
                continue

            origin_is_bearish = close[origin] < open_[origin]
            origin_is_bullish = close[origin] > open_[origin]
            move_is_bullish = close[i] > open_[i]
            move_is_bearish = close[i] < open_[i]

            if origin_is_bearish and move_is_bullish:
                order_block[origin] = _BULLISH
                top[origin] = high[origin]
                bottom[origin] = low[origin]
            elif origin_is_bullish and move_is_bearish:
                order_block[origin] = _BEARISH
                top[origin] = high[origin]
                bottom[origin] = low[origin]

        result[self.order_block_column] = order_block
        result[self.top_column] = top
        result[self.bottom_column] = bottom
        return result
