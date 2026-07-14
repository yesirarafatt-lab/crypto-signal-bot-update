"""
Break of Structure / Change of Character detection.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.application.strategies.smc.base_smc_detector import SMCDetector
from src.application.strategies.smc.swing_structure_analyzer import SwingStructureAnalyzer

_NONE_LABEL = ""
_BOS_BULLISH = "bos_bullish"
_BOS_BEARISH = "bos_bearish"
_CHOCH_BULLISH = "choch_bullish"
_CHOCH_BEARISH = "choch_bearish"


class BOSChoCHDetector(SMCDetector):
    """Detects Break of Structure (trend continuation) and Change of
    Character (trend reversal) events from confirmed swing points.

    Trend state is tracked internally as the sequence progresses:
    - In an uptrend, a close beyond the last swing high is a bullish BOS
      (continuation); a close beyond the last swing low is a bearish CHoCH
      (reversal, flips internal trend state to bearish).
    - In a downtrend, a close beyond the last swing low is a bearish BOS; a
      close beyond the last swing high is a bullish CHoCH (flips to bullish).
    - Before any trend is established, the first structural break simply
      sets the initial trend without being labeled BOS or CHoCH.

    Output column:
        structure_break: one of "bos_bullish", "bos_bearish",
            "choch_bullish", "choch_bearish", or "" for each row.
    """

    def __init__(self, swing_lookback: int = 5) -> None:
        self._swing_analyzer = SwingStructureAnalyzer(lookback=swing_lookback)

    @property
    def name(self) -> str:
        return "bos_choch"

    @property
    def min_candles_required(self) -> int:
        return self._swing_analyzer.min_candles_required

    @property
    def structure_break_column(self) -> str:
        return "structure_break"

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()
        n = len(df)

        swings = self._swing_analyzer.detect(df)
        swing_point = swings[self._swing_analyzer.swing_point_column].to_numpy()
        close = df["close"].to_numpy()

        structure_break = np.full(n, _NONE_LABEL, dtype=object)

        last_swing_high: float | None = None
        last_swing_low: float | None = None
        trend: str | None = None  # "bullish" | "bearish" | None (undetermined)

        for i in range(n):
            if swing_point[i] == "swing_high":
                last_swing_high = df["high"].iat[i]
            elif swing_point[i] == "swing_low":
                last_swing_low = df["low"].iat[i]

            if last_swing_high is not None and close[i] > last_swing_high:
                if trend is None:
                    trend = "bullish"
                elif trend == "bullish":
                    structure_break[i] = _BOS_BULLISH
                else:
                    structure_break[i] = _CHOCH_BULLISH
                    trend = "bullish"
                last_swing_high = None
            elif last_swing_low is not None and close[i] < last_swing_low:
                if trend is None:
                    trend = "bearish"
                elif trend == "bearish":
                    structure_break[i] = _BOS_BEARISH
                else:
                    structure_break[i] = _CHOCH_BEARISH
                    trend = "bearish"
                last_swing_low = None

        result[self.structure_break_column] = structure_break
        return result
