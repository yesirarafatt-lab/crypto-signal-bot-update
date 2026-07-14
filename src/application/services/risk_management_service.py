"""
Facade over sizing/SL/TP/trailing/break-even/loss-limit services.
"""

from __future__ import annotations

from decimal import Decimal

from src.application.dto.risk_evaluation_dto import RiskEvaluationDTO
from src.application.services.break_even_service import BreakEvenService
from src.application.services.consecutive_loss_tracker_service import ConsecutiveLossTrackerService
from src.application.services.daily_loss_limit_service import DailyLossLimitService
from src.application.services.entry_exit_calculator_service import EntryExitCalculatorService
from src.application.services.position_sizing_service import PositionSizingService
from src.application.services.trailing_stop_service import TrailingStopService
from src.core.domain.entities.account_state import AccountState
from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.risk_reward_ratio import RiskRewardRatio
from src.core.domain.value_objects.risk_score import RiskScore
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.exceptions.risk_exceptions import (
    InsufficientRiskRewardError,
    MaxOpenPositionsExceededError,
    RiskError,
)
from src.core.interfaces.account_state_repository import AccountStateRepository

_DEFAULT_MAX_RISK_PER_TRADE_PERCENT = 1.0
_DEFAULT_MIN_RISK_REWARD_RATIO = 1.5
_DEFAULT_MAX_OPEN_POSITIONS_TOTAL = 10
_DEFAULT_DAILY_LOSS_LIMIT_PERCENT = 5.0
_DEFAULT_MAX_CONSECUTIVE_LOSSES = 4
_DEFAULT_CONSECUTIVE_LOSS_COOLDOWN_HOURS = 12
_DEFAULT_BREAK_EVEN_TRIGGER_R_MULTIPLE = 1.0


