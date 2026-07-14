# src/infrastructure/telegram/handlers/subscribe_handler.py
"""
/subscribe command + interactive symbol/timeframe/confirm handler.
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

from src.application.services.subscription_service import SubscriptionService
from src.application.services.user_service import UserService
from src.application.use_cases.subscribe_user_use_case import SubscribeUserUseCase
from src.config.logger import get_logger
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe
from src.core.exceptions.auth_exceptions import UserBannedError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.telegram import constants
from src.infrastructure.telegram.command_utils import (
    build_confirm_keyboard,
    parse_confirm_callback,
    resolve_active_user,
)
from src.scheduler.jobs.signal_scan_job import DEFAULT_SYMBOLS, DEFAULT_TIMEFRAMES

logger = get_logger(__name__)

_SEP = constants.CALLBACK_SEP


def _symbol_keyboard() -> InlineKeyboardMarkup:
    """Build the symbol-selection keyboard, one button per scanned symbol
    in the watchlist the scheduled signal-scan job actually covers."""
    rows = [
        [
            InlineKeyboardButton(
                symbol.value, callback_data=f"{constants.CB_PREFIX_SYMBOL}{_SEP}{symbol.value}"
            )
        ]
        for symbol in DEFAULT_SYMBOLS
    ]
    rows.append([InlineKeyboardButton("❌ Cancel", callback_data=constants.CB_PREFIX_CANCEL)])
    return InlineKeyboardMarkup(rows)


def _timeframe_keyboard() -> InlineKeyboardMarkup:
    """Build the timeframe-selection keyboard, one button per timeframe in
    the watchlist the scheduled signal-scan job actually covers."""
    buttons = [
        InlineKeyboardButton(
            timeframe.value,
            callback_data=f"{constants.CB_PREFIX_TIMEFRAME}{_SEP}{timeframe.value}",
        )
        for timeframe in DEFAULT_TIMEFRAMES
    ]
    rows = [buttons, [InlineKeyboardButton("❌ Cancel", callback_data=constants.CB_PREFIX_CANCEL)]]
    return InlineKeyboardMarkup(rows)


async def handle_subscribe(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /subscribe: start the interactive symbol -> timeframe ->
    confirm flow, storing the in-progress selection in `context.user_data`."""
    message = update.effective_message
    if message is None:
        return

    user = await resolve_active_user(update)
    if user is None:
        return

    context.user_data.pop(constants.UDATA_PENDING_SYMBOL, None)
    context.user_data.pop(constants.UDATA_PENDING_TIMEFRAME, None)

    await message.reply_text(
        "Which symbol would you like to subscribe to?", reply_markup=_symbol_keyboard()
    )


async def handle_symbol_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle a symbol button press: store the choice and advance to
    timeframe selection."""
    query = update.callback_query
    if query is None or query.data is None or query.message is None:
        return
    await query.answer()

    symbol_value = query.data.split(_SEP, 1)[1]
    context.user_data[constants.UDATA_PENDING_SYMBOL] = symbol_value

    await query.edit_message_text(
        f"Symbol: {symbol_value}\nNow pick a timeframe:", reply_markup=_timeframe_keyboard()
    )


async def handle_timeframe_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle a timeframe button press: store the choice and show the
    final confirmation prompt."""
    query = update.callback_query
    if query is None or query.data is None or query.message is None:
        return
    await query.answer()

    timeframe_value = query.data.split(_SEP, 1)[1]
    context.user_data[constants.UDATA_PENDING_TIMEFRAME] = timeframe_value

    symbol_value = context.user_data.get(constants.UDATA_PENDING_SYMBOL)
    if symbol_value is None:
        await query.edit_message_text("Session expired — please run /subscribe again.")
        return

    await query.edit_message_text(
        f"Subscribe to {symbol_value} / {timeframe_value}?",
        reply_markup=build_confirm_keyboard(constants.CONFIRM_ACTION_SUBSCRIBE),
    )


async def handle_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the final Confirm/Cancel button press: persist the
    subscription via `SubscribeUserUseCase`, or discard the pending choice."""
    query = update.callback_query
    if query is None or query.data is None or query.message is None:
        return

    parsed = parse_confirm_callback(query.data)
    if parsed is None or parsed[0] != constants.CONFIRM_ACTION_SUBSCRIBE:
        return
    await query.answer()
    _, accepted = parsed

    if not accepted:
        context.user_data.pop(constants.UDATA_PENDING_SYMBOL, None)
        context.user_data.pop(constants.UDATA_PENDING_TIMEFRAME, None)
        await query.edit_message_text("Cancelled.")
        return

    telegram_user = update.effective_user
    symbol_value = context.user_data.pop(constants.UDATA_PENDING_SYMBOL, None)
    timeframe_value = context.user_data.pop(constants.UDATA_PENDING_TIMEFRAME, None)
    if telegram_user is None or symbol_value is None or timeframe_value is None:
        await query.edit_message_text("Session expired — please run /subscribe again.")
        return

    try:
        async with UnitOfWork() as uow:
            user_service = UserService(uow.users)
            subscription_service = SubscriptionService(uow.subscriptions)
            use_case = SubscribeUserUseCase(user_service, subscription_service)

            user = await user_service.get_or_create_telegram_user(
                telegram_id=telegram_user.id, username=telegram_user.username
            )
            subscription = await use_case.execute(
                user.id, Symbol(symbol_value), Timeframe(timeframe_value)
            )
        await query.edit_message_text(
            f"✅ Subscribed to {subscription.symbol} / {subscription.timeframe}. "
            f"Use /unsubscribe any time to stop."
        )
    except UserBannedError:
        await query.edit_message_text("Your account is banned and cannot subscribe.")
    except Exception:  # noqa: BLE001 - a callback handler must never crash the bot
        logger.exception("Unexpected error confirming subscription for telegram_id=%s.", telegram_user.id)
        await query.edit_message_text("Something went wrong saving that subscription. Please try again.")


async def handle_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the plain Cancel button shown during symbol/timeframe selection."""
    query = update.callback_query
    if query is None or query.message is None:
        return
    await query.answer()
    context.user_data.pop(constants.UDATA_PENDING_SYMBOL, None)
    context.user_data.pop(constants.UDATA_PENDING_TIMEFRAME, None)
    await query.edit_message_text("Cancelled.")


def register(application: Application) -> None:
    """Register /subscribe and its callback-driven selection flow on `application`."""
    application.add_handler(CommandHandler(constants.CMD_SUBSCRIBE, handle_subscribe))
    application.add_handler(
        CallbackQueryHandler(handle_symbol_choice, pattern=f"^{constants.CB_PREFIX_SYMBOL}{_SEP}")
    )
    application.add_handler(
        CallbackQueryHandler(
            handle_timeframe_choice, pattern=f"^{constants.CB_PREFIX_TIMEFRAME}{_SEP}"
        )
    )
    application.add_handler(
        CallbackQueryHandler(
            handle_confirm,
            pattern=f"^{constants.CB_PREFIX_CONFIRM}{_SEP}{constants.CONFIRM_ACTION_SUBSCRIBE}{_SEP}",
        )
    )
    application.add_handler(
        CallbackQueryHandler(handle_cancel, pattern=f"^{constants.CB_PREFIX_CANCEL}$")
    )
