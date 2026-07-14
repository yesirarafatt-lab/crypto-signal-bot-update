"""
GET /signals, /signals/{id}, /signals/latest, WS /signals/stream.
"""

from __future__ import annotations

import asyncio
from datetime import datetime

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect

from src.api.dependencies import get_current_user, get_signal_history_use_case, get_unit_of_work
from src.api.schemas.signal_schema import SignalListResponse, SignalResponse
from src.application.dto.signal_dto import SignalDTO
from src.application.dto.user_dto import UserDTO
from src.application.use_cases.get_signal_history_use_case import GetSignalHistoryUseCase
from src.core.domain.entities.signal import SignalStatus
from src.core.exceptions.validation_exceptions import ValidationError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.security.jwt_handler import JWTHandler, TokenError, TokenType
from src.utils.validators import parse_symbol

_STREAM_POLL_INTERVAL_SECONDS = 5.0

router = APIRouter(prefix="/signals", tags=["signals"])


@router.get("", response_model=SignalListResponse)
async def list_signals(
    symbol: str | None = Query(default=None, examples=["BTC/USDT"]),
    status_filter: SignalStatus | None = Query(default=None, alias="status"),
    since: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    use_case: GetSignalHistoryUseCase = Depends(get_signal_history_use_case),
    _current_user: UserDTO = Depends(get_current_user),
) -> SignalListResponse:
    """List signals, most recent first, optionally filtered by symbol,
    status, and creation time, paginated by `limit`/`offset`."""
    parsed_symbol = _parse_symbol_or_none(symbol)
    signals = await use_case.execute(
        symbol=parsed_symbol, status=status_filter, since=since, limit=limit, offset=offset
    )
    items = [SignalResponse.from_dto(dto) for dto in signals]
    return SignalListResponse(items=items, total=len(items), limit=limit, offset=offset)


@router.get("/latest", response_model=SignalListResponse)
async def get_latest_signals(
    symbol: str | None = Query(default=None, examples=["BTC/USDT"]),
    limit: int = Query(default=10, ge=1, le=100),
    use_case: GetSignalHistoryUseCase = Depends(get_signal_history_use_case),
    _current_user: UserDTO = Depends(get_current_user),
) -> SignalListResponse:
    """Return the most recently generated signals, newest first."""
    parsed_symbol = _parse_symbol_or_none(symbol)
    signals = await use_case.execute(symbol=parsed_symbol, limit=limit, offset=0)
    items = [SignalResponse.from_dto(dto) for dto in signals]
    return SignalListResponse(items=items, total=len(items), limit=limit, offset=0)


@router.get("/{signal_id}", response_model=SignalResponse)
async def get_signal(
    signal_id: str,
    uow: UnitOfWork = Depends(get_unit_of_work),
    _current_user: UserDTO = Depends(get_current_user),
) -> SignalResponse:
    """Return a single signal by id.

    Raises:
        EntityNotFoundError (404): if no signal with `signal_id` exists.
    """
    signal = await uow.signals.get_by_id(signal_id)
    return SignalResponse.from_dto(SignalDTO.from_entity(signal))


@router.websocket("/stream")
async def stream_signals(websocket: WebSocket) -> None:
    """Push newly created/updated open signals to the client as they appear.

    Authenticated via a `token` query parameter (browsers cannot set custom
    headers on a WebSocket handshake), carrying the same JWT access token
    used for regular HTTP requests. Polls the signal repository on a fixed
    interval rather than requiring a dedicated pub/sub broker, trading a
    few seconds of latency for not introducing new cross-cutting
    infrastructure.
    """
    token = websocket.query_params.get("token")
    if not token or not await _is_valid_access_token(token):
        await websocket.close(code=4401, reason="Missing or invalid access token.")
        return

    await websocket.accept()
    seen_signal_states: dict[str, str] = {}

    try:
        while True:
            async with UnitOfWork() as uow:
                open_signals = await uow.signals.get_open_signals()

            for signal in open_signals:
                dto = SignalDTO.from_entity(signal)
                previous_status = seen_signal_states.get(dto.id)
                if previous_status != dto.status:
                    seen_signal_states[dto.id] = dto.status
                    await websocket.send_json(SignalResponse.from_dto(dto).model_dump(mode="json"))

            await asyncio.sleep(_STREAM_POLL_INTERVAL_SECONDS)
    except WebSocketDisconnect:
        return


async def _is_valid_access_token(token: str) -> bool:
    from src.config.settings import get_settings

    jwt_handler = JWTHandler(get_settings().auth)
    try:
        jwt_handler.decode(token, expected_type=TokenType.ACCESS)
    except TokenError:
        return False
    return True


def _parse_symbol_or_none(symbol: str | None):
    if symbol is None:
        return None
    try:
        return parse_symbol(symbol)
    except ValidationError as exc:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail=str(exc)) from exc
