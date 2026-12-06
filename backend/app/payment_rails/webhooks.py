"""Verifying a payment rail webhook (V5 §7 ``POST /webhooks/payment-rails/{rail}/{token}``).

Refuses everything while ``PAYMENT_RAIL_WEBHOOK_SECRET`` or the path token is
missing (V4 §1.2: a verifier refuses when its secret is missing). The scheme
below is the fake rail's (``X-Rail-Signature: t=<unix>,v1=<hmac_sha256 hex of
"{t}.{body}">``, 300 s skew); a real partner brings its own from its contract.
"""

from __future__ import annotations

import hashlib
import hmac
import time

from app.core.config import Settings

__all__ = ["SKEW_SECONDS", "sign", "verify_webhook"]

SKEW_SECONDS = 300


def sign(secret: str, body: bytes, timestamp: int) -> str:
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"t={timestamp},v1={digest.hexdigest()}"


def verify_webhook(
    settings: Settings,
    *,
    token: str,
    signature: str | None,
    body: bytes,
    now: float | None = None,
) -> bool:
    secret = settings.payment_rail_webhook_secret
    expected_token = settings.payment_rail_webhook_token
    if secret is None or expected_token is None or not signature:
        return False
    if not hmac.compare_digest(token.encode(), expected_token.get_secret_value().encode()):
        return False
    parts = dict(item.split("=", 1) for item in signature.split(",") if "=" in item)
    try:
        timestamp = int(parts.get("t", ""))
    except ValueError:
        return False
    if abs((now or time.time()) - timestamp) > SKEW_SECONDS:
        return False
    expected = sign(secret.get_secret_value(), body, timestamp)
    return hmac.compare_digest(
        expected.encode(), f"t={timestamp},v1={parts.get('v1', '')}".encode()
    )
