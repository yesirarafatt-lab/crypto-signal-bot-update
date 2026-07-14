"""
CRUD /users/me/subscriptions.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from src.api.dependencies import (
    get_current_user,
    get_subscribe_user_use_case,
    get_subscription_service,
    get_unit_of_work,
    get_unsubscribe_user_use_case,
)
from src.api.schemas.subscription_schema import SubscriptionCreateRequest, SubscriptionResponse
from src.application.dto.user_dto import UserDTO
from src.application.services.subscription_service import SubscriptionService
from src.application.use_cases.subscribe_user_use_case import SubscribeUserUseCase
from src.application.use_cases.unsubscribe_user_use_case import UnsubscribeUserUseCase
from src.core.domain.value_objects.symbol import Symbol
from src.core.exceptions.validation_exceptions import ValidationError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.security.permissions import PermissionDeniedError
from src.utils.validators import parse_timeframe

router = APIRouter(prefix="/users/me/subscriptions", tags=["subscriptions"])


@router.get("", response_model=list[SubscriptionResponse])
async def list_my_subscriptions(
    active_only: bool = True,
    subscription_service: SubscriptionService = Depends(get_subscription_service),
    current_user: UserDTO = Depends(get_current_user),
) -> list[SubscriptionResponse]:
    """List the current user's symbol/timeframe subscriptions."""
    subscriptions = await subscription_service.list_subscriptions(
        current_user.id, active_only=active_only
    )
    return [SubscriptionResponse.from_dto(dto) for dto in subscriptions]


@router.post("", response_model=SubscriptionResponse, status_code=status.HTTP_201_CREATED)
async def create_subscription(
    payload: SubscriptionCreateRequest,
    use_case: SubscribeUserUseCase = Depends(get_subscribe_user_use_case),
    current_user: UserDTO = Depends(get_current_user),
) -> SubscriptionResponse:
    """Subscribe the current user to a symbol/timeframe's signal notifications.

    Raises:
        UserBannedError (403): if the current user is banned.
        422: if `symbol`/`timeframe` are malformed.
    """
    try:
        timeframe = parse_timeframe(payload.timeframe)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    subscription = await use_case.execute(current_user.id, Symbol(payload.symbol), timeframe)
    return SubscriptionResponse.from_dto(subscription)


@router.delete("/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_subscription(
    subscription_id: str,
    uow: UnitOfWork = Depends(get_unit_of_work),
    unsubscribe_use_case: UnsubscribeUserUseCase = Depends(get_unsubscribe_user_use_case),
    current_user: UserDTO = Depends(get_current_user),
) -> None:
    """Deactivate one of the current user's subscriptions by id.

    Raises:
        EntityNotFoundError (404): if no subscription with this id exists.
        PermissionDeniedError (403): if the subscription belongs to another user.
    """
    subscription = await uow.subscriptions.get_by_id(subscription_id)
    if subscription.user_id != current_user.id:
        raise PermissionDeniedError(
            f"User '{current_user.id}' may not modify subscription '{subscription_id}'."
        )
    await unsubscribe_use_case.execute(current_user.id, subscription.symbol, subscription.timeframe)
    return None
