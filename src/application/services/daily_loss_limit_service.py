"""
Tracks daily PnL, blocks new signals once limit is hit.
"""

from __future__ import annotations

from src.core.domain.entities.account_state import AccountState
from src.core.exceptions.risk_exceptions import DailyLossLimitExceededError
from src.core.interfaces.account_state_repository import AccountStateRepository

_DEFAULT_DAILY_LOSS_LIMIT_PERCENT = 5.0


class DailyLossLimitService:
    """Blocks new signal generation once the account's realized daily loss
    reaches `daily_loss_limit_percent` of equity.

    `is_limit_reached` is a pure function over an `AccountState` snapshot,
    kept separate from the repository-backed `enforce`/`check` methods so
    the rule itself is trivially unit-testable without a persistence layer.
    """

    def __init__(
        self,
        repository: AccountStateRepository | None = None,
        daily_loss_limit_percent: float = _DEFAULT_DAILY_LOSS_LIMIT_PERCENT,
    ) -> None:
        if daily_loss_limit_percent <= 0:
            raise ValueError("daily_loss_limit_percent must be positive.")
        self._repository = repository
        self._daily_loss_limit_percent = daily_loss_limit_percent

    def is_limit_reached(self, account_state: AccountState) -> bool:
        """True if today's realized loss has reached or exceeded the
        configured limit. `daily_pnl_percent` is negative on a losing day,
        so the comparison is against `-daily_loss_limit_percent`."""
        return account_state.daily_pnl_percent <= -self._daily_loss_limit_percent

    def check(self, account_state: AccountState) -> None:
        """Raise `DailyLossLimitExceededError` if `account_state` has hit
        the daily loss limit; otherwise return normally."""
        if self.is_limit_reached(account_state):
            raise DailyLossLimitExceededError(
                f"Daily loss {account_state.daily_pnl_percent:.2f}% has reached the "
                f"configured limit of -{self._daily_loss_limit_percent:.2f}%."
            )

    async def enforce(self) -> AccountState:
        """Fetch the current account state via the repository and raise
        `DailyLossLimitExceededError` if the daily loss limit has been hit;
        otherwise return the fetched state.

        Raises:
            RuntimeError: if this service was constructed without a repository.
        """
        if self._repository is None:
            raise RuntimeError("DailyLossLimitService.enforce requires a repository.")
        account_state = await self._repository.get_current()
        self.check(account_state)
        return account_state