class RiskManagementService:
    """The single entry point the signal-generation pipeline calls to turn a
    candidate trade (direction + price levels) into an approved or rejected
    `RiskEvaluationDTO`, by composing every lower-level risk/execution
    service: daily loss limit, consecutive-loss cooldown, max open
    positions, entry/exit planning (stop-loss + take-profits), minimum
    risk/reward, and position sizing.

    `break_even_service` and `trailing_stop_service` are exposed as
    properties rather than folded into `evaluate`, since they operate on
    *already-open* positions (position monitoring), not on a candidate
    trade being screened for approval.
    """

    def __init__(
        self,
        account_state_repository: AccountStateRepository | None = None,
        max_risk_per_trade_percent: float = _DEFAULT_MAX_RISK_PER_TRADE_PERCENT,
        min_risk_reward_ratio: float = _DEFAULT_MIN_RISK_REWARD_RATIO,
        max_open_positions_total: int = _DEFAULT_MAX_OPEN_POSITIONS_TOTAL,
        daily_loss_limit_percent: float = _DEFAULT_DAILY_LOSS_LIMIT_PERCENT,
        max_consecutive_losses: int = _DEFAULT_MAX_CONSECUTIVE_LOSSES,
        consecutive_loss_cooldown_hours: int = _DEFAULT_CONSECUTIVE_LOSS_COOLDOWN_HOURS,
        break_even_trigger_r_multiple: float = _DEFAULT_BREAK_EVEN_TRIGGER_R_MULTIPLE,
        position_sizing_service: PositionSizingService | None = None,
        entry_exit_calculator_service: EntryExitCalculatorService | None = None,
        break_even_service: BreakEvenService | None = None,
        trailing_stop_service: TrailingStopService | None = None,
    ) -> None:
        if max_risk_per_trade_percent <= 0:
            raise ValueError("max_risk_per_trade_percent must be positive.")
        if min_risk_reward_ratio <= 0:
            raise ValueError("min_risk_reward_ratio must be positive.")
        if max_open_positions_total < 1:
            raise ValueError("max_open_positions_total must be >= 1.")

        self._account_state_repository = account_state_repository
        self._max_risk_per_trade_percent = max_risk_per_trade_percent
        self._min_risk_reward_ratio = RiskRewardRatio(Decimal(str(min_risk_reward_ratio)))
        self._max_open_positions_total = max_open_positions_total

        self._daily_loss_limit_service = DailyLossLimitService(
            repository=account_state_repository, daily_loss_limit_percent=daily_loss_limit_percent
        )
        self._consecutive_loss_tracker = ConsecutiveLossTrackerService(
            repository=account_state_repository,
            max_consecutive_losses=max_consecutive_losses,
            cooldown_hours=consecutive_loss_cooldown_hours,
        )
        self._position_sizing_service = position_sizing_service or PositionSizingService()
        self._entry_exit_calculator = entry_exit_calculator_service or EntryExitCalculatorService()
        self._break_even_service = break_even_service or BreakEvenService(break_even_trigger_r_multiple)
        self._trailing_stop_service = trailing_stop_service or TrailingStopService()

    @property
    def break_even_service(self) -> BreakEvenService:
        """The break-even service for monitoring already-open positions."""
        return self._break_even_service

    @property
    def trailing_stop_service(self) -> TrailingStopService:
        """The trailing-stop service for monitoring already-open positions."""
        return self._trailing_stop_service

    @property
    def consecutive_loss_tracker(self) -> ConsecutiveLossTrackerService:
        """The consecutive-loss tracker, for recording closed-trade results."""
        return self._consecutive_loss_tracker

    def evaluate(
        self,
        account_state: AccountState,
        direction: TradeDecision,
        preferred_entry: Price,
        atr: float,
        atr_multiplier: float = 1.5,
        structure_price: Price | None = None,
        volatility_ratio: float | None = None,
        risk_score: RiskScore | None = None,
    ) -> RiskEvaluationDTO:
        """Evaluate a candidate trade against every configured risk rule and
        return an approved or rejected `RiskEvaluationDTO`.

        This is a pure function of the given `account_state` snapshot; it
        does not read from or write to any repository (see
        `evaluate_current` for the repository-backed convenience wrapper).
        Any `RiskError` raised by an underlying check results in a rejected
        `RiskEvaluationDTO` rather than propagating, since risk rejection is
        an expected, ordinary outcome for the caller to branch on.
        """
        score = risk_score if risk_score is not None else RiskScore(0.0)

        try:
            self._daily_loss_limit_service.check(account_state)
            self._consecutive_loss_tracker.check(account_state)
            if account_state.open_positions_count >= self._max_open_positions_total:
                raise MaxOpenPositionsExceededError(
                    f"Open positions ({account_state.open_positions_count}) has reached the "
                    f"configured maximum of {self._max_open_positions_total}."
                )

            plan = self._entry_exit_calculator.build_plan(
                preferred_entry=preferred_entry,
                direction=direction,
                atr=atr,
                atr_multiplier=atr_multiplier,
                structure_price=structure_price,
            )

            if not plan.risk_reward_ratio.meets_minimum(self._min_risk_reward_ratio):
                raise InsufficientRiskRewardError(
                    f"Risk/reward {plan.risk_reward_ratio} is below the configured minimum "
                    f"{self._min_risk_reward_ratio}."
                )

            position_size = self._position_sizing_service.calculate(
                equity=account_state.equity,
                risk_percent=self._max_risk_per_trade_percent,
                entry_price=preferred_entry,
                stop_loss_price=plan.stop_loss.price,
                volatility_ratio=volatility_ratio,
            )
        except RiskError as exc:
            return RiskEvaluationDTO.reject(risk_score=score, reason=str(exc))

        return RiskEvaluationDTO.approve(
            risk_score=score,
            position_size=position_size,
            stop_loss=plan.stop_loss,
            take_profits=plan.take_profits,
            risk_reward_ratio=plan.risk_reward_ratio,
        )

    async def evaluate_current(
        self,
        direction: TradeDecision,
        preferred_entry: Price,
        atr: float,
        atr_multiplier: float = 1.5,
        structure_price: Price | None = None,
        volatility_ratio: float | None = None,
        risk_score: RiskScore | None = None,
    ) -> RiskEvaluationDTO:
        """Fetch the current account state via the repository and evaluate
        the candidate trade against it.

        Raises:
            RuntimeError: if this service was constructed without an
                `account_state_repository`.
        """
        if self._account_state_repository is None:
            raise RuntimeError("RiskManagementService.evaluate_current requires a repository.")
        account_state = await self._account_state_repository.get_current()
        return self.evaluate(
            account_state=account_state,
            direction=direction,
            preferred_entry=preferred_entry,
            atr=atr,
            atr_multiplier=atr_multiplier,
            structure_price=structure_price,
            volatility_ratio=volatility_ratio,
            risk_score=risk_score,
        )
