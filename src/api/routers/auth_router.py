"""
POST /auth/login, /auth/refresh, /auth/logout.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from src.api.dependencies import get_authenticate_user_use_case, get_current_user
from src.api.schemas.auth_schema import LoginRequest, RefreshRequest, TokenResponse
from src.application.dto.user_dto import UserDTO
from src.application.use_cases.authenticate_user_use_case import AuthenticateUserUseCase

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    use_case: AuthenticateUserUseCase = Depends(get_authenticate_user_use_case),
) -> TokenResponse:
    """Authenticate dashboard credentials and issue a fresh access/refresh
    token pair.

    Raises (translated to HTTP by `exception_handlers`):
        InvalidCredentialsError (401), DashboardCredentialsNotSetError (401),
        UserBannedError (403).
    """
    result = await use_case.execute(payload.email, payload.password)
    return TokenResponse(
        access_token=result.tokens.access_token,
        refresh_token=result.tokens.refresh_token,
        token_type=result.tokens.token_type,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest,
    use_case: AuthenticateUserUseCase = Depends(get_authenticate_user_use_case),
) -> TokenResponse:
    """Exchange a valid, unexpired refresh token for a new access token.

    The supplied refresh token itself is returned unchanged alongside the
    new access token; a full re-login is required to rotate the refresh
    token itself.

    Raises (translated to HTTP by `exception_handlers`):
        TokenExpiredError (401), InvalidTokenError (401),
        EntityNotFoundError (404), UserBannedError (403).
    """
    new_access_token = await use_case.refresh(payload.refresh_token)
    return TokenResponse(access_token=new_access_token, refresh_token=payload.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(current_user: UserDTO = Depends(get_current_user)) -> None:
    """Log the current user out.

    Dashboard sessions are stateless JWTs with no server-side token store,
    so there is nothing to revoke server-side; this endpoint exists purely
    so clients have a single, authenticated call to make when a user signs
    out, and to establish the shape for a future token-blocklist if one is
    introduced. The client is responsible for discarding its stored tokens.
    """
    return None
