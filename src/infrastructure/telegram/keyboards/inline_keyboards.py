# src/infrastructure/telegram/keyboards/inline_keyboards.py
"""
Inline keyboard builders (settings, pagination, confirm).
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from ..constants import (
    ADMIN_BAN_USER,
    ADMIN_BROADCAST,
    ADMIN_STATS,
    ADMIN_UNBAN_USER,
    ADMIN_USERS,
    CALLBACK_CANCEL,
    PAGE_NEXT,
    PAGE_NOOP,
    PAGE_PREV,
    SETTINGS_BACK,
    SETTINGS_CLOSE,
    SETTINGS_TOGGLE_NOTIFICATIONS,
    SETTINGS_TOGGLE_RISK_ALERTS,
    build_confirm_callback,
    build_page_callback,
)


def _toggle_label(label: str, *, enabled: bool) -> str:
    indicator = "✅" if enabled else "❌"
    return f"{indicator} {label}"


def build_settings_keyboard(
    *, notifications_enabled: bool, risk_alerts_enabled: bool
) -> InlineKeyboardMarkup:
    """Builds the /settings inline menu with per-preference toggle buttons."""
    rows = [
        [
            InlineKeyboardButton(
                _toggle_label("Notifications", enabled=notifications_enabled),
                callback_data=SETTINGS_TOGGLE_NOTIFICATIONS,
            )
        ],
        [
            InlineKeyboardButton(
                _toggle_label("Risk alerts", enabled=risk_alerts_enabled),
                callback_data=SETTINGS_TOGGLE_RISK_ALERTS,
            )
        ],
        [
            InlineKeyboardButton("⬅️ Back", callback_data=SETTINGS_BACK),
            InlineKeyboardButton("✖️ Close", callback_data=SETTINGS_CLOSE),
        ],
    ]
    return InlineKeyboardMarkup(rows)


def build_pagination_keyboard(
    *, current_page: int, total_pages: int
) -> InlineKeyboardMarkup:
    """Builds a Prev/page-indicator/Next row for paginated list views.

    `current_page` and `total_pages` are both 1-indexed. Navigation buttons
    at the boundaries are replaced with a no-op button so Telegram never
    shows a dead callback_data pointing outside the valid range.
    """
    prev_button = (
        InlineKeyboardButton("⬅️", callback_data=build_page_callback(current_page - 1))
        if current_page > 1
        else InlineKeyboardButton(" ", callback_data=PAGE_NOOP)
    )
    next_button = (
        InlineKeyboardButton("➡️", callback_data=build_page_callback(current_page + 1))
        if current_page < total_pages
        else InlineKeyboardButton(" ", callback_data=PAGE_NOOP)
    )
    indicator_button = InlineKeyboardButton(
        f"{current_page}/{total_pages}", callback_data=PAGE_NOOP
    )
    return InlineKeyboardMarkup([[prev_button, indicator_button, next_button]])


def build_confirm_keyboard(action: str) -> InlineKeyboardMarkup:
    """Builds a Yes/No confirmation keyboard scoped to a specific `action`.

    `action` is echoed back in the callback_data so the handler can tell
    which pending confirmation this button press resolves.
    """
    rows = [
        [
            InlineKeyboardButton(
                "✅ Confirm", callback_data=build_confirm_callback(action, accepted=True)
            ),
            InlineKeyboardButton(
                "❌ Cancel", callback_data=build_confirm_callback(action, accepted=False)
            ),
        ]
    ]
    return InlineKeyboardMarkup(rows)


def build_admin_menu_keyboard() -> InlineKeyboardMarkup:
    """Builds the /admin inline menu (broadcast, stats, user management)."""
    rows = [
        [InlineKeyboardButton("📢 Broadcast", callback_data=ADMIN_BROADCAST)],
        [InlineKeyboardButton("📊 Stats", callback_data=ADMIN_STATS)],
        [InlineKeyboardButton("👥 Users", callback_data=ADMIN_USERS)],
        [
            InlineKeyboardButton("🚫 Ban user", callback_data=ADMIN_BAN_USER),
            InlineKeyboardButton("♻️ Unban user", callback_data=ADMIN_UNBAN_USER),
        ],
        [InlineKeyboardButton("✖️ Close", callback_data=CALLBACK_CANCEL)],
    ]
    return InlineKeyboardMarkup(rows)