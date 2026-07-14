"""
GET /history/trades, /history/signals.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.dependencies import get_current_user, get_signal_history_use_case, get_unit_of_work
from src.api.schemas.common_schema import PaginatedResponse
from src.api.schemas.signal_schema import SignalResponse
from src.api.schemas.trade_history_schema import TradeResultResponse
from src.application.dto.signal_dto import SignalDTO
from src.application.dto.user_dto import UserDTO
from src.application.use_cases.get_signal_history_use_case import GetSignalHistoryUseCase
from src.core.domain.entities.signal import SignalStatus
from src.core.exceptions.validation_exceptions import ValidationError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.utils.validators import parse_symbol

router = APIRouter(prefix="/history", tags=["history"])


@router.get("/trades", response_model=PaginatedResponse[TradeResultResponse])
async def get_trade_history(
    symbol: str | None = Query(default=None, examples=["BTC/USDT"]),
    since: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    uow: UnitOfWork = Depends(get_unit_of_work),
    _current_user: UserDTO = Depends(get_current_user),
) -> PaginatedResponse[TradeResultResponse]:
    """List closed trade results, most recently closed first, optionally
    filtered by symbol and closed-since time, paginated by `limit`/`offset`."""
    parsed_symbol = _parse_symbol_or_none(symbol)
    trade_results = await uow.trade_results.get_history(
        symbol=parsed_symbol, since=since, limit=limit, offset=offset
    )
    items = [TradeResultResponse.from_entity(result) for result in trade_results]
    return PaginatedResponse[TradeResultResponse](
        items=items, total=len(items), limit=limit, offset=offset
    )


@router.get("/signals", response_model=PaginatedResponse[SignalResponse])
async def get_signal_history(
    symbol: str | None = Query(default=None, examples=["BTC/USDT"]),
    status_filter: SignalStatus | None = Query(default=None, alias="status"),
    since: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    use_case: GetSignalHistoryUseCase = Depends(get_signal_history_use_case),
    _current_user: UserDTO = Depends(get_current_user),
) -> PaginatedResponse[SignalResponse]:
    """List past signals (any status), most recent first, optionally
    filtered by symbol, status, and creation time."""
    parsed_symbol = _parse_symbol_or_none(symbol)
    signals: list[SignalDTO] = list(
        await use_case.execute(
            symbol=parsed_symbol, status=status_filter, since=since, limit=limit, offset=offset
        )
    )
    items = [SignalResponse.from_dto(dto) for dto in signals]
    return PaginatedResponse[SignalResponse](items=items, total=len(items), limit=limit, offset=offset)


def _parse_symbol_or_none(symbol: str | None):
    if symbol is None:
        return None
    try:
        return parse_symbol(symbol)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
