"""
CacheProvider implementation backed by Redis.
"""

from __future__ import annotations

import logging
from typing import Any

import orjson
import redis.asyncio as redis_asyncio
from redis.exceptions import RedisError

from src.config.settings import RedisSettings
from src.core.interfaces.cache_provider import CacheProvider

logger = logging.getLogger(__name__)


class CacheError(Exception):
    """Raised when the underlying Redis operation fails unrecoverably."""


class RedisCacheProvider(CacheProvider):
    """`CacheProvider` backed by an async Redis client.

    Values are JSON-serialized (via `orjson`) on write and deserialized on
    read, so callers can cache arbitrary JSON-compatible Python objects
    (dicts, lists, numbers, strings) transparently. Raw Redis errors are
    translated into `CacheError` before leaving this module.
    """

    def __init__(self, settings: RedisSettings) -> None:
        self._settings = settings
        self._client: redis_asyncio.Redis | None = None

    async def connect(self) -> None:
        """Establish the underlying Redis connection pool. Idempotent."""
        if self._client is not None:
            return
        self._client = redis_asyncio.from_url(
            str(self._settings.url),
            max_connections=self._settings.max_connections,
            decode_responses=False,
        )
        await self._client.ping()
        logger.info("Connected to Redis at %s.", self._settings.url)

    def _require_client(self) -> redis_asyncio.Redis:
        if self._client is None:
            raise CacheError("RedisCacheProvider is not connected. Call connect() first.")
        return self._client

    async def get(self, key: str) -> Any | None:
        client = self._require_client()
        try:
            raw = await client.get(key)
        except RedisError as exc:
            raise CacheError(f"Failed to GET key '{key}': {exc}") from exc
        if raw is None:
            return None
        try:
            return orjson.loads(raw)
        except orjson.JSONDecodeError:
            # Value was stored by a non-JSON-aware writer; return it raw.
            return raw.decode("utf-8")

    async def set(self, key: str, value: Any, ttl_seconds: int | None = None) -> None:
        client = self._require_client()
        effective_ttl = ttl_seconds if ttl_seconds is not None else self._settings.cache_ttl_seconds
        try:
            serialized = orjson.dumps(value)
            if effective_ttl is not None and effective_ttl > 0:
                await client.set(key, serialized, ex=effective_ttl)
            else:
                await client.set(key, serialized)
        except RedisError as exc:
            raise CacheError(f"Failed to SET key '{key}': {exc}") from exc

    async def delete(self, key: str) -> None:
        client = self._require_client()
        try:
            await client.delete(key)
        except RedisError as exc:
            raise CacheError(f"Failed to DELETE key '{key}': {exc}") from exc

    async def exists(self, key: str) -> bool:
        client = self._require_client()
        try:
            return bool(await client.exists(key))
        except RedisError as exc:
            raise CacheError(f"Failed to check existence of key '{key}': {exc}") from exc

    async def increment(self, key: str, amount: int = 1) -> int:
        client = self._require_client()
        try:
            return await client.incrby(key, amount)
        except RedisError as exc:
            raise CacheError(f"Failed to INCR key '{key}': {exc}") from exc

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
            logger.info("Closed Redis connection.")

    async def __aenter__(self) -> "RedisCacheProvider":
        await self.connect()
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.close()
