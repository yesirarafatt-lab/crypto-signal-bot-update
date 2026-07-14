"""
Fans out a generated signal to notification channels.
"""

from __future__ import annotations

from src.application.services.notification_service import NotificationService
from src.core.interfaces.signal_repository import SignalRepository


class BroadcastSignalUseCase:
    """(re)broadcasts a persisted `Signal` to its subscribers on demand.

    `GenerateSignalUseCase` already broadcasts a signal at the moment it is
    generated; this use case exists separately for the cases that need to
    (re)trigger delivery for an *existing* signal id — an admin manually
    resending a signal, or a delivery-retry job — without re-running the
    whole analysis/risk pipeline.
    """

    def __init__(
        self, signal_repository: SignalRepository, notification_service: NotificationService
    ) -> None:
        self._signals = signal_repository
        self._notifications = notification_service

    async def execute(self, signal_id: str) -> int:
        """Broadcast the signal with `signal_id` to every active subscriber
        of its symbol/timeframe.

        Returns the number of subscribers successfully notified.

        Raises:
            EntityNotFoundError: if no signal with `signal_id` exists.
        """
        signal = await self._signals.get_by_id(signal_id)
        return await self._notifications.notify_subscribers(signal)
