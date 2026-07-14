"""
Input/data validation helpers.

Pure functions used by API schemas, Telegram handlers, and use cases to
validate raw external input before it is turned into domain value objects.
These raise plain `ValueError`/`InvalidValueError` rather than
framework-specific exceptions so they can be reused across FastAPI,
python-telegram-bot, and application-layer code alike.
"""

from __future__ import annotations

import re
from typing import Final

from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.timeframe import Timeframe
from src.core.exceptions.validation_exceptions import InvalidValueError

_EMAIL_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"
)
_RAW_SYMBOL_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9]{2,20}[/\-]?[A-Za-z0-9]{2,20}$")


def is_valid_email(email: str) -> bool:
    """True if `email` is a syntactically valid email address."""
    return bool(_EMAIL_PATTERN.match(email.strip()))


def validate_email(email: str) -> str:
    """Return `email` normalized (trimmed, lower-cased) if valid.

    Raises:
        InvalidValueError: if the email is malformed.
    """
    normalized = email.strip().lower()
    if not is_valid_email(normalized):
        raise InvalidValueError(f"'{email}' is not a valid email address.")
    return normalized


def normalize_symbol_string(raw: str) -> str:
    """Normalize a loosely-formatted symbol string (e.g. 'btcusdt', 'BTC-USDT',
    'btc/usdt') into the internal 'BASE/QUOTE' notation.

    This is a best-effort heuristic for common quote assets, intended for
    user-facing input (Telegram commands, API query params); exchange-side
    normalization for exchange-specific tickers belongs in
    `infrastructure/exchanges/symbol_normalizer.py`.

    Raises:
        InvalidValueError: if the input cannot be parsed into base/quote parts.
    """
    cleaned = raw.strip().upper().replace("-", "/").replace("_", "/")
    if "/" in cleaned:
        parts = cleaned.split("/")
        if len(parts) != 2 or not all(parts):
            raise InvalidValueError(f"Cannot parse symbol '{raw}'.")
        return f"{parts[0]}/{parts[1]}"

    if not _RAW_SYMBOL_PATTERN.match(cleaned):
        raise InvalidValueError(f"Cannot parse symbol '{raw}'.")

    known_quotes = ("USDT", "USDC", "BUSD", "USD", "BTC", "ETH")
    for quote in known_quotes:
        if cleaned.endswith(quote) and len(cleaned) > len(quote):
            return f"{cleaned[: -len(quote)]}/{quote}"

    raise InvalidValueError(
        f"Cannot infer base/quote split for '{raw}'. Use explicit 'BASE/QUOTE' notation."
    )


def parse_symbol(raw: str) -> Symbol:
    """Parse and validate a user-supplied symbol string into a `Symbol` value object."""
    return Symbol(normalize_symbol_string(raw))


def parse_timeframe(raw: str) -> Timeframe:
    """Parse and validate a user-supplied timeframe string into a `Timeframe` value object."""
    return Timeframe.from_string(raw.strip().lower())


def validate_positive(value: float, *, field_name: str) -> float:
    """Return `value` if strictly positive.

    Raises:
        InvalidValueError: if `value` is not strictly positive.
    """
    if value <= 0:
        raise InvalidValueError(f"'{field_name}' must be strictly positive, got {value}.")
    return value


def validate_percentage(value: float, *, field_name: str) -> float:
    """Return `value` if within the inclusive [0, 100] range.

    Raises:
        InvalidValueError: if `value` is outside [0, 100].
    """
    if not (0.0 <= value <= 100.0):
        raise InvalidValueError(f"'{field_name}' must be within [0, 100], got {value}.")
    return value


def validate_non_empty_string(value: str, *, field_name: str) -> str:
    """Return `value` stripped, if non-empty after stripping.

    Raises:
        InvalidValueError: if `value` is empty or whitespace-only.
    """
    stripped = value.strip()
    if not stripped:
        raise InvalidValueError(f"'{field_name}' must not be empty.")
    return stripped


def validate_telegram_id(value: int) -> int:
    """Return `value` if it is a plausible positive Telegram user id.

    Raises:
        InvalidValueError: if `value` is not a positive integer.
    """
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise InvalidValueError(f"Telegram id must be a positive integer, got {value!r}.")
    return value


def validate_password_strength(password: str, *, min_length: int = 8) -> str:
    """Return `password` if it meets minimum strength requirements
    (length, at least one letter and one digit).

    Raises:
        InvalidValueError: if the password is too weak.
    """
    if len(password) < min_length:
        raise InvalidValueError(f"Password must be at least {min_length} characters long.")
    if not re.search(r"[A-Za-z]", password):
        raise InvalidValueError("Password must contain at least one letter.")
    if not re.search(r"\d", password):
        raise InvalidValueError("Password must contain at least one digit.")
    return password


def validate_ohlcv_consistency(open_: float, high: float, low: float, close: float) -> None:
    """Validate OHLC relationships without constructing a `Candle` entity.

    Raises:
        InvalidValueError: if the OHLC values are internally inconsistent.
    """
    if high < low:
        raise InvalidValueError(f"high ({high}) cannot be below low ({low}).")
    if not (low <= open_ <= high):
        raise InvalidValueError(f"open ({open_}) must lie between low ({low}) and high ({high}).")
    if not (low <= close <= high):
        raise InvalidValueError(f"close ({close}) must lie between low ({low}) and high ({high}).")
