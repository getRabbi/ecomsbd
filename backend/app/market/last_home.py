"""The last answer of Seller Home, kept next to the API for a short time.

Home costs up to a dozen round trips to a database far away. Somebody who logs in again or
reloads the page sees this answer at once, and the new one replaces it when it lands: the
page always asks for both, so nothing here is ever the last word.

What keeps that honest: one shop's answer, for the role it was read with; every change made
in the shop drops it, so nobody sees their own change undone; and it goes after
:data:`KEEP_SECONDS`, before its picture links (an hour) stop working.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from app.common.cache import get_cache
from app.core.config import Settings
from app.core.logging import get_logger

__all__ = ["KEEP_SECONDS", "SIGNALS", "forget", "keep", "read"]

log = get_logger(__name__)

KEEP_SECONDS = 45 * 60
#: "This card was seen": sent all the time, changes nothing Home shows (as in ``lib/api.ts``).
SIGNALS = frozenset({"/v1/discovery/events", "/v1/discovery/seller/events", "/v1/hire/events"})


def _key(tenant: uuid.UUID) -> str:
    return f"seller-home:last:{tenant}"


async def read(settings: Settings, tenant: uuid.UUID, role: str) -> dict[str, Any] | None:
    try:
        raw = await get_cache(settings).get(_key(tenant))
        kept = json.loads(raw) if raw else None
    except Exception:
        log.warning("seller home: the last answer cannot be read", exc_info=True)
        return None
    return kept["home"] if kept and kept["role"] == role else None


async def keep(settings: Settings, tenant: uuid.UUID, role: str, home: dict[str, Any]) -> None:
    if settings.read_cache_ttl <= 0:
        return
    try:
        await get_cache(settings).set(
            _key(tenant),
            json.dumps({"role": role, "home": home}, default=str),
            ttl_seconds=KEEP_SECONDS,
        )
    except Exception:
        log.warning("seller home: the answer cannot be kept", exc_info=True)


async def forget(settings: Settings, tenant: uuid.UUID) -> None:
    if settings.read_cache_ttl <= 0:
        return
    try:
        await get_cache(settings).delete(_key(tenant))
    except Exception:
        log.warning("seller home: the last answer cannot be dropped", exc_info=True)
