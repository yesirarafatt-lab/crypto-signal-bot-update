# src/infrastructure/telegram/handlers/admin_handler.py
"""
/admin command handler (broadcast, stats, user mgmt).
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from src.application.dto.user_dto import UserDTO
from src.application.services.notification_service import NotificationService
from src.application.services.subscription_service import SubscriptionService
from src.application.services.user_service import UserService
from src.application.use_cases.get_signal_history_use_case import GetSignalHistoryUseCase
from src.application.use_cases.manage_user_use_case import ManageUserUseCase
from src.config.logger import get_logger
from src.core.domain.entities.user import UserRole
from src.core.exceptions.repository_exceptions import EntityNotFoundError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.telegram import constants
from src.infrastructure.telegram.command_utils import (
    build_confirm_keyboard,
    parse_confirm_callback,
    truncate,
)
from src.infrastructure.telegram.filters.admin_filter import ADMIN_FILTER
from src.infrastructure.telegram.notifier_impl import TelegramNotifierImpl

logger = get_logger(__name__)

_SEP = constants.CALLBACK_SEP
_USER_PAGE_SIZE = 200
_MAX_USER_PAGES = 25  # caps admin-stats scans at 5,000 users.


def _menu_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton("📊 Stats", callback_data=constants.CB_ADMIN_VIEW_STATS)],
        [InlineKeyboardButton("📢 Broadcast", callback_data=constants.CB_ADMIN_BROADCAST)],
        [
            InlineKeyboardButton("🚫 Ban user", callback_data=constants.CB_ADMIN_BAN_USER),
            InlineKeyboardButton("♻️ Unban user", callback_data=constants.CB_ADMIN_UNBAN_USER),
        ],
        [InlineKeyboardButton("✖️ Close", callback_data=constants.CB_ADMIN_BACK)],
    ]
    return InlineKeyboardMarkup(rows)


async def _deny_if_not_admin(update: Update) -> bool:
    """Reply with a permission-denied notice and return True if `update`'s
    sender is not an admin; otherwise return False."""
    if ADMIN_FILTER.filter(update):
        return False
    message = update.effective_message
    if message is not None:
        await message.reply_text("This command is restricted to administrators.")
    return True


async def handle_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /admin: open the admin panel, if the caller is an administrator."""
    message = update.effective_message
    if message is None:
        return
    if await _deny_if_not_admin(update):
        return

    context.user_data.pop(constants.UDATA_AWAITING_INPUT, None)
    await message.reply_text("🛠️ Admin panel", reply_markup=_menu_keyboard())


async def _all_users(user_service: UserService) -> list[UserDTO]:
    """Return every user, paginating through `UserService.list_users` up
    to `_MAX_USER_PAGES` pages (`_USER_PAGE_SIZE` each)."""
    users: list[UserDTO] = []
    offset = 0
    for _ in range(_MAX_USER_PAGES):
        page = list(await user_service.list_users(limit=_USER_PAGE_SIZE, offset=offset))
        users.extend(page)
        if len(page) < _USER_PAGE_SIZE:
            break
        offset += _USER_PAGE_SIZE
    return users


async def _build_stats_text() -> str:
    """Compute the admin stats view from existing services only: total
    users, total active subscriptions (summed per-user, since no
    all-subscriptions query exists), the 5 most recent signals, and a
    database-reachability health check."""
    database_status = "🟢 online"
    users: list[UserDTO] = []
    active_subscriptions = 0
    latest_lines: list[str] = []

    try:
        async with UnitOfWork() as uow:
            user_service = UserService(uow.users)
            users = await _all_users(user_service)

            subscription_service = SubscriptionService(uow.subscriptions)
            for user in users:
                subs = await subscription_service.list_subscriptions(user.id)
                active_subscriptions += len(subs)

            history_use_case = GetSignalHistoryUseCase(uow.signals)
            latest_signals = await history_use_case.execute(limit=5)
            for dto in latest_signals:
                latest_lines.append(
                    f"  • {dto.symbol}/{dto.timeframe} {dto.direction.upper()} "
                    f"({dto.status}) — {dto.created_at:%Y-%m-%d %H:%M UTC}"
                )
    except Exception:  # noqa: BLE001 - a stats view must never crash the handler
        logger.exception("Failed to compute admin stats.")
        database_status = "🔴 unreachable"

    banned = sum(1 for u in users if u.is_banned)
    admins = sum(1 for u in users if u.role == "admin")

    lines = [
        "📊 Admin stats",
        "",
        f"Database: {database_status}",
        f"Users: {len(users)} (admins: {admins}, banned: {banned})",
        f"Active subscriptions: {active_subscriptions}",
        "",
        "Latest signals:",
    ]
    lines.extend(latest_lines or ["  (none yet)"])
    return "\n".join(lines)


