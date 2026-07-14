"""
Periodic funding rate polling.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Sequence

from src.core.domain.entities.funding_rate import FundingRate
from src.core.domain.value_objects.symbol import Symbol
from src.core.exceptions.exchange_exceptions import ExchangeError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.exchanges.ccxt_exchange_client import CCXTExchangeClient

logger = logging.getLogger(__name__)

DEFAULT_SYMBOLS: tuple[Symbol, ...] = (Symbol("BTC/USDT"), Symbol("ETH/USDT"))


@dataclass(frozen=True, slots=True)
class FundingRatePollResult:
    """The outcome of one funding-rate poll cycle."""

    polled_symbols: int
    saved: int
    failed_symbols: tuple[str, ...]


async def run_funding_rate_poll_job(
    exchange_client: CCXTExchangeClient, symbols: Sequence[Symbol] = DEFAULT_SYMBOLS
) -> FundingRatePollResult:
    """Fetch the latest funding rate for each symbol in `symbols` and persist it.

    `MarketDataProvider` (the port `MarketDataService` depends on) exposes
    no funding-rate endpoint -- only ticker/OHLCV -- so this job talks to
    the underlying ccxt Bybit exchange bound to `exchange_client` directly,
    reusing that client's connection, rate limiting, retry policy, and
    error translation via its `_call` helper rather than duplicating them.
    `exchange_client` must already be connected (`connect()` called).
    """
    saved = 0
    failed: list[str] = []

    async with UnitOfWork() as uow:
        for symbol in symbols:
            try:
                funding_rate = await _fetch_funding_rate(exchange_client, symbol)
            except ExchangeError as exc:
                logger.warning("Funding rate fetch failed for %s: %s", symbol, exc)
                failed.append(symbol.value)
                continue

            if funding_rate is None:
                failed.append(symbol.value)
                continue

            await uow.funding_rates.save(funding_rate)
            saved += 1

    logger.info(
        "Funding rate poll complete: %d/%d symbol(s) saved (%d failed).",
        saved,
        len(symbols),
        len(failed),
    )
    return FundingRatePollResult(
        polled_symbols=len(symbols), saved=saved, failed_symbols=tuple(failed)
    )


async def _fetch_funding_rate(
    exchange_client: CCXTExchangeClient, symbol: Symbol
) -> FundingRate | None:
    ccxt_exchange = exchange_client._require_exchange()  # noqa: SLF001 - see module docstring.
    ccxt_symbol = exchange_client._symbol_normalizer.to_ccxt(  # noqa: SLF001
        symbol.value, exchange_client._settings.default_market_type  # noqa: SLF001
    )
    raw = await exchange_client._call(  # noqa: SLF001
        "fetch_funding_rate", ccxt_exchange.fetch_funding_rate, ccxt_symbol
    )
    rate = raw.get("fundingRate")
    if rate is None:
        return None

    timestamp_ms = raw.get("timestamp")
    timestamp = (
        datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
        if timestamp_ms is not None
        else datetime.now(timezone.utc)
    )
    next_funding_ms = raw.get("nextFundingTimestamp") or raw.get("fundingTimestamp")
    next_funding_time = (
        datetime.fromtimestamp(next_funding_ms / 1000, tz=timezone.utc)
        if next_funding_ms is not None
        else None
    )

    return FundingRate(
        symbol=symbol,
        rate=float(rate),
        timestamp=timestamp,
        next_funding_time=next_funding_time,
    )
