"""
Periodic price-tick poll driving trailing stop/break-even/partial TP.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from src.application.services.break_even_service import BreakEvenService
from src.application.services.consecutive_loss_tracker_service import (
    ConsecutiveLossTrackerService,
)
from src.application.services.trailing_stop_service import TrailingStopService
from src.application.strategies.indicators.atr_indicator import ATRIndicator
from src.application.strategies.indicators.indicator_engine import candles_to_dataframe
from src.application.use_cases.record_trade_result_use_case import RecordTradeResultUseCase
from src.application.use_cases.update_position_on_price_tick_use_case import (
    UpdatePositionOnPriceTickUseCase,
)
from src.core.domain.entities.position import Position
from src.core.domain.entities.trade_result import ExitReason, TradeResult
from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.exceptions.exchange_exceptions import ExchangeError
from src.core.exceptions.repository_exceptions import EntityNotFoundError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.exchanges.ccxt_exchange_client import CCXTExchangeClient

logger = logging.getLogger(__name__)

_DEFAULT_ATR_PERIOD = 14
_DEFAULT_ATR_TRAIL_MULTIPLIER = 1.5
_ATR_CANDLE_LIMIT = 200


@dataclass(frozen=True, slots=True)
class PositionMonitorResult:
    """The outcome of one position-monitor cycle."""

    checked: int
    stop_loss_moved: int
    closed: int
    failed: int


async def run_position_monitor_job(
    exchange_client: CCXTExchangeClient,
    atr_period: int = _DEFAULT_ATR_PERIOD,
    atr_trail_multiplier: float = _DEFAULT_ATR_TRAIL_MULTIPLIER,
) -> PositionMonitorResult:
    """Poll the latest price for every open position, run break-even/trailing
    stop management via `UpdatePositionOnPriceTickUseCase`, and fully close
    (via `RecordTradeResultUseCase`) any position whose stop-loss or every
    take-profit level has now been hit.
    """
    stop_loss_moved = 0
    closed = 0
    failed = 0
    atr_indicator = ATRIndicator(period=atr_period)

    async with UnitOfWork() as uow:
        open_positions = await uow.positions.get_open_positions()
        checked = len(open_positions)

        break_even_service = BreakEvenService()
        trailing_stop_service = TrailingStopService()
        tick_use_case = UpdatePositionOnPriceTickUseCase(
            uow.positions,
            break_even_service,
            trailing_stop_service,
            atr_trail_multiplier=atr_trail_multiplier,
        )
        record_trade_result_use_case = RecordTradeResultUseCase(
            uow.trade_results,
            uow.positions,
            uow.account_state,
            ConsecutiveLossTrackerService(),
        )

        for position in open_positions:
            try:
                current_price = await _fetch_last_price(exchange_client, position)
                atr = await _fetch_atr(uow, exchange_client, atr_indicator, position)
            except ExchangeError as exc:
                logger.warning(
                    "Price/ATR fetch failed for position %s (%s): %s",
                    position.id,
                    position.symbol,
                    exc,
                )
                failed += 1
                continue

            original_stop_price = position.stop_loss.price

            try:
                result = await tick_use_case.execute(
                    position.id, Price(current_price), atr=atr
                )
            except EntityNotFoundError:
                failed += 1
                continue

            if result.stop_loss_moved:
                stop_loss_moved += 1

            if result.should_close:
                await _close_position(
                    uow,
                    record_trade_result_use_case,
                    result.position,
                    Price(current_price),
                    original_stop_price,
                    stop_loss_hit=result.stop_loss_hit,
                )
                closed += 1

    logger.info(
        "Position monitor complete: %d checked, %d stop-loss move(s), %d closed, %d failed.",
        checked,
        stop_loss_moved,
        closed,
        failed,
    )
    return PositionMonitorResult(
        checked=checked, stop_loss_moved=stop_loss_moved, closed=closed, failed=failed
    )


async def _close_position(
    uow: UnitOfWork,
    record_trade_result_use_case: RecordTradeResultUseCase,
    position: Position,
    exit_price: Price,
    original_stop_price: Price,
    stop_loss_hit: bool,
) -> None:
    is_buy = position.direction is TradeDecision.BUY
    signed_price_delta = (
        exit_price.amount - position.entry_price.amount
        if is_buy
        else position.entry_price.amount - exit_price.amount
    )
    pnl = float(signed_price_delta) * position.quantity
    pnl_percent = float(
        position.entry_price.percent_difference(exit_price)
        if is_buy
        else exit_price.percent_difference(position.entry_price)
    )
    risk_distance = float(abs(position.entry_price.amount - original_stop_price.amount))
    r_multiple = (pnl / (risk_distance * position.quantity)) if risk_distance else 0.0

    now = datetime.now(timezone.utc)
    trade_result = TradeResult(
        signal_id=position.signal_id,
        position_id=position.id,
        symbol=position.symbol,
        direction=position.direction,
        entry_price=position.entry_price,
        exit_price=exit_price,
        quantity=position.quantity,
        pnl=pnl,
        pnl_percent=pnl_percent,
        r_multiple=r_multiple,
        exit_reason=ExitReason.STOP_LOSS if stop_loss_hit else ExitReason.TAKE_PROFIT,
        opened_at=position.opened_at,
        closed_at=now,
    )
    await record_trade_result_use_case.execute(trade_result)


async def _fetch_last_price(exchange_client: CCXTExchangeClient, position: Position) -> float:
    ticker = await exchange_client.fetch_ticker(position.symbol.value)
    last = ticker.get("last") or ticker.get("close")
    if last is None:
        raise ExchangeError(f"Ticker for {position.symbol} has no 'last' price.")
    return float(last)


async def _fetch_atr(
    uow: UnitOfWork,
    exchange_client: CCXTExchangeClient,
    atr_indicator: ATRIndicator,
    position: Position,
) -> float | None:
    """Compute the latest ATR reading for `position`'s symbol, using the
    timeframe of the signal that produced it. Returns None (skipping the
    trailing-stop leg for this tick, break-even still runs) if the signal
    or enough candle history is unavailable.
    """
    try:
        signal = await uow.signals.get_by_id(position.signal_id)
    except EntityNotFoundError:
        return None

    candles = await uow.candles.get_latest(
        position.symbol, signal.timeframe, limit=_ATR_CANDLE_LIMIT
    )
    if len(candles) < atr_indicator.min_periods_required:
        return None

    df = candles_to_dataframe(candles)
    result = atr_indicator.calculate(df)
    return float(result[atr_indicator.name].iloc[-1])
