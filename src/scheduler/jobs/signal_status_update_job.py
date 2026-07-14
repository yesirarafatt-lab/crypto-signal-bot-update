"""
Checks TP/SL hits on active signals.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from src.core.domain.entities.signal import Signal, SignalStatus
from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.exceptions.exchange_exceptions import ExchangeError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.exchanges.ccxt_exchange_client import CCXTExchangeClient

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SignalStatusUpdateResult:
    """The outcome of one signal-status-update cycle."""

    checked: int
    activated: int
    take_profit_hit: int
    stop_loss_hit: int
    expired: int
    failed: int


async def run_signal_status_update_job(
    exchange_client: CCXTExchangeClient,
) -> SignalStatusUpdateResult:
    """Re-evaluate every PENDING/ACTIVE signal against the latest exchange
    price: activates a PENDING signal once price enters its entry zone,
    closes an ACTIVE signal once its stop-loss or final take-profit is
    reached, and expires a PENDING signal past its `expires_at`.

    This only updates the `Signal` record's own lifecycle status; it does
    not touch any `Position` opened from a signal -- that side of a live
    trade's SL/TP management is `position_monitor_job`'s responsibility via
    `UpdatePositionOnPriceTickUseCase`.
    """
    activated = 0
    take_profit_hit = 0
    stop_loss_hit = 0
    expired = 0
    failed = 0
    now = datetime.now(timezone.utc)

    async with UnitOfWork() as uow:
        open_signals = await uow.signals.get_open_signals()
        checked = len(open_signals)

        for signal in open_signals:
            if signal.status is SignalStatus.PENDING and _is_expired(signal, now):
                signal.close(SignalStatus.EXPIRED)
                await uow.signals.update(signal)
                expired += 1
                continue

            try:
                current_price = await _fetch_last_price(exchange_client, signal)
            except ExchangeError as exc:
                logger.warning(
                    "Price fetch failed for signal %s (%s): %s", signal.id, signal.symbol, exc
                )
                failed += 1
                continue

            new_status = _evaluate(signal, current_price)
            if new_status is None:
                continue

            if new_status is SignalStatus.ACTIVE:
                signal.activate()
                activated += 1
            else:
                signal.close(new_status)
                if new_status is SignalStatus.TAKE_PROFIT_HIT:
                    take_profit_hit += 1
                elif new_status is SignalStatus.STOP_LOSS_HIT:
                    stop_loss_hit += 1

            await uow.signals.update(signal)

    logger.info(
        "Signal status update complete: %d checked, %d activated, %d TP hit, %d SL hit, "
        "%d expired, %d failed.",
        checked,
        activated,
        take_profit_hit,
        stop_loss_hit,
        expired,
        failed,
    )
    return SignalStatusUpdateResult(
        checked=checked,
        activated=activated,
        take_profit_hit=take_profit_hit,
        stop_loss_hit=stop_loss_hit,
        expired=expired,
        failed=failed,
    )


def _is_expired(signal: Signal, now: datetime) -> bool:
    if signal.expires_at is None:
        return False
    expires_at = signal.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return now >= expires_at


def _evaluate(signal: Signal, current_price: float) -> SignalStatus | None:
    """Return the new status `signal` should transition to given
    `current_price`, or None if no transition applies yet."""
    is_buy = signal.direction is TradeDecision.BUY

    if signal.status is SignalStatus.PENDING:
        if signal.entry_zone.range.contains(Price(current_price)):
            return SignalStatus.ACTIVE
        return None

    if signal.status is SignalStatus.ACTIVE:
        stop_price = float(signal.stop_loss.price.amount)
        if (is_buy and current_price <= stop_price) or (
            not is_buy and current_price >= stop_price
        ):
            return SignalStatus.STOP_LOSS_HIT

        final_take_profit = signal.take_profits[-1]
        tp_price = float(final_take_profit.price.amount)
        if (is_buy and current_price >= tp_price) or (not is_buy and current_price <= tp_price):
            return SignalStatus.TAKE_PROFIT_HIT

    return None


async def _fetch_last_price(exchange_client: CCXTExchangeClient, signal: Signal) -> float:
    ticker = await exchange_client.fetch_ticker(signal.symbol.value)
    last = ticker.get("last") or ticker.get("close")
    if last is None:
        raise ExchangeError(f"Ticker for {signal.symbol} has no 'last' price.")
    return float(last)
