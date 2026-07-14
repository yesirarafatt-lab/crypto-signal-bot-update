"""
Abstract base implementing IndicatorStrategy.
"""

from __future__ import annotations

from abc import abstractmethod
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Mapping, Sequence

from src.core.domain.entities.candle import Candle
from src.core.domain.entities.indicator_result import IndicatorResult
from src.core.domain.value_objects.confidence_score import ConfidenceScore
from src.core.domain.value_objects.trade_decision import TradeDecision
from src.core.interfaces.indicator_strategy import IndicatorStrategy


class BaseIndicatorBackedStrategy(IndicatorStrategy):
    """Shared scaffolding for strategies whose verdict is derived from one
    or more `Indicator` computations over candle history.

    Concrete subclasses implement `_evaluate_verdict`, which receives the
    already-validated, oldest-first candle sequence and must return a
    `(TradeDecision, confidence_value, metadata)` tuple; this base class
    handles input validation and `IndicatorResult` construction so every
    strategy behaves consistently.
    """

    @abstractmethod
    def _evaluate_verdict(
        self, candles: Sequence[Candle]
    ) -> tuple[TradeDecision, float, Mapping[str, object]]:
        """Compute this strategy's verdict for `candles` (oldest first).

        Returns:
            A tuple of (direction, confidence in [0, 100], metadata dict).
        """
        raise NotImplementedError

    async def evaluate(self, candles: Sequence[Candle]) -> IndicatorResult:
        if len(candles) < self.min_candles_required:
            raise ValueError(
                f"'{self.name}' requires at least {self.min_candles_required} candles, "
                f"got {len(candles)}."
            )
        direction, confidence_value, metadata = self._evaluate_verdict(candles)
        return IndicatorResult(
            name=self.name,
            direction=direction,
            confidence=ConfidenceScore(confidence_value),
            timestamp=datetime.now(timezone.utc),
            metadata=MappingProxyType(dict(metadata)),
        )
