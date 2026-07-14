"""
Adds a user subscription.
"""

from __future__ import annotations

from src.application.dto.subscription_dto import SubscriptionDTO
from src.application.services.subscription_service import SubscriptionService
from src.application.services.user_service import UserService
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe
from src.core.exceptions.auth_exceptions import UserBannedError


class SubscribeUserUseCase:
    """Subscribes an existing, non-banned user to a symbol/timeframe's
    signal notifications.

    Confirms the user exists and is not banned before delegating to
    `SubscriptionService`, so a banned or unknown user can't accumulate
    subscriptions that will never actually be delivered to.
    """

    def __init__(self, user_service: UserService, subscription_service: SubscriptionService) -> None:
        self._users = user_service
        self._subscriptions = subscription_service

    async def execute(
        self, user_id: str, symbol: Symbol, timeframe: Timeframe
    ) -> SubscriptionDTO:
        """Subscribe `user_id` to `symbol`/`timeframe`.

        Raises:
            EntityNotFoundError: if no such user exists.
            UserBannedError: if the user is banned.
        """
        user = await self._users.get_user(user_id)
        if user.is_banned:
            raise UserBannedError(f"User '{user_id}' is banned and cannot subscribe.")
        return await self._subscriptions.subscribe(user_id, symbol, timeframe)
