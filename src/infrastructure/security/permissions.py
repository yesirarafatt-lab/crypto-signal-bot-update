"""
Role-based permission checks (user/admin) shared by API and bot.
"""

from __future__ import annotations

from enum import Enum

from src.core.domain.entities.user import User, UserRole


class PermissionDeniedError(Exception):
    """Raised when a user lacks the permission required for an operation."""


class Permission(str, Enum):
    """A discrete capability that can be granted to a role.

    Kept coarse-grained (rather than one permission per endpoint) since this
    application only distinguishes regular users from admins today; the enum
    exists to give call-sites a self-documenting, typo-proof vocabulary
    that can be extended without touching every call-site.
    """

    VIEW_OWN_SIGNALS = "view_own_signals"
    MANAGE_OWN_SUBSCRIPTIONS = "manage_own_subscriptions"
    VIEW_OWN_HISTORY = "view_own_history"
    VIEW_ALL_USERS = "view_all_users"
    MANAGE_USERS = "manage_users"
    BAN_USERS = "ban_users"
    VIEW_SYSTEM_STATISTICS = "view_system_statistics"
    BROADCAST_MESSAGES = "broadcast_messages"
    MANAGE_RISK_SETTINGS = "manage_risk_settings"


_ROLE_PERMISSIONS: dict[UserRole, frozenset[Permission]] = {
    UserRole.USER: frozenset(
        {
            Permission.VIEW_OWN_SIGNALS,
            Permission.MANAGE_OWN_SUBSCRIPTIONS,
            Permission.VIEW_OWN_HISTORY,
        }
    ),
    UserRole.ADMIN: frozenset(Permission),
}


def role_has_permission(role: UserRole, permission: Permission) -> bool:
    """True if `role` is granted `permission`."""
    return permission in _ROLE_PERMISSIONS.get(role, frozenset())


def user_has_permission(user: User, permission: Permission) -> bool:
    """True if `user` (and their role) is granted `permission`.

    Banned users are denied every permission regardless of role.
    """
    if user.is_banned:
        return False
    return role_has_permission(user.role, permission)


def require_permission(user: User, permission: Permission) -> None:
    """Assert that `user` has `permission`.

    Raises:
        PermissionDeniedError: if the user lacks the permission or is banned.
    """
    if not user_has_permission(user, permission):
        raise PermissionDeniedError(
            f"User '{user.id}' (role={user.role.value}) lacks permission '{permission.value}'."
        )


def require_admin(user: User) -> None:
    """Assert that `user` is an active (non-banned) admin.

    Raises:
        PermissionDeniedError: if the user is not an admin or is banned.
    """
    if user.is_banned or not user.is_admin:
        raise PermissionDeniedError(f"User '{user.id}' does not have administrative access.")


def require_self_or_admin(actor: User, target_user_id: str) -> None:
    """Assert that `actor` is either operating on their own account or is an admin.

    Raises:
        PermissionDeniedError: if `actor` is banned, and is neither the
            target user nor an admin.
    """
    if actor.is_banned:
        raise PermissionDeniedError(f"User '{actor.id}' is banned.")
    if actor.id != target_user_id and not actor.is_admin:
        raise PermissionDeniedError(
            f"User '{actor.id}' may not act on behalf of user '{target_user_id}'."
        )
