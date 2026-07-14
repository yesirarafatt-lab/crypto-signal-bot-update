# src/infrastructure/telegram/command_utils.py
"""
Shared helpers reused across Telegram command/callback handlers.

Centralizes the small pieces of logic every handler otherwise duplicates:
resolving the calling Telegram user to a domain `UserDTO` (with the banned
check), MarkdownV2 escaping, and the callback-data / keyboard conventions
used by the paginated and confirm/cancel flows.
"""

from __future__ import annotations

import re
from typing import Final

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update

from src.application.dto.user_dto import UserDTO
from src.application.services.user_service import UserService
from src.config.logger import get_logger
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.telegram import constants

logger = get_logger(__name__)

_MARKDOWN_V2_SPECIAL_CHARS: Final[str] = r"_*[]()~`>#+-=|{}.!"
_MARKDOWN_V2_ESCAPE_PATTERN: Final[re.Pattern[str]] = re.compile(
    f"([{re.escape(_MARKDOWN_V2_SPECIAL_CHARS)}])"
)


def escape_markdown_v2(text: str) -> str:
    """Escape every character Telegram's MarkdownV2 parser treats as
    special, per https://core.telegram.org/bots/api#markdownv2-style.

    Apply this to any dynamic value (symbols, numbers, usernames, free-text)
    interpolated into a MarkdownV2-formatted message; never apply it to the
    literal formatting markers (`*bold*`, `_italic_`, ...) themselves.
    """
    return _MARKDOWN_V2_ESCAPE_PATTERN.sub(r"\\\1", text)


async def resolve_active_user(update: Update) -> UserDTO | None:
    """Resolve the update's sender to a `UserDTO`, registering them on
    first contact, and reply with a ban notice (returning None) if they are
    banned.

    Returns None (having already replied, or having nothing to reply to)
    whenever the caller should stop handling the update; every command
    handler that needs "the current user" should start with this and bail
    out early on None.
    """
    message = update.effective_message
    telegram_user = update.effective_user
    if message is None or telegram_user is None:
        return None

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
        return None

    return user


def build_confirm_keyboard(action: str) -> InlineKeyboardMarkup:
    """Build a Yes/No confirmation keyboard for `action`.

    `action` is echoed back in callback_data (see `parse_confirm_callback`)
    so the handler that receives the button press knows which pending
    confirmation it resolves.
    """
    sep = constants.CALLBACK_SEP
    prefix = constants.CB_PREFIX_CONFIRM
    rows = [
        [
            InlineKeyboardButton(
                "✅ Confirm", callback_data=f"{prefix}{sep}{action}{sep}yes"
            ),
            InlineKeyboardButton(
                "❌ Cancel", callback_data=f"{prefix}{sep}{action}{sep}no"
            ),
        ]
    ]
    return InlineKeyboardMarkup(rows)


def parse_confirm_callback(data: str) -> tuple[str, bool] | None:
    """Parse a `build_confirm_keyboard` callback_data string.

    Returns `(action, accepted)`, or None if `data` isn't a well-formed
    confirm callback.
    """
    parts = data.split(constants.CALLBACK_SEP)
    if len(parts) != 3 or parts[0] != constants.CB_PREFIX_CONFIRM:
        return None
    action, choice = parts[1], parts[2]
    if choice not in ("yes", "no"):
        return None
    return action, choice == "yes"


def build_prev_next_keyboard(
    *, page: int, has_next: bool, callback_for_page: "callable[[int], str]"
) -> InlineKeyboardMarkup:
    """Build a Prev/Next row for a paginated list view, without requiring a
    known total page count.

    `page` is 1-indexed. The Prev button is omitted on page 1; the Next
    button is omitted when the caller has already determined (typically by
    fetching one extra row) that there is no further page.
    `callback_for_page` builds the callback_data for a given target page.
    """
    buttons: list[InlineKeyboardButton] = []
    if page > 1:
        buttons.append(InlineKeyboardButton("⬅️ Prev", callback_data=callback_for_page(page - 1)))
    buttons.append(InlineKeyboardButton(f"· {page} ·", callback_data=constants.CB_NOOP))
    if has_next:
        buttons.append(InlineKeyboardButton("Next ➡️", callback_data=callback_for_page(page + 1)))
    return InlineKeyboardMarkup([buttons])


def build_history_page_callback(page: int, symbol: str | None) -> str:
    """Build the callback_data for jumping /history to `page`, preserving
    the optional `symbol` filter for that same paginated view."""
    sep = constants.CALLBACK_SEP
    token = symbol if symbol is not None else constants.CB_TOKEN_ALL_SYMBOLS
    return f"{constants.CB_PREFIX_HISTORY}{sep}{constants.CB_PREFIX_PAGE}{sep}{page}{sep}{token}"


def parse_history_page_callback(data: str) -> tuple[int, str | None] | None:
    """Parse a `build_history_page_callback` callback_data string.

    Returns `(page, symbol)` (symbol is None when unfiltered), or None if
    `data` isn't a well-formed history-page callback.
    """
    parts = data.split(constants.CALLBACK_SEP)
    if len(parts) != 4 or parts[0] != constants.CB_PREFIX_HISTORY or parts[1] != constants.CB_PREFIX_PAGE:
        return None
    try:
        page = int(parts[2])
    except ValueError:
        return None
    if page < 1:
        return None
    symbol = None if parts[3] == constants.CB_TOKEN_ALL_SYMBOLS else parts[3]
    return page, symbol


def truncate(text: str, max_length: int) -> str:
    """Truncate `text` to `max_length`, appending an ellipsis marker if it
    was cut, without ever exceeding `max_length`."""
    if len(text) <= max_length:
        return text
    return text[: max(0, max_length - 1)] + "…"
