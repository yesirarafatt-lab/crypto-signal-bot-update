"""
Manages user symbol/timeframe subscriptions.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol, Sequence

from src.application.dto.subscription_dto import SubscriptionDTO
from src.core.domain.entities.subscription import Subscription
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe
from src.core.exceptions.subscription_exceptions import SubscriptionNotFoundError


class SubscriptionRepositoryProtocol(Protocol):
    """The subset of `SqlAlchemySubscriptionRepository` this service depends
    on. No `core.interfaces` port is defined for `Subscription` (see that
    repository's docstring); this local `Protocol` lets the service depend
    on a shape rather than importing the infrastructure class directly,
    keeping the dependency direction of Clean Architecture intact."""

    async def save(self, subscription: Subscription) -> Subscription: ...

    async def update(self, subscription: Subscription) -> Subscription: ...

    async def get_by_id(self, subscription_id: str) -> Subscription: ...

    async def get_by_user(self, user_id: str) -> Sequence[Subscription]: ...

    async def get_active_subscribers(
        self, symbol: Symbol, timeframe: Timeframe
    ) -> Sequence[Subscription]: ...


class SubscriptionService:
    """Application-layer entry point for managing a user's symbol/timeframe
    watchlist, used by the Telegram settings handlers, the dashboard API,
    and the notification fan-out job (via `get_active_subscribers`)."""

    def __init__(self, subscription_repository: SubscriptionRepositoryProtocol) -> None:
        self._repository = subscription_repository

    async def subscribe(
        self, user_id: str, symbol: Symbol, timeframe: Timeframe
    ) -> SubscriptionDTO:
        """Subscribe `user_id` to `symbol`/`timeframe` notifications.

        Idempotent: if an active subscription already exists for this
        combination it is returned unchanged; if a previously deactivated
        one exists it is reactivated rather than duplicated.
        """
        existing = await self._find(user_id, symbol, timeframe)
        if existing is not None:
            if existing.is_active:
                return SubscriptionDTO.from_entity(existing)
            existing.reactivate()
            updated = await self._repository.update(existing)
            return SubscriptionDTO.from_entity(updated)

        subscription = Subscription(
            user_id=user_id,
            symbol=symbol,
            timeframe=timeframe,
            created_at=datetime.now(timezone.utc),
        )
        saved = await self._repository.save(subscription)
        return SubscriptionDTO.from_entity(saved)

    async def unsubscribe(self, user_id: str, symbol: Symbol, timeframe: Timeframe) -> None:
        """Deactivate `user_id`'s subscription to `symbol`/`timeframe`.

        Raises:
            SubscriptionNotFoundError: if no active subscription for this
                combination exists.
        """
        existing = await self._find(user_id, symbol, timeframe)
        if existing is None or not existing.is_active:
            raise SubscriptionNotFoundError(
                f"No active subscription for user '{user_id}' to "
                f"{symbol}/{timeframe}."
            )
        existing.deactivate()
        await self._repository.update(existing)

    async def unsubscribe_by_id(self, subscription_id: str) -> None:
        """Deactivate a subscription by its own id.

        Raises:
            EntityNotFoundError: if no subscription with this id exists.
        """
        subscription = await self._repository.get_by_id(subscription_id)
        subscription.deactivate()
        await self._repository.update(subscription)

    async def list_subscriptions(
        self, user_id: str, active_only: bool = True
    ) -> Sequence[SubscriptionDTO]:
        """Return `user_id`'s subscriptions, optionally filtered to active ones."""
        subscriptions = await self._repository.get_by_user(user_id)
        if active_only:
            subscriptions = [sub for sub in subscriptions if sub.is_active]
        return [SubscriptionDTO.from_entity(sub) for sub in subscriptions]

    async def get_active_subscribers(
        self, symbol: Symbol, timeframe: Timeframe
    ) -> Sequence[Subscription]:
        """Return every active subscription for `symbol`/`timeframe`, for the
        notification fan-out job to deliver a new signal to.

        Returns domain entities (not DTOs) since the caller typically needs
        `user_id` to join against `UserRepository` for delivery details
        (Telegram id, notification preferences, ban status).
        """
        return await self._repository.get_active_subscribers(symbol, timeframe)

    async def _find(
        self, user_id: str, symbol: Symbol, timeframe: Timeframe
    ) -> Subscription | None:
        """Return `user_id`'s subscription (active or not) matching
        `symbol`/`timeframe`, or None if none exists."""
        subscriptions = await self._repository.get_by_user(user_id)
        for sub in subscriptions:
            if sub.symbol == symbol and sub.timeframe == timeframe:
                return sub
        return None
