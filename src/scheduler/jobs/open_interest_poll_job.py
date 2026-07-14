"""
Periodic open interest polling.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Sequence

from src.core.domain.entities.open_interest import OpenInterest
from src.core.domain.value_objects.symbol import Symbol
from src.core.exceptions.exchange_exceptions import ExchangeError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.exchanges.ccxt_exchange_client import CCXTExchangeClient

logger = logging.getLogger(__name__)

DEFAULT_SYMBOLS: tuple[Symbol, ...] = (Symbol("BTC/USDT"), Symbol("ETH/USDT"))


@dataclass(frozen=True, slots=True)
class OpenInterestPollResult:
    """The outcome of one open-interest poll cycle."""

    polled_symbols: int
    saved: int
    failed_symbols: tuple[str, ...]


async def run_open_interest_poll_job(
    exchange_client: CCXTExchangeClient, symbols: Sequence[Symbol] = DEFAULT_SYMBOLS
) -> OpenInterestPollResult:
    """Fetch the latest open interest for each symbol in `symbols` and persist it.

    `MarketDataProvider` exposes no open-interest endpoint, so, like
    `funding_rate_poll_job`, this job reuses `exchange_client`'s already
    connected, rate-limited, retrying ccxt Bybit instance directly rather
    than duplicating that infrastructure. `exchange_client` must already
    be connected (`connect()` called).
    """
    saved = 0
    failed: list[str] = []

    async with UnitOfWork() as uow:
        for symbol in symbols:
            try:
                open_interest = await _fetch_open_interest(exchange_client, symbol)
            except ExchangeError as exc:
                logger.warning("Open interest fetch failed for %s: %s", symbol, exc)
                failed.append(symbol.value)
                continue

            if open_interest is None:
                failed.append(symbol.value)
                continue

            await uow.open_interest.save(open_interest)
            saved += 1

    logger.info(
        "Open interest poll complete: %d/%d symbol(s) saved (%d failed).",
        saved,
        len(symbols),
        len(failed),
    )
    return OpenInterestPollResult(
        polled_symbols=len(symbols), saved=saved, failed_symbols=tuple(failed)
    )


async def _fetch_open_interest(
    exchange_client: CCXTExchangeClient, symbol: Symbol
) -> OpenInterest | None:
    ccxt_exchange = exchange_client._require_exchange()  # noqa: SLF001 - see module docstring.
    ccxt_symbol = exchange_client._symbol_normalizer.to_ccxt(  # noqa: SLF001
        symbol.value, exchange_client._settings.default_market_type  # noqa: SLF001
    )
    raw = await exchange_client._call(  # noqa: SLF001
        "fetch_open_interest", ccxt_exchange.fetch_open_interest, ccxt_symbol
    )
    value = raw.get("openInterestAmount")
    if value is None:
        info = raw.get("info") or {}
        value = raw.get("openInterestValue") or info.get("openInterest")
    if value is None:
        return None

    timestamp_ms = raw.get("timestamp")
    timestamp = (
        datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
        if timestamp_ms is not None
        else datetime.now(timezone.utc)
    )

    return OpenInterest(symbol=symbol, value=float(value), timestamp=timestamp)
