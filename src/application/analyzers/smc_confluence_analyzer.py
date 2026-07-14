"""
Aggregates SMC Engine outputs into a directional score.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from src.application.strategies.smc.smc_engine import SMCEngine
from src.application.strategies.smc_confluence_strategy import SMCConfluenceStrategy
from src.core.domain.entities.candle import Candle
from src.core.domain.value_objects.confidence_score import ConfidenceScore
from src.core.domain.value_objects.trade_decision import TradeDecision

_DEFAULT_LOOKBACK_WINDOW = 10


@dataclass(frozen=True, slots=True)
class SMCConfluenceAnalysisResult:
    """The combined verdict of the full SMC detector pipeline over one
    candle history, in the same result shape used by `TrendAnalyzer` and
    `IndicatorConfluenceAnalyzer` so `AISignalEngine` can combine all three
    uniformly."""

    direction: TradeDecision
    confidence: ConfidenceScore
    fired_signals: Mapping[str, str]
    order_block_count: int
    fair_value_gap_count: int
    liquidity_zone_count: int
    structure_point_count: int


class SMCConfluenceAnalyzer:
    """Runs the full Smart Money Concepts detector pipeline (via `SMCEngine`)
    over candle history and reduces its many structural signals (BOS/CHoCH,
    order blocks, breaker blocks, fair value gaps, displacement,
    institutional candles, liquidity sweeps/grabs) into a single directional
    score, wrapping `SMCConfluenceStrategy` and re-shaping its result into
    the analyzer-layer shape shared by `TrendAnalyzer` and
    `IndicatorConfluenceAnalyzer`.
    """

    def __init__(self, engine: SMCEngine | None = None, lookback_window: int = _DEFAULT_LOOKBACK_WINDOW) -> None:
        shared_engine = engine or SMCEngine()
        self._strategy = SMCConfluenceStrategy(engine=shared_engine, lookback_window=lookback_window)

    @property
    def min_candles_required(self) -> int:
        return self._strategy.min_candles_required

    async def analyze(self, candles: Sequence[Candle]) -> SMCConfluenceAnalysisResult:
        """Run the SMC confluence strategy over `candles` and return the
        result in analyzer-layer shape.

        Raises:
            ValueError: if fewer than `min_candles_required` candles are given.
        """
        result = await self._strategy.evaluate(candles)
        metadata = result.metadata
        return SMCConfluenceAnalysisResult(
            direction=result.direction,
            confidence=result.confidence,
            fired_signals=dict(metadata.get("fired_signals", {})),
            order_block_count=int(metadata.get("order_block_count", 0)),
            fair_value_gap_count=int(metadata.get("fair_value_gap_count", 0)),
            liquidity_zone_count=int(metadata.get("liquidity_zone_count", 0)),
            structure_point_count=int(metadata.get("structure_point_count", 0)),
        )
