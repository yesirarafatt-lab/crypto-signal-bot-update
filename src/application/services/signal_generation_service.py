"""
Builds Signal entities from analyzer outputs.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from src.application.dto.risk_evaluation_dto import RiskEvaluationDTO
from src.application.dto.signal_analysis_dto import SignalAnalysisDTO
from src.application.services.entry_exit_calculator_service import EntryExitCalculatorService
from src.core.domain.entities.signal import Signal
from src.core.domain.value_objects.price import Price
from src.core.exceptions.signal_exceptions import SignalGenerationError

_DEFAULT_EXPIRY = timedelta(hours=24)
_LOW_LIQUIDITY_SCORE_THRESHOLD = 40.0


class SignalGenerationService:
    """Turns an actionable `SignalAnalysisDTO` plus an approved
    `RiskEvaluationDTO` into a persistable `Signal` entity.

    This is a pure assembly step: the analyzer/AI decision (direction,
    confidence) and the risk decision (stop-loss, take-profits, risk/reward)
    have both already been made by the time this service runs; it only
    builds the entry zone around the given `preferred_entry` and stitches
    everything into a `Signal`, raising `SignalGenerationError` rather than
    building an invalid one if the inputs aren't actually actionable/approved.
    """

    def __init__(
        self,
        entry_exit_calculator_service: EntryExitCalculatorService | None = None,
        default_expiry: timedelta | None = _DEFAULT_EXPIRY,
    ) -> None:
        self._entry_exit_calculator = entry_exit_calculator_service or EntryExitCalculatorService()
        self._default_expiry = default_expiry

    def build_signal(
        self,
        analysis: SignalAnalysisDTO,
        risk_evaluation: RiskEvaluationDTO,
        preferred_entry: Price,
        reasoning: str,
        expires_at: datetime | None = None,
    ) -> Signal:
        """Build the final `Signal` for an actionable analysis and an
        approved risk evaluation.

        Raises:
            SignalGenerationError: if `analysis` is not actionable (NO_TRADE)
                or `risk_evaluation` was rejected — callers should check
                these themselves and treat them as an expected "no signal
                this cycle" outcome rather than calling this method, but it
                is guarded here too so an invalid `Signal` is never built.
        """
        if not analysis.direction.is_actionable:
            raise SignalGenerationError(
                f"Cannot build a Signal for {analysis.symbol}/{analysis.timeframe}: "
                "analysis direction is NO_TRADE."
            )
        if not risk_evaluation.approved:
            raise SignalGenerationError(
                f"Cannot build a Signal for {analysis.symbol}/{analysis.timeframe}: "
                f"risk evaluation was rejected ({risk_evaluation.rejection_reason})."
            )

        entry_zone = self._entry_exit_calculator.build_entry_zone(
            preferred_entry, analysis.direction
        )
        resolved_expiry = expires_at
        if resolved_expiry is None and self._default_expiry is not None:
            resolved_expiry = analysis.analyzed_at + self._default_expiry

        return Signal(
            symbol=analysis.symbol,
            timeframe=analysis.timeframe,
            direction=analysis.direction,
            entry_zone=entry_zone,
            stop_loss=risk_evaluation.stop_loss,
            take_profits=risk_evaluation.take_profits,
            confidence=analysis.confidence,
            risk_score=risk_evaluation.risk_score,
            risk_reward_ratio=risk_evaluation.risk_reward_ratio,
            reasoning=reasoning,
            created_at=analysis.analyzed_at,
            expires_at=resolved_expiry,
            score_breakdown=analysis.score_breakdown,
            market_regime=analysis.market_regime,
            trend_direction=analysis.trend_direction,
            htf_bias=analysis.htf_bias,
            risk_notes=self._build_risk_notes(analysis, risk_evaluation),
        )

    @staticmethod
    def _build_risk_notes(
        analysis: SignalAnalysisDTO, risk_evaluation: RiskEvaluationDTO
    ) -> tuple[str, ...]:
        """Derive short, human-readable risk caveats purely from evidence
        already computed by the analyzer/risk pipeline — never a freeform
        or invented remark. Each note only fires when the underlying
        metric it reports on is actually in a noteworthy state, so a clean
        setup produces an empty tuple rather than padded boilerplate.
        """
        notes: list[str] = []

        if analysis.htf_bias == "conflicting":
            notes.append("Higher-timeframe trend conflicts with this signal's direction.")
        elif analysis.htf_bias == "unavailable":
            notes.append("Higher-timeframe confirmation was not available for this analysis.")

        if analysis.trend_direction == "ranging":
            notes.append(
                "Trend analyzer reads the market as ranging; this setup is driven by "
                "structure/indicator confluence rather than an established trend."
            )

        if risk_evaluation.risk_score.is_high_risk:
            notes.append(
                f"Composite risk score is elevated ({risk_evaluation.risk_score.value:.0f}/100)."
            )

        if (
            analysis.score_breakdown is not None
            and analysis.score_breakdown.liquidity_score < _LOW_LIQUIDITY_SCORE_THRESHOLD
        ):
            notes.append("Limited order-block/liquidity-zone confluence behind this setup.")

        return tuple(notes)