async def handle_menu_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Dispatch a top-level admin menu button press."""
    query = update.callback_query
    if query is None or query.data is None or query.message is None:
        return
    if await _deny_if_not_admin(update):
        await query.answer("Admins only.", show_alert=True)
        return
    await query.answer()

    back_row = [[InlineKeyboardButton("⬅️ Back", callback_data=constants.CB_ADMIN_BACK)]]

    if query.data == constants.CB_ADMIN_VIEW_STATS:
        text = await _build_stats_text()
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(back_row))
        return

    if query.data == constants.CB_ADMIN_BROADCAST:
        context.user_data[constants.UDATA_AWAITING_INPUT] = constants.ADMIN_ACTION_BROADCAST
        await query.edit_message_text(
            "Send the message to broadcast to every user as your next message.\n"
            "Send /cancel to abort.",
            reply_markup=InlineKeyboardMarkup(back_row),
        )
        return

    if query.data == constants.CB_ADMIN_BAN_USER:
        context.user_data[constants.UDATA_AWAITING_INPUT] = constants.ADMIN_ACTION_BAN
        await query.edit_message_text(
            "Send the Telegram ID or internal user ID to ban as your next message.\n"
            "Send /cancel to abort.",
            reply_markup=InlineKeyboardMarkup(back_row),
        )
        return

    if query.data == constants.CB_ADMIN_UNBAN_USER:
        context.user_data[constants.UDATA_AWAITING_INPUT] = constants.ADMIN_ACTION_UNBAN
        await query.edit_message_text(
            "Send the Telegram ID or internal user ID to unban as your next message.\n"
            "Send /cancel to abort.",
            reply_markup=InlineKeyboardMarkup(back_row),
        )
        return

    if query.data == constants.CB_ADMIN_BACK:
        context.user_data.pop(constants.UDATA_AWAITING_INPUT, None)
        await query.edit_message_text("🛠️ Admin panel", reply_markup=_menu_keyboard())
        return


async def _ensure_admin_role(user_service: UserService, user: UserDTO) -> UserDTO:
    """Reconcile the Telegram-level admin allowlist (`ADMIN_FILTER`, driven
    by `settings.telegram.admin_ids`) with the domain-level `User.role`
    that `ManageUserUseCase` actually authorizes against — the two are
    otherwise unconnected, so a configured Telegram admin whose DB role is
    still the USER default is promoted to ADMIN here, on first admin
    action, using the existing `UserService.set_role`.
    """
    if user.role == UserRole.ADMIN.value:
        return user
    return await user_service.set_role(user.id, UserRole.ADMIN)


async def _resolve_target_user(user_service: UserService, raw_text: str) -> UserDTO:
    """Resolve admin-supplied free text to a `UserDTO`, trying it first as
    a Telegram id (if numeric) and falling back to an internal user id.

    Raises:
        EntityNotFoundError: if neither lookup matches.
    """
    text = raw_text.strip()
    if text.isdigit():
        user = await user_service.get_by_telegram_id(int(text))
        if user is not None:
            return user
    return await user_service.get_user(text)


async def handle_admin_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle a plain-text follow-up from an admin who tapped Broadcast,
    Ban user, or Unban user. Ignored unless `UDATA_AWAITING_INPUT` is set,
    so it never interferes with ordinary conversation."""
    message = update.effective_message
    if message is None or message.text is None:
        return
    if await _deny_if_not_admin(update):
        return

    action = context.user_data.get(constants.UDATA_AWAITING_INPUT)
    if action is None:
        return

    text = message.text.strip()
    if text == f"/{constants.CMD_CANCEL}":
        context.user_data.pop(constants.UDATA_AWAITING_INPUT, None)
        await message.reply_text("Cancelled.")
        return

    if action == constants.ADMIN_ACTION_BROADCAST:
        context.user_data[constants.UDATA_AWAITING_INPUT] = None
        context.user_data["_broadcast_text"] = text
        await message.reply_text(
            f"Broadcast this to every user?\n\n{truncate(text, 500)}",
            reply_markup=build_confirm_keyboard(constants.CONFIRM_ACTION_BROADCAST),
        )
        return

    if action in (constants.ADMIN_ACTION_BAN, constants.ADMIN_ACTION_UNBAN):
        context.user_data.pop(constants.UDATA_AWAITING_INPUT, None)
        telegram_user = update.effective_user
        try:
            async with UnitOfWork() as uow:
                user_service = UserService(uow.users)
                acting_user = await user_service.get_or_create_telegram_user(
                    telegram_id=telegram_user.id, username=telegram_user.username
                )
                acting_user = await _ensure_admin_role(user_service, acting_user)
                use_case = ManageUserUseCase(user_service)
                target = await _resolve_target_user(user_service, text)
                if action == constants.ADMIN_ACTION_BAN:
                    updated = await use_case.ban_user(acting_user, target.id)
                    await message.reply_text(
                        f"🚫 Banned {updated.username or updated.telegram_id or updated.id}."
                    )
                else:
                    updated = await use_case.unban_user(acting_user, target.id)
                    await message.reply_text(
                        f"♻️ Unbanned {updated.username or updated.telegram_id or updated.id}."
                    )
        except EntityNotFoundError:
            await message.reply_text("No matching user found for that Telegram/user id.")
        except Exception:  # noqa: BLE001 - a command handler must never crash the bot
            logger.exception("Unexpected error performing admin action %s.", action)
            await message.reply_text("Something went wrong performing that action.")
        return


