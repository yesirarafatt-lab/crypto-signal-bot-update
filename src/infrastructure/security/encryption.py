"""
Fernet/AES encryption for sensitive stored fields.
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class DecryptionError(Exception):
    """Raised when ciphertext cannot be decrypted (wrong key, tampering, or corruption)."""


class FieldEncryptor:
    """Symmetric encryption for sensitive database fields (e.g. exchange API
    keys stored on behalf of users, TOTP secrets).

    Uses Fernet (AES-128-CBC + HMAC-SHA256) under the hood. The provided
    secret string is stretched into a valid 32-byte urlsafe-base64 Fernet key
    via SHA-256, so callers may pass any sufficiently random secret (e.g.
    `AUTH_JWT_SECRET_KEY` or a dedicated `ENCRYPTION_KEY`) rather than a
    pre-formatted Fernet key.
    """

    def __init__(self, secret: str) -> None:
        if len(secret) < 16:
            raise ValueError("Encryption secret must be at least 16 characters long.")
        derived_key = hashlib.sha256(secret.encode("utf-8")).digest()
        fernet_key = base64.urlsafe_b64encode(derived_key)
        self._fernet = Fernet(fernet_key)

    def encrypt(self, plaintext: str) -> str:
        """Encrypt `plaintext`, returning a urlsafe-base64 ciphertext token."""
        token = self._fernet.encrypt(plaintext.encode("utf-8"))
        return token.decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        """Decrypt a ciphertext token previously produced by `encrypt`.

        Raises:
            DecryptionError: if the token is invalid, tampered with, or was
                encrypted under a different key.
        """
        try:
            plaintext = self._fernet.decrypt(ciphertext.encode("utf-8"))
        except InvalidToken as exc:
            raise DecryptionError("Ciphertext is invalid, corrupted, or uses a different key.") from exc
        return plaintext.decode("utf-8")

    def rotate(self, ciphertext: str, new_secret: str) -> str:
        """Decrypt `ciphertext` under this instance's key and re-encrypt it
        under `new_secret`. Used when rotating the application's encryption key."""
        plaintext = self.decrypt(ciphertext)
        return FieldEncryptor(new_secret).encrypt(plaintext)
