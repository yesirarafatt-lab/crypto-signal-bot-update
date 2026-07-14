"""
UserResponse, UserUpdateRequest, UserRole.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from src.application.dto.user_dto import UserDTO
from src.core.domain.entities.user import UserRole

__all__ = ["UserRole", "UserResponse", "UserUpdateRequest", "UserRoleUpdateRequest"]


class UserResponse(BaseModel):
    """A user account, as returned by /users/me and admin user-management endpoints."""

    id: str
    telegram_id: int | None
    username: str | None
    email: str | None
    role: str
    is_banned: bool
    created_at: datetime

    @classmethod
    def from_dto(cls, dto: UserDTO) -> "UserResponse":
        """Build a `UserResponse` from a `UserDTO`."""
        return cls(
            id=dto.id,
            telegram_id=dto.telegram_id,
            username=dto.username,
            email=dto.email,
            role=dto.role,
            is_banned=dto.is_banned,
            created_at=dto.created_at,
        )


class UserUpdateRequest(BaseModel):
    """A self-service profile update, PATCHed to /users/me."""

    username: str | None = Field(default=None, min_length=1, max_length=64)


class UserRoleUpdateRequest(BaseModel):
    """An admin-only role change, PATCHed to /users/{user_id}/role."""

    role: UserRole
