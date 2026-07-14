# src/infrastructure/telegram/handlers/help_handler.py
"""
/help command handler.
"""

from __future__ import annotations

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from src.config.logger import get_logger
from src.infrastructure.telegram import constants
from src.infrastructure.telegram.filters.admin_filter import ADMIN_FILTER

logger = get_logger(__name__)


async def handle_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /help: list every command available to the caller, including
    admin-only commands if the caller is an administrator."""
    message = update.effective_message
    if message is None:
        return

    is_admin = ADMIN_FILTER.filter(update)

    lines = ["Available commands:", ""]
    for name, description in constants.BOT_COMMANDS:
        if name in constants.ADMIN_ONLY_COMMANDS and not is_admin:
            continue
        lines.append(f"/{name} — {description}")

    await message.reply_text("\n".join(lines))


def register(application: Application) -> None:
    """Register the /help command handler on `application`."""
    application.add_handler(CommandHandler(constants.CMD_HELP, handle_help))