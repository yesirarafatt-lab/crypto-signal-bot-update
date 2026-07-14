"""
Combines SMC engine outputs into a directional bias + confidence.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from src.application.strategies.base_strategy import BaseIndicatorBackedStrategy
from src.application.strategies.smc.smc_engine import SMCEngine
from src.core.domain.entities.candle import Candle
from src.core.domain.value_objects.trade_decision import TradeDecision

_DEFAULT_LOOKBACK_WINDOW = 10

# Fixed weight each signal type contributes when it fires, within the
# lookback window, in a given direction. Larger weights reflect signals
# considered more reliable/significant in SMC theory (structure breaks and
# order-block-derived zones outweigh single-candle anomalies).
_SIGNAL_WEIGHTS: Mapping[str, float] = {
    "structure_break": 3.0,
    "order_block": 2.0,
    "breaker_block": 2.0,
    "liquidity_sweep": 2.0,
    "liquidity_grab": 2.0,
    "displacement": 1.5,
    "fair_value_gap": 1.0,
    "institutional_candle": 1.0,
}


class SMCConfluenceStrategy(BaseIndicatorBackedStrategy):
    """An `IndicatorStrategy` that runs the full SMC detector pipeline over
    candle history and combines every signal detected within the most
    recent `lookback_window` candles (BOS/CHoCH, order blocks, breaker
    blocks, fair value gaps, displacement, institutional candles, liquidity
    sweeps/grabs) into a single directional bias and confidence score, for
    use alongside the classic indicator strategies in the
    `StrategyAggregator`.

    Each signal type contributes a fixed weight (see `_SIGNAL_WEIGHTS`) to
    whichever direction it fired in within the window; confidence is the
    winning direction's share of the total weight available across all
    signal types.
    """

    def __init__(
        self,
        engine: SMCEngine | None = None,
        lookback_window: int = _DEFAULT_LOOKBACK_WINDOW,
    ) -> None:
        if lookback_window < 1:
            raise ValueError("lookback_window must be >= 1.")
        self._engine = engine or SMCEngine()
        self._lookback_window = lookback_window

    @property
    def name(self) -> str:
        return "smc_confluence"

    @property
    def min_candles_required(self) -> int:
        return self._engine.min_candles_required + self._lookback_window

    def _evaluate_verdict(
        self, candles: Sequence[Candle]
    ) -> tuple[TradeDecision, float, Mapping[str, object]]:
        analysis = self._engine.run(candles)
        window = analysis.enriched.tail(self._lookback_window)

        bullish_weight = 0.0
        bearish_weight = 0.0
        fired_signals: dict[str, str] = {}

        def _tally(
            column: str, weight: float, bullish_labels: set[str], bearish_labels: set[str]
        ) -> None:
            nonlocal bullish_weight, bearish_weight
            if column not in window.columns:
                return
            values = window[column]
            if values.isin(bullish_labels).any():
                bullish_weight += weight
                fired_signals[column] = "bullish"
            if values.isin(bearish_labels).any():
                bearish_weight += weight
                fired_signals[column] = "bearish"

        _tally(
            "structure_break",
            _SIGNAL_WEIGHTS["structure_break"],
            {"bos_bullish", "choch_bullish"},
            {"bos_bearish", "choch_bearish"},
        )
        _tally("order_block", _SIGNAL_WEIGHTS["order_block"], {"bullish"}, {"bearish"})
        _tally("breaker_block", _SIGNAL_WEIGHTS["breaker_block"], {"bullish"}, {"bearish"})
        _tally("liquidity_sweep", _SIGNAL_WEIGHTS["liquidity_sweep"], {"bullish"}, {"bearish"})
        _tally("liquidity_grab", _SIGNAL_WEIGHTS["liquidity_grab"], {"bullish"}, {"bearish"})
        _tally("displacement", _SIGNAL_WEIGHTS["displacement"], {"bullish"}, {"bearish"})
        _tally("fair_value_gap", _SIGNAL_WEIGHTS["fair_value_gap"], {"bullish"}, {"bearish"})
        _tally(
            "institutional_candle",
            _SIGNAL_WEIGHTS["institutional_candle"],
            {"bullish"},
            {"bearish"},
        )

        total_weight = sum(_SIGNAL_WEIGHTS.values())
        metadata: dict[str, object] = {
            "fired_signals": fired_signals,
            "bullish_weight": bullish_weight,
            "bearish_weight": bearish_weight,
            "total_weight": total_weight,
            "order_block_count": len(analysis.order_blocks),
            "fair_value_gap_count": len(analysis.fair_value_gaps),
            "liquidity_zone_count": len(analysis.liquidity_zones),
            "structure_point_count": len(analysis.structure_points),
        }

        if total_weight <= 0 or bullish_weight == bearish_weight:
            return TradeDecision.NO_TRADE, 0.0, metadata
        if bullish_weight > bearish_weight:
            confidence = min(100.0, (bullish_weight / total_weight) * 100.0)
            return TradeDecision.BUY, confidence, metadata
        confidence = min(100.0, (bearish_weight / total_weight) * 100.0)
        return TradeDecision.SELL, confidence, metadata
