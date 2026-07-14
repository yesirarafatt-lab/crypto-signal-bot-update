"""
GET/PATCH /users/me, admin user management.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.api.dependencies import (
    get_current_admin,
    get_current_user,
    get_manage_user_use_case,
    get_user_service,
)
from src.api.schemas.user_schema import UserResponse, UserRoleUpdateRequest, UserUpdateRequest
from src.application.dto.user_dto import UserDTO
from src.application.services.user_service import UserService
from src.application.use_cases.manage_user_use_case import ManageUserUseCase

router = APIRouter(tags=["users"])


@router.get("/users/me", response_model=UserResponse)
async def get_my_profile(current_user: UserDTO = Depends(get_current_user)) -> UserResponse:
    """Return the currently authenticated user's profile."""
    return UserResponse.from_dto(current_user)


@router.patch("/users/me", response_model=UserResponse)
async def update_my_profile(
    payload: UserUpdateRequest,
    user_service: UserService = Depends(get_user_service),
    current_user: UserDTO = Depends(get_current_user),
) -> UserResponse:
    """Update the currently authenticated user's own profile (username only)."""
    if payload.username is not None:
        updated = await user_service.update_username(current_user.id, payload.username)
        return UserResponse.from_dto(updated)
    return UserResponse.from_dto(current_user)


@router.get("/users", response_model=list[UserResponse])
async def list_users(
    limit: int = 100,
    offset: int = 0,
    use_case: ManageUserUseCase = Depends(get_manage_user_use_case),
    admin: UserDTO = Depends(get_current_admin),
) -> list[UserResponse]:
    """List all users, paginated. Admin only.

    Raises:
        InsufficientPermissionsError (403): if the caller is not an admin.
    """
    users = await use_case.list_users(admin, limit=limit, offset=offset)
    return [UserResponse.from_dto(user) for user in users]


@router.get("/users/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: str,
    use_case: ManageUserUseCase = Depends(get_manage_user_use_case),
    admin: UserDTO = Depends(get_current_admin),
) -> UserResponse:
    """Return a single user by id. Admin only.

    Raises:
        InsufficientPermissionsError (403): if the caller is not an admin.
        EntityNotFoundError (404): if no such user exists.
    """
    user = await use_case.get_user(admin, user_id)
    return UserResponse.from_dto(user)


@router.post("/users/{user_id}/ban", response_model=UserResponse)
async def ban_user(
    user_id: str,
    use_case: ManageUserUseCase = Depends(get_manage_user_use_case),
    admin: UserDTO = Depends(get_current_admin),
) -> UserResponse:
    """Ban a user, revoking bot/dashboard access. Admin only.

    Raises:
        InsufficientPermissionsError (403): if the caller is not an admin.
        EntityNotFoundError (404): if no such user exists.
    """
    user = await use_case.ban_user(admin, user_id)
    return UserResponse.from_dto(user)


@router.post("/users/{user_id}/unban", response_model=UserResponse)
async def unban_user(
    user_id: str,
    use_case: ManageUserUseCase = Depends(get_manage_user_use_case),
    admin: UserDTO = Depends(get_current_admin),
) -> UserResponse:
    """Lift a ban on a user. Admin only.

    Raises:
        InsufficientPermissionsError (403): if the caller is not an admin.
        EntityNotFoundError (404): if no such user exists.
    """
    user = await use_case.unban_user(admin, user_id)
    return UserResponse.from_dto(user)


@router.patch("/users/{user_id}/role", response_model=UserResponse)
async def set_user_role(
    user_id: str,
    payload: UserRoleUpdateRequest,
    use_case: ManageUserUseCase = Depends(get_manage_user_use_case),
    admin: UserDTO = Depends(get_current_admin),
) -> UserResponse:
    """Promote/demote a user's role. Admin only.

    Raises:
        InsufficientPermissionsError (403): if the caller is not an admin.
        EntityNotFoundError (404): if no such user exists.
    """
    user = await use_case.set_role(admin, user_id, payload.role)
    return UserResponse.from_dto(user)
