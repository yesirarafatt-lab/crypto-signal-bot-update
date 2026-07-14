# src/infrastructure/telegram/middlewares/logging_middleware.py
"""
Per-update logging with correlation id.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Final

from telegram import Update
from telegram.ext import Application, ContextTypes, TypeHandler

from src.config.logger import get_logger

logger = get_logger(__name__)

_STATE_KEY: Final[str] = "_logging_middleware_state"


def _describe_update(update: Update) -> dict[str, Any]:
    user = update.effective_user
    chat = update.effective_chat

    kind = "unknown"
    if update.message is not None:
        kind = "message"
    elif update.edited_message is not None:
        kind = "edited_message"
    elif update.callback_query is not None:
        kind = "callback_query"
    elif update.inline_query is not None:
        kind = "inline_query"
    elif update.my_chat_member is not None:
        kind = "my_chat_member"

    return {
        "update_id": update.update_id,
        "update_type": kind,
        "user_id": user.id if user is not None else None,
        "username": user.username if user is not None else None,
        "chat_id": chat.id if chat is not None else None,
    }


async def _log_update_received(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Assigns a correlation id to the update and logs its receipt.

    Registered in handler group -1 so it observes every update exactly
    once, before any command/message/callback handler in the default (or
    later) groups runs.
    """
    correlation_id = uuid.uuid4().hex
    state: dict[int, tuple[str, float]] = context.bot_data.setdefault(_STATE_KEY, {})
    state[update.update_id] = (correlation_id, time.monotonic())

    logger.info(
        "Update received.",
        extra={"correlation_id": correlation_id, **_describe_update(update)},
    )


async def _log_update_processed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Logs completion of an update's processing along with elapsed duration.

    Registered in a very high handler group so it fires after every other
    registered handler group has had a chance to process the update.
    """
    state: dict[int, tuple[str, float]] = context.bot_data.get(_STATE_KEY, {})
    entry = state.pop(update.update_id, None)
    if entry is None:
        return

    correlation_id, started_at = entry
    elapsed_ms = round((time.monotonic() - started_at) * 1000, 2)

    logger.info(
        "Update processed.",
        extra={
            "correlation_id": correlation_id,
            "update_id": update.update_id,
            "elapsed_ms": elapsed_ms,
        },
    )


def register_logging_middleware(application: Application) -> None:
    """Registers the receive/complete logging TypeHandlers on `application`.

    Call once during bot startup (e.g. from bot.py's Application builder)
    before polling/webhook processing begins.
    """
    application.add_handler(TypeHandler(Update, _log_update_received), group=-1)
    application.add_handler(TypeHandler(Update, _log_update_processed), group=999)
