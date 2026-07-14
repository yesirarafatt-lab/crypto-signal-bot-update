"""
SQLAlchemy ORM models.

Every model module is imported here so that importing this package (or
anything that transitively imports it) guarantees `Base.metadata` is fully
populated — this matters for Alembic autogenerate and for any
`Base.metadata.create_all(...)` call, both of which only "see" tables whose
model module has actually been imported somewhere in the process.
"""

from __future__ import annotations

from src.infrastructure.database.models.account_state_model import AccountStateModel
from src.infrastructure.database.models.api_key_model import ApiKeyModel
from src.infrastructure.database.models.candle_model import CandleModel
from src.infrastructure.database.models.daily_statistics_model import DailyStatisticsModel
from src.infrastructure.database.models.funding_rate_model import FundingRateModel
from src.infrastructure.database.models.liquidation_model import LiquidationModel
from src.infrastructure.database.models.log_entry_model import LogEntryModel
from src.infrastructure.database.models.open_interest_model import OpenInterestModel
from src.infrastructure.database.models.position_model import (
    PositionModel,
    PositionTakeProfitModel,
)
from src.infrastructure.database.models.signal_delivery_model import SignalDeliveryModel
from src.infrastructure.database.models.signal_model import SignalModel, SignalTakeProfitModel
from src.infrastructure.database.models.subscription_model import SubscriptionModel
from src.infrastructure.database.models.trade_result_model import TradeResultModel
from src.infrastructure.database.models.user_model import UserModel

__all__ = [
    "AccountStateModel",
    "ApiKeyModel",
    "CandleModel",
    "DailyStatisticsModel",
    "FundingRateModel",
    "LiquidationModel",
    "LogEntryModel",
    "OpenInterestModel",
    "PositionModel",
    "PositionTakeProfitModel",
    "SignalDeliveryModel",
    "SignalModel",
    "SignalTakeProfitModel",
    "SubscriptionModel",
    "TradeResultModel",
    "UserModel",
]
