"""
Argon2 password hashing for dashboard login.
"""

from __future__ import annotations

from passlib.context import CryptContext

_pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")


class PasswordHasher:
    """Hashes and verifies dashboard passwords using Argon2id (via passlib).

    Stateless and safe to share as a singleton; all configuration is
    passlib's Argon2 defaults, which are tuned for interactive login latency.
    """

    def hash(self, plain_password: str) -> str:
        """Hash `plain_password`, returning an Argon2 hash string safe to persist."""
        if not plain_password:
            raise ValueError("Password must not be empty.")
        return _pwd_context.hash(plain_password)

    def verify(self, plain_password: str, hashed_password: str) -> bool:
        """True if `plain_password` matches `hashed_password`."""
        return _pwd_context.verify(plain_password, hashed_password)

    def needs_rehash(self, hashed_password: str) -> bool:
        """True if `hashed_password` was hashed with outdated parameters and
        should be re-hashed on next successful login."""
        return _pwd_context.needs_update(hashed_password)
