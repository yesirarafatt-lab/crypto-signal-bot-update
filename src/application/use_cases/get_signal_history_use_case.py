"""
Retrieves paginated signal history.
"""

from __future__ import annotations

from datetime import datetime
from typing import Sequence

from src.application.dto.signal_dto import SignalDTO
from src.core.domain.entities.signal import SignalStatus
from src.core.domain.value_objects.symbol import Symbol
from src.core.interfaces.signal_repository import SignalRepository


class GetSignalHistoryUseCase:
    """Retrieves past signals for the dashboard API and Telegram `/history`
    command, converting each to a `SignalDTO` so callers never need to know
    about the domain `Signal` entity or its value objects.
    """

    def __init__(self, signal_repository: SignalRepository) -> None:
        self._signals = signal_repository

    async def execute(
        self,
        symbol: Symbol | None = None,
        status: SignalStatus | None = None,
        since: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[SignalDTO]:
        """Return past signals, most recent first, filtered by any
        combination of `symbol`, `status`, and `since`, paginated by
        `limit`/`offset`."""
        signals = await self._signals.get_history(
            symbol=symbol, status=status, since=since, limit=limit, offset=offset
        )
        return [SignalDTO.from_entity(signal) for signal in signals]