async def handle_broadcast_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the Confirm/Cancel button after an admin submits broadcast text."""
    query = update.callback_query
    if query is None or query.data is None or query.message is None:
        return

    parsed = parse_confirm_callback(query.data)
    if parsed is None or parsed[0] != constants.CONFIRM_ACTION_BROADCAST:
        return
    if await _deny_if_not_admin(update):
        await query.answer("Admins only.", show_alert=True)
        return
    await query.answer()
    _, accepted = parsed

    text = context.user_data.pop("_broadcast_text", None)
    if not accepted or text is None:
        await query.edit_message_text("Broadcast cancelled.")
        return

    delivered = 0
    async with UnitOfWork() as uow:
        user_service = UserService(uow.users)
        notifier = TelegramNotifierImpl(context.bot)
        notification_service = NotificationService(uow.subscriptions, uow.users, notifier)
        users = await _all_users(user_service)
        for user in users:
            if await notification_service.send_message(user.id, text):
                delivered += 1

    await query.edit_message_text(f"📢 Broadcast delivered to {delivered}/{len(users)} user(s).")


def register(application: Application) -> None:
    """Register /admin and its callback/text handlers on `application`."""
    application.add_handler(CommandHandler(constants.CMD_ADMIN, handle_admin))
    application.add_handler(
        CallbackQueryHandler(
            handle_menu_action,
            pattern=f"^{constants.CB_PREFIX_ADMIN}{_SEP}",
        )
    )
    application.add_handler(
        CallbackQueryHandler(
            handle_broadcast_confirm,
            pattern=f"^{constants.CB_PREFIX_CONFIRM}{_SEP}{constants.CONFIRM_ACTION_BROADCAST}{_SEP}",
        )
    )
    application.add_handler(
        MessageHandler(filters.TEXT & ADMIN_FILTER, handle_admin_text_input)
    )
