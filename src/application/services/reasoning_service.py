"""
Builds signal reasoning text (rule-based fallback + optional AI).
"""

from __future__ import annotations

import logging
from typing import Any, Mapping

from src.application.dto.signal_analysis_dto import SignalAnalysisDTO
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.interfaces.reasoning_generator import ReasoningGenerator

logger = logging.getLogger(__name__)

_NO_TRADE_FALLBACK_TEXT = (
    "No trade signal: the available evidence did not reach sufficient agreement "
    "on a direction."
)
_GENERIC_FALLBACK_TEXT = (
    "{direction} signal on {symbol} ({timeframe}) with {confidence:.0f}% confidence, "
    "based on {agreeing}/{total} agreeing indicators."
)


class ReasoningService:
    """Produces the human-readable explanation attached to a `Signal`.

    Always builds a deterministic, rule-based explanation from the
    `SignalAnalysisDTO`'s accumulated `reasoning_fragments` (falling back to
    a generic templated sentence if analyzers contributed none). When an
    AI-backed `ReasoningGenerator` is configured and enabled, its output is
    preferred, but the rule-based text remains the fallback if the
    generator is unavailable, disabled, or raises — per the
    `ReasoningGenerator` contract, an external reasoning provider must never
    block signal generation.
    """

    def __init__(
        self,
        generator: ReasoningGenerator | None = None,
        ai_enabled: bool = False,
    ) -> None:
        self._generator = generator
        self._ai_enabled = ai_enabled and generator is not None

    @property
    def ai_enabled(self) -> bool:
        """True if an AI-backed generator is configured and enabled."""
        return self._ai_enabled

    async def generate(self, analysis: SignalAnalysisDTO) -> str:
        """Produce the reasoning text for `analysis`.

        Tries the AI-backed generator first (if enabled); falls back to the
        deterministic rule-based explanation if the generator is disabled,
        unconfigured, or raises any exception.
        """
        fallback_text = self._rule_based_reasoning(analysis)

        if not self._ai_enabled or self._generator is None:
            return fallback_text

        try:
            context = self._build_analysis_context(analysis)
            ai_text = await self._generator.generate(analysis.direction, context)
        except Exception:
            logger.warning(
                "ReasoningGenerator failed for %s/%s; falling back to rule-based reasoning.",
                analysis.symbol,
                analysis.timeframe,
                exc_info=True,
            )
            return fallback_text

        ai_text = (ai_text or "").strip()
        return ai_text if ai_text else fallback_text

    def _rule_based_reasoning(self, analysis: SignalAnalysisDTO) -> str:
        """Build the deterministic, template-based reasoning text from the
        analyzer-contributed fragments, or a generic summary if none were
        contributed."""
        compiled = analysis.compile_reasoning()
        if compiled:
            return compiled

        if not analysis.is_actionable:
            return _NO_TRADE_FALLBACK_TEXT

        total = analysis.total_indicator_count
        agreeing = analysis.agreeing_indicator_count
        return _GENERIC_FALLBACK_TEXT.format(
            direction=analysis.direction.value.upper(),
            symbol=analysis.symbol.value,
            timeframe=analysis.timeframe.value,
            confidence=analysis.confidence.value,
            agreeing=agreeing,
            total=total,
        )

    @staticmethod
    def _build_analysis_context(analysis: SignalAnalysisDTO) -> Mapping[str, Any]:
        """Flatten `analysis` into a plain-data mapping suitable for handing
        to an AI-backed `ReasoningGenerator` as prompt context."""
        return {
            "symbol": analysis.symbol.value,
            "timeframe": analysis.timeframe.value,
            "direction": analysis.direction.value,
            "confidence": analysis.confidence.value,
            "is_actionable": analysis.is_actionable,
            "agreeing_indicator_count": analysis.agreeing_indicator_count,
            "total_indicator_count": analysis.total_indicator_count,
            "indicators": [
                {
                    "name": result.name,
                    "direction": result.direction.value,
                    "confidence": result.confidence.value,
                }
                for result in analysis.indicator_results
            ],
            "order_block_count": len(analysis.order_blocks),
            "fair_value_gap_count": len(analysis.fair_value_gaps),
            "liquidity_zone_count": len(analysis.liquidity_zones),
            "structure_break_count": len(analysis.structure_breaks),
            "rule_based_fragments": list(analysis.reasoning_fragments),
        }
