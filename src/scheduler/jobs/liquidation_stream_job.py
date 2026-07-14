"""
Manages long-running liquidation WebSocket subscriptions.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Sequence

from src.application.services.liquidation_service import LiquidationService
from src.core.domain.value_objects.symbol import Symbol
from src.core.exceptions.exchange_exceptions import ExchangeError
from src.core.interfaces.liquidation_stream import LiquidationStream
from src.infrastructure.database.unit_of_work import UnitOfWork

logger = logging.getLogger(__name__)

DEFAULT_SYMBOLS: tuple[Symbol, ...] = (Symbol("BTC/USDT"), Symbol("ETH/USDT"))
_RECONNECT_BACKOFF_SECONDS = 5.0


async def run_liquidation_stream_job(
    stream: LiquidationStream, symbols: Sequence[Symbol] = DEFAULT_SYMBOLS
) -> None:
    """Connect `stream`, subscribe to `symbols`, and persist every
    liquidation event received until cancelled.

    This is a long-running consumer rather than a periodic poll: unlike the
    other scheduler jobs, it is intended to be launched once as a
    standalone background task alongside the `AsyncIOScheduler` (see
    `job_scheduler.create_scheduler`'s docstring) and left running for the
    life of the process. It reconnects on stream-level failures rather than
    letting one disconnect end liquidation ingestion entirely; cancel the
    owning task to shut it down.

    Each event is persisted through its own `UnitOfWork`/transaction via
    `LiquidationService.record`, so a slow or failing database write for
    one event never blocks or drops the next one waiting on the socket.
    """
    async with stream:
        await stream.subscribe(symbols)
        logger.info("Liquidation stream started for %d symbol(s).", len(symbols))

        while True:
            try:
                async for event in stream.events():
                    try:
                        async with UnitOfWork() as uow:
                            await LiquidationService(uow.liquidations).record(event)
                    except Exception:  # noqa: BLE001 - one bad event must not kill the stream.
                        logger.exception(
                            "Failed to persist liquidation event for %s.", event.symbol
                        )
                # `events()` returned normally (stream closed cleanly); reconnect below.
                logger.warning("Liquidation stream ended; reconnecting.")
            except asyncio.CancelledError:
                raise
            except ExchangeError as exc:
                logger.warning("Liquidation stream error: %s; reconnecting.", exc)
            except Exception:  # noqa: BLE001 - guarantee the consumer loop never dies silently.
                logger.exception("Unexpected liquidation stream failure; reconnecting.")

            await asyncio.sleep(_RECONNECT_BACKOFF_SECONDS)
            try:
                await stream.connect()
                await stream.subscribe(symbols)
            except ExchangeError as exc:
                logger.warning("Liquidation stream reconnect failed: %s", exc)
