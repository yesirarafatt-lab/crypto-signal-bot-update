# src/infrastructure/telegram/handlers/signal_handler.py
"""
/signal command handler.
"""

from __future__ import annotations

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from src.application.services.ai_signal_engine import AISignalEngine
from src.application.services.market_data_service import MarketDataService
from src.application.services.notification_service import NotificationService
from src.application.services.reasoning_service import ReasoningService
from src.application.services.risk_management_service import RiskManagementService
from src.application.services.signal_generation_service import SignalGenerationService
from src.application.use_cases.generate_signal_use_case import GenerateSignalUseCase
from src.config.logger import get_logger
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe
from src.core.exceptions.exchange_exceptions import ExchangeError
from src.core.exceptions.repository_exceptions import EntityNotFoundError
from src.core.exceptions.risk_exceptions import RiskError
from src.core.exceptions.validation_exceptions import InvalidValueError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.exchanges.exchange_factory import create_exchange_client
from src.infrastructure.telegram import constants
from src.infrastructure.telegram.command_utils import resolve_active_user
from src.infrastructure.telegram.notifier_impl import TelegramNotifierImpl
from src.scheduler.jobs.signal_scan_job import DEFAULT_SYMBOLS, DEFAULT_TIMEFRAMES
from src.utils.validators import parse_symbol, parse_timeframe

logger = get_logger(__name__)

_DEFAULT_SYMBOL: Symbol = DEFAULT_SYMBOLS[0]
_DEFAULT_TIMEFRAME: Timeframe = DEFAULT_TIMEFRAMES[0]


def _parse_args(args: list[str]) -> tuple[Symbol, Timeframe] | None:
    """Parse `/signal [SYMBOL] [TIMEFRAME]` arguments.

    Either or both may be omitted, in which case the watchlist's default
    symbol/timeframe (the first entries of `DEFAULT_SYMBOLS`/
    `DEFAULT_TIMEFRAMES`, the same watchlist the scheduled scan job uses)
    is used. Returns None if a supplied argument fails to parse.
    """
    symbol = _DEFAULT_SYMBOL
    timeframe = _DEFAULT_TIMEFRAME
    try:
        if len(args) >= 1:
            symbol = parse_symbol(args[0])
        if len(args) >= 2:
            timeframe = parse_timeframe(args[1])
    except InvalidValueError:
        return None
    return symbol, timeframe


async def handle_signal(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /signal: run the full signal-generation pipeline for a
    caller-chosen (or default) symbol/timeframe and deliver the result
    directly to the caller, without broadcasting it to other subscribers.

    Usage: `/signal [SYMBOL] [TIMEFRAME]`, e.g. `/signal BTC/USDT 1h`.
    """
    message = update.effective_message
    if message is None:
        return

    user = await resolve_active_user(update)
    if user is None:
        return

    parsed = _parse_args(list(context.args or []))
    if parsed is None:
        await message.reply_text(
            "Couldn't parse that. Usage: /signal [SYMBOL] [TIMEFRAME]\n"
            "Example: /signal BTC/USDT 1h"
        )
        return
    symbol, timeframe = parsed

    await message.reply_text(f"🔍 Analyzing {symbol}/{timeframe}…")

    try:
        async with create_exchange_client() as exchange_client:
            async with UnitOfWork() as uow:
                market_data_service = MarketDataService(
                    market_data_provider=exchange_client,
                    candle_repository=uow.candles,
                    funding_rate_repository=uow.funding_rates,
                    open_interest_repository=uow.open_interest,
                )
                snapshot = await market_data_service.build_snapshot(symbol, timeframe)

                try:
                    account_state = await uow.account_state.get_current()
                except EntityNotFoundError:
                    await message.reply_text(
                        "Account/risk state hasn't been initialized yet; "
                        "an administrator needs to set it up before signals "
                        "can be generated."
                    )
                    return

                notifier = TelegramNotifierImpl(context.bot)
                notification_service = NotificationService(uow.subscriptions, uow.users, notifier)
                use_case = GenerateSignalUseCase(
                    ai_signal_engine=AISignalEngine(),
                    reasoning_service=ReasoningService(),
                    risk_management_service=RiskManagementService(uow.account_state),
                    signal_generation_service=SignalGenerationService(),
                    signal_repository=uow.signals,
                    notification_service=notification_service,
                )
                result = await use_case.execute(snapshot, account_state, notify=False)

                if not result.generated:
                    await message.reply_text(
                        f"No signal for {symbol}/{timeframe} right now.\n"
                        f"Reason: {result.reason or 'No actionable setup found.'}"
                    )
                    return

                delivered = await notification_service.notify_user(user.id, result.signal)

        if not delivered:
            await message.reply_text(
                "Signal generated but I couldn't deliver it here — please make "
                "sure you've started a chat with the bot and try again."
            )
    except ExchangeError:
        logger.exception("Exchange error while handling /signal for %s/%s.", symbol, timeframe)
        await message.reply_text(
            "Couldn't reach the exchange to fetch market data. Please try again shortly."
        )
    except RiskError as exc:
        await message.reply_text(f"Signal blocked by risk management: {exc}")
    except Exception:  # noqa: BLE001 - a command handler must never crash the bot
        logger.exception("Unexpected error while handling /signal for %s/%s.", symbol, timeframe)
        await message.reply_text("Something went wrong generating that signal. Please try again.")


def register(application: Application) -> None:
    """Register the /signal command handler on `application`."""
    application.add_handler(CommandHandler(constants.CMD_SIGNAL, handle_signal))
