"""
PTB v22 Application builder, startup/shutdown lifecycle.
"""

from __future__ import annotations

from types import ModuleType
from typing import Final

from telegram import BotCommand, BotCommandScopeChat, BotCommandScopeDefault
from telegram.error import TelegramError
from telegram.ext import Application, ApplicationBuilder, ContextTypes

from src.config.logger import get_logger
from src.config.settings import get_settings
from src.infrastructure.telegram import constants
from src.infrastructure.telegram.handlers import (
    admin_handler,
    error_handler,
    help_handler,
    history_handler,
    settings_handler,
    signal_handler,
    start_handler,
    status_handler,
    subscribe_handler,
    unsubscribe_handler,
)
from src.infrastructure.telegram.middlewares import (
    auth_middleware,
    logging_middleware,
    throttling_middleware,
)

logger = get_logger(__name__)

# Handler modules registered against `application`, in registration order.
# Each module may optionally expose a `register(application: Application) ->
# None` function that wires its own CommandHandler/CallbackQueryHandler(s).
# Modules that don't (not yet implemented) are skipped with a warning
# rather than crashing the whole bot component — mirrors the defensive
# pattern `src/main.py` already uses around this module's own
# `build_application()`.
_HANDLER_MODULES: Final[tuple[ModuleType, ...]] = (
    start_handler,
    help_handler,
    status_handler,
    signal_handler,
    subscribe_handler,
    unsubscribe_handler,
    history_handler,
    settings_handler,
    admin_handler,
)

# Middleware modules registered against `application` before any handler
# module, in registration order. Each exposes `register_<name>_middleware`.
_MIDDLEWARE_REGISTRARS: Final[tuple[tuple[ModuleType, str], ...]] = (
    (logging_middleware, "register_logging_middleware"),
    (auth_middleware, "register_auth_middleware"),
    (throttling_middleware, "register_throttling_middleware"),
)


def _call_if_present(module: ModuleType, attr_name: str, application: Application) -> bool:
    """Call `module.<attr_name>(application)` if it exists and is callable.

    Returns whether the call was made. Missing/non-callable attributes are
    logged and skipped rather than raising, since several modules in this
    codebase are still scaffolded and not yet implemented.
    """
    func = getattr(module, attr_name, None)
    if not callable(func):
        logger.warning(
            "%s.%s() is not implemented yet; skipping registration.",
            module.__name__,
            attr_name,
        )
        return False

    func(application)
    return True


def _register_middlewares(application: Application) -> None:
    """Register every implemented middleware, in `_MIDDLEWARE_REGISTRARS` order."""
    for module, attr_name in _MIDDLEWARE_REGISTRARS:
        _call_if_present(module, attr_name, application)


def _register_handlers(application: Application) -> None:
    """Register every implemented command/callback handler module."""
    for module in _HANDLER_MODULES:
        _call_if_present(module, "register", application)


def _register_error_handler(application: Application) -> None:
    """Register the global PTB error handler.

    Delegates to `error_handler.handle_error` if that module has been
    implemented; otherwise falls back to a minimal handler that just logs
    the exception, so an unhandled error in any handler never crashes the
    polling loop.
    """
    handler = getattr(error_handler, "handle_error", None)
    if callable(handler):
        application.add_error_handler(handler)
        return

    logger.warning(
        "%s.handle_error() is not implemented yet; registering a fallback "
        "logging-only error handler.",
        error_handler.__name__,
    )

    async def _fallback_handle_error(
        update: object, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        logger.error(
            "Unhandled exception while processing update %r.",
            update,
            exc_info=context.error,
        )

    application.add_error_handler(_fallback_handle_error)


async def _set_bot_commands(application: Application) -> None:
    """Publish the bot's command list to Telegram's client-side command menu.

    Admin-only commands are published solely to each configured admin's
    private chat scope; everyone else gets the default scope populated
    with the remaining, non-admin commands.
    """
    settings = get_settings()

    default_commands = [
        BotCommand(name, description)
        for name, description in constants.BOT_COMMANDS
        if name not in constants.ADMIN_ONLY_COMMANDS
    ]
    admin_commands = [
        BotCommand(name, description) for name, description in constants.BOT_COMMANDS
    ]

    try:
        await application.bot.set_my_commands(
            default_commands, scope=BotCommandScopeDefault()
        )
    except TelegramError:
        logger.exception("Failed to set default bot commands.")

    for admin_id in settings.telegram.admin_ids:
        try:
            await application.bot.set_my_commands(
                admin_commands, scope=BotCommandScopeChat(chat_id=admin_id)
            )
        except TelegramError:
            logger.exception("Failed to set admin bot commands for chat_id=%s.", admin_id)


async def _post_init(application: Application) -> None:
    """PTB `post_init` hook: runs once, after `Application.initialize()`.

    Called by PTB itself as part of the `async with application` context
    manager entered in `src/main.py`, before polling/webhook processing
    begins.
    """
    settings = get_settings()
    application.bot_data[constants.BOT_DATA_USER_SERVICE] = None
    application.bot_data[constants.BOT_DATA_SIGNAL_SERVICE] = None
    application.bot_data[constants.BOT_DATA_SUBSCRIPTION_SERVICE] = None
    application.bot_data[constants.BOT_DATA_NOTIFIER] = None

    await _set_bot_commands(application)

    bot_user = await application.bot.get_me()
    logger.info(
        "Telegram bot initialized as @%s (id=%s, environment=%s).",
        bot_user.username,
        bot_user.id,
        settings.environment,
    )


async def _post_shutdown(application: Application) -> None:
    """PTB `post_shutdown` hook: runs once, after `Application.shutdown()`."""
    logger.info("Telegram bot shutdown complete.")


def build_application() -> Application:
    """Build (but do not start) the PTB v22 `Application`.

    Returns a fully configured `Application` — token set, middleware and
    handler modules registered, lifecycle hooks attached — ready for the
    caller (`src/main.py`) to `async with` and start polling/webhook
    processing on. This function itself never starts the bot; that is the
    caller's responsibility.
    """
    settings = get_settings()

    application = (
        ApplicationBuilder()
        .token(settings.telegram.bot_token.get_secret_value())
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )

    _register_middlewares(application)
    _register_handlers(application)
    _register_error_handler(application)

    logger.info("Telegram Application built (use_webhook=%s).", settings.telegram.use_webhook)
    return application