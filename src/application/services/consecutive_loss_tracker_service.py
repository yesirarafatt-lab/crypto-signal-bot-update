"""
Tracks loss streaks, triggers cooldown/size reduction.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from src.core.domain.entities.account_state import AccountState
from src.core.domain.entities.trade_result import TradeResult
from src.core.exceptions.risk_exceptions import ConsecutiveLossLimitExceededError
from src.core.interfaces.account_state_repository import AccountStateRepository

_DEFAULT_MAX_CONSECUTIVE_LOSSES = 4
_DEFAULT_COOLDOWN_HOURS = 12


class ConsecutiveLossTrackerService:
    """Tracks the account's current losing-trade streak and enforces a
    cooldown period once `max_consecutive_losses` is reached, to force a
    pause after a run of bad trades rather than compounding losses at full
    size.
    """

    def __init__(
        self,
        repository: AccountStateRepository | None = None,
        max_consecutive_losses: int = _DEFAULT_MAX_CONSECUTIVE_LOSSES,
        cooldown_hours: int = _DEFAULT_COOLDOWN_HOURS,
    ) -> None:
        if max_consecutive_losses < 1:
            raise ValueError("max_consecutive_losses must be >= 1.")
        if cooldown_hours < 1:
            raise ValueError("cooldown_hours must be >= 1.")
        self._repository = repository
        self._max_consecutive_losses = max_consecutive_losses
        self._cooldown_hours = cooldown_hours

    def is_in_cooldown(self, account_state: AccountState, as_of: datetime | None = None) -> bool:
        """True if `account_state` is currently under a consecutive-loss cooldown."""
        return account_state.is_in_cooldown(as_of)

    def check(self, account_state: AccountState, as_of: datetime | None = None) -> None:
        """Raise `ConsecutiveLossLimitExceededError` if `account_state` is
        currently in a consecutive-loss cooldown; otherwise return normally."""
        if self.is_in_cooldown(account_state, as_of):
            raise ConsecutiveLossLimitExceededError(
                f"Account is in a consecutive-loss cooldown until {account_state.cooldown_until}."
            )

    def apply_result(self, account_state: AccountState, trade_result: TradeResult) -> AccountState:
        """Return a new `AccountState` reflecting `trade_result`: a win
        resets the loss streak, a loss increments it and, once
        `max_consecutive_losses` is reached, opens a cooldown window
        starting from the trade's close time."""
        if trade_result.is_loss:
            new_streak = account_state.consecutive_losses + 1
            cooldown_until = account_state.cooldown_until
            if new_streak >= self._max_consecutive_losses:
                cooldown_until = trade_result.closed_at + timedelta(hours=self._cooldown_hours)
            return replace(
                account_state,
                consecutive_losses=new_streak,
                cooldown_until=cooldown_until,
                updated_at=trade_result.closed_at,
            )
        return replace(
            account_state,
            consecutive_losses=0,
            cooldown_until=None,
            updated_at=trade_result.closed_at,
        )

    async def record_result(self, trade_result: TradeResult) -> AccountState:
        """Fetch the current account state, apply `trade_result` to its loss
        streak, persist the update, and return the new state.

        Raises:
            RuntimeError: if this service was constructed without a repository.
        """
        if self._repository is None:
            raise RuntimeError("ConsecutiveLossTrackerService.record_result requires a repository.")
        current = await self._repository.get_current()
        updated = self.apply_result(current, trade_result)
        return await self._repository.save(updated)
