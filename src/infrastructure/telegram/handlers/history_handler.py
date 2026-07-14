# src/infrastructure/telegram/handlers/history_handler.py
"""
/history command handler.
"""

from __future__ import annotations

from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from src.application.dto.signal_dto import SignalDTO
from src.application.use_cases.get_signal_history_use_case import GetSignalHistoryUseCase
from src.config.logger import get_logger
from src.core.domain.value_objects.symbol import Symbol
from src.core.exceptions.validation_exceptions import InvalidValueError
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.telegram import constants
from src.infrastructure.telegram.command_utils import (
    build_history_page_callback,
    build_prev_next_keyboard,
    parse_history_page_callback,
    resolve_active_user,
)
from src.utils.validators import parse_symbol

logger = get_logger(__name__)

_PAGE_SIZE = constants.DEFAULT_PAGE_SIZE


def _format_line(dto: SignalDTO) -> str:
    """Render one `SignalDTO` as a single history list line."""
    emoji = "🟢" if dto.direction == "buy" else "🔴" if dto.direction == "sell" else "⚪"
    return (
        f"{emoji} {dto.symbol} · {dto.timeframe} — {dto.direction.upper()} "
        f"({dto.status}) · {dto.created_at:%Y-%m-%d %H:%M UTC}"
    )


async def _render_page(symbol: Symbol | None, page: int) -> tuple[str, bool]:
    """Fetch and format one page of signal history.

    Fetches `_PAGE_SIZE + 1` rows to cheaply detect whether a further page
    exists, without needing a separate count query. Returns the rendered
    text and whether a next page is available.
    """
    offset = (page - 1) * _PAGE_SIZE
    async with UnitOfWork() as uow:
        use_case = GetSignalHistoryUseCase(uow.signals)
        signals = await use_case.execute(symbol=symbol, limit=_PAGE_SIZE + 1, offset=offset)

    has_next = len(signals) > _PAGE_SIZE
    page_signals = signals[:_PAGE_SIZE]

    if not page_signals:
        header = f"No signal history{f' for {symbol}' if symbol else ''}."
        return header, False

    header = f"Signal history{f' for {symbol}' if symbol else ''} (page {page}):"
    lines = [header, ""] + [_format_line(dto) for dto in page_signals]
    return "\n".join(lines), has_next


async def handle_history(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /history [SYMBOL]: show the first page of signal history,
    most recent first, optionally filtered to one symbol."""
    message = update.effective_message
    if message is None:
        return

    user = await resolve_active_user(update)
    if user is None:
        return

    symbol: Symbol | None = None
    args = list(context.args or [])
    if args:
        try:
            symbol = parse_symbol(args[0])
        except InvalidValueError:
            await message.reply_text(
                "Couldn't parse that symbol. Usage: /history [SYMBOL], e.g. /history BTC/USDT"
            )
            return

    text, has_next = await _render_page(symbol, page=1)
    symbol_str = symbol.value if symbol else None
    keyboard = build_prev_next_keyboard(
        page=1,
        has_next=has_next,
        callback_for_page=lambda p: build_history_page_callback(p, symbol_str),
    )
    await message.reply_text(text, reply_markup=keyboard if has_next else None)


async def handle_history_page(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle a Prev/Next pagination button press on a /history listing."""
    query = update.callback_query
    if query is None or query.data is None or query.message is None:
        return
    await query.answer()

    parsed = parse_history_page_callback(query.data)
    if parsed is None:
        return
    page, symbol_str = parsed

    symbol = Symbol(symbol_str) if symbol_str is not None else None
    text, has_next = await _render_page(symbol, page)
    keyboard = build_prev_next_keyboard(
        page=page,
        has_next=has_next,
        callback_for_page=lambda p: build_history_page_callback(p, symbol_str),
    )
    await query.edit_message_text(text, reply_markup=keyboard)


def register(application: Application) -> None:
    """Register /history and its pagination callback on `application`."""
    application.add_handler(CommandHandler(constants.CMD_HISTORY, handle_history))
    application.add_handler(
        CallbackQueryHandler(
            handle_history_page,
            pattern=f"^{constants.CB_PREFIX_HISTORY}{constants.CALLBACK_SEP}{constants.CB_PREFIX_PAGE}{constants.CALLBACK_SEP}",
        )
    )
