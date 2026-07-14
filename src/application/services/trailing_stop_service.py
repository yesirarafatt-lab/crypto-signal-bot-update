"""
Trailing stop logic (ATR trail, percent trail, structure trail).
"""

from __future__ import annotations

from decimal import Decimal

from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.stop_loss_level import StopLossBasis, StopLossLevel
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.exceptions.risk_exceptions import InvalidRiskParametersError


class TrailingStopService:
    """Computes candidate trailing-stop levels from ATR, a flat percentage,
    or market structure, and ratchets a position's stop-loss forward
    without ever loosening it.
    """

    def calculate_atr_trail(
        self, current_price: Price, atr: float, direction: TradeDecision, multiplier: float = 1.5
    ) -> StopLossLevel:
        """A trailing stop `multiplier * atr` behind `current_price`."""
        if atr <= 0:
            raise InvalidRiskParametersError(f"atr must be positive, got {atr}.")
        if multiplier <= 0:
            raise InvalidRiskParametersError(f"multiplier must be positive, got {multiplier}.")
        distance = atr * multiplier
        return self._trail(current_price, distance, direction, StopLossBasis.ATR)

    def calculate_percent_trail(
        self, current_price: Price, percent: float, direction: TradeDecision
    ) -> StopLossLevel:
        """A trailing stop `percent`% behind `current_price`."""
        if percent <= 0:
            raise InvalidRiskParametersError(f"percent must be positive, got {percent}.")
        distance = float(current_price.amount) * (percent / 100.0)
        return self._trail(current_price, distance, direction, StopLossBasis.PERCENTAGE)

    def calculate_structure_trail(
        self,
        current_price: Price,
        structure_price: Price,
        direction: TradeDecision,
        buffer_percent: float = 0.1,
    ) -> StopLossLevel:
        """A trailing stop just beyond the most recent market structure
        level (e.g. the latest higher-low in an uptrend), offset by
        `buffer_percent` of `current_price`."""
        if buffer_percent < 0:
            raise InvalidRiskParametersError(f"buffer_percent must be >= 0, got {buffer_percent}.")
        buffer = Decimal(str(float(current_price.amount) * (buffer_percent / 100.0)))
        if direction is TradeDecision.BUY:
            price = Price(structure_price.amount - buffer, precision=structure_price.precision)
        elif direction is TradeDecision.SELL:
            price = Price(structure_price.amount + buffer, precision=structure_price.precision)
        else:
            raise InvalidRiskParametersError("direction must be BUY or SELL.")
        return StopLossLevel(price=price, basis=StopLossBasis.STRUCTURE)

    def update_trailing_stop(
        self, current_stop: StopLossLevel, candidate_stop: StopLossLevel, direction: TradeDecision
    ) -> StopLossLevel:
        """Ratchet the stop forward: return whichever of `current_stop` and
        `candidate_stop` is more favorable (tighter, i.e. closer to current
        price without loosening risk) — the higher of the two for a BUY,
        the lower of the two for a SELL — so a trailing stop never moves
        backward and gives up already-locked-in protection."""
        if direction is TradeDecision.BUY:
            return candidate_stop if candidate_stop.price.amount > current_stop.price.amount else current_stop
        if direction is TradeDecision.SELL:
            return candidate_stop if candidate_stop.price.amount < current_stop.price.amount else current_stop
        raise InvalidRiskParametersError("direction must be BUY or SELL.")

    @staticmethod
    def _trail(
        current_price: Price, distance: float, direction: TradeDecision, basis: StopLossBasis
    ) -> StopLossLevel:
        if direction is TradeDecision.BUY:
            price = Price(current_price.amount - Decimal(str(distance)), precision=current_price.precision)
        elif direction is TradeDecision.SELL:
            price = Price(current_price.amount + Decimal(str(distance)), precision=current_price.precision)
        else:
            raise InvalidRiskParametersError("direction must be BUY or SELL.")
        return StopLossLevel(price=price, basis=basis)
