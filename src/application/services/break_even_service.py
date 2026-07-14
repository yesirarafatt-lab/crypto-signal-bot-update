"""
Moves stop-loss to entry (+buffer) after trigger condition.
"""

from __future__ import annotations

from decimal import Decimal

from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.stop_loss_level import StopLossBasis, StopLossLevel
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.exceptions.risk_exceptions import InvalidRiskParametersError

_DEFAULT_TRIGGER_R_MULTIPLE = 1.0


class BreakEvenService:
    """Moves a position's stop-loss to (approximately) its entry price once
    the trade has moved `trigger_r_multiple` R in its favor, eliminating
    downside risk on a trade that has already proven itself while leaving
    upside uncapped.
    """

    def __init__(self, trigger_r_multiple: float = _DEFAULT_TRIGGER_R_MULTIPLE) -> None:
        if trigger_r_multiple <= 0:
            raise ValueError("trigger_r_multiple must be positive.")
        self._trigger_r_multiple = trigger_r_multiple

    def current_r_multiple(
        self, entry_price: Price, initial_stop_loss: Price, current_price: Price, direction: TradeDecision
    ) -> float:
        """The trade's current profit expressed as a multiple of its
        original risk distance (negative while underwater)."""
        risk_distance = abs(entry_price.amount - initial_stop_loss.amount)
        if risk_distance == 0:
            raise InvalidRiskParametersError("entry_price and initial_stop_loss cannot be equal.")
        if direction is TradeDecision.BUY:
            unrealized = current_price.amount - entry_price.amount
        elif direction is TradeDecision.SELL:
            unrealized = entry_price.amount - current_price.amount
        else:
            raise InvalidRiskParametersError("direction must be BUY or SELL.")
        return float(unrealized / risk_distance)

    def should_trigger(
        self, entry_price: Price, initial_stop_loss: Price, current_price: Price, direction: TradeDecision
    ) -> bool:
        """True once the trade has reached `trigger_r_multiple` R in profit."""
        return (
            self.current_r_multiple(entry_price, initial_stop_loss, current_price, direction)
            >= self._trigger_r_multiple
        )

    def move_to_break_even(
        self, entry_price: Price, direction: TradeDecision, buffer_percent: float = 0.0
    ) -> StopLossLevel:
        """Return a new stop-loss at `entry_price`, optionally offset by
        `buffer_percent` in the profitable direction to cover fees/slippage
        (e.g. entry + a small buffer for a BUY, so a break-even exit isn't
        actually a marginal loss after costs)."""
        if buffer_percent < 0:
            raise InvalidRiskParametersError(f"buffer_percent must be >= 0, got {buffer_percent}.")
        buffer = Decimal(str(float(entry_price.amount) * (buffer_percent / 100.0)))
        if direction is TradeDecision.BUY:
            price = Price(entry_price.amount + buffer, precision=entry_price.precision)
        elif direction is TradeDecision.SELL:
            price = Price(entry_price.amount - buffer, precision=entry_price.precision)
        else:
            raise InvalidRiskParametersError("direction must be BUY or SELL.")
        return StopLossLevel(price=price, basis=StopLossBasis.FIXED)
