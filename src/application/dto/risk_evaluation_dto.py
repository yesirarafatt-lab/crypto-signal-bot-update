"""
Risk evaluation result: approved, size, SL, TP(s), RR.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from src.core.domain.value_objects.position_size import PositionSize
from src.core.domain.value_objects.risk_reward_ratio import RiskRewardRatio
from src.core.domain.value_objects.risk_score import RiskScore
from src.core.domain.value_objects.stop_loss_level import StopLossLevel
from src.core.domain.value_objects.take_profit_level import TakeProfitLevel
from src.core.exceptions.validation_exceptions import InvalidValueError


@dataclass(frozen=True, slots=True)
class RiskEvaluationDTO:
    """The outcome of `RiskManagementService` evaluating a candidate trade:
    whether it's approved, and if so, the sizing/exit plan to attach to the
    resulting `Signal`. If rejected, `rejection_reason` explains why and the
    sizing/exit fields are left unset.
    """

    approved: bool
    risk_score: RiskScore
    position_size: PositionSize | None = None
    stop_loss: StopLossLevel | None = None
    take_profits: list[TakeProfitLevel] = field(default_factory=list)
    risk_reward_ratio: RiskRewardRatio | None = None
    rejection_reason: str | None = None

    def __post_init__(self) -> None:
        if self.approved:
            if self.position_size is None or self.stop_loss is None or not self.take_profits:
                raise InvalidValueError(
                    "An approved RiskEvaluationDTO must include position_size, "
                    "stop_loss, and at least one take_profit."
                )
            if self.risk_reward_ratio is None:
                raise InvalidValueError(
                    "An approved RiskEvaluationDTO must include a risk_reward_ratio."
                )
        elif self.rejection_reason is None:
            raise InvalidValueError(
                "A rejected RiskEvaluationDTO must include a rejection_reason."
            )

    @classmethod
    def reject(cls, risk_score: RiskScore, reason: str) -> "RiskEvaluationDTO":
        """Build a rejected evaluation with the given reason."""
        return cls(approved=False, risk_score=risk_score, rejection_reason=reason)

    @classmethod
    def approve(
        cls,
        risk_score: RiskScore,
        position_size: PositionSize,
        stop_loss: StopLossLevel,
        take_profits: list[TakeProfitLevel],
        risk_reward_ratio: RiskRewardRatio,
    ) -> "RiskEvaluationDTO":
        """Build an approved evaluation with the full sizing/exit plan."""
        return cls(
            approved=True,
            risk_score=risk_score,
            position_size=position_size,
            stop_loss=stop_loss,
            take_profits=take_profits,
            risk_reward_ratio=risk_reward_ratio,
        )
