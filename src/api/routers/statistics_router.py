"""
GET /statistics/daily, /statistics/summary, /statistics/equity-curve.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.api.dependencies import (
    get_current_user,
    get_performance_summary_use_case,
    get_statistics_service,
)
from src.api.schemas.performance_schema import PerformanceSummaryResponse
from src.api.schemas.statistics_schema import DailyStatisticsResponse, EquityCurvePoint
from src.application.dto.user_dto import UserDTO
from src.application.services.statistics_aggregation_service import (
    StatisticsAggregationService,
)
from src.application.use_cases.get_performance_summary_use_case import (
    GetPerformanceSummaryUseCase,
)

router = APIRouter(prefix="/statistics", tags=["statistics"])


@router.get("/daily", response_model=DailyStatisticsResponse)
async def get_daily_statistics(
    trade_date: date = Query(...),
    statistics_service: StatisticsAggregationService = Depends(get_statistics_service),
    _current_user: UserDTO = Depends(get_current_user),
) -> DailyStatisticsResponse:
    """Return the precomputed statistics rollup for a single day.

    Raises:
        404: if `trade_date` has not yet been aggregated by the scheduler's
            statistics-rollup job.
    """
    daily = await statistics_service.get_day(trade_date)
    if daily is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No statistics have been aggregated for {trade_date}.",
        )
    return DailyStatisticsResponse.from_dto(daily)


@router.get("/summary", response_model=PerformanceSummaryResponse)
async def get_statistics_summary(
    start_date: date = Query(...),
    end_date: date = Query(...),
    use_case: GetPerformanceSummaryUseCase = Depends(get_performance_summary_use_case),
    _current_user: UserDTO = Depends(get_current_user),
) -> PerformanceSummaryResponse:
    """Return the aggregated performance summary over [start_date, end_date]."""
    summary = await use_case.execute(start_date, end_date)
    return PerformanceSummaryResponse.from_dto(summary)


@router.get("/equity-curve", response_model=list[EquityCurvePoint])
async def get_equity_curve(
    start_date: date = Query(...),
    end_date: date = Query(...),
    statistics_service: StatisticsAggregationService = Depends(get_statistics_service),
    _current_user: UserDTO = Depends(get_current_user),
) -> list[EquityCurvePoint]:
    """Return the cumulative-PnL equity curve over [start_date, end_date],
    one point per already-aggregated day, ascending by date."""
    daily_rollups = await statistics_service.get_range(start_date, end_date)

    points: list[EquityCurvePoint] = []
    cumulative_pnl = 0.0
    cumulative_pnl_percent = 0.0
    for day in daily_rollups:
        cumulative_pnl += day.total_pnl
        cumulative_pnl_percent += day.total_pnl_percent
        points.append(
            EquityCurvePoint(
                trade_date=day.trade_date,
                daily_pnl=day.total_pnl,
                cumulative_pnl=cumulative_pnl,
                cumulative_pnl_percent=cumulative_pnl_percent,
            )
        )
    return points
