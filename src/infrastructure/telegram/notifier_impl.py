# src/infrastructure/telegram/notifier_impl.py
"""
Notifier implementation using PTB Bot.send_message.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Final

from telegram import Bot
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TelegramError, TimedOut

from src.application.dto.signal_dto import SignalDTO
from src.config.logger import get_logger
from src.core.domain.entities.signal import Signal
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.exceptions.repository_exceptions import EntityNotFoundError
from src.core.interfaces.notifier import Notifier
from src.infrastructure.database.unit_of_work import UnitOfWork
from src.infrastructure.telegram.command_utils import escape_markdown_v2
from src.infrastructure.telegram.constants import MAX_MESSAGE_LENGTH

logger = get_logger(__name__)

_MAX_SEND_ATTEMPTS: Final[int] = 3


_HTF_BIAS_LABELS: Final[dict[str, str]] = {
    "aligned": "HTF aligned ✅",
    "conflicting": "HTF conflicting ⚠️",
    "unavailable": "HTF n/a",
}


def _format_signal_message(signal: Signal) -> str:
    """Render `signal` as a MarkdownV2-formatted Telegram message body.

    Every dynamic text value is escaped with `escape_markdown_v2`; numeric
    values are wrapped in inline code spans both for readability and
    because MarkdownV2 code spans don't require escaping '.'/'-', which
    keeps formatted floats simple to interpolate.
    """
    dto = SignalDTO.from_entity(signal)
    direction_emoji = "🟢" if dto.direction == TradeDecision.BUY.value else "🔴"

    symbol = escape_markdown_v2(dto.symbol)
    timeframe = escape_markdown_v2(dto.timeframe)
    direction = escape_markdown_v2(dto.direction.upper())
    strength = escape_markdown_v2(dto.strength.replace("_", " ").title())
    stop_loss_basis = escape_markdown_v2(dto.stop_loss_basis)

    lines = [
        f"{direction_emoji} *{symbol} · {timeframe} — {direction}*",
        f"Strength: _{strength}_ \\(`{dto.confidence:.1f}%` confidence\\)",
    ]
    if dto.trade_grade:
        lines.append(f"Trade grade: `{escape_markdown_v2(dto.trade_grade)}`")

    context_bits: list[str] = []
    if dto.trend_direction:
        context_bits.append(f"Trend: {escape_markdown_v2(dto.trend_direction.title())}")
    if dto.market_regime:
        context_bits.append(
            f"Regime: {escape_markdown_v2(dto.market_regime.replace('_', ' ').title())}"
        )
    if dto.htf_bias:
        label = _HTF_BIAS_LABELS.get(dto.htf_bias, dto.htf_bias)
        context_bits.append(escape_markdown_v2(label))
    if context_bits:
        lines.append(" · ".join(context_bits))

    lines.append("")
    lines.append(
        f"Entry: `{dto.entry_lower:g}` – `{dto.entry_upper:g}` "
        f"\\(preferred `{dto.preferred_entry:g}`\\)"
    )
    lines.append(f"Stop loss: `{dto.stop_loss:g}` \\({stop_loss_basis}\\)")
    for tp in dto.take_profits:
        label = escape_markdown_v2(tp.label)
        lines.append(
            f"Take profit \\({label}\\): `{tp.price:g}` — `{tp.size_fraction:.0%}` of position"
        )
    lines.append(f"Risk/reward: `{dto.risk_reward_ratio:.2f}`")
    lines.append(f"Risk score: `{dto.risk_score:.1f}`")

    if dto.risk_notes:
        lines.append("")
        lines.append("⚠️ Risk notes:")
        for note in dto.risk_notes:
            lines.append(f"• {escape_markdown_v2(note)}")

    if dto.reasoning:
        lines.append("")
        lines.append(escape_markdown_v2(dto.reasoning))

    if dto.expires_at is not None:
        lines.append("")
        expires_label = escape_markdown_v2(dto.expires_at.strftime("%Y-%m-%d %H:%M UTC"))
        lines.append(f"Expires: {expires_label}")

    return "\n".join(lines)


class TelegramNotifierImpl(Notifier):
    """`Notifier` implementation delivering signals and plain messages to
    Telegram users via `telegram.Bot.send_message`.

    `user_id` throughout this class is the domain `User.id` (not a Telegram
    chat id); each call resolves it to the user's linked `telegram_id`
    through a fresh `UnitOfWork`, so this class stays decoupled from any
    particular request/update lifecycle.
    """

    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    async def send_signal(self, user_id: str, signal: Signal) -> bool:
        chat_id = await self._resolve_chat_id(user_id)
        if chat_id is None:
            return False
        return await self._send(chat_id, _format_signal_message(signal))

    async def send_message(self, user_id: str, text: str) -> bool:
        chat_id = await self._resolve_chat_id(user_id)
        if chat_id is None:
            return False
        return await self._send(chat_id, text)

    async def broadcast_signal(self, user_ids: Sequence[str], signal: Signal) -> int:
        text = _format_signal_message(signal)
        delivered = 0
        for user_id in user_ids:
            chat_id = await self._resolve_chat_id(user_id)
            if chat_id is None:
                continue
            if await self._send(chat_id, text):
                delivered += 1
        return delivered

    async def _resolve_chat_id(self, user_id: str) -> int | None:
        """Return the Telegram chat id to deliver to for `user_id`, or None
        if delivery should be skipped (unknown user, no linked Telegram
        account, banned user, or a persistence failure)."""
        try:
            async with UnitOfWork() as uow:
                user = await uow.users.get_by_id(user_id)
        except EntityNotFoundError:
            logger.warning("Cannot notify unknown user_id=%s.", user_id)
            return None
        except Exception:  # noqa: BLE001 - a lookup failure must not crash delivery
            logger.exception("Failed to look up user_id=%s for Telegram delivery.", user_id)
            return None

        if user.telegram_id is None:
            logger.warning("user_id=%s has no linked Telegram account; skipping.", user_id)
            return None
        if user.is_banned:
            logger.info("Skipping Telegram delivery to banned user_id=%s.", user_id)
            return None
        return user.telegram_id

    async def _send(
        self, chat_id: int, text: str, *, parse_mode: str | None = ParseMode.MARKDOWN_V2
    ) -> bool:
        """Deliver `text` to `chat_id`.

        Retries on rate limits (`RetryAfter`, honoring Telegram's requested
        delay) and transient network errors (`TimedOut`/`NetworkError`,
        with a short exponential backoff), up to `_MAX_SEND_ATTEMPTS`
        total. If MarkdownV2 entity parsing fails (e.g. a caller-supplied
        string, such as an admin broadcast, wasn't escaped), falls back to
        plain text once rather than dropping the message. Permanent
        failures (`Forbidden` — the user blocked the bot — or any other
        `BadRequest`) are not retried.
        """
        attempt = 0
        current_parse_mode = parse_mode
        while attempt < _MAX_SEND_ATTEMPTS:
            attempt += 1
            try:
                await self._bot.send_message(
                    chat_id=chat_id,
                    text=text[:MAX_MESSAGE_LENGTH],
                    parse_mode=current_parse_mode,
                    disable_web_page_preview=True,
                )
                return True
            except RetryAfter as exc:
                wait_seconds = float(exc.retry_after) + 0.5
                logger.warning(
                    "Rate-limited sending to chat_id=%s; retrying in %.1fs (attempt %d/%d).",
                    chat_id,
                    wait_seconds,
                    attempt,
                    _MAX_SEND_ATTEMPTS,
                )
                await asyncio.sleep(wait_seconds)
            except (TimedOut, NetworkError):
                if attempt >= _MAX_SEND_ATTEMPTS:
                    logger.warning(
                        "Giving up delivering to chat_id=%s after %d attempts (network error).",
                        chat_id,
                        attempt,
                    )
                    return False
                await asyncio.sleep(2 ** (attempt - 1))
            except BadRequest as exc:
                if current_parse_mode is not None and "can't parse entities" in str(exc).lower():
                    logger.warning(
                        "MarkdownV2 parse error delivering to chat_id=%s; retrying as plain text.",
                        chat_id,
                    )
                    current_parse_mode = None
                    continue
                logger.warning("Bad request delivering to chat_id=%s: %s", chat_id, exc)
                return False
            except Forbidden:
                logger.warning("chat_id=%s has blocked the bot or is unreachable.", chat_id)
                return False
            except TelegramError:
                logger.warning(
                    "Failed to deliver Telegram message to chat_id=%s.", chat_id, exc_info=True
                )
                return False
        return False
