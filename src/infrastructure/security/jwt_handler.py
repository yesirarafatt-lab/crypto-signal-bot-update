"""
JWT encode/decode/verify for dashboard access + refresh tokens.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

import jwt

from src.config.settings import DashboardAuthSettings
from src.core.domain.entities.user import User, UserRole


class TokenError(Exception):
    """Base class for all JWT-related failures."""


class TokenExpiredError(TokenError):
    """Raised when a token's expiry (`exp`) claim has passed."""


class InvalidTokenError(TokenError):
    """Raised when a token is malformed, has an invalid signature, or has the wrong type."""


class TokenType(str, Enum):
    """Distinguishes access tokens (short-lived, API auth) from refresh tokens
    (long-lived, used only to mint new access tokens)."""

    ACCESS = "access"
    REFRESH = "refresh"


@dataclass(frozen=True, slots=True)
class TokenPair:
    """An access/refresh token pair issued at login or refresh time."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"


@dataclass(frozen=True, slots=True)
class DecodedToken:
    """Claims extracted from a verified JWT."""

    user_id: str
    role: UserRole
    token_type: TokenType
    jti: str
    issued_at: datetime
    expires_at: datetime


class JWTHandler:
    """Issues and verifies HS256 JWTs for the dashboard API.

    Access tokens carry the user's role for authorization checks; refresh
    tokens carry only identity and must be exchanged for a fresh access
    token rather than used directly against protected endpoints.
    """

    def __init__(self, settings: DashboardAuthSettings) -> None:
        self._settings = settings

    def _encode(
        self, *, user_id: str, role: UserRole, token_type: TokenType, expires_delta: timedelta
    ) -> str:
        now = datetime.now(timezone.utc)
        payload: dict[str, Any] = {
            "sub": user_id,
            "role": role.value,
            "type": token_type.value,
            "jti": str(uuid.uuid4()),
            "iat": now,
            "exp": now + expires_delta,
        }
        return jwt.encode(
            payload, self._settings.jwt_secret_key.get_secret_value(), algorithm=self._settings.jwt_algorithm
        )

    def create_access_token(self, user: User) -> str:
        """Issue a short-lived access token for `user`."""
        return self._encode(
            user_id=user.id,
            role=user.role,
            token_type=TokenType.ACCESS,
            expires_delta=timedelta(minutes=self._settings.access_token_expire_minutes),
        )

    def create_refresh_token(self, user: User) -> str:
        """Issue a long-lived refresh token for `user`."""
        return self._encode(
            user_id=user.id,
            role=user.role,
            token_type=TokenType.REFRESH,
            expires_delta=timedelta(days=self._settings.refresh_token_expire_days),
        )

    def create_token_pair(self, user: User) -> TokenPair:
        """Issue a matched access/refresh token pair for `user`, e.g. at login."""
        return TokenPair(
            access_token=self.create_access_token(user),
            refresh_token=self.create_refresh_token(user),
        )

    def decode(self, token: str, *, expected_type: TokenType | None = None) -> DecodedToken:
        """Verify signature and expiry, and decode `token` into its claims.

        Raises:
            TokenExpiredError: if the token has expired.
            InvalidTokenError: if the signature, structure, or claims are
                invalid, or `expected_type` does not match the token's type.
        """
        try:
            payload = jwt.decode(
                token,
                self._settings.jwt_secret_key.get_secret_value(),
                algorithms=[self._settings.jwt_algorithm],
            )
        except jwt.ExpiredSignatureError as exc:
            raise TokenExpiredError("Token has expired.") from exc
        except jwt.InvalidTokenError as exc:
            raise InvalidTokenError(f"Token is invalid: {exc}") from exc

        try:
            token_type = TokenType(payload["type"])
            decoded = DecodedToken(
                user_id=payload["sub"],
                role=UserRole(payload["role"]),
                token_type=token_type,
                jti=payload["jti"],
                issued_at=datetime.fromtimestamp(payload["iat"], tz=timezone.utc),
                expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
            )
        except (KeyError, ValueError) as exc:
            raise InvalidTokenError(f"Token payload is malformed: {exc}") from exc

        if expected_type is not None and decoded.token_type is not expected_type:
            raise InvalidTokenError(
                f"Expected a '{expected_type.value}' token, got '{decoded.token_type.value}'."
            )
        return decoded

    def refresh_access_token(self, refresh_token: str, *, role: UserRole | None = None) -> str:
        """Verify `refresh_token` and mint a new access token for its subject.

        `role` may be supplied to reflect a role change since the refresh
        token was issued; otherwise the refresh token's own role claim is used.
        """
        decoded = self.decode(refresh_token, expected_type=TokenType.REFRESH)
        return self._encode(
            user_id=decoded.user_id,
            role=role if role is not None else decoded.role,
            token_type=TokenType.ACCESS,
            expires_delta=timedelta(minutes=self._settings.access_token_expire_minutes),
        )
