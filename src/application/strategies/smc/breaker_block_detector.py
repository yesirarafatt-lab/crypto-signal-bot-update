"""
Breaker block detection.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.smc.base_smc_detector import SMCDetector
from src.application.strategies.smc.order_block_detector import OrderBlockDetector

_NONE_LABEL = ""
_BULLISH = "bullish"
_BEARISH = "bearish"


class BreakerBlockDetector(SMCDetector):
    """Detects breaker blocks: an order block that is fully violated (price
    closes beyond its far boundary) is reclassified as a breaker — the
    zone's polarity flips and it is expected to act as support/resistance
    in the *opposite* direction from the original order block.

    A bullish order block that gets closed below (invalidated) becomes a
    bearish breaker block; a bearish order block that gets closed above
    becomes a bullish breaker block. Each order block is tracked until it
    is either broken (flagged as a breaker) or the data ends.

    Output columns:
        breaker_block: "bullish", "bearish", or "" — anchored on the same
            origin candle as the order block it was derived from.
        breaker_top / breaker_bottom: the breaker zone's bounds, populated
            only on rows where `breaker_block` is non-empty.
    """

    def __init__(self, order_block_detector: OrderBlockDetector | None = None) -> None:
        self._order_block_detector = order_block_detector or OrderBlockDetector()

    @property
    def name(self) -> str:
        return "breaker_block"

    @property
    def min_candles_required(self) -> int:
        return self._order_block_detector.min_candles_required

    @property
    def breaker_column(self) -> str:
        return "breaker_block"

    @property
    def top_column(self) -> str:
        return "breaker_top"

    @property
    def bottom_column(self) -> str:
        return "breaker_bottom"

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        n = len(df)

        order_blocks = self._order_block_detector.detect(df)
        ob = order_blocks[self._order_block_detector.order_block_column].to_numpy()
        ob_top = order_blocks[self._order_block_detector.top_column].to_numpy()
        ob_bottom = order_blocks[self._order_block_detector.bottom_column].to_numpy()
        close = df["close"].to_numpy()

        breaker = np.full(n, _NONE_LABEL, dtype=object)
        top = np.full(n, np.nan)
        bottom = np.full(n, np.nan)

        # (origin_idx, direction, top, bottom) for order blocks not yet broken.
        pending: list[tuple[int, str, float, float]] = []

        for i in range(n):
            if ob[i] in (_BULLISH, _BEARISH):
                pending.append((i, str(ob[i]), float(ob_top[i]), float(ob_bottom[i])))

            still_pending: list[tuple[int, str, float, float]] = []
            for origin_idx, direction, ob_t, ob_b in pending:
                if origin_idx == i:
                    # The origin candle itself cannot break its own block.
                    still_pending.append((origin_idx, direction, ob_t, ob_b))
                    continue
                if direction == _BULLISH and close[i] < ob_b:
                    breaker[origin_idx] = _BEARISH
                    top[origin_idx] = ob_t
                    bottom[origin_idx] = ob_b
                elif direction == _BEARISH and close[i] > ob_t:
                    breaker[origin_idx] = _BULLISH
                    top[origin_idx] = ob_t
                    bottom[origin_idx] = ob_b
                else:
                    still_pending.append((origin_idx, direction, ob_t, ob_b))
            pending = still_pending

        result[self.breaker_column] = breaker
        result[self.top_column] = top
        result[self.bottom_column] = bottom
        return result
