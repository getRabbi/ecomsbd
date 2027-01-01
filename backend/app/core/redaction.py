"""Log and diagnostic redaction.

Master spec section 33 lists what must never reach a log: OTP codes, courier
credentials, bKash/Play secrets, customer phone numbers in plain text, and
access/refresh tokens. Section 101 additionally requires masked phone display
(``01712****78``) in UI and admin surfaces.

Redaction is applied centrally in the logging formatter rather than at each call
site, so a new feature module cannot leak a secret by forgetting to scrub it.
"""

from __future__ import annotations

import re
from typing import Any

__all__ = [
    "REDACTED",
    "is_sensitive_key",
    "mask_email",
    "mask_phone",
    "redact_text",
    "redact_value",
]

REDACTED = "[redacted]"

#: Substrings that mark a mapping key as sensitive. Matched case-insensitively.
_SENSITIVE_KEY_PARTS: tuple[str, ...] = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    # Hyphenated HTTP header forms. Steadfast's auth headers are literally
    # `Api-Key` and `Secret-Key`, and a dict of headers reaches a log line with
    # those exact keys — `api_key` alone would not have matched either.
    "api-key",
    "secret-key",
    "authorization",
    "auth_header",
    "credential",
    "private_key",
    "signing_key",
    "encryption_key",
    "hmac",
    "otp",
    "code_hash",
    "session_key",
    "refresh",
    "access_key",
    "cookie",
    "x-api-key",
    # The Cloudflare Transform Rule's shared secret (``X-Origin-Auth``): the
    # middleware strips it, and a captured header dict never carries it either.
    "origin-auth",
    "purchase_token",
    "client_secret",
    "authorization_code",
    "signup_state",
    "browser_session",
    "registration_pin",
    # EPS: the request signature, its key, and the signed checkout link.
    "x-hash",
    "hash_key",
    "redirecturl",
    "checkout_url",
    "eps_merchant_id",
    "eps_store_id",
)

#: Keys holding a phone number: masked rather than removed, so support can still
#: correlate a case without the log becoming a phone-number dump.
_PHONE_KEY_PARTS: tuple[str, ...] = ("phone", "msisdn", "mobile", "recipient_number")

_BD_PHONE_RE = re.compile(r"(?:\+?880|0)1[3-9]\d{8}")
_BEARER_RE = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._\-=/+]{8,}")
_LONG_SECRET_RE = re.compile(r"\b(?:sk|pk|key|tok)_[A-Za-z0-9]{12,}\b")
#: A credential carried as a URL query parameter. RedX authenticates its
#: callbacks with ``?token=…`` in the callback URL, and the server's access log
#: writes every request line with its query string. The value is removed and
#: the name kept, so a reader still sees that one was present.
_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:token|access_token|input_token|fb_exchange_token|client_secret|code|state|secret|signature|api_key|apikey|key)=)[^&\s\"'#]+"
)


#: Launch run 19: AwajDigital's webhook carries our secret token as the last
#: path segment (``/v1/webhooks/voice/awajdigital/<token>``); the request log
#: and the access line keep the route, never the token.
_PATH_SECRET_RE = re.compile(r"(/webhooks/voice/awajdigital/)[^/?#\s\"']+")

#: EPS sends the buyer back with return data in the query string, and its own page is a signed
#: link: the address is kept, the whole query goes.
_EPS_QUERY_RE = re.compile(
    r"(?i)(/billing/online/return/[^\s?\"'#]*\?|\beps\.com\.bd/[^\s?\"'#]*\?)[^\s\"'#]+"
)


def is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


def _is_phone_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in _PHONE_KEY_PARTS)


def mask_phone(value: str | None) -> str | None:
    """``+8801712345678`` -> ``01712****78`` (master spec section 101).

    Keeps enough digits for a seller to recognise their own customer while
    refusing to render a complete, dialable number into a log or admin screen.
    """
    if not value:
        return value
    digits = re.sub(r"\D", "", value)
    if len(digits) < 7:
        return "*" * len(digits)
    if digits.startswith("880"):
        digits = "0" + digits[3:]
    return f"{digits[:5]}****{digits[-2:]}"


def mask_email(value: str | None) -> str | None:
    """``seller@example.com`` -> ``s****r@example.com``.

    The domain is kept whole because it is the half that is useful when
    diagnosing delivery — mail to one provider bouncing is a pattern only
    visible if the domain survives. The local part is the identifying half and
    is reduced to its first and last character.
    """
    if not value or "@" not in value:
        return value
    local, _, domain = value.rpartition("@")
    if len(local) <= 2:
        return f"{'*' * len(local)}@{domain}"
    return f"{local[0]}{'*' * (len(local) - 2)}{local[-1]}@{domain}"


def redact_text(value: str) -> str:
    """Scrub secrets and phone numbers that appear inside free text."""
    scrubbed = _BEARER_RE.sub(lambda m: f"{m.group(1)} {REDACTED}", value)
    scrubbed = _LONG_SECRET_RE.sub(REDACTED, scrubbed)
    scrubbed = _QUERY_SECRET_RE.sub(lambda m: f"{m.group(1)}{REDACTED}", scrubbed)
    scrubbed = _PATH_SECRET_RE.sub(lambda m: f"{m.group(1)}{REDACTED}", scrubbed)
    scrubbed = _EPS_QUERY_RE.sub(lambda m: f"{m.group(1)}{REDACTED}", scrubbed)
    return _BD_PHONE_RE.sub(lambda m: mask_phone(m.group(0)) or REDACTED, scrubbed)


def redact_value(value: Any, *, key: str | None = None, _depth: int = 0) -> Any:
    """Recursively redact a value destined for a log line or support bundle."""
    if _depth > 6:
        return "[truncated]"

    if key is not None and is_sensitive_key(key):
        return REDACTED

    if isinstance(value, dict):
        return {str(k): redact_value(v, key=str(k), _depth=_depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [redact_value(v, key=key, _depth=_depth + 1) for v in value]
    if isinstance(value, str):
        if key is not None and _is_phone_key(key):
            return mask_phone(value)
        return redact_text(value)
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    return value
