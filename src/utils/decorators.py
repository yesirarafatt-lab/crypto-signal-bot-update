"""
Retry, timing, and error-handling decorators.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import time
from typing import Any, Awaitable, Callable, ParamSpec, TypeVar

logger = logging.getLogger(__name__)

_P = ParamSpec("_P")
_T = TypeVar("_T")


def async_retry(
    *,
    max_attempts: int = 3,
    initial_wait_seconds: float = 1.0,
    max_wait_seconds: float = 10.0,
    exponential_base: float = 2.0,
    exceptions: tuple[type[Exception], ...] = (Exception,),
) -> Callable[[Callable[_P, Awaitable[_T]]], Callable[_P, Awaitable[_T]]]:
    """Retry an async function with exponential backoff on the given exceptions.

    Unlike `RetryPolicy` (which wraps a bound operation object at call time),
    this decorator is applied at definition time for simple fire-and-forget
    retry needs across the codebase (jobs, notifiers, etc.).
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1.")

    def decorator(func: Callable[_P, Awaitable[_T]]) -> Callable[_P, Awaitable[_T]]:
        @functools.wraps(func)
        async def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _T:
            wait_seconds = initial_wait_seconds
            last_exception: Exception | None = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as exc:  # noqa: BLE001 - intentional broad retry surface
                    last_exception = exc
                    if attempt == max_attempts:
                        logger.error(
                            "%s failed after %d attempts: %s", func.__qualname__, attempt, exc
                        )
                        raise
                    logger.warning(
                        "%s attempt %d/%d failed: %s. Retrying in %.1fs.",
                        func.__qualname__,
                        attempt,
                        max_attempts,
                        exc,
                        wait_seconds,
                    )
                    await asyncio.sleep(wait_seconds)
                    wait_seconds = min(wait_seconds * exponential_base, max_wait_seconds)
            # Unreachable, but keeps type checkers satisfied.
            assert last_exception is not None
            raise last_exception

        return wrapper

    return decorator


def timed(*, level: int = logging.DEBUG) -> Callable[[Callable[_P, Any]], Callable[_P, Any]]:
    """Log the wall-clock execution time of a sync or async function."""

    def decorator(func: Callable[_P, Any]) -> Callable[_P, Any]:
        if asyncio.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(*args: _P.args, **kwargs: _P.kwargs) -> Any:
                start = time.perf_counter()
                try:
                    return await func(*args, **kwargs)
                finally:
                    elapsed_ms = (time.perf_counter() - start) * 1000
                    logger.log(level, "%s completed in %.2fms.", func.__qualname__, elapsed_ms)

            return async_wrapper

        @functools.wraps(func)
        def sync_wrapper(*args: _P.args, **kwargs: _P.kwargs) -> Any:
            start = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                elapsed_ms = (time.perf_counter() - start) * 1000
                logger.log(level, "%s completed in %.2fms.", func.__qualname__, elapsed_ms)

        return sync_wrapper

    return decorator


def suppress_and_log(
    *,
    exceptions: tuple[type[Exception], ...] = (Exception,),
    default: Any = None,
    message: str | None = None,
) -> Callable[[Callable[_P, Any]], Callable[_P, Any]]:
    """Suppress the given exceptions, logging them and returning `default`
    instead of propagating. Intended for non-critical paths (e.g. best-effort
    notification delivery) where a single failure must not crash a batch job.
    """

    def decorator(func: Callable[_P, Any]) -> Callable[_P, Any]:
        if asyncio.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(*args: _P.args, **kwargs: _P.kwargs) -> Any:
                try:
                    return await func(*args, **kwargs)
                except exceptions as exc:  # noqa: BLE001
                    logger.error(message or f"{func.__qualname__} failed: %s", exc)
                    return default

            return async_wrapper

        @functools.wraps(func)
        def sync_wrapper(*args: _P.args, **kwargs: _P.kwargs) -> Any:
            try:
                return func(*args, **kwargs)
            except exceptions as exc:  # noqa: BLE001
                logger.error(message or f"{func.__qualname__} failed: %s", exc)
                return default

        return sync_wrapper

    return decorator


def singleton(cls: type[_T]) -> Callable[..., _T]:
    """Turn a class into a process-wide singleton, lazily instantiated on
    first call with the given constructor arguments."""
    instances: dict[type[_T], _T] = {}

    @functools.wraps(cls)
    def get_instance(*args: Any, **kwargs: Any) -> _T:
        if cls not in instances:
            instances[cls] = cls(*args, **kwargs)
        return instances[cls]

    return get_instance
