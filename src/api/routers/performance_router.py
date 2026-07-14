"""
GET /performance/win-rate, /performance/r-multiple, /performance/by-symbol.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, Query

from src.api.dependencies import (
    get_current_user,
    get_performance_summary_use_case,
    get_unit_of_work,
)
from src.api.schemas.performance_schema import SymbolPerformanceResponse
from src.application.dto.user_dto import UserDTO
from src.application.use_cases.get_performance_summary_use_case import (
    GetPerformanceSummaryUseCase,
)
from src.infrastructure.database.unit_of_work import UnitOfWork

router = APIRouter(prefix="/performance", tags=["performance"])


@router.get("/win-rate")
async def get_win_rate(
    start_date: date = Query(...),
    end_date: date = Query(...),
    use_case: GetPerformanceSummaryUseCase = Depends(get_performance_summary_use_case),
    _current_user: UserDTO = Depends(get_current_user),
) -> dict[str, object]:
    """Return the aggregate win rate over [start_date, end_date]."""
    summary = await use_case.execute(start_date, end_date)
    return {
        "start_date": summary.start_date,
        "end_date": summary.end_date,
        "total_signals": summary.total_signals,
        "wins": summary.wins,
        "losses": summary.losses,
        "win_rate": summary.win_rate,
    }


@router.get("/r-multiple")
async def get_r_multiple(
    start_date: date = Query(...),
    end_date: date = Query(...),
    use_case: GetPerformanceSummaryUseCase = Depends(get_performance_summary_use_case),
    _current_user: UserDTO = Depends(get_current_user),
) -> dict[str, object]:
    """Return the average R-multiple over [start_date, end_date]."""
    summary = await use_case.execute(start_date, end_date)
    return {
        "start_date": summary.start_date,
        "end_date": summary.end_date,
        "total_signals": summary.total_signals,
        "avg_r_multiple": summary.avg_r_multiple,
    }


@router.get("/by-symbol", response_model=list[SymbolPerformanceResponse])
async def get_performance_by_symbol(
    start_date: date = Query(...),
    end_date: date = Query(...),
    uow: UnitOfWork = Depends(get_unit_of_work),
    _current_user: UserDTO = Depends(get_current_user),
) -> list[SymbolPerformanceResponse]:
    """Return win rate, PnL, and average R-multiple broken down by symbol
    over [start_date, end_date]."""
    start = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    end = datetime.combine(end_date, time.max, tzinfo=timezone.utc)
    trade_results = await uow.trade_results.get_closed_between(start, end)

    by_symbol: dict[str, list] = defaultdict(list)
    for result in trade_results:
        by_symbol[result.symbol.value].append(result)

    responses: list[SymbolPerformanceResponse] = []
    for symbol, results in sorted(by_symbol.items()):
        total = len(results)
        wins = sum(1 for result in results if result.is_win)
        losses = sum(1 for result in results if result.is_loss)
        responses.append(
            SymbolPerformanceResponse(
                symbol=symbol,
                total_trades=total,
                wins=wins,
                losses=losses,
                win_rate=(wins / total) if total else 0.0,
                total_pnl=sum(result.pnl for result in results),
                avg_r_multiple=(sum(result.r_multiple for result in results) / total) if total else 0.0,
            )
        )
    return responses
