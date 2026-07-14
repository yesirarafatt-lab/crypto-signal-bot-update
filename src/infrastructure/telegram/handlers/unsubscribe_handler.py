# src/infrastructure/telegram/handlers/unsubscribe_handler.py
"""
/unsubscribe command handler.
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from src.application.services.subscription_service import SubscriptionService
from src.config.logger import get_logger
from src.core.exceptions.subscription_exceptions import SubscriptionNotFoundError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.telegram import constants
from src.infrastructure.telegram.command_utils import resolve_active_user

logger = get_logger(__name__)

_SEP = constants.CALLBACK_SEP


async def handle_unsubscribe(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /unsubscribe: list the caller's active subscriptions as
    tappable buttons, one per symbol/timeframe pair.

    The generic Cancel button reuses the shared callback handler already
    registered by `subscribe_handler` (same `constants.CB_PREFIX_CANCEL`
    callback_data), so this module intentionally does not register a
    second one.
    """
    message = update.effective_message
    if message is None:
        return

    user = await resolve_active_user(update)
    if user is None:
        return

    async with UnitOfWork() as uow:
        subscription_service = SubscriptionService(uow.subscriptions)
        subscriptions = await subscription_service.list_subscriptions(user.id)

    if not subscriptions:
        await message.reply_text(
            f"You have no active subscriptions. Use /{constants.CMD_SUBSCRIBE} to add one."
        )
        return

    rows = [
        [
            InlineKeyboardButton(
                f"{sub.symbol} / {sub.timeframe}",
                callback_data=f"{constants.CB_PREFIX_UNSUBSCRIBE}{_SEP}{sub.id}",
            )
        ]
        for sub in subscriptions
    ]
    rows.append([InlineKeyboardButton("❌ Cancel", callback_data=constants.CB_PREFIX_CANCEL)])

    await message.reply_text(
        "Select a subscription to remove:", reply_markup=InlineKeyboardMarkup(rows)
    )


async def handle_unsubscribe_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle a subscription button press: deactivate that subscription by id."""
    query = update.callback_query
    if query is None or query.data is None or query.message is None:
        return
    await query.answer()

    subscription_id = query.data.split(_SEP, 1)[1]

    try:
        async with UnitOfWork() as uow:
            subscription_service = SubscriptionService(uow.subscriptions)
            # `get_by_id` first purely to report which pair was removed in
            # the confirmation message; `unsubscribe_by_id` is the existing
            # `SubscriptionService` method built for exactly this
            # id-driven (rather than symbol/timeframe-driven) removal flow.
            subscription = await uow.subscriptions.get_by_id(subscription_id)
            await subscription_service.unsubscribe_by_id(subscription_id)
        await query.edit_message_text(
            f"✅ Unsubscribed from {subscription.symbol} / {subscription.timeframe}."
        )
    except SubscriptionNotFoundError:
        await query.edit_message_text("That subscription is already inactive.")
    except Exception:  # noqa: BLE001 - a callback handler must never crash the bot
        logger.exception("Unexpected error unsubscribing subscription_id=%s.", subscription_id)
        await query.edit_message_text("Something went wrong removing that subscription.")


def register(application: Application) -> None:
    """Register /unsubscribe and its selection callback on `application`."""
    application.add_handler(CommandHandler(constants.CMD_UNSUBSCRIBE, handle_unsubscribe))
    application.add_handler(
        CallbackQueryHandler(
            handle_unsubscribe_choice, pattern=f"^{constants.CB_PREFIX_UNSUBSCRIBE}{_SEP}"
        )
    )
