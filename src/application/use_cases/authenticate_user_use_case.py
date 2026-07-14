"""
Dashboard login use case.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.application.services.auth_service import AuthService
from src.infrastructure.security.jwt_handler import TokenPair


@dataclass(frozen=True, slots=True)
class AuthenticateUserResult:
    """The outcome of a successful `AuthenticateUserUseCase.execute` call."""

    tokens: TokenPair


class AuthenticateUserUseCase:
    """Dashboard login: verifies email/password credentials and issues a
    fresh access/refresh token pair.

    Thin orchestration over `AuthService`, kept as its own use case (rather
    than the API router calling `AuthService` directly) so login/refresh
    are exercised identically whether triggered from the HTTP API or any
    future non-HTTP entry point.
    """

    def __init__(self, auth_service: AuthService) -> None:
        self._auth_service = auth_service

    async def execute(self, email: str, password: str) -> AuthenticateUserResult:
        """Authenticate `email`/`password` and issue a fresh token pair.

        Raises:
            InvalidCredentialsError: if no user matches `email`, or the
                password does not match.
            DashboardCredentialsNotSetError: if the matched user has no
                dashboard password set (Telegram-only account).
            UserBannedError: if the matched user is banned.
        """
        tokens = await self._auth_service.login(email, password)
        return AuthenticateUserResult(tokens=tokens)

    async def refresh(self, refresh_token: str) -> str:
        """Exchange a valid refresh token for a new access token.

        Raises:
            TokenExpiredError, InvalidTokenError: see `AuthService.refresh`.
            EntityNotFoundError, UserBannedError: see `AuthService.refresh`.
        """
        return await self._auth_service.refresh(refresh_token)
