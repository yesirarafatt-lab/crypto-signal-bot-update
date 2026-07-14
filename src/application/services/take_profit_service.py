"""
Take-profit level calculation incl. partial TP split.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Sequence

from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.stop_loss_level import StopLossLevel
from src.core.domain.value_objects.take_profit_level import TakeProfitLevel
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.exceptions.risk_exceptions import InvalidRiskParametersError

_DEFAULT_RR_MULTIPLES: tuple[float, ...] = (1.5, 2.5, 4.0)
_DEFAULT_SIZE_FRACTIONS: tuple[float, ...] = (0.5, 0.3, 0.2)
_FRACTION_SUM_TOLERANCE = 1e-6


class TakeProfitService:
    """Computes one or more take-profit targets as multiples of the
    entry-to-stop-loss risk distance, each closing a configured fraction of
    the position (a partial take-profit ladder).
    """

    def calculate_targets(
        self,
        entry_price: Price,
        stop_loss: StopLossLevel,
        direction: TradeDecision,
        rr_multiples: Sequence[float] = _DEFAULT_RR_MULTIPLES,
        size_fractions: Sequence[float] = _DEFAULT_SIZE_FRACTIONS,
    ) -> list[TakeProfitLevel]:
        """Compute a take-profit ladder: for each `(rr_multiple, size_fraction)`
        pair, a target `rr_multiple * risk_distance` away from `entry_price`
        in the profitable direction, closing `size_fraction` of the position.

        Raises:
            InvalidRiskParametersError: if the two sequences differ in
                length, contain non-positive multiples, or the fractions
                don't sum to ~1.0.
        """
        if len(rr_multiples) != len(size_fractions):
            raise InvalidRiskParametersError(
                "rr_multiples and size_fractions must have the same length, got "
                f"{len(rr_multiples)} and {len(size_fractions)}."
            )
        if not rr_multiples:
            raise InvalidRiskParametersError("rr_multiples must contain at least one value.")
        if any(multiple <= 0 for multiple in rr_multiples):
            raise InvalidRiskParametersError("All rr_multiples must be positive.")
        fraction_total = sum(size_fractions)
        if abs(fraction_total - 1.0) > _FRACTION_SUM_TOLERANCE:
            raise InvalidRiskParametersError(
                f"size_fractions must sum to 1.0, got {fraction_total}."
            )
        if direction not in (TradeDecision.BUY, TradeDecision.SELL):
            raise InvalidRiskParametersError("direction must be BUY or SELL.")

        risk_distance = abs(entry_price.amount - stop_loss.price.amount)
        if risk_distance == 0:
            raise InvalidRiskParametersError("entry_price and stop_loss cannot be equal.")

        targets: list[TakeProfitLevel] = []
        for index, (multiple, fraction) in enumerate(zip(rr_multiples, size_fractions), start=1):
            reward_distance = risk_distance * Decimal(str(multiple))
            if direction is TradeDecision.BUY:
                target_amount = entry_price.amount + reward_distance
            else:
                target_amount = entry_price.amount - reward_distance
            target_price = Price(target_amount, precision=entry_price.precision)
            targets.append(
                TakeProfitLevel(price=target_price, size_fraction=fraction, label=f"TP{index}")
            )
        return targets
