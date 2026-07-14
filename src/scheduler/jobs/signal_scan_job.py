"""
Periodic signal generation trigger per symbol/timeframe.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Sequence

from src.application.services.ai_signal_engine import AISignalEngine
from src.application.services.market_data_service import MarketDataService
from src.application.services.notification_service import NotificationService
from src.application.services.reasoning_service import ReasoningService
from src.application.services.risk_management_service import RiskManagementService
from src.application.services.signal_generation_service import SignalGenerationService
from src.application.use_cases.generate_signal_use_case import (
    GenerateSignalResult,
    GenerateSignalUseCase,
)
from src.core.domain.entities.candle import Candle
from src.core.domain.entities.signal import Signal
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe
from src.core.exceptions.exchange_exceptions import ExchangeError
from src.core.exceptions.repository_exceptions import EntityNotFoundError
from src.core.interfaces.cache_provider import CacheProvider
from src.core.interfaces.notifier import Notifier
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.exchanges.ccxt_exchange_client import CCXTExchangeClient

logger = logging.getLogger(__name__)

DEFAULT_SYMBOLS: tuple[Symbol, ...] = (Symbol("BTC/USDT"), Symbol("ETH/USDT"))
DEFAULT_TIMEFRAMES: tuple[Timeframe, ...] = (Timeframe.M15, Timeframe.H1, Timeframe.H4)


class _NullNotifier(Notifier):
    """No-op `Notifier` used while a real outbound channel (e.g. the
    Telegram bot) is not yet wired up, so signal generation can still run
    and persist signals without a delivery channel failing the cycle."""

    async def send_signal(self, user_id: str, signal: Signal) -> bool:
        return False

    async def send_message(self, user_id: str, text: str) -> bool:
        return False

    async def broadcast_signal(self, user_ids: Sequence[str], signal: Signal) -> int:
        return 0


@dataclass(frozen=True, slots=True)
class SignalScanResult:
    """The outcome of one signal-scan cycle across the whole watchlist."""

    scanned: int
    generated: int
    notified: int
    failed: int


async def run_signal_scan_job(
    exchange_client: CCXTExchangeClient,
    symbols: Sequence[Symbol] = DEFAULT_SYMBOLS,
    timeframes: Sequence[Timeframe] = DEFAULT_TIMEFRAMES,
    cache_provider: CacheProvider | None = None,
    notifier: Notifier | None = None,
    notify: bool = True,
) -> SignalScanResult:
    """Run the full signal-generation pipeline for every symbol/timeframe
    pair in the watchlist, persisting and (optionally) broadcasting any
    signal produced.

    Each pair is evaluated against its own fresh `UnitOfWork`/transaction,
    so one pair's failure (a transient exchange error, no account state
    configured yet, etc.) never aborts the rest of the scan cycle.
    """
    generated = 0
    notified = 0
    failed = 0
    scanned = 0
    resolved_notifier = notifier or _NullNotifier()

    for symbol in symbols:
        for timeframe in timeframes:
            scanned += 1
            try:
                result = await _scan_one(
                    exchange_client, symbol, timeframe, cache_provider, resolved_notifier, notify
                )
            except (ExchangeError, EntityNotFoundError) as exc:
                logger.warning(
                    "Signal scan failed for %s/%s: %s", symbol, timeframe, exc
                )
                failed += 1
                continue

            if result.generated:
                generated += 1
                notified += result.notified_count
                logger.info(
                    "Generated %s signal for %s/%s (confidence=%.1f).",
                    result.signal.direction,  # type: ignore[union-attr]
                    symbol,
                    timeframe,
                    float(result.signal.confidence.value),  # type: ignore[union-attr]
                )

    logger.info(
        "Signal scan complete: %d pair(s) scanned, %d signal(s) generated, "
        "%d subscriber(s) notified, %d failed.",
        scanned,
        generated,
        notified,
        failed,
    )
    return SignalScanResult(
        scanned=scanned, generated=generated, notified=notified, failed=failed
    )


async def _scan_one(
    exchange_client: CCXTExchangeClient,
    symbol: Symbol,
    timeframe: Timeframe,
    cache_provider: CacheProvider | None,
    notifier: Notifier,
    notify: bool,
) -> GenerateSignalResult:
    async with UnitOfWork() as uow:
        market_data_service = MarketDataService(
            market_data_provider=exchange_client,
            candle_repository=uow.candles,
            funding_rate_repository=uow.funding_rates,
            open_interest_repository=uow.open_interest,
            cache_provider=cache_provider,
        )
        snapshot = await market_data_service.build_snapshot(symbol, timeframe)
        higher_timeframe_candles = await _fetch_higher_timeframe_candles(
            market_data_service, symbol, timeframe
        )

        try:
            account_state = await uow.account_state.get_current()
        except EntityNotFoundError:
            logger.info(
                "No account state initialized yet; skipping signal scan for %s/%s.",
                symbol,
                timeframe,
            )
            return GenerateSignalResult(
                signal=None, notified_count=0, reason="No account state initialized."
            )

        notification_service = NotificationService(uow.subscriptions, uow.users, notifier)
        use_case = GenerateSignalUseCase(
            ai_signal_engine=AISignalEngine(),
            reasoning_service=ReasoningService(),
            risk_management_service=RiskManagementService(uow.account_state),
            signal_generation_service=SignalGenerationService(),
            signal_repository=uow.signals,
            notification_service=notification_service,
        )
        return await use_case.execute(
            snapshot,
            account_state,
            higher_timeframe_candles=higher_timeframe_candles,
            notify=notify,
        )


async def _fetch_higher_timeframe_candles(
    market_data_service: MarketDataService, symbol: Symbol, timeframe: Timeframe
) -> Sequence[Candle] | None:
    """Fetch the candle history for `timeframe`'s next-higher timeframe
    (via `Timeframe.higher_timeframe`) so `GenerateSignalUseCase` can
    actually perform the higher-timeframe bias cross-check that
    `TrendAnalyzer`/`AISignalEngine` already implement but were previously
    never fed (this field was silently always `None` in production).

    Returns `None` (rather than raising) on fetch failure, so a
    transient HTF data issue degrades the signal to single-timeframe
    analysis instead of failing the whole scan for that pair — HTF
    alignment is a confidence modifier, not a hard requirement.
    """
    higher_timeframe = timeframe.higher_timeframe
    if higher_timeframe == timeframe:
        return None
    try:
        htf_snapshot = await market_data_service.build_snapshot(symbol, higher_timeframe)
    except (ExchangeError, EntityNotFoundError) as exc:
        logger.info(
            "Could not fetch higher-timeframe (%s) candles for %s/%s: %s. "
            "Proceeding without HTF bias for this cycle.",
            higher_timeframe,
            symbol,
            timeframe,
            exc,
        )
        return None
    return htf_snapshot.candles
