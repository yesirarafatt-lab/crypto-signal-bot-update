"""
Dynamic position sizing (equity %, ATR/volatility-adjusted).
"""

from __future__ import annotations

from src.core.domain.value_objects.position_size import PositionSize
from src.core.domain.value_objects.price import Price
from src.core.exceptions.risk_exceptions import InvalidRiskParametersError

_MAX_VOLATILITY_DAMPENING = 0.5  # never reduce risk below 50% of the requested amount.


class PositionSizingService:
    """Computes trade size from a fixed percentage of account equity risked
    against the distance to the stop-loss, optionally dampened when current
    volatility is elevated relative to its own recent average.

    The core formula: `risk_amount = equity * (risk_percent / 100)`, and
    `units = risk_amount / stop_distance`, so that if price reaches the
    stop-loss, the realized loss is exactly `risk_amount` (before fees/slippage).
    """

    def __init__(self, max_leverage: float = 1.0) -> None:
        if max_leverage < 1.0:
            raise ValueError("max_leverage must be >= 1.0.")
        self._max_leverage = max_leverage

    def calculate(
        self,
        equity: float,
        risk_percent: float,
        entry_price: Price,
        stop_loss_price: Price,
        leverage: float = 1.0,
        volatility_ratio: float | None = None,
    ) -> PositionSize:
        """Compute the position size for a trade risking `risk_percent` of
        `equity` between `entry_price` and `stop_loss_price`.

        Args:
            equity: Current account equity (in quote currency).
            risk_percent: Percentage of equity to risk on this trade, e.g. 1.0 for 1%.
            entry_price: Intended entry price.
            stop_loss_price: The stop-loss price the trade will be invalidated at.
            leverage: Leverage to apply when computing margin (must be within
                `[1.0, max_leverage]`).
            volatility_ratio: Optional current-ATR / average-ATR ratio; when
                greater than 1.0, the effective risk is dampened proportionally
                (never below `_MAX_VOLATILITY_DAMPENING` of the requested risk),
                so elevated volatility produces a smaller position rather than a
                stop placed unrealistically close.

        Raises:
            InvalidRiskParametersError: if inputs are invalid or the computed
                size would be non-positive.
        """
        if equity <= 0:
            raise InvalidRiskParametersError(f"equity must be positive, got {equity}.")
        if risk_percent <= 0:
            raise InvalidRiskParametersError(f"risk_percent must be positive, got {risk_percent}.")
        if not (1.0 <= leverage <= self._max_leverage):
            raise InvalidRiskParametersError(
                f"leverage must be within [1.0, {self._max_leverage}], got {leverage}."
            )
        stop_distance = abs(entry_price.amount - stop_loss_price.amount)
        if stop_distance == 0:
            raise InvalidRiskParametersError(
                "entry_price and stop_loss_price cannot be equal (zero stop distance)."
            )

        effective_risk_percent = risk_percent
        if volatility_ratio is not None and volatility_ratio > 1.0:
            dampening = max(_MAX_VOLATILITY_DAMPENING, 1.0 / volatility_ratio)
            effective_risk_percent = risk_percent * dampening

        risk_amount = equity * (effective_risk_percent / 100.0)
        units = risk_amount / float(stop_distance)
        notional = units * entry_price.as_float()
        margin = notional / leverage

        if units <= 0 or notional <= 0 or margin <= 0:
            raise InvalidRiskParametersError(
                "Computed position size is non-positive; check equity/risk/price inputs."
            )
        return PositionSize(units=units, notional=notional, margin=margin)
