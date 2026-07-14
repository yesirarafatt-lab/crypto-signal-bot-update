"""
Computes a real, evidence-based RiskScore from analyzer output.
"""

from __future__ import annotations

from types import MappingProxyType

from src.application.analyzers.market_regime_analyzer import MarketRegimeResult
from src.core.domain.value_objects.risk_score import RiskScore

_DEFAULT_WEIGHTS: MappingProxyType[str, float] = MappingProxyType(
    {
        "volatility": 0.35,
        "regime": 0.20,
        "liquidity": 0.25,
        "htf_conflict": 0.20,
    }
)
_RANGING_REGIME_PENALTY = 55.0
_HTF_UNAVAILABLE_PENALTY = 30.0
_HTF_CONFLICT_PENALTY = 70.0


class RiskScoreCalculatorService:
    """Derives a 0-100 `RiskScore` (higher = riskier) from analyzer
    evidence already produced elsewhere in the pipeline, rather than
    leaving it unset.

    Before this service existed, `RiskManagementService.evaluate` silently
    defaulted every trade's `risk_score` to `RiskScore(0.0)` — the best
    possible (zero-risk) reading — because nothing in the pipeline ever
    computed one. Since `RiskScore` feeds directly into `TradeGrade`
    (20% weight, as risk *quality*) and is displayed to subscribers as an
    explicit signal field, that placeholder was silently inflating every
    grade and giving traders a meaningless "risk score" that never moved.

    Every factor here is read from an analyzer result the platform already
    computes for other reasons — nothing is invented:

    - `volatility`: `MarketRegimeAnalyzer`'s ATR percentile (how volatile
      the asset is relative to its own recent history).
    - `regime`: a flat penalty when the market isn't classified as
      trending (ranging conditions make trend-following setups less
      reliable, independent of volatility level).
    - `liquidity`: the inverse of `AISignalEngine`'s liquidity confluence
      score (thin order-block/liquidity-zone evidence behind a setup is a
      risk factor, not just a confidence deduction).
    - `htf_conflict`: whether `TrendAnalyzer`'s higher-timeframe check
      agreed with, disagreed with, or wasn't available for the
      lower-timeframe bias.
    """

    def __init__(self, weights: dict[str, float] | None = None) -> None:
        raw_weights = dict(weights) if weights else dict(_DEFAULT_WEIGHTS)
        total = sum(raw_weights.values())
        if total <= 0:
            raise ValueError("RiskScoreCalculatorService weights must sum to a positive value.")
        self._weights = {name: value / total for name, value in raw_weights.items()}

    def calculate(
        self,
        regime_result: MarketRegimeResult,
        liquidity_score: float,
        htf_aligned: bool | None,
    ) -> RiskScore:
        """Compute the composite `RiskScore` for the current market
        conditions.

        `liquidity_score` is `ConfluenceScoreBreakdown.liquidity_score`
        (0-100, higher = more structural confluence) for the candidate
        setup; `htf_aligned` is `TrendAnalysisResult.htf_aligned` (`None`
        when no higher-timeframe candles were supplied).
        """
        volatility_factor = min(100.0, max(0.0, regime_result.atr_percentile * 100.0))
        regime_factor = 0.0 if regime_result.regime.is_trending else _RANGING_REGIME_PENALTY
        liquidity_factor = min(100.0, max(0.0, 100.0 - liquidity_score))
        if htf_aligned is None:
            htf_conflict_factor = _HTF_UNAVAILABLE_PENALTY
        elif htf_aligned:
            htf_conflict_factor = 0.0
        else:
            htf_conflict_factor = _HTF_CONFLICT_PENALTY

        factors = {
            "volatility": round(volatility_factor, 1),
            "regime": round(regime_factor, 1),
            "liquidity": round(liquidity_factor, 1),
            "htf_conflict": round(htf_conflict_factor, 1),
        }
        composite = sum(factors[name] * weight for name, weight in self._weights.items())
        return RiskScore(value=round(min(100.0, max(0.0, composite)), 1), factors=factors)
