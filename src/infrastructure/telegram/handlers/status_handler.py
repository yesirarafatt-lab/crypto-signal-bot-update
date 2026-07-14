# src/infrastructure/telegram/handlers/status_handler.py
"""
/status command handler.
"""

from __future__ import annotations

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from src.application.dto.subscription_dto import SubscriptionDTO
from src.application.dto.user_dto import UserDTO
from src.application.services.subscription_service import SubscriptionService
from src.application.services.user_service import UserService
from src.config.logger import get_logger
from src.config.settings import get_settings
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.telegram import constants

logger = get_logger(__name__)


async def handle_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /status: report overall bot/market status alongside the
    caller's own account and subscription state."""
    message = update.effective_message
    telegram_user = update.effective_user
    if message is None or telegram_user is None:
        return

    settings = get_settings()

    user: UserDTO | None = None
    subscriptions: list[SubscriptionDTO] = []
    database_status = "🟢 online"
    try:
        async with UnitOfWork() as uow:
            user_service = UserService(uow.users)
            user = await user_service.get_or_create_telegram_user(
                telegram_id=telegram_user.id, username=telegram_user.username
            )
            subscription_service = SubscriptionService(uow.subscriptions)
            subscriptions = list(await subscription_service.list_subscriptions(user.id))
    except Exception:  # noqa: BLE001 - a status check must never crash the handler
        logger.exception("Failed to reach the database while handling /status.")
        database_status = "🔴 unreachable"

    market_type = settings.exchange.default_market_type
    if settings.exchange.use_testnet:
        market_type = f"{market_type}, testnet"

    lines = [
        f"{settings.app_name} v{settings.app_version}",
        f"Environment: {settings.environment}",
        f"Exchange: {settings.exchange.name} ({market_type})",
        f"Database: {database_status}",
    ]

    if user is not None:
        display_name = user.username or telegram_user.first_name or "there"
        lines.append("")
        lines.append(f"Account: {display_name} ({user.role})")
        lines.append("Banned: yes" if user.is_banned else "Banned: no")
        lines.append(f"Active subscriptions: {len(subscriptions)}")
        for subscription in subscriptions:
            lines.append(f"  • {subscription.symbol} / {subscription.timeframe}")
        if not subscriptions:
            lines.append(
                f"No active subscriptions yet — use /{constants.CMD_SUBSCRIBE} to add one."
            )

    await message.reply_text("\n".join(lines))


def register(application: Application) -> None:
    """Register the /status command handler on `application`."""
    application.add_handler(CommandHandler(constants.CMD_STATUS, handle_status))