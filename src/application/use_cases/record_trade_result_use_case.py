"""
Persists a closed trade, updates account state.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol

from src.application.services.consecutive_loss_tracker_service import (
    ConsecutiveLossTrackerService,
)
from src.core.domain.entities.account_state import AccountState
from src.core.domain.entities.position import PositionStatus
from src.core.domain.entities.trade_result import TradeResult
from src.core.interfaces.account_state_repository import AccountStateRepository
from src.core.interfaces.position_repository import PositionRepository


class TradeResultRepositoryProtocol(Protocol):
    """The subset of `SqlAlchemyTradeResultRepository` this use case depends
    on. No `core.interfaces` port is defined for `TradeResult`; this local
    `Protocol` avoids importing the infrastructure class directly."""

    async def save(self, trade_result: TradeResult) -> TradeResult: ...


@dataclass(frozen=True, slots=True)
class RecordTradeResultResult:
    """The outcome of a successful `RecordTradeResultUseCase.execute` call."""

    trade_result: TradeResult
    account_state: AccountState


class RecordTradeResultUseCase:
    """Persists a closed trade's `TradeResult`, closes its `Position`, and
    updates the account's equity/daily-PnL/consecutive-loss-streak state
    accordingly.

    This is the single place equity and the loss streak are mutated
    together, so the two can never drift out of sync: a trade result is
    never recorded without the account state reflecting its PnL and
    win/loss outcome in the same operation.
    """

    def __init__(
        self,
        trade_result_repository: TradeResultRepositoryProtocol,
        position_repository: PositionRepository,
        account_state_repository: AccountStateRepository,
        consecutive_loss_tracker_service: ConsecutiveLossTrackerService,
    ) -> None:
        self._trade_results = trade_result_repository
        self._positions = position_repository
        self._account_states = account_state_repository
        self._consecutive_loss_tracker = consecutive_loss_tracker_service

    async def execute(self, trade_result: TradeResult) -> RecordTradeResultResult:
        """Persist `trade_result`, close its position, and roll its PnL and
        win/loss outcome into the current account state.

        Raises:
            EntityNotFoundError: if `trade_result.position_id` does not
                match any position.
        """
        saved_result = await self._trade_results.save(trade_result)

        position = await self._positions.get_by_id(trade_result.position_id)
        if position.status is PositionStatus.OPEN:
            position.close(trade_result.closed_at)
            await self._positions.update(position)

        current_state = await self._account_states.get_current()
        equity_adjusted_state = replace(
            current_state,
            equity=current_state.equity + saved_result.pnl,
            daily_pnl=current_state.daily_pnl + saved_result.pnl,
            open_positions_count=max(0, current_state.open_positions_count - 1),
            updated_at=saved_result.closed_at,
        )
        updated_state = self._consecutive_loss_tracker.apply_result(
            equity_adjusted_state, saved_result
        )
        persisted_state = await self._account_states.save(updated_state)

        return RecordTradeResultResult(trade_result=saved_result, account_state=persisted_state)
