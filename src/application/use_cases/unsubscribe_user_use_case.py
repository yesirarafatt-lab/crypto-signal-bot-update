"""
Removes a user subscription.
"""

from __future__ import annotations

from src.application.services.subscription_service import SubscriptionService
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe


class UnsubscribeUserUseCase:
    """Removes an existing user's subscription to a symbol/timeframe.

    Thin orchestration over `SubscriptionService`, kept as its own use case
    for symmetry with `SubscribeUserUseCase` and as the single entry point
    the API router and Telegram settings handler both call.
    """

    def __init__(self, subscription_service: SubscriptionService) -> None:
        self._subscriptions = subscription_service

    async def execute(self, user_id: str, symbol: Symbol, timeframe: Timeframe) -> None:
        """Deactivate `user_id`'s subscription to `symbol`/`timeframe`.

        Raises:
            SubscriptionNotFoundError: if no active subscription for this
                combination exists.
        """
        await self._subscriptions.unsubscribe(user_id, symbol, timeframe)
