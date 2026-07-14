"""
Fans out signals to notifier channels (Telegram, API).
"""

from __future__ import annotations

from src.application.services.subscription_service import (
    SubscriptionRepositoryProtocol,
    SubscriptionService,
)
from src.core.domain.entities.signal import Signal
from src.core.interfaces.notifier import Notifier
from src.core.interfaces.user_repository import UserRepository


class NotificationService:
    """Fans a newly generated `Signal` out to every user subscribed to its
    `symbol`/`timeframe`, over whichever `Notifier` channel(s) are wired in.

    Delivery is best-effort per recipient: a banned user is silently
    skipped, and a failed send to one user never prevents delivery to the
    rest of the fan-out list.
    """

    def __init__(
        self,
        subscription_repository: SubscriptionRepositoryProtocol,
        user_repository: UserRepository,
        notifier: Notifier,
    ) -> None:
        self._subscriptions = SubscriptionService(subscription_repository)
        self._users = user_repository
        self._notifier = notifier

    async def notify_subscribers(self, signal: Signal) -> int:
        """Deliver `signal` to every active subscriber of its symbol/timeframe.

        Returns the number of subscribers successfully notified.
        """
        subscribers = await self._subscriptions.get_active_subscribers(
            signal.symbol, signal.timeframe
        )
        if not subscribers:
            return 0

        recipient_ids: list[str] = []
        for subscription in subscribers:
            user = await self._users.get_by_id(subscription.user_id)
            if not user.is_banned:
                recipient_ids.append(user.id)

        if not recipient_ids:
            return 0

        return await self._notifier.broadcast_signal(recipient_ids, signal)

    async def notify_user(self, user_id: str, signal: Signal) -> bool:
        """Deliver `signal` directly to a single user, bypassing subscription
        matching (e.g. for an on-demand "analyze this symbol now" request).

        Returns True on successful delivery.
        """
        user = await self._users.get_by_id(user_id)
        if user.is_banned:
            return False
        return await self._notifier.send_signal(user_id, signal)

    async def send_message(self, user_id: str, text: str) -> bool:
        """Deliver a plain-text message to `user_id` (alerts, admin
        broadcasts, system notices). Returns True on successful delivery.
        """
        user = await self._users.get_by_id(user_id)
        if user.is_banned:
            return False
        return await self._notifier.send_message(user_id, text)
