"""
Intermediate analyzer output bundle before final Signal is built.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from src.core.domain.entities.fair_value_gap import FairValueGap
from src.core.domain.entities.indicator_result import IndicatorResult
from src.core.domain.entities.liquidity_zone import LiquidityZone
from src.core.domain.entities.order_block import OrderBlock
from src.core.domain.entities.structure_break import StructureBreak
from src.core.domain.value_objects.confidence_score import ConfidenceScore
from src.core.domain.value_objects.confluence_score_breakdown import ConfluenceScoreBreakdown
from src.core.domain.value_objects.risk_score import RiskScore
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe
from src.core.domain.value_objects.trade_decision import TradeDecision


@dataclass(slots=True)
class SignalAnalysisDTO:
    """The combined verdict of every analyzer/strategy layer for one
    symbol/timeframe, produced by `AISignalEngine` before risk management
    and entry/exit calculation turn it into a final `Signal`.

    Carries both the aggregated directional/confidence verdict and the raw
    supporting evidence (indicator results, SMC structures) so that
    downstream reasoning generation can explain *why* a decision was made.
    """

    symbol: Symbol
    timeframe: Timeframe
    direction: TradeDecision
    confidence: ConfidenceScore
    analyzed_at: datetime
    indicator_results: list[IndicatorResult] = field(default_factory=list)
    order_blocks: list[OrderBlock] = field(default_factory=list)
    fair_value_gaps: list[FairValueGap] = field(default_factory=list)
    liquidity_zones: list[LiquidityZone] = field(default_factory=list)
    structure_breaks: list[StructureBreak] = field(default_factory=list)
    reasoning_fragments: list[str] = field(default_factory=list)
    score_breakdown: ConfluenceScoreBreakdown | None = None
    market_regime: str | None = None
    risk_score: RiskScore | None = None
    # trend_direction is one of "bullish" / "bearish" / "ranging" — TrendAnalyzer's
    # read of market structure, distinct from `direction` (the final trade
    # decision), since the two can differ (e.g. an SMC/indicator-driven signal
    # firing while the trend analyzer itself reads the market as ranging).
    trend_direction: str | None = None
    # htf_bias is one of "aligned" / "conflicting" / "unavailable" — whether the
    # higher-timeframe trend confirmed the lower-timeframe bias.
    htf_bias: str | None = None

    @property
    def is_actionable(self) -> bool:
        """True if this analysis produced a BUY/SELL verdict rather than NO_TRADE."""
        return self.direction.is_actionable

    @property
    def agreeing_indicator_count(self) -> int:
        """The number of indicator results whose direction matches the final verdict."""
        return sum(1 for result in self.indicator_results if result.direction == self.direction)

    @property
    def total_indicator_count(self) -> int:
        """The total number of indicator/strategy results considered."""
        return len(self.indicator_results)

    def compile_reasoning(self) -> str:
        """Join the accumulated reasoning fragments into a single human-readable
        explanation, in the order analyzers contributed them."""
        return " ".join(fragment.strip() for fragment in self.reasoning_fragments if fragment.strip())
