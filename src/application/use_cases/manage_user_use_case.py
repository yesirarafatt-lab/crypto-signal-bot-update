"""
Admin user management use case.
"""

from __future__ import annotations

from typing import Sequence

from src.application.dto.user_dto import UserDTO
from src.application.services.user_service import UserService
from src.core.domain.entities.user import UserRole
from src.core.exceptions.auth_exceptions import InsufficientPermissionsError


class ManageUserUseCase:
    """Admin operations over user accounts: listing, banning/unbanning, and
    role changes, gated on the acting user actually holding the ADMIN role.

    Thin orchestration over `UserService`; the only added behavior is the
    admin-permission check every method performs before delegating, so
    every admin action in the API/Telegram layers is guaranteed to have
    gone through the same authorization gate.
    """

    def __init__(self, user_service: UserService) -> None:
        self._users = user_service

    async def list_users(
        self, acting_user: UserDTO, limit: int = 100, offset: int = 0
    ) -> Sequence[UserDTO]:
        """List users, paginated by `limit`/`offset`.

        Raises:
            InsufficientPermissionsError: if `acting_user` is not an admin.
        """
        self._require_admin(acting_user)
        return await self._users.list_users(limit=limit, offset=offset)

    async def get_user(self, acting_user: UserDTO, user_id: str) -> UserDTO:
        """Return the user with `user_id`.

        Raises:
            InsufficientPermissionsError: if `acting_user` is not an admin.
            EntityNotFoundError: if no such user exists.
        """
        self._require_admin(acting_user)
        return await self._users.get_user(user_id)

    async def ban_user(self, acting_user: UserDTO, user_id: str) -> UserDTO:
        """Ban `user_id`, revoking bot/dashboard access.

        Raises:
            InsufficientPermissionsError: if `acting_user` is not an admin.
            EntityNotFoundError: if no such user exists.
        """
        self._require_admin(acting_user)
        return await self._users.ban_user(user_id)

    async def unban_user(self, acting_user: UserDTO, user_id: str) -> UserDTO:
        """Lift a ban on `user_id`.

        Raises:
            InsufficientPermissionsError: if `acting_user` is not an admin.
            EntityNotFoundError: if no such user exists.
        """
        self._require_admin(acting_user)
        return await self._users.unban_user(user_id)

    async def set_role(self, acting_user: UserDTO, user_id: str, role: UserRole) -> UserDTO:
        """Promote/demote `user_id` to `role`.

        Raises:
            InsufficientPermissionsError: if `acting_user` is not an admin.
            EntityNotFoundError: if no such user exists.
        """
        self._require_admin(acting_user)
        return await self._users.set_role(user_id, role)

    @staticmethod
    def _require_admin(acting_user: UserDTO) -> None:
        if acting_user.role != UserRole.ADMIN.value:
            raise InsufficientPermissionsError(
                f"User '{acting_user.id}' does not have admin permissions."
            )
