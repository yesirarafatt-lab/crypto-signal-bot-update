# src/infrastructure/telegram/filters/admin_filter.py
"""
Custom filter restricting handlers to admin users.
"""

from __future__ import annotations

from telegram import Update
from telegram.ext import filters

from src.config.settings import get_settings


class AdminFilter(filters.UpdateFilter):
    """Matches updates whose sender's Telegram user id is in
    `TELEGRAM_ADMIN_IDS`.

    Operates on the raw update (rather than just messages) so it can gate
    command handlers, callback query handlers, and any other update type
    with a single filter, e.g.:

        application.add_handler(CommandHandler("admin", admin_handler, filters=ADMIN_FILTER))
    """

    def __init__(self) -> None:
        super().__init__(name="AdminFilter")

    def filter(self, update: Update) -> bool:
        user = update.effective_user
        if user is None:
            return False
        return user.id in get_settings().telegram.admin_ids


ADMIN_FILTER = AdminFilter()
