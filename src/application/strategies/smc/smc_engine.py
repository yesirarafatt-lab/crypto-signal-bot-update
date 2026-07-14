"""
Facade: runs full SMC detector pipeline in dependency order.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import pandas as pd

from src.application.strategies.smc.bos_choch_detector import BOSChoCHDetector
from src.application.strategies.smc.breaker_block_detector import BreakerBlockDetector
from src.application.strategies.smc.displacement_detector import DisplacementDetector
from src.application.strategies.smc.fair_value_gap_detector import FairValueGapDetector
from src.application.strategies.smc.institutional_candle_detector import (
    InstitutionalCandleDetector,
)
from src.application.strategies.smc.liquidity_grab_detector import LiquidityGrabDetector
from src.application.strategies.smc.liquidity_sweep_detector import LiquiditySweepDetector
from src.application.strategies.smc.order_block_detector import OrderBlockDetector
from src.application.strategies.smc.swing_structure_analyzer import SwingStructureAnalyzer
from src.core.domain.entities.candle import Candle
from src.core.domain.entities.fair_value_gap import FairValueGap
from src.core.domain.entities.liquidity_zone import LiquidityZone, LiquidityZoneType
from src.core.domain.entities.market_structure_point import MarketStructurePoint, StructurePointType
from src.core.domain.entities.order_block import OrderBlock
from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.domain.value_objects.zone_range import ZoneRange

_BULLISH = "bullish"
_BEARISH = "bearish"
_MIN_ZONE_HALF_WIDTH = 1e-8


@dataclass(slots=True)
class SMCAnalysis:
    """The full, enriched output of running every SMC detector over one
    candle history: the annotated DataFrame plus rich domain entities
    extracted from it, ready for persistence, reasoning generation, or the
    `SMCConfluenceStrategy`.
    """

    enriched: pd.DataFrame
    order_blocks: list[OrderBlock] = field(default_factory=list)
    fair_value_gaps: list[FairValueGap] = field(default_factory=list)
    liquidity_zones: list[LiquidityZone] = field(default_factory=list)
    structure_points: list[MarketStructurePoint] = field(default_factory=list)


class SMCEngine:
    """Runs the full Smart Money Concepts detector pipeline over OHLCV data
    in dependency order — swing structure, BOS/CHoCH, order blocks, breaker
    blocks, fair value gaps, displacement, institutional candles, liquidity
    sweeps, liquidity grabs — and extracts the flagged rows into rich
    domain entities.
    """

    def __init__(self, swing_lookback: int = 5, atr_period: int = 14) -> None:
        self._swing_analyzer = SwingStructureAnalyzer(lookback=swing_lookback)
        self._bos_choch = BOSChoCHDetector(swing_lookback=swing_lookback)
        self._order_block = OrderBlockDetector(atr_period=atr_period)
        self._breaker_block = BreakerBlockDetector(order_block_detector=self._order_block)
        self._fair_value_gap = FairValueGapDetector()
        self._displacement = DisplacementDetector(atr_period=atr_period)
        self._institutional_candle = InstitutionalCandleDetector(atr_period=atr_period)
        self._liquidity_sweep = LiquiditySweepDetector(swing_lookback=swing_lookback)
        self._liquidity_grab = LiquidityGrabDetector()

    @property
    def min_candles_required(self) -> int:
        return max(
            self._swing_analyzer.min_candles_required,
            self._bos_choch.min_candles_required,
            self._order_block.min_candles_required,
            self._breaker_block.min_candles_required,
            self._fair_value_gap.min_candles_required,
            self._displacement.min_candles_required,
            self._institutional_candle.min_candles_required,
            self._liquidity_sweep.min_candles_required,
            self._liquidity_grab.min_candles_required,
        )

    @staticmethod
    def _to_dataframe(candles: Sequence[Candle]) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "open": [c.open for c in candles],
                "high": [c.high for c in candles],
                "low": [c.low for c in candles],
                "close": [c.close for c in candles],
                "volume": [c.volume for c in candles],
            }
        )

    def run(self, candles: Sequence[Candle]) -> SMCAnalysis:
        """Run the full detector pipeline over `candles` (oldest first) and
        return the enriched DataFrame plus extracted domain entities.

        Raises:
            ValueError: if fewer than `min_candles_required` candles are given.
        """
        if len(candles) < self.min_candles_required:
            raise ValueError(
                f"SMCEngine requires at least {self.min_candles_required} candles, "
                f"got {len(candles)}."
            )
        df = self._to_dataframe(candles)

        df = self._swing_analyzer.detect(df)
        df = self._bos_choch.detect(df)
        df = self._order_block.detect(df)
        df = self._breaker_block.detect(df)
        df = self._fair_value_gap.detect(df)
        df = self._displacement.detect(df)
        df = self._institutional_candle.detect(df)
        df = self._liquidity_sweep.detect(df)
        df = self._liquidity_grab.detect(df)

        symbol = candles[0].symbol
        timeframe = candles[0].timeframe

        return SMCAnalysis(
            enriched=df,
            order_blocks=self._extract_order_blocks(df, candles, symbol, timeframe),
            fair_value_gaps=self._extract_fair_value_gaps(df, candles, symbol, timeframe),
            liquidity_zones=self._extract_liquidity_zones(df, candles, symbol, timeframe),
            structure_points=self._extract_structure_points(df, candles, symbol, timeframe),
        )

    def _extract_order_blocks(
        self, df: pd.DataFrame, candles: Sequence[Candle], symbol: Symbol, timeframe: Timeframe
    ) -> list[OrderBlock]:
        blocks: list[OrderBlock] = []
        col = self._order_block.order_block_column
        top_col = self._order_block.top_column
        bottom_col = self._order_block.bottom_column
        for i in range(len(df)):
            label = df[col].iat[i]
            if label not in (_BULLISH, _BEARISH):
                continue
            blocks.append(
                OrderBlock(
                    symbol=symbol,
                    timeframe=timeframe,
                    zone=ZoneRange(top=Price(df[top_col].iat[i]), bottom=Price(df[bottom_col].iat[i])),
                    direction=TradeDecision.BUY if label == _BULLISH else TradeDecision.SELL,
                    formed_at=candles[i].timestamp,
                )
            )
        return blocks

    def _extract_fair_value_gaps(
        self, df: pd.DataFrame, candles: Sequence[Candle], symbol: Symbol, timeframe: Timeframe
    ) -> list[FairValueGap]:
        gaps: list[FairValueGap] = []
        col = self._fair_value_gap.gap_column
        top_col = self._fair_value_gap.top_column
        bottom_col = self._fair_value_gap.bottom_column
        for i in range(len(df)):
            label = df[col].iat[i]
            if label not in (_BULLISH, _BEARISH):
                continue
            gaps.append(
                FairValueGap(
                    symbol=symbol,
                    timeframe=timeframe,
                    zone=ZoneRange(top=Price(df[top_col].iat[i]), bottom=Price(df[bottom_col].iat[i])),
                    direction=TradeDecision.BUY if label == _BULLISH else TradeDecision.SELL,
                    formed_at=candles[i].timestamp,
                )
            )
        return gaps

    def _extract_liquidity_zones(
        self, df: pd.DataFrame, candles: Sequence[Candle], symbol: Symbol, timeframe: Timeframe
    ) -> list[LiquidityZone]:
        zones: list[LiquidityZone] = []
        col = self._liquidity_grab.grab_column
        level_col = self._liquidity_grab.grabbed_level_column
        for i in range(len(df)):
            label = df[col].iat[i]
            if label not in (_BULLISH, _BEARISH):
                continue
            level = float(df[level_col].iat[i])
            zone_type = (
                LiquidityZoneType.EQUAL_LOWS if label == _BULLISH else LiquidityZoneType.EQUAL_HIGHS
            )
            # The pool level itself has no width; give it a thin band so it
            # forms a valid (non-degenerate where possible) ZoneRange.
            half_width = max(abs(level) * 0.00025, _MIN_ZONE_HALF_WIDTH)
            zones.append(
                LiquidityZone(
                    symbol=symbol,
                    timeframe=timeframe,
                    zone=ZoneRange(top=Price(level + half_width), bottom=Price(level - half_width)),
                    zone_type=zone_type,
                    formed_at=candles[i].timestamp,
                    swept=True,
                    swept_at=candles[i].timestamp,
                )
            )
        return zones

    def _extract_structure_points(
        self, df: pd.DataFrame, candles: Sequence[Candle], symbol: Symbol, timeframe: Timeframe
    ) -> list[MarketStructurePoint]:
        points: list[MarketStructurePoint] = []
        swing_col = self._swing_analyzer.swing_point_column
        type_col = self._swing_analyzer.structure_point_type_column
        valid_types = {member.value for member in StructurePointType}
        for i in range(len(df)):
            swing = df[swing_col].iat[i]
            if swing not in ("swing_high", "swing_low"):
                continue
            point_type_label = df[type_col].iat[i]
            if point_type_label not in valid_types:
                continue
            price = candles[i].high if swing == "swing_high" else candles[i].low
            points.append(
                MarketStructurePoint(
                    symbol=symbol,
                    timeframe=timeframe,
                    price=Price(price),
                    point_type=StructurePointType(point_type_label),
                    timestamp=candles[i].timestamp,
                )
            )
        return points
