"""
User data transfer object.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.core.domain.entities.user import User, UserRole


@dataclass(frozen=True, slots=True)
class UserDTO:
    """A flattened, serialization-friendly view of a `User`, for the API
    layer and Telegram command handlers. Never carries `hashed_password`."""

    id: str
    telegram_id: int | None
    username: str | None
    email: str | None
    role: str
    is_banned: bool
    created_at: datetime

    @classmethod
    def from_entity(cls, user: User) -> "UserDTO":
        """Build a `UserDTO` from a domain `User` entity, dropping
        `hashed_password` so it never reaches an outer layer."""
        return cls(
            id=user.id,
            telegram_id=user.telegram_id,
            username=user.username,
            email=user.email,
            role=UserRole(user.role).value,
            is_banned=user.is_banned,
            created_at=user.created_at,
        )
