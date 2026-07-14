"""
Computes/rolls up daily_statistics from trade_results.
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Protocol, Sequence

from src.application.dto.daily_statistics_dto import DailyStatisticsDTO
from src.core.domain.entities.trade_result import TradeResult
from src.core.domain.value_objects.symbol import Symbol


class TradeResultRepositoryProtocol(Protocol):
    """The subset of `SqlAlchemyTradeResultRepository` this service depends on."""

    async def get_closed_between(
        self, start: datetime, end: datetime
    ) -> Sequence[TradeResult]: ...

    async def get_history(
        self,
        symbol: Symbol | None = None,
        since: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[TradeResult]: ...


class StatisticsRepositoryProtocol(Protocol):
    """The subset of `SqlAlchemyStatisticsRepository` this service depends on."""

    async def upsert_daily(self, stats: dict) -> None: ...

    async def get_by_date(self, trade_date: date) -> object | None: ...

    async def get_range(self, start: date, end: date) -> Sequence[object]: ...


class StatisticsAggregationService:
    """Rolls up closed `TradeResult`s into precomputed `daily_statistics`
    rows, for fast dashboard/reporting reads without scanning trade history
    on every request.
    """

    def __init__(
        self,
        trade_result_repository: TradeResultRepositoryProtocol,
        statistics_repository: StatisticsRepositoryProtocol,
    ) -> None:
        self._trade_results = trade_result_repository
        self._statistics = statistics_repository

    async def aggregate_day(self, trade_date: date) -> DailyStatisticsDTO:
        """Recompute and persist the rollup for `trade_date` from every
        trade result closed that day (UTC), then return it.

        Idempotent: re-running for an already-aggregated date overwrites
        the existing row with a freshly computed one.
        """
        start = datetime.combine(trade_date, time.min, tzinfo=timezone.utc)
        end = datetime.combine(trade_date, time.max, tzinfo=timezone.utc)
        results = await self._trade_results.get_closed_between(start, end)

        values = self._compute(trade_date, results)
        await self._statistics.upsert_daily(values)
        return DailyStatisticsDTO.from_values(values)

    async def get_day(self, trade_date: date) -> DailyStatisticsDTO | None:
        """Return the precomputed rollup for `trade_date`, or None if it
        has not been aggregated yet."""
        model = await self._statistics.get_by_date(trade_date)
        return DailyStatisticsDTO.from_model(model) if model is not None else None

    async def get_range(self, start: date, end: date) -> list[DailyStatisticsDTO]:
        """Return precomputed rollups for every aggregated date in
        [start, end], ascending by date."""
        models = await self._statistics.get_range(start, end)
        return [DailyStatisticsDTO.from_model(model) for model in models]

    def _compute(self, trade_date: date, results: Sequence[TradeResult]) -> dict:
        total = len(results)
        wins = sum(1 for result in results if result.is_win)
        losses = sum(1 for result in results if result.is_loss)
        r_multiples = [result.r_multiple for result in results]
        pnls = [result.pnl for result in results]

        return {
            "trade_date": trade_date,
            "total_signals": total,
            "wins": wins,
            "losses": losses,
            "win_rate": (wins / total) if total else 0.0,
            "total_pnl": sum(pnls),
            "total_pnl_percent": sum(result.pnl_percent for result in results),
            "avg_r_multiple": (sum(r_multiples) / total) if total else 0.0,
            "best_trade_pnl": max(pnls, default=0.0),
            "worst_trade_pnl": min(pnls, default=0.0),
        }
