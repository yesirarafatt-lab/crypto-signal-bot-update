"""
Runs trailing stop / break-even / partial TP checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from src.application.services.break_even_service import BreakEvenService
from src.application.services.trailing_stop_service import TrailingStopService
from src.core.domain.entities.position import Position, PositionStatus
from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.stop_loss_level import StopLossBasis
from src.core.domain.value_objects.take_profit_level import TakeProfitLevel
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.interfaces.position_repository import PositionRepository

_DEFAULT_ATR_TRAIL_MULTIPLIER = 1.5


@dataclass(frozen=True, slots=True)
class PriceTickResult:
    """The outcome of running one price tick against an open position.

    `triggered_take_profits`/`stop_loss_hit` are reported rather than acted
    on here: this use case only manages the stop-loss (break-even move,
    then trailing); actually closing the position (in full or in part) and
    recording its `TradeResult` is `RecordTradeResultUseCase`'s
    responsibility, since `Position`/`TakeProfitLevel` carry no per-level
    fill state for this use case to update on a *partial* close.
    """

    position: Position
    stop_loss_moved: bool
    stop_loss_hit: bool
    triggered_take_profits: list[TakeProfitLevel] = field(default_factory=list)

    @property
    def should_close(self) -> bool:
        """True if the stop was hit or every take-profit level has
        triggered, i.e. the caller should now fully close this position."""
        return self.stop_loss_hit or (
            bool(self.position.take_profits)
            and len(self.triggered_take_profits) == len(self.position.take_profits)
        )


class UpdatePositionOnPriceTickUseCase:
    """Reacts to a new price tick for an open position: moves its stop-loss
    to break-even once triggered, ratchets it forward with a trailing stop
    thereafter, and reports whether the stop or any take-profit level has
    been breached by the new price.

    The stop-loss never loosens: `TrailingStopService.update_trailing_stop`
    only replaces the current stop with a candidate that is strictly more
    favorable, so a single flapping tick can't undo previously locked-in
    protection.
    """

    def __init__(
        self,
        position_repository: PositionRepository,
        break_even_service: BreakEvenService,
        trailing_stop_service: TrailingStopService,
        atr_trail_multiplier: float = _DEFAULT_ATR_TRAIL_MULTIPLIER,
    ) -> None:
        self._positions = position_repository
        self._break_even = break_even_service
        self._trailing_stop = trailing_stop_service
        self._atr_trail_multiplier = atr_trail_multiplier

    async def execute(
        self, position_id: str, current_price: Price, atr: float | None = None
    ) -> PriceTickResult:
        """Process one price tick for `position_id`.

        `atr` drives the trailing-stop leg; omit it to only run the
        break-even check (e.g. when no fresh ATR reading is available yet).

        Raises:
            EntityNotFoundError: if no position with `position_id` exists.
        """
        position = await self._positions.get_by_id(position_id)

        if position.status is not PositionStatus.OPEN:
            return PriceTickResult(
                position=position, stop_loss_moved=False, stop_loss_hit=False
            )

        original_stop = position.stop_loss
        candidate_stop = original_stop

        if candidate_stop.basis is not StopLossBasis.FIXED and self._break_even.should_trigger(
            position.entry_price, candidate_stop.price, current_price, position.direction
        ):
            candidate_stop = self._break_even.move_to_break_even(
                position.entry_price, position.direction
            )

        if atr is not None:
            atr_trail = self._trailing_stop.calculate_atr_trail(
                current_price, atr, position.direction, self._atr_trail_multiplier
            )
            candidate_stop = self._trailing_stop.update_trailing_stop(
                candidate_stop, atr_trail, position.direction
            )

        stop_loss_moved = candidate_stop.price.amount != original_stop.price.amount
        if stop_loss_moved:
            position.update_stop_loss(candidate_stop)
            position = await self._positions.update(position)

        stop_loss_hit = self._is_stop_hit(position, current_price)
        triggered_take_profits = [
            tp for tp in position.take_profits if self._is_take_profit_hit(position, tp, current_price)
        ]

        return PriceTickResult(
            position=position,
            stop_loss_moved=stop_loss_moved,
            stop_loss_hit=stop_loss_hit,
            triggered_take_profits=triggered_take_profits,
        )

    @staticmethod
    def _is_stop_hit(position: Position, current_price: Price) -> bool:
        if position.direction is TradeDecision.BUY:
            return current_price.amount <= position.stop_loss.price.amount
        return current_price.amount >= position.stop_loss.price.amount

    @staticmethod
    def _is_take_profit_hit(
        position: Position, take_profit: TakeProfitLevel, current_price: Price
    ) -> bool:
        if position.direction is TradeDecision.BUY:
            return current_price.amount >= take_profit.price.amount
        return current_price.amount <= take_profit.price.amount
