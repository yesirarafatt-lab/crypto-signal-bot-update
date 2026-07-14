"""
Core orchestrator: runs analyzers, produces final BUY/SELL/NO_TRADE decision.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Sequence

import pandas as pd

from src.application.analyzers.confluence_weights import ConfluenceWeights
from src.application.analyzers.indicator_confluence_analyzer import (
    IndicatorConfluenceAnalyzer,
    IndicatorConfluenceResult,
)
from src.application.analyzers.market_regime_analyzer import (
    MarketRegime,
    MarketRegimeAnalyzer,
    MarketRegimeResult,
)
from src.application.analyzers.smc_confluence_analyzer import (
    SMCConfluenceAnalysisResult,
    SMCConfluenceAnalyzer,
)
from src.application.analyzers.trend_analyzer import TrendAnalysisResult, TrendAnalyzer
from src.application.dto.market_snapshot_dto import MarketSnapshotDTO
from src.application.dto.signal_analysis_dto import SignalAnalysisDTO
from src.application.services.risk_scoring_service import RiskScoreCalculatorService
from src.application.strategies.indicators.indicator_engine import candles_to_dataframe
from src.application.strategies.indicators.volume_profile_indicator import VolumeProfileIndicator
from src.application.strategies.smc.smc_engine import SMCAnalysis, SMCEngine
from src.core.domain.entities.candle import Candle
from src.core.domain.entities.indicator_result import IndicatorResult
from src.core.domain.entities.market_structure_point import MarketStructurePoint, StructurePointType
from src.core.domain.entities.structure_break import StructureBreak, StructureBreakType
from src.core.domain.value_objects.confidence_score import ConfidenceScore
from src.core.domain.value_objects.confluence_score_breakdown import ConfluenceScoreBreakdown
from src.core.domain.value_objects.trade_decision import TradeDecision

logger = logging.getLogger(__name__)

_DEFAULT_MIN_AGREEMENT_RATIO = 0.5
_DEFAULT_MIN_OVERALL_CONFLUENCE = 55.0
_MOMENTUM_STRATEGY_NAMES = frozenset({"rsi", "macd"})
_VOLUME_PROFILE_LOOKBACK = 100

_HIGH_POINT_TYPES = frozenset({StructurePointType.HIGHER_HIGH, StructurePointType.LOWER_HIGH})
_LOW_POINT_TYPES = frozenset({StructurePointType.HIGHER_LOW, StructurePointType.LOWER_LOW})

_BOS_BULLISH = "bos_bullish"
_BOS_BEARISH = "bos_bearish"
_CHOCH_BULLISH = "choch_bullish"
_CHOCH_BEARISH = "choch_bearish"
_BULLISH_BREAK_LABELS = frozenset({_BOS_BULLISH, _CHOCH_BULLISH})
_BEARISH_BREAK_LABELS = frozenset({_BOS_BEARISH, _CHOCH_BEARISH})
_STRUCTURE_BREAK_COLUMN = "structure_break"


class AISignalEngine:
    """The top-level orchestrator that runs every analyzer layer (trend,
    classic-indicator confluence, SMC confluence) over a `MarketSnapshotDTO`
    and combines their verdicts into a single `SignalAnalysisDTO`.

    This is a third, coarser confluence layer on top of the two the
    sub-analyzers already perform internally: `IndicatorConfluenceAnalyzer`
    combines RSI/MACD/Bollinger/EMA, and `SMCConfluenceAnalyzer` combines
    the SMC detector pipeline, each into their own directional verdict.
    `AISignalEngine` then weighs those two verdicts against the standalone
    `TrendAnalyzer` bias, using the same weighted-vote-with-minimum-
    agreement approach as `IndicatorConfluenceAnalyzer`, so a signal only
    fires when trend, technicals, and market structure sufficiently agree.

    The SMC detector pipeline is run a second time (via a directly owned
    `SMCEngine`, shared with the `SMCConfluenceAnalyzer` instance) purely to
    extract the raw supporting entities (order blocks, fair value gaps,
    liquidity zones, structure breaks) that `SMCConfluenceAnalyzer` itself
    only reduces to counts. Sharing the `SMCEngine` instance keeps detector
    configuration consistent between the two calls; the recomputation cost
    is accepted in exchange for not needing to widen `SMCConfluenceAnalyzer`'s
    return contract.
    """

    def __init__(
        self,
        trend_analyzer: TrendAnalyzer | None = None,
        indicator_confluence_analyzer: IndicatorConfluenceAnalyzer | None = None,
        smc_confluence_analyzer: SMCConfluenceAnalyzer | None = None,
        smc_engine: SMCEngine | None = None,
        market_regime_analyzer: MarketRegimeAnalyzer | None = None,
        volume_profile_indicator: VolumeProfileIndicator | None = None,
        risk_score_calculator: RiskScoreCalculatorService | None = None,
        weights: ConfluenceWeights | None = None,
        trending_weights: ConfluenceWeights | None = None,
        ranging_weights: ConfluenceWeights | None = None,
        min_agreement_ratio: float = _DEFAULT_MIN_AGREEMENT_RATIO,
        min_overall_confluence: float = _DEFAULT_MIN_OVERALL_CONFLUENCE,
    ) -> None:
        if not (0.0 < min_agreement_ratio <= 1.0):
            raise ValueError("min_agreement_ratio must be within (0, 1].")
        if not (0.0 <= min_overall_confluence <= 100.0):
            raise ValueError("min_overall_confluence must be within [0, 100].")

        self._smc_engine = smc_engine or SMCEngine()
        self._trend_analyzer = trend_analyzer or TrendAnalyzer()
        self._indicator_confluence_analyzer = (
            indicator_confluence_analyzer or IndicatorConfluenceAnalyzer()
        )
        self._smc_confluence_analyzer = smc_confluence_analyzer or SMCConfluenceAnalyzer(
            engine=self._smc_engine
        )
        self._market_regime_analyzer = market_regime_analyzer or MarketRegimeAnalyzer()
        self._volume_profile_indicator = volume_profile_indicator or VolumeProfileIndicator(
            lookback=_VOLUME_PROFILE_LOOKBACK
        )
        self._risk_score_calculator = risk_score_calculator or RiskScoreCalculatorService()
        self._weights = weights or ConfluenceWeights.analyzer_defaults()
        self._trending_weights = trending_weights or ConfluenceWeights.trending_analyzer_defaults()
        self._ranging_weights = ranging_weights or ConfluenceWeights.ranging_analyzer_defaults()
        self._min_agreement_ratio = min_agreement_ratio
        self._min_overall_confluence = min_overall_confluence

    @property
    def min_candles_required(self) -> int:
        return max(
            self._trend_analyzer.min_candles_required,
            self._indicator_confluence_analyzer.min_candles_required,
            self._smc_confluence_analyzer.min_candles_required,
            self._market_regime_analyzer.min_candles_required,
        )

    async def analyze(
        self,
        snapshot: MarketSnapshotDTO,
        higher_timeframe_candles: Sequence[Candle] | None = None,
    ) -> SignalAnalysisDTO:
        """Run every analyzer layer over `snapshot.candles` and combine their
        verdicts into a single `SignalAnalysisDTO`.

        Raises:
            ValueError: if `snapshot` has fewer than `min_candles_required` candles.
        """
        candles = snapshot.candles
        if len(candles) < self.min_candles_required:
            raise ValueError(
                f"AISignalEngine requires at least {self.min_candles_required} candles, "
                f"got {len(candles)}."
            )

        regime_result = self._market_regime_analyzer.analyze(candles)
        active_weights = self._weights_for_regime(regime_result.regime)

        trend_result = self._trend_analyzer.analyze(candles, higher_timeframe_candles)
        indicator_result = await self._indicator_confluence_analyzer.analyze(candles)
        smc_result = await self._smc_confluence_analyzer.analyze(candles)
        smc_analysis = self._smc_engine.run(candles)

        direction, confidence = self._combine(
            trend_result, indicator_result, smc_result, active_weights
        )

        score_breakdown = self._build_score_breakdown(
            direction, trend_result, indicator_result, smc_result, candles
        )

        # Signal-quality gate: even if the weighted vote reached an
        # actionable direction, an institutional desk still passes on
        # setups with weak overall confluence breadth (e.g. trend agrees
        # but structure/liquidity/volume don't back it up). This is what
        # makes the platform produce fewer, higher-quality signals rather
        # than firing on any bare-majority vote.
        if direction.is_actionable and score_breakdown.overall_confluence < self._min_overall_confluence:
            logger.info(
                "%s/%s: direction %s reached agreement but overall confluence %.1f < "
                "minimum %.1f; downgrading to NO_TRADE.",
                snapshot.symbol,
                snapshot.timeframe,
                direction.value,
                score_breakdown.overall_confluence,
                self._min_overall_confluence,
            )
            direction = TradeDecision.NO_TRADE
            confidence = ConfidenceScore(0.0)

        risk_score = self._risk_score_calculator.calculate(
            regime_result=regime_result,
            liquidity_score=score_breakdown.liquidity_score,
            htf_aligned=trend_result.htf_aligned,
        )

        analyzed_at = snapshot.snapshot_at if snapshot.snapshot_at.tzinfo else snapshot.snapshot_at.replace(
            tzinfo=timezone.utc
        )

        return SignalAnalysisDTO(
            symbol=snapshot.symbol,
            timeframe=snapshot.timeframe,
            direction=direction,
            confidence=confidence,
            analyzed_at=analyzed_at,
            indicator_results=self._build_indicator_results(
                trend_result, indicator_result, smc_result, snapshot
            ),
            order_blocks=list(smc_analysis.order_blocks),
            fair_value_gaps=list(smc_analysis.fair_value_gaps),
            liquidity_zones=list(smc_analysis.liquidity_zones),
            structure_breaks=self._extract_structure_breaks(smc_analysis, candles),
            reasoning_fragments=self._build_reasoning_fragments(
                direction, trend_result, indicator_result, smc_result, regime_result
            ),
            score_breakdown=score_breakdown,
            market_regime=regime_result.regime.value,
            risk_score=risk_score,
            trend_direction=self._trend_direction_label(trend_result),
            htf_bias=self._htf_bias_label(trend_result),
        )

    @staticmethod
    def _trend_direction_label(trend_result: TrendAnalysisResult) -> str:
        """Map `TrendAnalysisResult` to a "bullish"/"bearish"/"ranging"
        label — the market-structure read, kept distinct from the final
        `TradeDecision` since the two can disagree (e.g. an SMC-driven
        signal firing while the trend analyzer itself reads the market as
        ranging)."""
        if not trend_result.is_trending:
            return "ranging"
        if trend_result.direction is TradeDecision.BUY:
            return "bullish"
        if trend_result.direction is TradeDecision.SELL:
            return "bearish"
        return "ranging"

    @staticmethod
    def _htf_bias_label(trend_result: TrendAnalysisResult) -> str:
        """Map `TrendAnalysisResult.htf_aligned` to an "aligned"/
        "conflicting"/"unavailable" label for display and risk-note
        purposes."""
        if trend_result.htf_aligned is None:
            return "unavailable"
        return "aligned" if trend_result.htf_aligned else "conflicting"

    def _weights_for_regime(self, regime: MarketRegime) -> ConfluenceWeights:
        """Select the analyzer-layer weight profile for the current market
        regime, falling back to the regime-agnostic defaults for whichever
        instance-level override wasn't explicitly customized by the
        caller (so a caller who only overrides `weights` still gets
        sensible trending/ranging behavior)."""
        return self._trending_weights if regime.is_trending else self._ranging_weights

    def _combine(
        self,
        trend_result: TrendAnalysisResult,
        indicator_result: IndicatorConfluenceResult,
        smc_result: SMCConfluenceAnalysisResult,
        weights: ConfluenceWeights | None = None,
    ) -> tuple[TradeDecision, ConfidenceScore]:
        """Combine the three analyzer-layer verdicts into a final direction
        and confidence, using a weighted vote gated by `min_agreement_ratio`
        (mirroring `IndicatorConfluenceAnalyzer`'s combination approach one
        layer up). `weights` defaults to the regime-agnostic table when not
        given (e.g. by direct unit tests of `_combine`)."""
        active_weights = weights or self._weights
        votes = (
            ("trend", trend_result.direction, trend_result.confidence),
            ("indicator_confluence", indicator_result.direction, indicator_result.confidence),
            ("smc_confluence", smc_result.direction, smc_result.confidence),
        )

        buy_weight = 0.0
        sell_weight = 0.0
        total_weight = 0.0

        for name, direction, confidence in votes:
            weight = active_weights.get(name)
            total_weight += weight
            weighted_vote = weight * (confidence.value / 100.0)
            if direction is TradeDecision.BUY:
                buy_weight += weighted_vote
            elif direction is TradeDecision.SELL:
                sell_weight += weighted_vote

        if total_weight <= 0:
            return TradeDecision.NO_TRADE, ConfidenceScore(0.0)

        dominant_weight = max(buy_weight, sell_weight)
        agreement_ratio = dominant_weight / total_weight

        if agreement_ratio < self._min_agreement_ratio or buy_weight == sell_weight:
            return TradeDecision.NO_TRADE, ConfidenceScore(0.0)

        direction = TradeDecision.BUY if buy_weight > sell_weight else TradeDecision.SELL
        confidence_value = min(100.0, agreement_ratio * 100.0)
        return direction, ConfidenceScore(confidence_value)

    def _build_score_breakdown(
        self,
        direction: TradeDecision,
        trend_result: TrendAnalysisResult,
        indicator_result: IndicatorConfluenceResult,
        smc_result: SMCConfluenceAnalysisResult,
        candles: Sequence[Candle],
    ) -> ConfluenceScoreBreakdown:
        """Derive the five explainable 0-100 dimension scores from evidence
        the analyzer layers already produced, plus one dormant-until-now
        indicator (`VolumeProfileIndicator`) newly wired in here for volume
        confirmation. Every score is scaled from real analyzer output —
        never an invented number — per the platform's confidence
        requirements.
        """
        trend_score = trend_result.confidence.value if trend_result.is_trending else 0.0
        structure_score = smc_result.confidence.value
        momentum_score = self._momentum_score(direction, indicator_result)
        liquidity_score = self._liquidity_score(smc_result)
        volume_score = self._volume_score(direction, candles)

        return ConfluenceScoreBreakdown.compute(
            trend_score=trend_score,
            structure_score=structure_score,
            momentum_score=momentum_score,
            liquidity_score=liquidity_score,
            volume_score=volume_score,
        )

    @staticmethod
    def _momentum_score(
        direction: TradeDecision, indicator_result: IndicatorConfluenceResult
    ) -> float:
        """Isolate the momentum-family strategies (RSI, MACD) out of
        `IndicatorConfluenceAnalyzer`'s contributions and score how
        strongly they agree with the final direction, rather than reusing
        the whole indicator-confluence confidence (which also includes
        trend/volatility-family strategies like EMA crossover and
        Bollinger Bands)."""
        if not direction.is_actionable:
            return 0.0
        relevant = [
            contribution
            for name, contribution in indicator_result.contributions.items()
            if name in _MOMENTUM_STRATEGY_NAMES
        ]
        if not relevant:
            return 0.0
        agreeing = [c for c in relevant if c["direction"] == direction.value]
        if not agreeing:
            return 0.0
        avg_confidence = sum(float(c["confidence"]) for c in agreeing) / len(agreeing)
        coverage_ratio = len(agreeing) / len(relevant)
        return avg_confidence * coverage_ratio

    @staticmethod
    def _liquidity_score(smc_result: SMCConfluenceAnalysisResult) -> float:
        """Rank how much liquidity-relevant SMC structure (order blocks,
        liquidity zones) is present near the current setup. Normalized
        against a threshold count rather than an unbounded raw count, since
        more than a handful of active zones doesn't meaningfully add more
        confirmation."""
        _SATURATION_COUNT = 4
        weighted_count = smc_result.liquidity_zone_count + 0.5 * smc_result.order_block_count
        return min(100.0, (weighted_count / _SATURATION_COUNT) * 100.0)

    def _volume_score(self, direction: TradeDecision, candles: Sequence[Candle]) -> float:
        """Score volume confirmation using `VolumeProfileIndicator` (an
        existing indicator that was implemented but never wired into any
        analyzer): a BUY/SELL is best volume-confirmed when the latest
        close sits outside the recent value area in the direction traded
        (i.e. price has moved away from the high-volume consensus zone,
        indicating conviction rather than range-bound noise), and weakest
        when price is sitting inside the value area."""
        if not direction.is_actionable or len(candles) < self._volume_profile_indicator.min_periods_required:
            return 50.0

        df = candles_to_dataframe(candles)
        result = self._volume_profile_indicator.calculate(df)
        va_high = result[self._volume_profile_indicator.value_area_high_column].iloc[-1]
        va_low = result[self._volume_profile_indicator.value_area_low_column].iloc[-1]
        if pd.isna(va_high) or pd.isna(va_low):
            return 50.0

        close = candles[-1].close
        if direction is TradeDecision.BUY:
            if close > va_high:
                return 80.0
            if close < va_low:
                return 20.0
            return 50.0
        if close < va_low:
            return 80.0
        if close > va_high:
            return 20.0
        return 50.0

    @staticmethod
    def _build_indicator_results(
        trend_result: TrendAnalysisResult,
        indicator_result: IndicatorConfluenceResult,
        smc_result: SMCConfluenceAnalysisResult,
        snapshot: MarketSnapshotDTO,
    ) -> list[IndicatorResult]:
        """Flatten every sub-analyzer/strategy verdict (trend, each classic
        indicator strategy, SMC confluence) into a uniform list of
        `IndicatorResult` evidence entries for the `SignalAnalysisDTO`."""
        timestamp = snapshot.snapshot_at
        results: list[IndicatorResult] = [
            IndicatorResult(
                name="trend",
                direction=trend_result.direction,
                confidence=trend_result.confidence,
                timestamp=timestamp,
                metadata=MappingProxyType(
                    {
                        "adx_value": trend_result.adx_value,
                        "is_trending": trend_result.is_trending,
                        "htf_aligned": trend_result.htf_aligned,
                    }
                ),
            )
        ]

        for name, contribution in indicator_result.contributions.items():
            results.append(
                IndicatorResult(
                    name=name,
                    direction=TradeDecision(contribution["direction"]),
                    confidence=ConfidenceScore(float(contribution["confidence"])),
                    timestamp=timestamp,
                    metadata=MappingProxyType({"weight": contribution["weight"]}),
                )
            )

        results.append(
            IndicatorResult(
                name="smc_confluence",
                direction=smc_result.direction,
                confidence=smc_result.confidence,
                timestamp=timestamp,
                metadata=MappingProxyType(dict(smc_result.fired_signals)),
            )
        )
        return results

    @staticmethod
    def _extract_structure_breaks(
        smc_analysis: SMCAnalysis, candles: Sequence[Candle]
    ) -> list[StructureBreak]:
        """Reconstruct `StructureBreak` entities from the enriched SMC
        DataFrame's `structure_break` column, linking each break back to
        the most recent compatible `MarketStructurePoint` it broke through
        (a "high" point for bullish breaks, a "low" point for bearish
        breaks)."""
        df = smc_analysis.enriched
        if _STRUCTURE_BREAK_COLUMN not in df.columns:
            return []

        structure_points = smc_analysis.structure_points
        breaks: list[StructureBreak] = []
        point_cursor = 0

        for i in range(len(df)):
            label = df[_STRUCTURE_BREAK_COLUMN].iat[i]
            if label not in _BULLISH_BREAK_LABELS and label not in _BEARISH_BREAK_LABELS:
                continue

            candle = candles[i]
            is_bullish = label in _BULLISH_BREAK_LABELS
            wanted_types = _HIGH_POINT_TYPES if is_bullish else _LOW_POINT_TYPES

            broken_point: MarketStructurePoint | None = None
            for point in structure_points:
                if point.timestamp > candle.timestamp:
                    break
                if point.point_type in wanted_types:
                    broken_point = point

            if broken_point is None:
                continue

            break_type = (
                StructureBreakType.BOS
                if label in (_BOS_BULLISH, _BOS_BEARISH)
                else StructureBreakType.CHOCH
            )
            breaks.append(
                StructureBreak(
                    symbol=candle.symbol,
                    timeframe=candle.timeframe,
                    break_type=break_type,
                    direction=TradeDecision.BUY if is_bullish else TradeDecision.SELL,
                    break_price=candle.close,
                    broken_point=broken_point,
                    timestamp=candle.timestamp,
                )
            )
        return breaks

    @staticmethod
    def _build_reasoning_fragments(
        direction: TradeDecision,
        trend_result: TrendAnalysisResult,
        indicator_result: IndicatorConfluenceResult,
        smc_result: SMCConfluenceAnalysisResult,
        regime_result: MarketRegimeResult,
    ) -> list[str]:
        """Build the rule-based reasoning fragments summarizing why each
        analyzer layer voted the way it did, used as the deterministic
        fallback explanation by `ReasoningService`."""
        fragments: list[str] = [
            f"Market regime: {regime_result.regime.value.replace('_', ' ')} "
            f"(ADX {regime_result.adx_value:.1f}, ATR percentile {regime_result.atr_percentile:.0%})."
        ]

        if not direction.is_actionable:
            fragments.append(
                "No trade: trend, indicator, and market-structure analysis did not "
                "reach sufficient agreement on a direction, or overall confluence was "
                "below the minimum quality bar."
            )
            return fragments

        if trend_result.is_trending:
            fragments.append(
                f"Trend analysis favors {trend_result.direction.value.upper()} "
                f"(ADX {trend_result.adx_value:.1f})."
            )
        else:
            fragments.append("Trend analysis shows a ranging market (low ADX).")

        if trend_result.htf_aligned is True:
            fragments.append("Higher-timeframe trend confirms the lower-timeframe bias.")
        elif trend_result.htf_aligned is False:
            fragments.append("Higher-timeframe trend disagrees, discounting confidence.")

        if indicator_result.direction.is_actionable:
            fragments.append(
                f"Indicator confluence ({', '.join(indicator_result.contributions)}) leans "
                f"{indicator_result.direction.value.upper()} "
                f"({indicator_result.agreement_ratio:.0%} agreement)."
            )

        if smc_result.direction.is_actionable:
            fired = ", ".join(smc_result.fired_signals) or "structural signals"
            fragments.append(
                f"Smart Money Concepts confirm {smc_result.direction.value.upper()} via {fired}."
            )

        return fragments
