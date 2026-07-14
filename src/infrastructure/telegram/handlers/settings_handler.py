# src/infrastructure/telegram/handlers/settings_handler.py
"""
/settings command + inline settings menu handler.

The domain model has no standalone "notification preference" or "risk
preference" flag on `User` — the only persisted, per-recipient toggle that
actually controls delivery is `Subscription.is_active` (see
`SubscriptionService.get_active_subscribers`, which the notification
fan-out job queries directly). This menu is therefore built around what is
actually there: each subscription's own active/paused state doubles as its
notification toggle, and the timeframe "preference" is simply which
timeframe(s) a user is subscribed to. A risk-preference toggle is
deliberately not offered, since no such field is persisted anywhere yet.
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from src.application.dto.subscription_dto import SubscriptionDTO
from src.application.dto.user_dto import UserDTO
from src.application.services.subscription_service import SubscriptionService
from src.config.logger import get_logger
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.telegram import constants
from src.infrastructure.telegram.command_utils import resolve_active_user

logger = get_logger(__name__)

_SEP = constants.CALLBACK_SEP
_CB_PREFIX_SETTINGS_TOGGLE = f"{constants.CB_PREFIX_SETTINGS}{_SEP}toggle"


def _menu_text(user: UserDTO, subscriptions: list[SubscriptionDTO]) -> str:
    lines = [
        "⚙️ Settings",
        "",
        f"Account: {user.username or user.telegram_id} ({user.role})",
        "",
        "Notifications are controlled per subscription below — tap one to "
        "pause/resume it. Risk preference isn't configurable yet (uses the "
        "account-wide risk settings).",
    ]
    if not subscriptions:
        lines.append("")
        lines.append(f"You have no subscriptions yet — use /{constants.CMD_SUBSCRIBE} to add one.")
    return "\n".join(lines)


def _menu_keyboard(subscriptions: list[SubscriptionDTO]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                f"{'✅' if sub.is_active else '⏸️'} {sub.symbol} / {sub.timeframe}",
                callback_data=f"{_CB_PREFIX_SETTINGS_TOGGLE}{_SEP}{sub.id}",
            )
        ]
        for sub in subscriptions
    ]
    rows.append([InlineKeyboardButton("✖️ Close", callback_data=constants.CB_SETTINGS_BACK)])
    return InlineKeyboardMarkup(rows)


async def _load(user_id: str) -> list[SubscriptionDTO]:
    async with UnitOfWork() as uow:
        subscription_service = SubscriptionService(uow.subscriptions)
        subscriptions = await subscription_service.list_subscriptions(user_id, active_only=False)
    return list(subscriptions)


async def handle_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /settings: show the interactive settings menu."""
    message = update.effective_message
    if message is None:
        return

    user = await resolve_active_user(update)
    if user is None:
        return

    subscriptions = await _load(user.id)
    await message.reply_text(
        _menu_text(user, subscriptions), reply_markup=_menu_keyboard(subscriptions)
    )


async def handle_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle a per-subscription toggle button press: pause an active
    subscription or resume a paused one, then redraw the menu."""
    query = update.callback_query
    telegram_user = update.effective_user
    if query is None or query.data is None or query.message is None or telegram_user is None:
        return
    await query.answer()

    subscription_id = query.data.split(_SEP)[-1]

    async with UnitOfWork() as uow:
        subscription_service = SubscriptionService(uow.subscriptions)
        subscription = await uow.subscriptions.get_by_id(subscription_id)
        if subscription.is_active:
            await subscription_service.unsubscribe_by_id(subscription_id)
        else:
            await subscription_service.subscribe(
                subscription.user_id, subscription.symbol, subscription.timeframe
            )
        user = await uow.users.get_by_id(subscription.user_id)

    user_dto = UserDTO.from_entity(user)
    subscriptions = await _load(user_dto.id)
    await query.edit_message_text(
        _menu_text(user_dto, subscriptions), reply_markup=_menu_keyboard(subscriptions)
    )


async def handle_close(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the Close button: dismiss the settings menu."""
    query = update.callback_query
    if query is None or query.message is None:
        return
    await query.answer()
    await query.edit_message_text("Settings closed. Use /settings any time to reopen.")


def register(application: Application) -> None:
    """Register /settings and its callback handlers on `application`."""
    application.add_handler(CommandHandler(constants.CMD_SETTINGS, handle_settings))
    application.add_handler(
        CallbackQueryHandler(handle_toggle, pattern=f"^{_CB_PREFIX_SETTINGS_TOGGLE}{_SEP}")
    )
    application.add_handler(
        CallbackQueryHandler(handle_close, pattern=f"^{constants.CB_SETTINGS_BACK}$")
    )
