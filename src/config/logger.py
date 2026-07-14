"""
Rotating, colorized, JSON-capable logging setup. Place: src/config/logger.py
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, ClassVar

import orjson

from src.config.settings import LoggingSettings, get_settings

_CONFIGURED = False

_RESERVED_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
        "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
        "created", "msecs", "relativeCreated", "thread", "threadName",
        "processName", "process", "taskName",
    }
)


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON, suitable for log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)

        extras = {
            key: value
            for key, value in record.__dict__.items()
            if key not in _RESERVED_RECORD_ATTRS and not key.startswith("_")
        }
        if extras:
            payload["extra"] = extras

        return orjson.dumps(payload, default=str).decode("utf-8")


class ColorFormatter(logging.Formatter):
    """Human-readable, ANSI-colorized console formatter."""

    _COLORS: ClassVar[dict[int, str]] = {
        logging.DEBUG: "\033[36m",
        logging.INFO: "\033[32m",
        logging.WARNING: "\033[33m",
        logging.ERROR: "\033[31m",
        logging.CRITICAL: "\033[1;31m",
    }
    _RESET = "\033[0m"

    def __init__(self) -> None:
        super().__init__(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    def format(self, record: logging.LogRecord) -> str:
        color = self._COLORS.get(record.levelno, "")
        formatted = super().format(record)
        if not color or not sys.stdout.isatty():
            return formatted
        return f"{color}{formatted}{self._RESET}"


class DatabaseLogHandler(logging.Handler):
    """Buffers ERROR+ log records for asynchronous persistence to the
    `log_entries` table. The scheduler/application layer is responsible for
    draining `drain()` periodically and writing rows via a repository; this
    handler must never perform blocking I/O itself since it executes on the
    calling thread's synchronous logging path.
    """

    def __init__(self, level: int = logging.ERROR, max_buffered: int = 1000) -> None:
        super().__init__(level=level)
        self._max_buffered = max_buffered
        self._buffer: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        if len(self._buffer) >= self._max_buffered:
            self._buffer.pop(0)
        self._buffer.append(
            {
                "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc),
                "level": record.levelname,
                "logger": record.name,
                "message": record.getMessage(),
                "exception": self.formatException(record.exc_info) if record.exc_info else None,
            }
        )

    def drain(self) -> list[dict[str, Any]]:
        """Return and clear all buffered log records."""
        buffered, self._buffer = self._buffer, []
        return buffered


def _build_console_handler(settings: LoggingSettings) -> logging.Handler:
    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(JsonFormatter() if settings.json_console else ColorFormatter())
    return handler


def _build_file_handler(settings: LoggingSettings) -> logging.Handler:
    log_dir = Path(settings.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.TimedRotatingFileHandler(
        filename=log_dir / "app.log",
        when="midnight",
        backupCount=settings.backup_count_days,
        encoding="utf-8",
        utc=True,
    )
    handler.setFormatter(JsonFormatter() if settings.json_file else ColorFormatter())
    return handler


def setup_logging(
    settings: LoggingSettings | None = None, *, force: bool = False
) -> DatabaseLogHandler | None:
    """Configure the root logger once per process.

    Idempotent: subsequent calls are no-ops unless `force=True`. Returns the
    installed `DatabaseLogHandler` when `persist_to_database` is enabled, so
    callers (e.g. a scheduler job) can periodically drain it; otherwise None.

    Also wires Sentry error tracking when `sentry_dsn` is configured.
    """
    global _CONFIGURED
    if _CONFIGURED and not force:
        return None

    resolved_settings = settings if settings is not None else get_settings().logging

    root_logger = logging.getLogger()
    root_logger.setLevel(resolved_settings.to_python_level())
    for existing_handler in list(root_logger.handlers):
        root_logger.removeHandler(existing_handler)

    root_logger.addHandler(_build_console_handler(resolved_settings))

    if resolved_settings.enable_file_logging:
        root_logger.addHandler(_build_file_handler(resolved_settings))

    db_handler: DatabaseLogHandler | None = None
    if resolved_settings.persist_to_database:
        db_handler = DatabaseLogHandler(level=logging.ERROR)
        root_logger.addHandler(db_handler)

    if resolved_settings.to_python_level() > logging.DEBUG:
        for noisy_logger_name in ("httpx", "httpcore", "apscheduler", "ccxt"):
            logging.getLogger(noisy_logger_name).setLevel(logging.WARNING)

    if resolved_settings.sentry_dsn is not None:
        try:
            import sentry_sdk

            sentry_sdk.init(
                dsn=resolved_settings.sentry_dsn.get_secret_value(),
                traces_sample_rate=0.0,
            )
        except ImportError:
            logging.getLogger(__name__).warning(
                "LOG_SENTRY_DSN is set but the 'sentry-sdk' package is not installed."
            )

    _CONFIGURED = True
    logging.getLogger(__name__).info(
        "Logging configured (level=%s, json_console=%s, file_logging=%s).",
        resolved_settings.level,
        resolved_settings.json_console,
        resolved_settings.enable_file_logging,
    )
    return db_handler


def get_logger(name: str) -> logging.Logger:
    """Return a module-scoped logger, configuring logging on first use."""
    if not _CONFIGURED:
        setup_logging()
    return logging.getLogger(name)
