# src/infrastructure/telegram/handlers/start_handler.py
"""
/start command handler.
"""

from __future__ import annotations

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from src.application.services.user_service import UserService
from src.config.logger import get_logger
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.telegram import constants

logger = get_logger(__name__)


async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start: register (or look up) the caller as a bot user and
    send a welcome message introducing the available commands."""
    message = update.effective_message
    telegram_user = update.effective_user
    if message is None or telegram_user is None:
        return

    async with UnitOfWork() as uow:
        user_service = UserService(uow.users)
        user = await user_service.get_or_create_telegram_user(
            telegram_id=telegram_user.id, username=telegram_user.username
        )

    if user.is_banned:
        await message.reply_text(
            "Your account has been banned from using this bot. "
            "Contact an administrator if you believe this is a mistake."
        )
        return

    display_name = user.username or telegram_user.first_name or "there"
    command_lines = "\n".join(
        f"/{name} — {description}"
        for name, description in constants.BOT_COMMANDS
        if name not in constants.ADMIN_ONLY_COMMANDS
    )

    await message.reply_text(
        f"Welcome, {display_name}! 👋\n\n"
        "I'm your AI crypto signal bot. I scan the market and deliver "
        "trading signals for the symbols and timeframes you subscribe to.\n\n"
        "Here's what you can do:\n"
        f"{command_lines}\n\n"
        f"Use /{constants.CMD_SUBSCRIBE} to start receiving signals, or "
        f"/{constants.CMD_HELP} any time you need this list again."
    )


def register(application: Application) -> None:
    """Register the /start command handler on `application`."""
    application.add_handler(CommandHandler(constants.CMD_START, handle_start))