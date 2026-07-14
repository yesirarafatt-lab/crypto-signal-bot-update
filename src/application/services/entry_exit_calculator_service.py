"""
Computes entry zone, stop-loss, and take-profit levels.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Sequence

from src.application.services.stop_loss_service import StopLossService
from src.application.services.take_profit_service import TakeProfitService
from src.core.domain.value_objects.entry_zone import EntryZone
from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.risk_reward_ratio import RiskRewardRatio
from src.core.domain.value_objects.stop_loss_level import StopLossLevel
from src.core.domain.value_objects.take_profit_level import TakeProfitLevel
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.domain.value_objects.zone_range import ZoneRange
from src.core.exceptions.risk_exceptions import InvalidRiskParametersError

_DEFAULT_ENTRY_ZONE_BUFFER_PERCENT = 0.15


@dataclass(frozen=True, slots=True)
class EntryExitPlan:
    """The full entry/exit plan for a candidate trade."""

    entry_zone: EntryZone
    stop_loss: StopLossLevel
    take_profits: list[TakeProfitLevel]
    risk_reward_ratio: RiskRewardRatio


class EntryExitCalculatorService:
    """Combines `StopLossService` and `TakeProfitService` into one entry/exit
    plan: an entry zone around a preferred entry price, a stop-loss (ATR
    and/or structure based), and a take-profit ladder, plus the resulting
    risk/reward ratio for the nearest (first) target.
    """

    def __init__(
        self,
        stop_loss_service: StopLossService | None = None,
        take_profit_service: TakeProfitService | None = None,
    ) -> None:
        self._stop_loss_service = stop_loss_service or StopLossService()
        self._take_profit_service = take_profit_service or TakeProfitService()

    def build_entry_zone(
        self,
        preferred_entry: Price,
        direction: TradeDecision,
        zone_buffer_percent: float = _DEFAULT_ENTRY_ZONE_BUFFER_PERCENT,
    ) -> EntryZone:
        """Build a narrow entry zone around `preferred_entry`, extending
        `zone_buffer_percent` further into the current price action on the
        side an order-book limit entry would realistically fill from (below
        the preferred price for a BUY, above it for a SELL)."""
        if zone_buffer_percent < 0:
            raise InvalidRiskParametersError(
                f"zone_buffer_percent must be >= 0, got {zone_buffer_percent}."
            )
        buffer = Decimal(str(float(preferred_entry.amount) * (zone_buffer_percent / 100.0)))
        if direction is TradeDecision.BUY:
            bottom = Price(preferred_entry.amount - buffer, precision=preferred_entry.precision)
            top = preferred_entry
        elif direction is TradeDecision.SELL:
            bottom = preferred_entry
            top = Price(preferred_entry.amount + buffer, precision=preferred_entry.precision)
        else:
            raise InvalidRiskParametersError("direction must be BUY or SELL.")
        return EntryZone(range=ZoneRange(top=top, bottom=bottom), preferred_entry=preferred_entry)

    def build_plan(
        self,
        preferred_entry: Price,
        direction: TradeDecision,
        atr: float,
        atr_multiplier: float = 1.5,
        structure_price: Price | None = None,
        structure_buffer_percent: float = 0.1,
        rr_multiples: Sequence[float] | None = None,
        size_fractions: Sequence[float] | None = None,
        entry_zone_buffer_percent: float = _DEFAULT_ENTRY_ZONE_BUFFER_PERCENT,
    ) -> EntryExitPlan:
        """Build the full entry/exit plan for a candidate trade at
        `preferred_entry`.

        Raises:
            InvalidRiskParametersError: if any underlying calculation fails
                (invalid direction, non-positive ATR, degenerate risk
                distance, etc.).
        """
        entry_zone = self.build_entry_zone(preferred_entry, direction, entry_zone_buffer_percent)
        stop_loss = self._stop_loss_service.calculate_combined_stop(
            entry_price=preferred_entry,
            direction=direction,
            atr=atr,
            atr_multiplier=atr_multiplier,
            structure_price=structure_price,
            structure_buffer_percent=structure_buffer_percent,
        )
        kwargs: dict[str, Sequence[float]] = {}
        if rr_multiples is not None:
            kwargs["rr_multiples"] = rr_multiples
        if size_fractions is not None:
            kwargs["size_fractions"] = size_fractions
        take_profits = self._take_profit_service.calculate_targets(
            entry_price=preferred_entry, stop_loss=stop_loss, direction=direction, **kwargs
        )
        risk_reward_ratio = RiskRewardRatio.from_prices(
            entry=preferred_entry, stop_loss=stop_loss.price, target=take_profits[0].price
        )
        return EntryExitPlan(
            entry_zone=entry_zone,
            stop_loss=stop_loss,
            take_profits=take_profits,
            risk_reward_ratio=risk_reward_ratio,
        )
