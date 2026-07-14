"""
ATR-based and structure-based stop-loss calculation.
"""

from __future__ import annotations

from decimal import Decimal

from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.stop_loss_level import StopLossBasis, StopLossLevel
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.exceptions.risk_exceptions import InvalidRiskParametersError


class StopLossService:
    """Computes stop-loss levels from ATR volatility, market structure, or a
    flat percentage, and can combine ATR and structure into a single,
    safer stop that respects both.
    """

    def calculate_atr_stop(
        self, entry_price: Price, atr: float, direction: TradeDecision, multiplier: float = 1.5
    ) -> StopLossLevel:
        """A stop placed `multiplier * atr` away from `entry_price`, on the
        side that invalidates the trade."""
        if atr <= 0:
            raise InvalidRiskParametersError(f"atr must be positive, got {atr}.")
        if multiplier <= 0:
            raise InvalidRiskParametersError(f"multiplier must be positive, got {multiplier}.")
        distance = atr * multiplier
        price = self._offset(entry_price, distance, direction, invalidating=True)
        return StopLossLevel(price=price, basis=StopLossBasis.ATR)

    def calculate_structure_stop(
        self,
        entry_price: Price,
        structure_price: Price,
        direction: TradeDecision,
        buffer_percent: float = 0.1,
    ) -> StopLossLevel:
        """A stop placed just beyond a market structure level (e.g. a swing
        low for a BUY, a swing high for a SELL), offset by `buffer_percent`
        of `entry_price` so the stop sits beyond the structure itself rather
        than exactly on it."""
        if buffer_percent < 0:
            raise InvalidRiskParametersError(f"buffer_percent must be >= 0, got {buffer_percent}.")
        buffer = Decimal(str(float(entry_price.amount) * (buffer_percent / 100.0)))
        if direction is TradeDecision.BUY:
            if structure_price.amount >= entry_price.amount:
                raise InvalidRiskParametersError(
                    "structure_price must be below entry_price for a BUY structure stop."
                )
            price = Price(structure_price.amount - buffer, precision=structure_price.precision)
        elif direction is TradeDecision.SELL:
            if structure_price.amount <= entry_price.amount:
                raise InvalidRiskParametersError(
                    "structure_price must be above entry_price for a SELL structure stop."
                )
            price = Price(structure_price.amount + buffer, precision=structure_price.precision)
        else:
            raise InvalidRiskParametersError("direction must be BUY or SELL for a structure stop.")
        return StopLossLevel(price=price, basis=StopLossBasis.STRUCTURE)

    def calculate_percentage_stop(
        self, entry_price: Price, percent: float, direction: TradeDecision
    ) -> StopLossLevel:
        """A stop placed `percent`% away from `entry_price`, on the side
        that invalidates the trade."""
        if percent <= 0:
            raise InvalidRiskParametersError(f"percent must be positive, got {percent}.")
        distance = float(entry_price.amount) * (percent / 100.0)
        price = self._offset(entry_price, distance, direction, invalidating=True)
        return StopLossLevel(price=price, basis=StopLossBasis.PERCENTAGE)

    def calculate_combined_stop(
        self,
        entry_price: Price,
        direction: TradeDecision,
        atr: float,
        atr_multiplier: float = 1.5,
        structure_price: Price | None = None,
        structure_buffer_percent: float = 0.1,
    ) -> StopLossLevel:
        """Compute both an ATR stop and (if `structure_price` is given) a
        structure stop, and return whichever sits *further* from entry.

        A stop derived purely from structure can sit unrealistically close
        to entry in low-volatility conditions (getting stopped out by
        normal noise); one derived purely from ATR can ignore an obviously
        significant nearby level. Taking the wider of the two avoids both
        failure modes at the cost of a larger, but more realistic, risk
        distance.
        """
        atr_stop = self.calculate_atr_stop(entry_price, atr, direction, atr_multiplier)
        if structure_price is None:
            return atr_stop

        structure_stop = self.calculate_structure_stop(
            entry_price, structure_price, direction, structure_buffer_percent
        )
        atr_distance = abs(entry_price.amount - atr_stop.price.amount)
        structure_distance = abs(entry_price.amount - structure_stop.price.amount)
        return structure_stop if structure_distance > atr_distance else atr_stop

    @staticmethod
    def _offset(entry_price: Price, distance: float, direction: TradeDecision, *, invalidating: bool) -> Price:
        """Offset `entry_price` by `distance`, below for a BUY's stop (or a
        SELL's target) and above for a SELL's stop (or a BUY's target)."""
        below = direction is TradeDecision.BUY if invalidating else direction is TradeDecision.SELL
        if direction not in (TradeDecision.BUY, TradeDecision.SELL):
            raise InvalidRiskParametersError("direction must be BUY or SELL.")
        amount = entry_price.amount - Decimal(str(distance)) if below else entry_price.amount + Decimal(str(distance))
        return Price(amount, precision=entry_price.precision)
