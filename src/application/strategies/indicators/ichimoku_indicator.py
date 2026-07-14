"""
ichimoku indicator implementation (pandas DataFrame in/out).
"""

from __future__ import annotations

import pandas as pd

from src.application.strategies.indicators.base_indicator import Indicator
from src.utils.indicators import highest, lowest


class IchimokuIndicator(Indicator):
    """Ichimoku Kinko Hyo cloud system: conversion line (tenkan-sen), base
    line (kijun-sen), leading spans A/B (senkou span, shifted forward by
    `displacement` bars to form the cloud), and the lagging span (chikou).

    Leading spans are shifted forward and the lagging span is shifted
    backward, so the last `displacement` rows of the leading-span columns,
    and the first `displacement` rows of the lagging-span column, are NaN by
    construction — this mirrors the standard Ichimoku definition rather than
    being a calculation defect.
    """

    def __init__(
        self,
        conversion_period: int = 9,
        base_period: int = 26,
        leading_span_b_period: int = 52,
        displacement: int = 26,
    ) -> None:
        if min(conversion_period, base_period, leading_span_b_period, displacement) < 1:
            raise ValueError("All Ichimoku periods must be >= 1.")
        self._conversion_period = conversion_period
        self._base_period = base_period
        self._leading_span_b_period = leading_span_b_period
        self._displacement = displacement

    @property
    def name(self) -> str:
        return "ichimoku"

    @property
    def min_periods_required(self) -> int:
        return self._leading_span_b_period + self._displacement

    @property
    def conversion_column(self) -> str:
        return f"{self.name}_conversion"

    @property
    def base_column(self) -> str:
        return f"{self.name}_base"

    @property
    def leading_span_a_column(self) -> str:
        return f"{self.name}_span_a"

    @property
    def leading_span_b_column(self) -> str:
        return f"{self.name}_span_b"

    @property
    def lagging_span_column(self) -> str:
        return f"{self.name}_lagging"

    def _midline(self, high: pd.Series, low: pd.Series, period: int) -> pd.Series:
        return (highest(high.to_numpy(), period) + lowest(low.to_numpy(), period)) / 2.0

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        self._validate_input(df)
        result = df.copy()

        high, low, close = df["high"], df["low"], df["close"]

        conversion = self._midline(high, low, self._conversion_period)
        base = self._midline(high, low, self._base_period)
        span_a = ((conversion + base) / 2.0).shift(self._displacement)
        span_b = self._midline(high, low, self._leading_span_b_period).shift(self._displacement)
        lagging = close.shift(-self._displacement)

        result[self.conversion_column] = conversion.to_numpy()
        result[self.base_column] = base.to_numpy()
        result[self.leading_span_a_column] = span_a.to_numpy()
        result[self.leading_span_b_column] = span_b.to_numpy()
        result[self.lagging_span_column] = lagging.to_numpy()
        return result
