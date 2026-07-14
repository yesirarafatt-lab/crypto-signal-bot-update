"""
User profile and account management.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence

from src.application.dto.user_dto import UserDTO
from src.core.domain.entities.user import User, UserRole
from src.core.exceptions.auth_exceptions import (
    DashboardCredentialsNotSetError,
    InvalidCredentialsError,
    UserBannedError,
)
from src.core.exceptions.repository_exceptions import DuplicateEntityError
from src.core.interfaces.user_repository import UserRepository
from src.infrastructure.security.password_hasher import PasswordHasher


class UserService:
    """Application-layer entry point for creating, looking up, and managing
    `User` identities, shared by the Telegram bot (telegram_id-keyed) and the
    dashboard API (email/password-keyed).

    Password hashing is delegated to `PasswordHasher`; this service never
    handles or stores plaintext passwords beyond the call in which they are
    hashed or verified.
    """

    def __init__(
        self,
        user_repository: UserRepository,
        password_hasher: PasswordHasher | None = None,
    ) -> None:
        self._repository = user_repository
        self._password_hasher = password_hasher or PasswordHasher()

    async def get_or_create_telegram_user(
        self, telegram_id: int, username: str | None = None
    ) -> UserDTO:
        """Return the existing user for `telegram_id`, creating one if this
        is the first time this Telegram account has interacted with the bot.

        If the user already exists and `username` has changed (a Telegram
        display-name update), the stored username is refreshed.
        """
        existing = await self._repository.get_by_telegram_id(telegram_id)
        if existing is not None:
            if username is not None and existing.username != username:
                existing.username = username
                existing = await self._repository.update(existing)
            return UserDTO.from_entity(existing)

        user = User(
            created_at=datetime.now(timezone.utc),
            telegram_id=telegram_id,
            username=username,
        )
        saved = await self._repository.save(user)
        return UserDTO.from_entity(saved)

    async def register_dashboard_user(
        self, email: str, password: str, username: str | None = None
    ) -> UserDTO:
        """Register a brand-new dashboard-only account.

        Raises:
            DuplicateEntityError: if a user with `email` already exists.
        """
        existing = await self._repository.get_by_email(email)
        if existing is not None:
            raise DuplicateEntityError(f"A user with email '{email}' already exists.")

        user = User(
            created_at=datetime.now(timezone.utc),
            email=email,
            hashed_password=self._password_hasher.hash(password),
            username=username,
        )
        saved = await self._repository.save(user)
        return UserDTO.from_entity(saved)

    async def link_dashboard_credentials(
        self, user_id: str, email: str, password: str
    ) -> UserDTO:
        """Add (or replace) dashboard login credentials on an existing
        (typically Telegram-only) user, e.g. so they can also use the web
        dashboard.

        Raises:
            EntityNotFoundError: if no user with `user_id` exists.
            DuplicateEntityError: if `email` is already used by another user.
        """
        user = await self._repository.get_by_id(user_id)
        existing = await self._repository.get_by_email(email)
        if existing is not None and existing.id != user_id:
            raise DuplicateEntityError(f"A user with email '{email}' already exists.")

        user.email = email
        user.hashed_password = self._password_hasher.hash(password)
        updated = await self._repository.update(user)
        return UserDTO.from_entity(updated)

    async def verify_dashboard_credentials(self, email: str, password: str) -> UserDTO:
        """Verify an email/password login attempt for the dashboard.

        Raises:
            InvalidCredentialsError: if no user matches `email`, or the
                password does not match.
            DashboardCredentialsNotSetError: if the matched user has no
                dashboard password (Telegram-only account).
            UserBannedError: if the matched user is banned.
        """
        user = await self._repository.get_by_email(email)
        if user is None:
            raise InvalidCredentialsError("Email or password is incorrect.")
        if user.hashed_password is None:
            raise DashboardCredentialsNotSetError(
                "This account has no dashboard password set."
            )
        if not self._password_hasher.verify(password, user.hashed_password):
            raise InvalidCredentialsError("Email or password is incorrect.")
        if user.is_banned:
            raise UserBannedError("This account has been banned.")

        if self._password_hasher.needs_rehash(user.hashed_password):
            user.hashed_password = self._password_hasher.hash(password)
            user = await self._repository.update(user)

        return UserDTO.from_entity(user)

    async def get_user(self, user_id: str) -> UserDTO:
        """Return the user with `user_id`.

        Raises:
            EntityNotFoundError: if no such user exists.
        """
        user = await self._repository.get_by_id(user_id)
        return UserDTO.from_entity(user)

    async def get_by_telegram_id(self, telegram_id: int) -> UserDTO | None:
        """Return the user linked to `telegram_id`, or None if none exists."""
        user = await self._repository.get_by_telegram_id(telegram_id)
        return UserDTO.from_entity(user) if user is not None else None

    async def list_users(self, limit: int = 100, offset: int = 0) -> Sequence[UserDTO]:
        """Return users ordered by creation date, paginated by `limit`/`offset`."""
        users = await self._repository.list_all(limit=limit, offset=offset)
        return [UserDTO.from_entity(user) for user in users]

    async def update_username(self, user_id: str, username: str) -> UserDTO:
        """Update the display username for `user_id`.

        Raises:
            EntityNotFoundError: if no such user exists.
        """
        user = await self._repository.get_by_id(user_id)
        user.username = username
        updated = await self._repository.update(user)
        return UserDTO.from_entity(updated)

    async def ban_user(self, user_id: str) -> UserDTO:
        """Ban `user_id`, revoking bot/dashboard access.

        Raises:
            EntityNotFoundError: if no such user exists.
        """
        user = await self._repository.get_by_id(user_id)
        user.ban()
        updated = await self._repository.update(user)
        return UserDTO.from_entity(updated)

    async def unban_user(self, user_id: str) -> UserDTO:
        """Lift a ban on `user_id`.

        Raises:
            EntityNotFoundError: if no such user exists.
        """
        user = await self._repository.get_by_id(user_id)
        user.unban()
        updated = await self._repository.update(user)
        return UserDTO.from_entity(updated)

    async def set_role(self, user_id: str, role: UserRole) -> UserDTO:
        """Set `user_id`'s authorization role (promote to admin / demote to user).

        Raises:
            EntityNotFoundError: if no such user exists.
        """
        user = await self._repository.get_by_id(user_id)
        user.role = role
        updated = await self._repository.update(user)
        return UserDTO.from_entity(updated)
