"""
Dashboard login: credential verification, token issuance/refresh.
"""

from __future__ import annotations

from src.core.domain.entities.user import User
from src.core.exceptions.auth_exceptions import (
    DashboardCredentialsNotSetError,
    InvalidCredentialsError,
    UserBannedError,
)
from src.core.interfaces.user_repository import UserRepository
from src.infrastructure.security.jwt_handler import JWTHandler, TokenPair, TokenType
from src.infrastructure.security.password_hasher import PasswordHasher


class AuthService:
    """Application-layer entry point for the dashboard's login/refresh flow.

    This intentionally verifies credentials against `UserRepository`
    directly rather than delegating to `UserService.verify_dashboard_credentials`:
    `JWTHandler` needs the raw `User` entity (its `role` claim requires the
    `UserRole` enum), whereas `UserService` deliberately returns `UserDTO`
    (plain strings, no `hashed_password`) to every other caller. Keeping
    that entity access confined to this one token-issuing service avoids
    leaking `User` internals to the rest of the application layer.
    """

    def __init__(
        self,
        user_repository: UserRepository,
        jwt_handler: JWTHandler,
        password_hasher: PasswordHasher | None = None,
    ) -> None:
        self._repository = user_repository
        self._jwt_handler = jwt_handler
        self._password_hasher = password_hasher or PasswordHasher()

    async def login(self, email: str, password: str) -> TokenPair:
        """Verify an email/password login attempt and issue a fresh
        access/refresh token pair.

        Raises:
            InvalidCredentialsError: if no user matches `email`, or the
                password does not match.
            DashboardCredentialsNotSetError: if the matched user has no
                dashboard password (Telegram-only account).
            UserBannedError: if the matched user is banned.
        """
        user = await self._verify_credentials(email, password)
        return self._jwt_handler.create_token_pair(user)

    async def refresh(self, refresh_token: str) -> str:
        """Verify `refresh_token` and mint a new access token.

        The current user is re-fetched so a role change or ban applied
        since the refresh token was issued is reflected/enforced immediately,
        rather than trusting the token's stale `role` claim.

        Raises:
            TokenExpiredError: if `refresh_token` has expired.
            InvalidTokenError: if `refresh_token` is malformed, invalid, or
                not a refresh token.
            EntityNotFoundError: if the token's subject no longer exists.
            UserBannedError: if the token's subject has since been banned.
        """
        decoded = self._jwt_handler.decode(refresh_token, expected_type=TokenType.REFRESH)
        user = await self._repository.get_by_id(decoded.user_id)
        if user.is_banned:
            raise UserBannedError("This account has been banned.")
        return self._jwt_handler.refresh_access_token(refresh_token, role=user.role)

    async def get_current_user(self, access_token: str) -> User:
        """Resolve an access token to its current `User`, for use by the API
        auth middleware / dependency-injected "current user" guard.

        Raises:
            TokenExpiredError: if `access_token` has expired.
            InvalidTokenError: if `access_token` is malformed, invalid, or
                not an access token.
            EntityNotFoundError: if the token's subject no longer exists.
            UserBannedError: if the token's subject has since been banned.
        """
        decoded = self._jwt_handler.decode(access_token, expected_type=TokenType.ACCESS)
        user = await self._repository.get_by_id(decoded.user_id)
        if user.is_banned:
            raise UserBannedError("This account has been banned.")
        return user

    async def _verify_credentials(self, email: str, password: str) -> User:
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

        return user
