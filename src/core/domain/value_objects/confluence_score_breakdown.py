"""
Confluence score breakdown value object (0-100 per dimension).
"""

from __future__ import annotations

from dataclasses import dataclass

from src.core.exceptions.validation_exceptions import OutOfRangeError

_DIMENSION_WEIGHTS: dict[str, float] = {
    "trend_score": 0.25,
    "structure_score": 0.25,
    "momentum_score": 0.20,
    "liquidity_score": 0.15,
    "volume_score": 0.15,
}


@dataclass(frozen=True, slots=True)
class ConfluenceScoreBreakdown:
    """The explainable, per-dimension scoring behind a signal's overall
    confluence rating — trend, market structure (SMC), momentum, liquidity,
    and volume, each 0-100.

    `overall_confluence` is not a free variable: it is always derived from
    the five dimension scores via `compute`, so it can never be set to an
    arbitrary/invented value independent of the underlying analysis. This
    mirrors `RiskScore`'s factor-breakdown pattern but for the
    signal-quality side of the pipeline (`AISignalEngine`) rather than the
    risk side (`RiskManagementService`).
    """

    trend_score: float
    structure_score: float
    momentum_score: float
    liquidity_score: float
    volume_score: float
    overall_confluence: float

    def __post_init__(self) -> None:
        for name in ("trend_score", "structure_score", "momentum_score", "liquidity_score", "volume_score", "overall_confluence"):
            value = getattr(self, name)
            if not (0.0 <= value <= 100.0):
                raise OutOfRangeError(f"ConfluenceScoreBreakdown.{name} must be within [0, 100], got {value}.")

        expected = self._weighted_total()
        if abs(expected - self.overall_confluence) > 1e-6:
            raise OutOfRangeError(
                "ConfluenceScoreBreakdown.overall_confluence must equal the weighted sum of its "
                f"dimension scores ({expected:.4f}), got {self.overall_confluence:.4f}. Use "
                "ConfluenceScoreBreakdown.compute(...) rather than constructing this directly."
            )

    def _weighted_total(self) -> float:
        return round(
            self.trend_score * _DIMENSION_WEIGHTS["trend_score"]
            + self.structure_score * _DIMENSION_WEIGHTS["structure_score"]
            + self.momentum_score * _DIMENSION_WEIGHTS["momentum_score"]
            + self.liquidity_score * _DIMENSION_WEIGHTS["liquidity_score"]
            + self.volume_score * _DIMENSION_WEIGHTS["volume_score"],
            6,
        )

    @classmethod
    def compute(
        cls,
        trend_score: float,
        structure_score: float,
        momentum_score: float,
        liquidity_score: float,
        volume_score: float,
    ) -> "ConfluenceScoreBreakdown":
        """Build a `ConfluenceScoreBreakdown`, deriving `overall_confluence`
        as the weighted sum of the five dimension scores (weights:
        trend 25%, structure 25%, momentum 20%, liquidity 15%, volume 15%
        — structure and trend are weighted highest since SMC/market-
        structure and directional trend are the primary institutional
        confluence drivers, with momentum/liquidity/volume as
        confirmation)."""
        clamped = {
            "trend_score": min(100.0, max(0.0, trend_score)),
            "structure_score": min(100.0, max(0.0, structure_score)),
            "momentum_score": min(100.0, max(0.0, momentum_score)),
            "liquidity_score": min(100.0, max(0.0, liquidity_score)),
            "volume_score": min(100.0, max(0.0, volume_score)),
        }
        overall = round(sum(clamped[name] * weight for name, weight in _DIMENSION_WEIGHTS.items()), 6)
        return cls(overall_confluence=overall, **clamped)

    @property
    def as_dict(self) -> dict[str, float]:
        """A plain dict view, convenient for DTO/API serialization."""
        return {
            "trend_score": round(self.trend_score, 1),
            "structure_score": round(self.structure_score, 1),
            "momentum_score": round(self.momentum_score, 1),
            "liquidity_score": round(self.liquidity_score, 1),
            "volume_score": round(self.volume_score, 1),
            "overall_confluence": round(self.overall_confluence, 1),
        }
