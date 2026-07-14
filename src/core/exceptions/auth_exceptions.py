"""
Authentication/authorization exception hierarchy.
"""

from __future__ import annotations


class AuthError(Exception):
    """Base class for all authentication/authorization domain exceptions."""


class InvalidCredentialsError(AuthError):
    """Raised when an email/password pair does not match any user."""


class UserBannedError(AuthError):
    """Raised when a banned user attempts to authenticate."""


class DashboardCredentialsNotSetError(AuthError):
    """Raised when a user has no dashboard password set (Telegram-only account)."""


class InsufficientPermissionsError(AuthError):
    """Raised when an authenticated user lacks the role required for an action."""
