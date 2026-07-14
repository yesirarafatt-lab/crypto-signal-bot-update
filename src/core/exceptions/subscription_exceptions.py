"""
Subscription domain exception hierarchy.
"""

from __future__ import annotations


class SubscriptionError(Exception):
    """Base class for all subscription-related domain exceptions."""


class SubscriptionNotFoundError(SubscriptionError):
    """Raised when a referenced subscription (or user/symbol/timeframe
    combination) does not exist."""


class DuplicateSubscriptionError(SubscriptionError):
    """Raised when a user already has an active subscription for the same
    symbol/timeframe pair."""
