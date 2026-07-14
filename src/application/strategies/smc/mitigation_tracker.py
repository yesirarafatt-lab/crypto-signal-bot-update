"""
Tracks mitigation status of order blocks / FVGs / breakers.
"""

from __future__ import annotations

from typing import Sequence

from src.core.domain.entities.candle import Candle
from src.core.domain.entities.fair_value_gap import FairValueGap
from src.core.domain.entities.liquidity_zone import LiquidityZone
from src.core.domain.entities.order_block import OrderBlock


class MitigationTracker:
    """Sweeps subsequent candle history against previously detected SMC
    structures (order blocks, breaker blocks, fair value gaps, liquidity
    zones) and marks each one mitigated/filled/swept the first time price
    trades back through its zone.

    Breaker blocks have no distinct domain entity (a breaker is simply a
    polarity-flipped order block), so they are tracked identically via
    `update_order_blocks`. Each `update_*` method mutates the given
    entities in place (calling their `mark_*` methods) and also returns
    them, for convenience chaining.
    """

    def update_order_blocks(
        self, order_blocks: Sequence[OrderBlock], candles: Sequence[Candle]
    ) -> list[OrderBlock]:
        """Mark each still-active order block mitigated once a later candle's
        range overlaps its zone (price has traded back into it)."""
        for block in order_blocks:
            if block.mitigated:
                continue
            for candle in candles:
                if candle.timestamp <= block.formed_at:
                    continue
                if candle.low <= block.zone.top.as_float() and candle.high >= block.zone.bottom.as_float():
                    block.mark_mitigated(candle.timestamp)
                    break
        return list(order_blocks)

    def update_fair_value_gaps(
        self, gaps: Sequence[FairValueGap], candles: Sequence[Candle]
    ) -> list[FairValueGap]:
        """Mark each still-open fair value gap filled once a later candle's
        range *fully* covers the gap (the imbalance has been completely
        traded through, not just partially retested)."""
        for gap in gaps:
            if gap.filled:
                continue
            for candle in candles:
                if candle.timestamp <= gap.formed_at:
                    continue
                if candle.low <= gap.zone.bottom.as_float() and candle.high >= gap.zone.top.as_float():
                    gap.mark_filled(candle.timestamp)
                    break
        return list(gaps)

    def update_liquidity_zones(
        self, zones: Sequence[LiquidityZone], candles: Sequence[Candle]
    ) -> list[LiquidityZone]:
        """Mark each still-unswept liquidity zone swept once a later candle's
        range overlaps it (price has traded through the resting liquidity)."""
        for zone in zones:
            if zone.swept:
                continue
            for candle in candles:
                if candle.timestamp <= zone.formed_at:
                    continue
                if candle.low <= zone.zone.top.as_float() and candle.high >= zone.zone.bottom.as_float():
                    zone.mark_swept(candle.timestamp)
                    break
        return list(zones)
