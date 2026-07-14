"""
Timezone-safe datetime helpers.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

_MS_PER_SECOND = 1000


def utcnow() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def to_utc(value: datetime) -> datetime:
    """Return `value` converted to UTC, treating naive datetimes as already UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def ensure_aware(value: datetime) -> datetime:
    """Alias of `to_utc`, kept for call-sites that want to express intent
    ("make this timezone-aware") rather than "convert this to UTC"."""
    return to_utc(value)


def to_millis(value: datetime) -> int:
    """Convert a datetime to Unix epoch milliseconds (as used by exchange APIs)."""
    return int(to_utc(value).timestamp() * _MS_PER_SECOND)


def from_millis(millis: int) -> datetime:
    """Convert Unix epoch milliseconds (as returned by exchange APIs) to a
    timezone-aware UTC datetime."""
    return datetime.fromtimestamp(millis / _MS_PER_SECOND, tz=timezone.utc)


def is_within(value: datetime, *, reference: datetime | None = None, tolerance: timedelta) -> bool:
    """True if `value` falls within `tolerance` of `reference` (defaults to now)."""
    ref = reference if reference is not None else utcnow()
    return abs(to_utc(value) - to_utc(ref)) <= tolerance


def floor_to_interval(value: datetime, interval_seconds: int) -> datetime:
    """Floor `value` down to the nearest multiple of `interval_seconds` since epoch.

    Used to align timestamps onto candle-close boundaries (e.g. flooring to
    the start of the current 1h candle).
    """
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be > 0.")
    aware = to_utc(value)
    epoch_seconds = aware.timestamp()
    floored = (epoch_seconds // interval_seconds) * interval_seconds
    return datetime.fromtimestamp(floored, tz=timezone.utc)


def next_interval_boundary(value: datetime, interval_seconds: int) -> datetime:
    """Return the next timestamp at, or after, `value` that aligns to
    `interval_seconds` since epoch."""
    floored = floor_to_interval(value, interval_seconds)
    if floored == to_utc(value):
        return floored
    return floored + timedelta(seconds=interval_seconds)


def format_iso(value: datetime) -> str:
    """Format `value` as an ISO-8601 string in UTC with a 'Z' suffix."""
    return to_utc(value).isoformat().replace("+00:00", "Z")


def humanize_duration(seconds: float) -> str:
    """Render a duration in seconds as a compact human-readable string, e.g. '2h 15m'."""
    if seconds < 0:
        raise ValueError("seconds must be >= 0.")
    total_seconds = int(round(seconds))
    days, remainder = divmod(total_seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, secs = divmod(remainder, 60)

    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if not parts or (secs and not days and not hours):
        parts.append(f"{secs}s")
    return " ".join(parts)
