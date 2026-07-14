"""
Command names, callback data keys, role constants.
"""

from __future__ import annotations

from typing import Final

# ---------------------------------------------------------------------------
# Bot commands (registered with BotFather / Application.bot_data["commands"])
# ---------------------------------------------------------------------------

CMD_START: Final[str] = "start"
CMD_HELP: Final[str] = "help"
CMD_STATUS: Final[str] = "status"
CMD_SIGNAL: Final[str] = "signal"
CMD_SIGNALS: Final[str] = "signals"
CMD_HISTORY: Final[str] = "history"
CMD_SETTINGS: Final[str] = "settings"
CMD_SUBSCRIBE: Final[str] = "subscribe"
CMD_UNSUBSCRIBE: Final[str] = "unsubscribe"
CMD_ADMIN: Final[str] = "admin"
CMD_CANCEL: Final[str] = "cancel"

BOT_COMMANDS: Final[list[tuple[str, str]]] = [
    (CMD_START, "Start the bot and register your account"),
    (CMD_HELP, "Show available commands"),
    (CMD_STATUS, "Show bot and market status"),
    (CMD_SIGNAL, "Request an on-demand signal"),
    (CMD_SIGNALS, "List your active signals"),
    (CMD_HISTORY, "View your signal/trade history"),
    (CMD_SETTINGS, "Manage your notification settings"),
    (CMD_SUBSCRIBE, "Subscribe to a symbol/timeframe"),
    (CMD_UNSUBSCRIBE, "Unsubscribe from a symbol/timeframe"),
    (CMD_ADMIN, "Open the admin panel (admins only)"),
]

ADMIN_ONLY_COMMANDS: Final[frozenset[str]] = frozenset({CMD_ADMIN})

# ---------------------------------------------------------------------------
# Callback data keys / prefixes (used to route CallbackQueryHandler)
#
# Callback data is built as "<prefix><sep><payload>" so handlers can route
# on prefix alone via `startswith`, then parse the remainder.
# ---------------------------------------------------------------------------

CALLBACK_SEP: Final[str] = ":"

CB_PREFIX_SETTINGS: Final[str] = "settings"
CB_PREFIX_SUBSCRIBE: Final[str] = "subscribe"
CB_PREFIX_UNSUBSCRIBE: Final[str] = "unsubscribe"
CB_PREFIX_SIGNAL: Final[str] = "signal"
CB_PREFIX_HISTORY: Final[str] = "history"
CB_PREFIX_ADMIN: Final[str] = "admin"
CB_PREFIX_CONFIRM: Final[str] = "confirm"
CB_PREFIX_CANCEL: Final[str] = "cancel"
CB_PREFIX_PAGE: Final[str] = "page"
CB_PREFIX_SYMBOL: Final[str] = "symbol"
CB_PREFIX_TIMEFRAME: Final[str] = "timeframe"
CB_PREFIX_NOOP: Final[str] = "noop"

# Fully-formed callback data values for simple (payload-less) actions.
CB_SETTINGS_TOGGLE_NOTIFICATIONS: Final[str] = f"{CB_PREFIX_SETTINGS}{CALLBACK_SEP}toggle_notifications"
CB_SETTINGS_TOGGLE_RISK_ALERTS: Final[str] = f"{CB_PREFIX_SETTINGS}{CALLBACK_SEP}toggle_risk_alerts"
CB_SETTINGS_BACK: Final[str] = f"{CB_PREFIX_SETTINGS}{CALLBACK_SEP}back"

CB_ADMIN_BAN_USER: Final[str] = f"{CB_PREFIX_ADMIN}{CALLBACK_SEP}ban_user"
CB_ADMIN_UNBAN_USER: Final[str] = f"{CB_PREFIX_ADMIN}{CALLBACK_SEP}unban_user"
CB_ADMIN_BROADCAST: Final[str] = f"{CB_PREFIX_ADMIN}{CALLBACK_SEP}broadcast"
CB_ADMIN_VIEW_STATS: Final[str] = f"{CB_PREFIX_ADMIN}{CALLBACK_SEP}view_stats"
CB_ADMIN_BACK: Final[str] = f"{CB_PREFIX_ADMIN}{CALLBACK_SEP}back"

CB_NOOP: Final[str] = CB_PREFIX_NOOP

# Payload token meaning "no symbol filter" in history pagination callback_data.
CB_TOKEN_ALL_SYMBOLS: Final[str] = "ALL"

# `CB_PREFIX_CONFIRM` action payloads (the `action` argument threaded through
# `command_utils.build_confirm_keyboard`/`parse_confirm_callback`).
CONFIRM_ACTION_SUBSCRIBE: Final[str] = "subscribe"
CONFIRM_ACTION_BROADCAST: Final[str] = "broadcast"

# `UDATA_AWAITING_INPUT` values: what a plain-text follow-up message from an
# admin, sent after tapping an /admin menu button, should be interpreted as.
ADMIN_ACTION_BAN: Final[str] = "ban_user"
ADMIN_ACTION_UNBAN: Final[str] = "unban_user"
ADMIN_ACTION_BROADCAST: Final[str] = "broadcast"

# ---------------------------------------------------------------------------
# Conversation / user_data & chat_data keys
# ---------------------------------------------------------------------------

UDATA_PENDING_SYMBOL: Final[str] = "pending_symbol"
UDATA_PENDING_TIMEFRAME: Final[str] = "pending_timeframe"
UDATA_AWAITING_INPUT: Final[str] = "awaiting_input"
UDATA_CURRENT_PAGE: Final[str] = "current_page"

BOT_DATA_USER_SERVICE: Final[str] = "user_service"
BOT_DATA_SIGNAL_SERVICE: Final[str] = "signal_service"
BOT_DATA_SUBSCRIPTION_SERVICE: Final[str] = "subscription_service"
BOT_DATA_NOTIFIER: Final[str] = "notifier"

# ---------------------------------------------------------------------------
# Role labels (mirrors src.core.domain.entities.user.UserRole values, kept
# as plain strings here so the telegram layer has no domain import cycle
# for simple display/formatting purposes)
# ---------------------------------------------------------------------------

ROLE_USER: Final[str] = "user"
ROLE_ADMIN: Final[str] = "admin"

# ---------------------------------------------------------------------------
# Pagination / formatting
# ---------------------------------------------------------------------------

DEFAULT_PAGE_SIZE: Final[int] = 5
MAX_MESSAGE_LENGTH: Final[int] = 4096

# ---------------------------------------------------------------------------
# Throttling
# ---------------------------------------------------------------------------

DEFAULT_THROTTLE_SECONDS: Final[float] = 1.0
