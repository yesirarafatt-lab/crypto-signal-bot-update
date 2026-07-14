"""
LoginRequest, TokenResponse, RefreshRequest.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from src.core.exceptions.validation_exceptions import ValidationError
from src.utils.validators import validate_email


class LoginRequest(BaseModel):
    """Dashboard login credentials, POSTed to /auth/login."""

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=255)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        try:
            return validate_email(value)
        except ValidationError as exc:
            raise ValueError(str(exc)) from exc


class RefreshRequest(BaseModel):
    """A refresh token, POSTed to /auth/refresh to mint a new access token."""

    refresh_token: str = Field(min_length=1)


class TokenResponse(BaseModel):
    """An access/refresh token pair, returned by /auth/login and /auth/refresh."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
