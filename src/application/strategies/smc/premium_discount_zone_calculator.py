"""
Premium/equilibrium/discount zone calculation.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from src.core.domain.value_objects.price import Price
from src.core.domain.value_objects.zone_range import ZoneRange


class PriceZoneClassification(str, Enum):
    """Where a price sits within a swing range, per SMC premium/discount theory."""

    PREMIUM = "premium"
    EQUILIBRIUM = "equilibrium"
    DISCOUNT = "discount"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class PremiumDiscountZones:
    """The premium, equilibrium, and discount sub-ranges of a swing range."""

    premium: ZoneRange
    equilibrium: ZoneRange
    discount: ZoneRange


class PremiumDiscountZoneCalculator:
    """Splits a swing range (most recent significant swing high to swing
    low) into premium (upper, sell-favorable), discount (lower,
    buy-favorable), and equilibrium (a narrow band around the midpoint)
    zones, per Smart Money Concepts theory: entries taken in the discount
    zone of a bullish range (or the premium zone of a bearish range) offer
    a more favorable risk/reward than chasing price at a range extreme.
    """

    def __init__(self, equilibrium_band_percent: float = 5.0) -> None:
        if not (0.0 <= equilibrium_band_percent < 50.0):
            raise ValueError("equilibrium_band_percent must be within [0, 50).")
        self._equilibrium_band_percent = equilibrium_band_percent

    def calculate(self, swing_range: ZoneRange) -> PremiumDiscountZones:
        """Split `swing_range` into premium/equilibrium/discount sub-zones."""
        height = swing_range.height
        band_fraction = Decimal(str(self._equilibrium_band_percent)) / Decimal(100)
        band_height = height * band_fraction
        precision = max(swing_range.top.precision, swing_range.bottom.precision)

        equilibrium_top_amount = swing_range.midpoint.amount + band_height / 2
        equilibrium_bottom_amount = swing_range.midpoint.amount - band_height / 2

        equilibrium = ZoneRange(
            top=Price(equilibrium_top_amount, precision=precision),
            bottom=Price(equilibrium_bottom_amount, precision=precision),
        )
        premium = ZoneRange(top=swing_range.top, bottom=equilibrium.top)
        discount = ZoneRange(top=equilibrium.bottom, bottom=swing_range.bottom)
        return PremiumDiscountZones(premium=premium, equilibrium=equilibrium, discount=discount)

    def classify(self, price: Price, swing_range: ZoneRange) -> PriceZoneClassification:
        """Classify where `price` sits within `swing_range`'s premium/
        equilibrium/discount split."""
        zones = self.calculate(swing_range)
        if zones.equilibrium.contains(price):
            return PriceZoneClassification.EQUILIBRIUM
        if zones.premium.contains(price):
            return PriceZoneClassification.PREMIUM
        return PriceZoneClassification.DISCOUNT
