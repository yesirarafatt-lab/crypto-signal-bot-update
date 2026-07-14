"""
Aggregates liquidation events (clusters, cascade detection).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol, Sequence

from src.application.dto.liquidation_cluster_dto import LiquidationClusterDTO
from src.core.domain.entities.liquidation_event import LiquidationEvent
from src.core.domain.value_objects.symbol import Symbol


class LiquidationRepositoryProtocol(Protocol):
    """The subset of `SqlAlchemyLiquidationRepository` this service depends
    on. No `core.interfaces` port is defined for `LiquidationEvent` (see
    that repository's docstring); this local `Protocol` avoids importing
    the infrastructure class directly."""

    async def save(self, event: LiquidationEvent) -> None: ...

    async def save_many(self, events: Sequence[LiquidationEvent]) -> None: ...

    async def get_recent(
        self, symbol: Symbol, since: datetime, limit: int = 500
    ) -> Sequence[LiquidationEvent]: ...

    async def delete_older_than(self, cutoff: datetime) -> int: ...


class LiquidationService:
    """Ingests streamed `LiquidationEvent`s and aggregates them into
    same-side, time-windowed clusters, flagging cascades (a large,
    fast pile-up of forced liquidations that often precedes a sharp
    reversal or continuation move).

    Clustering is a simple greedy pass: consecutive events (ordered by
    time) are grouped together as long as they share a side and each falls
    within `cluster_window` of the cluster's first event. A cluster is a
    cascade once it accumulates at least `cascade_min_events` events and
    `cascade_notional_threshold` in total notional value.
    """

    def __init__(
        self,
        repository: LiquidationRepositoryProtocol,
        cluster_window: timedelta = timedelta(minutes=5),
        cascade_notional_threshold: float = 1_000_000.0,
        cascade_min_events: int = 5,
    ) -> None:
        self._repository = repository
        self._cluster_window = cluster_window
        self._cascade_notional_threshold = cascade_notional_threshold
        self._cascade_min_events = cascade_min_events

    async def record(self, event: LiquidationEvent) -> None:
        """Persist a single liquidation event as it arrives from the stream."""
        await self._repository.save(event)

    async def record_many(self, events: Sequence[LiquidationEvent]) -> None:
        """Persist a batch of liquidation events."""
        if events:
            await self._repository.save_many(events)

    async def get_recent_clusters(
        self, symbol: Symbol, lookback: timedelta = timedelta(minutes=15)
    ) -> list[LiquidationClusterDTO]:
        """Return same-side liquidation clusters for `symbol` within
        `lookback` of now, oldest first."""
        since = datetime.now(timezone.utc) - lookback
        events = await self._repository.get_recent(symbol, since)
        return self._cluster(events)

    async def detect_cascade(
        self, symbol: Symbol, lookback: timedelta = timedelta(minutes=15)
    ) -> LiquidationClusterDTO | None:
        """Return the most recent cascade-flagged cluster for `symbol`
        within `lookback`, or None if no cluster currently qualifies."""
        clusters = await self.get_recent_clusters(symbol, lookback)
        for cluster in reversed(clusters):
            if cluster.is_cascade:
                return cluster
        return None

    async def purge_older_than(self, cutoff: datetime) -> int:
        """Delete liquidation events older than `cutoff`. Returns the
        number of rows deleted."""
        return await self._repository.delete_older_than(cutoff)

    def _cluster(self, events: Sequence[LiquidationEvent]) -> list[LiquidationClusterDTO]:
        clusters: list[LiquidationClusterDTO] = []
        current: list[LiquidationEvent] = []

        for event in events:
            if current and (
                event.side != current[0].side
                or event.timestamp - current[0].timestamp > self._cluster_window
            ):
                clusters.append(self._build_cluster(current))
                current = []
            current.append(event)

        if current:
            clusters.append(self._build_cluster(current))
        return clusters

    def _build_cluster(self, events: Sequence[LiquidationEvent]) -> LiquidationClusterDTO:
        total_notional = sum(event.notional_value for event in events)
        total_quantity = sum(event.quantity for event in events)
        average_price = (
            sum(event.price * event.quantity for event in events) / total_quantity
            if total_quantity
            else events[0].price
        )
        is_cascade = (
            len(events) >= self._cascade_min_events
            and total_notional >= self._cascade_notional_threshold
        )
        return LiquidationClusterDTO(
            symbol=events[0].symbol,
            side=events[0].side,
            event_count=len(events),
            total_notional=total_notional,
            average_price=average_price,
            started_at=events[0].timestamp,
            ended_at=events[-1].timestamp,
            is_cascade=is_cascade,
        )
