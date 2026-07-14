"""
Orchestrates AI Signal Engine -> persistence -> broadcast.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Sequence

from src.application.dto.market_snapshot_dto import MarketSnapshotDTO
from src.application.services.ai_signal_engine import AISignalEngine
from src.application.services.notification_service import NotificationService
from src.application.services.reasoning_service import ReasoningService
from src.application.services.risk_management_service import RiskManagementService
from src.application.services.signal_generation_service import SignalGenerationService
from src.application.strategies.indicators.atr_indicator import ATRIndicator
from src.application.strategies.indicators.indicator_engine import candles_to_dataframe
from src.core.domain.entities.account_state import AccountState
from src.core.domain.entities.candle import Candle
from src.core.domain.entities.signal import Signal
from src.core.domain.value_objects.price import Price
from src.core.exceptions.risk_exceptions import RiskError
from src.core.exceptions.signal_exceptions import SignalGenerationError
from src.core.interfaces.signal_repository import SignalRepository

logger = logging.getLogger(__name__)

_DEFAULT_ATR_PERIOD = 14
_DEFAULT_ATR_MULTIPLIER = 1.5


@dataclass(frozen=True, slots=True)
class GenerateSignalResult:
    """The outcome of one `GenerateSignalUseCase.execute` run.

    `signal` is set only when a new signal was actually generated,
    persisted, and (if requested) broadcast; otherwise `reason` explains why
    the cycle produced no signal (no actionable analysis, or risk
    rejection), which is an ordinary, expected outcome rather than a
    failure.
    """

    signal: Signal | None
    notified_count: int
    reason: str | None = None

    @property
    def generated(self) -> bool:
        """True if a new `Signal` was generated this cycle."""
        return self.signal is not None


class GenerateSignalUseCase:
    """Runs the full signal-generation pipeline for one market snapshot:
    `AISignalEngine` analysis -> risk evaluation -> `Signal` assembly ->
    persistence -> subscriber broadcast.

    Each stage can end the cycle with no signal produced (NO_TRADE verdict,
    risk rejection) without that being treated as an error — `execute`
    returns a `GenerateSignalResult` describing the outcome either way, so
    callers (e.g. the scheduled signal-scan job) don't need to distinguish
    "nothing to trade this cycle" from a genuine failure via exceptions.
    """

    def __init__(
        self,
        ai_signal_engine: AISignalEngine,
        reasoning_service: ReasoningService,
        risk_management_service: RiskManagementService,
        signal_generation_service: SignalGenerationService,
        signal_repository: SignalRepository,
        notification_service: NotificationService,
        atr_period: int = _DEFAULT_ATR_PERIOD,
    ) -> None:
        self._ai_signal_engine = ai_signal_engine
        self._reasoning_service = reasoning_service
        self._risk_management_service = risk_management_service
        self._signal_generation_service = signal_generation_service
        self._signal_repository = signal_repository
        self._notification_service = notification_service
        self._atr_indicator = ATRIndicator(period=atr_period)

    async def execute(
        self,
        snapshot: MarketSnapshotDTO,
        account_state: AccountState,
        higher_timeframe_candles: Sequence[Candle] | None = None,
        atr_multiplier: float = _DEFAULT_ATR_MULTIPLIER,
        notify: bool = True,
    ) -> GenerateSignalResult:
        """Run the signal-generation pipeline once for `snapshot`.

        `account_state` is a caller-supplied snapshot (rather than fetched
        internally) so this use case stays a pure function of its inputs;
        callers backed by a repository should fetch it immediately before
        calling this.
        """
        analysis = await self._ai_signal_engine.analyze(snapshot, higher_timeframe_candles)

        if not analysis.direction.is_actionable:
            logger.info(
                "No actionable signal for %s/%s this cycle.", snapshot.symbol, snapshot.timeframe
            )
            return GenerateSignalResult(
                signal=None, notified_count=0, reason="No actionable analysis (NO_TRADE)."
            )

        preferred_entry = Price(snapshot.latest_candle.close)
        atr_value = self._calculate_atr(snapshot.candles)

        try:
            risk_evaluation = self._risk_management_service.evaluate(
                account_state=account_state,
                direction=analysis.direction,
                preferred_entry=preferred_entry,
                atr=atr_value,
                atr_multiplier=atr_multiplier,
                risk_score=analysis.risk_score,
            )
        except RiskError as exc:
            logger.info(
                "Risk evaluation raised for %s/%s: %s", snapshot.symbol, snapshot.timeframe, exc
            )
            return GenerateSignalResult(signal=None, notified_count=0, reason=str(exc))

        if not risk_evaluation.approved:
            logger.info(
                "Signal for %s/%s rejected by risk management: %s",
                snapshot.symbol,
                snapshot.timeframe,
                risk_evaluation.rejection_reason,
            )
            return GenerateSignalResult(
                signal=None, notified_count=0, reason=risk_evaluation.rejection_reason
            )

        reasoning = await self._reasoning_service.generate(analysis)

        try:
            signal = self._signal_generation_service.build_signal(
                analysis=analysis,
                risk_evaluation=risk_evaluation,
                preferred_entry=preferred_entry,
                reasoning=reasoning,
            )
        except SignalGenerationError as exc:
            logger.warning(
                "Signal assembly failed for %s/%s: %s", snapshot.symbol, snapshot.timeframe, exc
            )
            return GenerateSignalResult(signal=None, notified_count=0, reason=str(exc))

        saved_signal = await self._signal_repository.save(signal)

        notified_count = 0
        if notify:
            notified_count = await self._notification_service.notify_subscribers(saved_signal)

        return GenerateSignalResult(signal=saved_signal, notified_count=notified_count)

    def _calculate_atr(self, candles: Sequence[Candle]) -> float:
        """Compute the latest ATR value from `candles` for use as the
        risk-management pipeline's volatility input.

        Raises:
            ValueError: if `candles` is shorter than the configured ATR
                indicator's minimum required periods.
        """
        df = candles_to_dataframe(candles)
        result = self._atr_indicator.calculate(df)
        return float(result[self._atr_indicator.name].iloc[-1])
