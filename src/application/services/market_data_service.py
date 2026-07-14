"""
Orchestrates OHLCV/funding/OI/order book/volume collection, caches results.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Protocol, Sequence

from src.application.dto.market_snapshot_dto import MarketSnapshotDTO
from src.core.domain.entities.candle import Candle
from src.core.domain.entities.funding_rate import FundingRate
from src.core.domain.entities.open_interest import OpenInterest
from src.core.domain.entities.order_book import OrderBook
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe
from src.core.exceptions.exchange_exceptions import ExchangeError
from src.core.interfaces.cache_provider import CacheProvider
from src.core.interfaces.candle_repository import CandleRepository
from src.core.interfaces.market_data_provider import MarketDataProvider

logger = logging.getLogger(__name__)

_DEFAULT_CANDLE_LIMIT = 200
_CACHE_KEY_PREFIX = "market_data:candles"
_MIN_CACHE_TTL_SECONDS = 15


class FundingRateRepositoryProtocol(Protocol):
    """The subset of `SqlAlchemyFundingRateRepository` this service depends on."""

    async def get_latest(self, symbol: Symbol, limit: int = 100) -> Sequence[FundingRate]: ...


class OpenInterestRepositoryProtocol(Protocol):
    """The subset of `SqlAlchemyOpenInterestRepository` this service depends on."""

    async def get_latest(self, symbol: Symbol, limit: int = 100) -> Sequence[OpenInterest]: ...


class MarketDataService:
    """Assembles the `MarketSnapshotDTO` the signal-generation pipeline runs
    on: backfills OHLCV from the exchange when the persisted candle history
    is missing or stale (caching the result briefly to avoid redundant
    exchange calls across concurrent analyzer runs), and attaches the
    latest persisted funding-rate/open-interest readings (themselves kept
    fresh out-of-band by the scheduler's poll jobs).

    Order book snapshots are not fetched here: `MarketDataProvider` exposes
    no order-book endpoint, and a point-in-time depth read isn't a time
    series worth persisting like candles are. A caller that has already
    obtained a fresh `OrderBook` (e.g. from a websocket feed) may pass it
    into `build_snapshot` to have it attached for `OrderBookService` to
    analyze downstream; otherwise the snapshot simply omits it.
    """

    def __init__(
        self,
        market_data_provider: MarketDataProvider,
        candle_repository: CandleRepository,
        funding_rate_repository: FundingRateRepositoryProtocol | None = None,
        open_interest_repository: OpenInterestRepositoryProtocol | None = None,
        cache_provider: CacheProvider | None = None,
        candle_limit: int = _DEFAULT_CANDLE_LIMIT,
    ) -> None:
        self._provider = market_data_provider
        self._candles = candle_repository
        self._funding_rates = funding_rate_repository
        self._open_interests = open_interest_repository
        self._cache = cache_provider
        self._candle_limit = candle_limit

    async def build_snapshot(
        self,
        symbol: Symbol,
        timeframe: Timeframe,
        order_book: OrderBook | None = None,
    ) -> MarketSnapshotDTO:
        """Assemble a `MarketSnapshotDTO` for `symbol`/`timeframe`.

        Raises:
            ExchangeError: if no usable candle history exists (neither a
                sufficiently fresh persisted set nor a live exchange fetch
                could be obtained).
        """
        candles = await self._get_candles(symbol, timeframe)
        funding_rate = await self._get_latest_funding_rate(symbol)
        open_interest = await self._get_latest_open_interest(symbol)

        return MarketSnapshotDTO(
            symbol=symbol,
            timeframe=timeframe,
            candles=list(candles),
            snapshot_at=datetime.now(timezone.utc),
            order_book=order_book,
            funding_rate=funding_rate,
            open_interest=open_interest,
        )

    async def _get_candles(self, symbol: Symbol, timeframe: Timeframe) -> Sequence[Candle]:
        cached = await self._get_cached_candles(symbol, timeframe)
        if cached is not None:
            return cached

        persisted = await self._candles.get_latest(symbol, timeframe, limit=self._candle_limit)
        if self._is_fresh(persisted, timeframe):
            await self._cache_candles(symbol, timeframe, persisted)
            return persisted

        try:
            fetched = await self._fetch_and_persist_candles(symbol, timeframe)
        except ExchangeError:
            if persisted:
                logger.warning(
                    "OHLCV fetch failed for %s/%s; falling back to %d stale persisted "
                    "candle(s).",
                    symbol,
                    timeframe,
                    len(persisted),
                )
                return persisted
            raise

        if not fetched:
            if persisted:
                return persisted
            raise ExchangeError(
                f"No candle data available for {symbol}/{timeframe} from either the "
                "exchange or persisted history."
            )

        await self._cache_candles(symbol, timeframe, fetched)
        return fetched

    async def _fetch_and_persist_candles(
        self, symbol: Symbol, timeframe: Timeframe
    ) -> Sequence[Candle]:
        rows = await self._provider.fetch_ohlcv(
            symbol.value, timeframe.value, limit=self._candle_limit
        )
        candles = [self._row_to_candle(symbol, timeframe, row) for row in rows]
        if candles:
            await self._candles.save_many(candles)
        return candles

    @staticmethod
    def _row_to_candle(symbol: Symbol, timeframe: Timeframe, row: Sequence[float]) -> Candle:
        timestamp_ms, open_, high, low, close, volume = row[:6]
        return Candle(
            symbol=symbol,
            timeframe=timeframe,
            timestamp=datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc),
            open=float(open_),
            high=float(high),
            low=float(low),
            close=float(close),
            volume=float(volume),
        )

    @staticmethod
    def _is_fresh(candles: Sequence[Candle], timeframe: Timeframe) -> bool:
        """True if the most recent candle is no older than two full periods
        of `timeframe`, i.e. at most one candle "late"."""
        if not candles:
            return False
        latest_timestamp = candles[-1].timestamp
        if latest_timestamp.tzinfo is None:
            latest_timestamp = latest_timestamp.replace(tzinfo=timezone.utc)
        age_seconds = (datetime.now(timezone.utc) - latest_timestamp).total_seconds()
        return age_seconds <= timeframe.seconds * 2

    async def _get_cached_candles(
        self, symbol: Symbol, timeframe: Timeframe
    ) -> Sequence[Candle] | None:
        if self._cache is None:
            return None
        cached = await self._cache.get(self._cache_key(symbol, timeframe))
        return cached if cached else None

    async def _cache_candles(
        self, symbol: Symbol, timeframe: Timeframe, candles: Sequence[Candle]
    ) -> None:
        if self._cache is None or not candles:
            return
        ttl = max(_MIN_CACHE_TTL_SECONDS, timeframe.seconds // 2)
        await self._cache.set(self._cache_key(symbol, timeframe), list(candles), ttl_seconds=ttl)

    @staticmethod
    def _cache_key(symbol: Symbol, timeframe: Timeframe) -> str:
        return f"{_CACHE_KEY_PREFIX}:{symbol.value}:{timeframe.value}"

    async def _get_latest_funding_rate(self, symbol: Symbol) -> FundingRate | None:
        if self._funding_rates is None:
            return None
        rates = await self._funding_rates.get_latest(symbol, limit=1)
        return rates[-1] if rates else None

    async def _get_latest_open_interest(self, symbol: Symbol) -> OpenInterest | None:
        if self._open_interests is None:
            return None
        readings = await self._open_interests.get_latest(symbol, limit=1)
        return readings[-1] if readings else None
