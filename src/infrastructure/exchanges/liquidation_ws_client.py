"""
Bybit public liquidation stream client (LiquidationStream implementation).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Final, Sequence

import orjson
import websockets
from websockets.asyncio.client import ClientConnection

from src.config.settings import ExchangeSettings
from src.core.domain.entities.liquidation_event import LiquidationEvent
from src.core.domain.value_objects.symbol import Symbol
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.exceptions.exchange_exceptions import ExchangeConnectionError
from src.infrastructure.exchanges.symbol_normalizer import SymbolNormalizer

logger = logging.getLogger(__name__)

_MAINNET_URL: Final[str] = "wss://stream.bybit.com/v5/public/linear"
_TESTNET_URL: Final[str] = "wss://stream-testnet.bybit.com/v5/public/linear"
_PING_INTERVAL_SECONDS: Final[int] = 20
_RECONNECT_DELAY_SECONDS: Final[float] = 3.0

# Bybit's liquidation feed reports the side of the liquidated position being
# closed out: a "Buy" liquidation message means a short position was
# force-closed by a market buy, so the trader was net short; conversely
# "Sell" means a long position was force-closed. We surface the closing
# side itself since that's what downstream cascade-detection cares about.
_BYBIT_SIDE_MAP: Final[dict[str, TradeDecision]] = {
    "Buy": TradeDecision.BUY,
    "Sell": TradeDecision.SELL,
}


class BybitLiquidationStreamClient:
    """`LiquidationStream` implementation backed by Bybit's public v5
    websocket `liquidation.{symbol}` topic (linear/USDT perpetuals).

    Reconnects automatically on unexpected disconnects; `events()` yields
    continuously across reconnects for as long as the consumer keeps
    iterating, so callers do not need their own reconnect loop.
    """

    def __init__(self, settings: ExchangeSettings, symbol_normalizer: SymbolNormalizer) -> None:
        self._settings = settings
        self._symbol_normalizer = symbol_normalizer
        self._url = _TESTNET_URL if settings.use_testnet else _MAINNET_URL
        self._connection: ClientConnection | None = None
        self._subscribed_topics: list[str] = []
        self._connected = asyncio.Event()
        self._closed = False

    async def connect(self) -> None:
        """Open the underlying websocket connection. Idempotent."""
        if self._connection is not None:
            return
        try:
            self._connection = await websockets.connect(
                self._url, ping_interval=_PING_INTERVAL_SECONDS
            )
        except OSError as exc:
            raise ExchangeConnectionError(f"Failed to connect to Bybit liquidation stream: {exc}") from exc
        self._closed = False
        self._connected.set()
        logger.info("Connected to Bybit liquidation stream at %s.", self._url)

    async def disconnect(self) -> None:
        """Close the underlying websocket connection and release its resources."""
        self._closed = True
        self._connected.clear()
        if self._connection is not None:
            await self._connection.close()
            self._connection = None
        logger.info("Disconnected from Bybit liquidation stream.")

    async def subscribe(self, symbols: Sequence[Symbol]) -> None:
        """Subscribe to liquidation events for `symbols`, replacing any prior subscription."""
        if not symbols:
            raise ValueError("symbols must not be empty.")
        if self._connection is None:
            raise ExchangeConnectionError("Not connected. Call connect() before subscribe().")

        topics = [
            f"liquidation.{self._symbol_normalizer.to_ccxt(str(symbol), 'futures').split(':')[0].replace('/', '')}"
            for symbol in symbols
        ]
        if self._subscribed_topics:
            await self._connection.send(
                orjson.dumps({"op": "unsubscribe", "args": self._subscribed_topics}).decode()
            )
        await self._connection.send(orjson.dumps({"op": "subscribe", "args": topics}).decode())
        self._subscribed_topics = topics
        logger.info("Subscribed to Bybit liquidation topics: %s", topics)

    def _parse_message(self, raw: dict[str, Any]) -> LiquidationEvent | None:
        topic: str | None = raw.get("topic")
        if not topic or not topic.startswith("liquidation."):
            return None
        data = raw.get("data")
        if not isinstance(data, dict):
            return None

        ccxt_symbol = data["symbol"]
        internal_symbol = self._symbol_normalizer.from_ccxt(ccxt_symbol)

        return LiquidationEvent(
            symbol=Symbol(internal_symbol),
            side=_BYBIT_SIDE_MAP[data["side"]],
            price=float(data["price"]),
            quantity=float(data["size"]),
            timestamp=datetime.fromtimestamp(int(data["updatedTime"]) / 1000, tz=timezone.utc),
        )

    async def _reconnect_and_resubscribe(self) -> None:
        await asyncio.sleep(_RECONNECT_DELAY_SECONDS)
        self._connection = None
        await self.connect()
        if self._subscribed_topics:
            assert self._connection is not None
            await self._connection.send(
                orjson.dumps({"op": "subscribe", "args": self._subscribed_topics}).decode()
            )

    async def events(self) -> AsyncIterator[LiquidationEvent]:
        """Yield liquidation events as they arrive, reconnecting on disconnects
        until `disconnect()` is called."""
        if self._connection is None:
            raise ExchangeConnectionError("Not connected. Call connect() and subscribe() first.")

        while not self._closed:
            try:
                assert self._connection is not None
                async for raw_message in self._connection:
                    try:
                        payload = orjson.loads(raw_message)
                    except orjson.JSONDecodeError:
                        continue
                    event = self._parse_message(payload)
                    if event is not None:
                        yield event
            except websockets.ConnectionClosed:
                if self._closed:
                    return
                logger.warning("Bybit liquidation stream disconnected. Reconnecting...")
                await self._reconnect_and_resubscribe()

    async def __aenter__(self) -> "BybitLiquidationStreamClient":
        await self.connect()
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.disconnect()
