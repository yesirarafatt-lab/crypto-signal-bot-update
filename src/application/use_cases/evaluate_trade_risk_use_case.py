"""
Pre-signal risk gate (loss limits, streaks, R:R).
"""

from __future__ import annotations

from src.application.dto.risk_evaluation_dto import RiskEvaluationDTO
from src.application.services.risk_management_service import RiskManagementService
from src.core.domain.entities.account_state import AccountState
from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.risk_score import RiskScore
from src.core.domain.value_objects.trade_decision import TradeDecision


class EvaluateTradeRiskUseCase:
    """Screens a candidate trade against every configured risk rule (daily
    loss limit, consecutive-loss cooldown, max open positions, minimum
    risk/reward, position sizing), returning an approved or rejected
    `RiskEvaluationDTO`.

    Thin orchestration over `RiskManagementService`, exposed as its own use
    case so callers that only need a risk verdict (e.g. an API "can I take
    this trade" preview endpoint, or a Telegram admin command) don't need
    to run the full signal-generation pipeline to get one.
    """

    def __init__(self, risk_management_service: RiskManagementService) -> None:
        self._risk_management = risk_management_service

    async def execute(
        self,
        direction: TradeDecision,
        preferred_entry: Price,
        atr: float,
        account_state: AccountState | None = None,
        atr_multiplier: float = 1.5,
        structure_price: Price | None = None,
        volatility_ratio: float | None = None,
        risk_score: RiskScore | None = None,
    ) -> RiskEvaluationDTO:
        """Evaluate a candidate trade and return its risk verdict.

        If `account_state` is omitted, the current account state is fetched
        via the repository `RiskManagementService` was constructed with.

        Raises:
            RuntimeError: if `account_state` is omitted and
                `RiskManagementService` was constructed without a
                repository.
        """
        if account_state is not None:
            return self._risk_management.evaluate(
                account_state=account_state,
                direction=direction,
                preferred_entry=preferred_entry,
                atr=atr,
                atr_multiplier=atr_multiplier,
                structure_price=structure_price,
                volatility_ratio=volatility_ratio,
                risk_score=risk_score,
            )

        return await self._risk_management.evaluate_current(
            direction=direction,
            preferred_entry=preferred_entry,
            atr=atr,
            atr_multiplier=atr_multiplier,
            structure_price=structure_price,
            volatility_ratio=volatility_ratio,
            risk_score=risk_score,
        )
