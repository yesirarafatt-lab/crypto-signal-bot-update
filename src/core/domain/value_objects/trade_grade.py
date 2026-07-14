"""
Trade grade value object (institutional A+..D letter grading).
"""

from __future__ import annotations

from enum import Enum

from src.core.domain.value_objects.confidence_score import ConfidenceScore
from src.core.domain.value_objects.confluence_score_breakdown import ConfluenceScoreBreakdown
from src.core.domain.value_objects.risk_score import RiskScore


class TradeGrade(str, Enum):
    """An institutional-style letter grade summarizing a signal's overall
    quality (confidence + confluence + risk), distinct from
    `SignalStrength`: `SignalStrength` buckets confidence alone, while
    `TradeGrade` is the discipline-facing grade traders actually act on
    ("only take A/A+ setups"), factoring in confluence breadth and risk
    quality as well as confidence.
    """

    A_PLUS = "A+"
    A = "A"
    B = "B"
    C = "C"
    D = "D"

    def __str__(self) -> str:
        return self.value

    @property
    def is_tradeable_grade(self) -> bool:
        """True for grades an institutional desk would actually act on
        (A+/A/B); C/D are informational-only, filtered by
        `AISignalEngine`'s minimum-confluence gate before a `Signal` is
        even built, but the grade is still exposed for observability."""
        return self in (TradeGrade.A_PLUS, TradeGrade.A, TradeGrade.B)

    @classmethod
    def from_scores(
        cls,
        confidence: ConfidenceScore,
        score_breakdown: ConfluenceScoreBreakdown,
        risk_score: RiskScore,
    ) -> "TradeGrade":
        """Derive a letter grade from the three independently-computed
        quality signals already produced by the pipeline: AI confidence
        (`AISignalEngine`), confluence breadth (`ConfluenceScoreBreakdown`),
        and risk quality (`RiskManagementService`, where a *lower*
        `RiskScore` is better).

        `composite` is a 0-100 blend: 45% confidence, 35% overall
        confluence, 20% risk quality (`100 - risk_score`) — confidence and
        confluence dominate since they represent analytical conviction,
        while risk quality can pull a high-conviction setup down a grade
        (or a moderate one up) but not flip the verdict on its own.
        """
        risk_quality = 100.0 - risk_score.value
        composite = (
            confidence.value * 0.45
            + score_breakdown.overall_confluence * 0.35
            + risk_quality * 0.20
        )
        if composite >= 88.0:
            return cls.A_PLUS
        if composite >= 76.0:
            return cls.A
        if composite >= 62.0:
            return cls.B
        if composite >= 48.0:
            return cls.C
        return cls.D
