"""
DI providers: get_db_session, get_current_user, get_current_admin, repos.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from functools import lru_cache

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.application.dto.user_dto import UserDTO
from src.application.services.auth_service import AuthService
from src.application.services.statistics_aggregation_service import (
    StatisticsAggregationService,
)
from src.application.services.subscription_service import SubscriptionService
from src.application.services.user_service import UserService
from src.application.use_cases.authenticate_user_use_case import AuthenticateUserUseCase
from src.application.use_cases.get_performance_summary_use_case import (
    GetPerformanceSummaryUseCase,
)
from src.application.use_cases.get_signal_history_use_case import GetSignalHistoryUseCase
from src.application.use_cases.manage_user_use_case import ManageUserUseCase
from src.application.use_cases.subscribe_user_use_case import SubscribeUserUseCase
from src.application.use_cases.unsubscribe_user_use_case import UnsubscribeUserUseCase
from src.config.settings import Settings, get_settings
from src.core.domain.entities.user import UserRole
from src.core.exceptions.auth_exceptions import AuthError, InsufficientPermissionsError
from src.infrastructure.cache.redis_cache import RedisCacheProvider
from src.infrastructure.database.session import get_db_session
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.security.jwt_handler import JWTHandler
from src.infrastructure.security.password_hasher import PasswordHasher

_cache_provider: RedisCacheProvider | None = None
_cache_provider_lock = asyncio.Lock()


def get_settings_dependency() -> Settings:
    """FastAPI-injectable accessor for the process-wide, cached `Settings`."""
    return get_settings()


@lru_cache(maxsize=1)
def get_jwt_handler() -> JWTHandler:
    """Return the process-wide `JWTHandler`, bound to the dashboard auth settings."""
    return JWTHandler(get_settings().auth)


@lru_cache(maxsize=1)
def get_password_hasher() -> PasswordHasher:
    """Return the process-wide `PasswordHasher`."""
    return PasswordHasher()


async def get_cache_provider() -> RedisCacheProvider:
    """Return the process-wide, connected `RedisCacheProvider`.

    Used by the rate-limiting middleware and any endpoint needing shared
    caching. Lazily connected on first use and cached for the life of the
    process; call `close_cache_provider()` during application shutdown.
    """
    global _cache_provider
    if _cache_provider is None:
        async with _cache_provider_lock:
            if _cache_provider is None:
                provider = RedisCacheProvider(get_settings().redis)
                await provider.connect()
                _cache_provider = provider
    return _cache_provider


async def close_cache_provider() -> None:
    """Release the process-wide cache provider's connections, if one was created."""
    global _cache_provider
    if _cache_provider is not None:
        await _cache_provider.close()
        _cache_provider = None


async def get_unit_of_work(
    session: AsyncSession = Depends(get_db_session),
) -> AsyncIterator[UnitOfWork]:
    """Request-scoped `UnitOfWork`, joined to the request's `AsyncSession` so
    every repository call within a single request shares one transaction."""
    uow = UnitOfWork(session=session)
    async with uow:
        yield uow


def get_user_service(uow: UnitOfWork = Depends(get_unit_of_work)) -> UserService:
    """Provide a `UserService` bound to the request's `UnitOfWork`."""
    return UserService(uow.users, get_password_hasher())


def get_auth_service(uow: UnitOfWork = Depends(get_unit_of_work)) -> AuthService:
    """Provide an `AuthService` bound to the request's `UnitOfWork`."""
    return AuthService(uow.users, get_jwt_handler(), get_password_hasher())


def get_subscription_service(
    uow: UnitOfWork = Depends(get_unit_of_work),
) -> SubscriptionService:
    """Provide a `SubscriptionService` bound to the request's `UnitOfWork`."""
    return SubscriptionService(uow.subscriptions)


def get_statistics_service(
    uow: UnitOfWork = Depends(get_unit_of_work),
) -> StatisticsAggregationService:
    """Provide a `StatisticsAggregationService` bound to the request's `UnitOfWork`."""
    return StatisticsAggregationService(uow.trade_results, uow.statistics)


def get_authenticate_user_use_case(
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthenticateUserUseCase:
    """Provide an `AuthenticateUserUseCase` for the /auth router."""
    return AuthenticateUserUseCase(auth_service)


def get_manage_user_use_case(
    user_service: UserService = Depends(get_user_service),
) -> ManageUserUseCase:
    """Provide a `ManageUserUseCase` for admin user-management endpoints."""
    return ManageUserUseCase(user_service)


def get_signal_history_use_case(
    uow: UnitOfWork = Depends(get_unit_of_work),
) -> GetSignalHistoryUseCase:
    """Provide a `GetSignalHistoryUseCase` for the /signals and /history routers."""
    return GetSignalHistoryUseCase(uow.signals)


def get_performance_summary_use_case(
    statistics_service: StatisticsAggregationService = Depends(get_statistics_service),
) -> GetPerformanceSummaryUseCase:
    """Provide a `GetPerformanceSummaryUseCase` for the /performance and /statistics routers."""
    return GetPerformanceSummaryUseCase(statistics_service)


def get_subscribe_user_use_case(
    user_service: UserService = Depends(get_user_service),
    subscription_service: SubscriptionService = Depends(get_subscription_service),
) -> SubscribeUserUseCase:
    """Provide a `SubscribeUserUseCase` for the /users/me/subscriptions router."""
    return SubscribeUserUseCase(user_service, subscription_service)


def get_unsubscribe_user_use_case(
    subscription_service: SubscriptionService = Depends(get_subscription_service),
) -> UnsubscribeUserUseCase:
    """Provide an `UnsubscribeUserUseCase` for the /users/me/subscriptions router."""
    return UnsubscribeUserUseCase(subscription_service)


def _extract_bearer_token(request: Request) -> str:
    header = request.headers.get("Authorization")
    if not header or not header.lower().startswith("bearer "):
        raise AuthError("Missing or malformed Authorization header.")
    return header.split(" ", 1)[1].strip()


async def get_current_user(
    request: Request,
    auth_service: AuthService = Depends(get_auth_service),
) -> UserDTO:
    """Resolve the bearer access token on `request` to the current, freshly
    re-fetched `UserDTO`.

    Raises:
        AuthError (and subclasses TokenExpiredError, InvalidTokenError,
            UserBannedError, ...): translated to 401/403 by
            `exception_handlers.register_exception_handlers`.
    """
    token = _extract_bearer_token(request)
    user = await auth_service.get_current_user(token)
    return UserDTO.from_entity(user)


async def get_current_admin(
    current_user: UserDTO = Depends(get_current_user),
) -> UserDTO:
    """Resolve the current user and additionally require the ADMIN role.

    Raises:
        InsufficientPermissionsError: if `current_user` is not an admin.
    """
    if current_user.role != UserRole.ADMIN.value:
        raise InsufficientPermissionsError(
            f"User '{current_user.id}' does not have administrative access."
        )
    return current_user
