"""
Maps domain exceptions to HTTP status codes + consistent error JSON.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.api.schemas.common_schema import ErrorResponse
from src.core.exceptions.auth_exceptions import (
    AuthError,
    DashboardCredentialsNotSetError,
    InsufficientPermissionsError,
    InvalidCredentialsError,
    UserBannedError,
)
from src.core.exceptions.exchange_exceptions import ExchangeError
from src.core.exceptions.repository_exceptions import (
    ConcurrencyConflictError,
    DuplicateEntityError,
    EntityNotFoundError,
    RepositoryError,
)
from src.core.exceptions.risk_exceptions import RiskError
from src.core.exceptions.signal_exceptions import SignalError, SignalNotFoundError
from src.core.exceptions.subscription_exceptions import (
    SubscriptionError,
    SubscriptionNotFoundError,
)
from src.core.exceptions.validation_exceptions import ValidationError
from src.infrastructure.security.jwt_handler import InvalidTokenError, TokenError, TokenExpiredError
from src.infrastructure.security.permissions import PermissionDeniedError

logger = logging.getLogger(__name__)


def _error_response(
    status_code: int, error: str, message: str, detail: str | None = None
) -> JSONResponse:
    body = ErrorResponse(error=error, message=message, detail=detail)
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


def register_exception_handlers(app: FastAPI) -> None:
    """Register every domain-exception -> HTTP response mapping on `app`.

    Kept centralized so routers raise plain domain exceptions and never
    construct `HTTPException` themselves, keeping the API layer thin and
    every error response body consistently shaped as `ErrorResponse`.

    FastAPI/Starlette resolve the handler for a raised exception by walking
    its type's MRO and using the most specific registered ancestor, so
    subclass handlers registered here (e.g. `SignalNotFoundError`) always
    take precedence over their broader base-class handler (e.g. `SignalError`)
    regardless of registration order.
    """

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            error="validation_error",
            message="Request validation failed.",
            detail=str(exc.errors()),
        )

    @app.exception_handler(InvalidCredentialsError)
    async def handle_invalid_credentials(
        request: Request, exc: InvalidCredentialsError
    ) -> JSONResponse:
        return _error_response(status.HTTP_401_UNAUTHORIZED, "invalid_credentials", str(exc))

    @app.exception_handler(DashboardCredentialsNotSetError)
    async def handle_no_dashboard_credentials(
        request: Request, exc: DashboardCredentialsNotSetError
    ) -> JSONResponse:
        return _error_response(status.HTTP_401_UNAUTHORIZED, "credentials_not_set", str(exc))

    @app.exception_handler(UserBannedError)
    async def handle_user_banned(request: Request, exc: UserBannedError) -> JSONResponse:
        return _error_response(status.HTTP_403_FORBIDDEN, "user_banned", str(exc))

    @app.exception_handler(InsufficientPermissionsError)
    async def handle_insufficient_permissions(
        request: Request, exc: InsufficientPermissionsError
    ) -> JSONResponse:
        return _error_response(status.HTTP_403_FORBIDDEN, "insufficient_permissions", str(exc))

    @app.exception_handler(PermissionDeniedError)
    async def handle_permission_denied(
        request: Request, exc: PermissionDeniedError
    ) -> JSONResponse:
        return _error_response(status.HTTP_403_FORBIDDEN, "permission_denied", str(exc))

    @app.exception_handler(TokenExpiredError)
    async def handle_token_expired(request: Request, exc: TokenExpiredError) -> JSONResponse:
        return _error_response(status.HTTP_401_UNAUTHORIZED, "token_expired", str(exc))

    @app.exception_handler(InvalidTokenError)
    async def handle_invalid_token(request: Request, exc: InvalidTokenError) -> JSONResponse:
        return _error_response(status.HTTP_401_UNAUTHORIZED, "invalid_token", str(exc))

    @app.exception_handler(TokenError)
    async def handle_token_error(request: Request, exc: TokenError) -> JSONResponse:
        return _error_response(status.HTTP_401_UNAUTHORIZED, "token_error", str(exc))

    @app.exception_handler(AuthError)
    async def handle_auth_error(request: Request, exc: AuthError) -> JSONResponse:
        return _error_response(status.HTTP_401_UNAUTHORIZED, "auth_error", str(exc))

    @app.exception_handler(SignalNotFoundError)
    async def handle_signal_not_found(
        request: Request, exc: SignalNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, "signal_not_found", str(exc))

    @app.exception_handler(SubscriptionNotFoundError)
    async def handle_subscription_not_found(
        request: Request, exc: SubscriptionNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, "subscription_not_found", str(exc))

    @app.exception_handler(EntityNotFoundError)
    async def handle_entity_not_found(request: Request, exc: EntityNotFoundError) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, "not_found", str(exc))

    @app.exception_handler(DuplicateEntityError)
    async def handle_duplicate_entity(
        request: Request, exc: DuplicateEntityError
    ) -> JSONResponse:
        return _error_response(status.HTTP_409_CONFLICT, "duplicate_entity", str(exc))

    @app.exception_handler(ConcurrencyConflictError)
    async def handle_concurrency_conflict(
        request: Request, exc: ConcurrencyConflictError
    ) -> JSONResponse:
        return _error_response(status.HTTP_409_CONFLICT, "concurrency_conflict", str(exc))

    @app.exception_handler(RepositoryError)
    async def handle_repository_error(request: Request, exc: RepositoryError) -> JSONResponse:
        logger.error("Unhandled repository error: %s", exc, exc_info=exc)
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR, "repository_error", str(exc)
        )

    @app.exception_handler(SignalError)
    async def handle_signal_error(request: Request, exc: SignalError) -> JSONResponse:
        return _error_response(status.HTTP_400_BAD_REQUEST, "signal_error", str(exc))

    @app.exception_handler(SubscriptionError)
    async def handle_subscription_error(
        request: Request, exc: SubscriptionError
    ) -> JSONResponse:
        return _error_response(status.HTTP_400_BAD_REQUEST, "subscription_error", str(exc))

    @app.exception_handler(RiskError)
    async def handle_risk_error(request: Request, exc: RiskError) -> JSONResponse:
        return _error_response(status.HTTP_400_BAD_REQUEST, "risk_error", str(exc))

    @app.exception_handler(ValidationError)
    async def handle_validation_domain_error(
        request: Request, exc: ValidationError
    ) -> JSONResponse:
        return _error_response(status.HTTP_400_BAD_REQUEST, "validation_error", str(exc))

    @app.exception_handler(ExchangeError)
    async def handle_exchange_error(request: Request, exc: ExchangeError) -> JSONResponse:
        logger.error("Unhandled exchange error: %s", exc, exc_info=exc)
        return _error_response(status.HTTP_502_BAD_GATEWAY, "exchange_error", str(exc))

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled exception while processing %s %s", request.method, request.url.path
        )
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            "An unexpected error occurred.",
        )
