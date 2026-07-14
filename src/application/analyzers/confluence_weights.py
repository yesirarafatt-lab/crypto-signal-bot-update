"""
Configurable weight table per analyzer/indicator.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

_DEFAULT_WEIGHT = 1.0

# Default weights for the classic indicator strategies feeding
# `IndicatorConfluenceAnalyzer` / `StrategyAggregator`.
DEFAULT_STRATEGY_WEIGHTS: Mapping[str, float] = {
    "rsi": 1.0,
    "macd": 1.0,
    "bollinger_bands": 1.0,
    "ema_crossover": 1.0,
    "smc_confluence": 1.5,
}

# Default weights for the top-level analyzer layer (trend / indicator
# confluence / SMC confluence), consumed by the AI signal engine when
# combining their verdicts into a final decision.
DEFAULT_ANALYZER_WEIGHTS: Mapping[str, float] = {
    "trend": 1.0,
    "indicator_confluence": 1.0,
    "smc_confluence": 1.2,
}

# Regime-specific analyzer-layer weight profiles, selected by
# `AISignalEngine` based on `MarketRegimeAnalyzer`'s classification instead
# of scoring every market condition with one static table. Trending
# regimes lean further into trend/SMC (structure follows through in a
# trend); ranging regimes lean into classic oscillator-based indicator
# confluence (RSI/Bollinger mean-reversion reads are more reliable when
# there is no trend to fight) and discount trend-following weight, since a
# "trend" vote in a ranging market is close to noise.
TRENDING_ANALYZER_WEIGHTS: Mapping[str, float] = {
    "trend": 1.3,
    "indicator_confluence": 0.9,
    "smc_confluence": 1.3,
}

RANGING_ANALYZER_WEIGHTS: Mapping[str, float] = {
    "trend": 0.5,
    "indicator_confluence": 1.3,
    "smc_confluence": 1.1,
}


@dataclass(frozen=True, slots=True)
class ConfluenceWeights:
    """An immutable, named weight table with a fallback default weight for
    any name not explicitly configured.

    Used to tune how much influence each indicator/strategy/analyzer has
    when its verdict is combined with others' (see `StrategyAggregator`,
    `IndicatorConfluenceAnalyzer`, `AISignalEngine`). Lookups use a stable
    canonical key (e.g. "rsi") chosen by the caller, independent of any
    parameterized instance name (e.g. "rsi_strategy_rsi_14"), so weight
    configuration doesn't break when indicator periods change.
    """

    weights: Mapping[str, float] = field(default_factory=dict)
    default_weight: float = _DEFAULT_WEIGHT

    def __post_init__(self) -> None:
        if self.default_weight < 0:
            raise ValueError("default_weight must be >= 0.")
        for key, weight in self.weights.items():
            if weight < 0:
                raise ValueError(f"Weight for '{key}' must be >= 0, got {weight}.")

    def get(self, key: str) -> float:
        """Return the configured weight for `key`, or `default_weight` if unset."""
        return self.weights.get(key, self.default_weight)

    def with_override(self, key: str, weight: float) -> "ConfluenceWeights":
        """Return a new `ConfluenceWeights` with `key`'s weight replaced."""
        if weight < 0:
            raise ValueError("weight must be >= 0.")
        updated = dict(self.weights)
        updated[key] = weight
        return ConfluenceWeights(weights=updated, default_weight=self.default_weight)

    @classmethod
    def strategy_defaults(cls) -> "ConfluenceWeights":
        """The default weight table for indicator/SMC strategies."""
        return cls(weights=dict(DEFAULT_STRATEGY_WEIGHTS))

    @classmethod
    def analyzer_defaults(cls) -> "ConfluenceWeights":
        """The default (regime-agnostic) weight table for the top-level
        trend/indicator/SMC analyzers."""
        return cls(weights=dict(DEFAULT_ANALYZER_WEIGHTS))

    @classmethod
    def trending_analyzer_defaults(cls) -> "ConfluenceWeights":
        """The analyzer-layer weight table used when `MarketRegimeAnalyzer`
        classifies the market as trending."""
        return cls(weights=dict(TRENDING_ANALYZER_WEIGHTS))

    @classmethod
    def ranging_analyzer_defaults(cls) -> "ConfluenceWeights":
        """The analyzer-layer weight table used when `MarketRegimeAnalyzer`
        classifies the market as ranging."""
        return cls(weights=dict(RANGING_ANALYZER_WEIGHTS))
