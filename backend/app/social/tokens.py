"""Social OAuth tokens at rest (V6 invariant 7, ADR 0010).

AES-256-GCM under a key derived from ``SOCIAL_TOKEN_ENC_KEY`` (SHA-256 of the
secret), each envelope bound to its connection (``context``), so a token copied
to another row does not decrypt. Envelope ``s1.<nonce>.<ciphertext>``. No key,
no connections: :class:`PlatformUnavailableError` (``SOCIAL_TOKEN_ENC_KEY_REQUIRED``).
Tokens never leave the API: no view, log line or error carries one.
"""

from __future__ import annotations

import base64
import hashlib
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings
from app.social.port import PlatformUnavailableError

__all__ = ["TokenCipher", "token_context"]

_VERSION = "s1"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def token_context(tenant_id: object, platform: str, external_account_id: str, kind: str) -> str:
    return f"social:{tenant_id}:{platform}:{external_account_id}:{kind}"


class TokenCipher:
    def __init__(self, settings: Settings) -> None:
        secret = settings.social_token_enc_key
        if secret is None:
            raise PlatformUnavailableError(
                "social tokens need an encryption key", reason="SOCIAL_TOKEN_ENC_KEY_REQUIRED"
            )
        self._aead = AESGCM(hashlib.sha256(secret.get_secret_value().encode()).digest())

    def encrypt(self, plaintext: str, *, context: str) -> str:
        nonce = secrets.token_bytes(12)
        sealed = self._aead.encrypt(nonce, plaintext.encode(), context.encode())
        return ".".join((_VERSION, _b64(nonce), _b64(sealed)))

    def decrypt(self, envelope: str, *, context: str) -> str:
        version, nonce, sealed = envelope.split(".")
        if version != _VERSION:
            raise ValueError("unknown token envelope")
        return self._aead.decrypt(_unb64(nonce), _unb64(sealed), context.encode()).decode()
