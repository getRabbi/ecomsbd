"""The public site's API (WP-S2). No session; nothing here names a tenant.

``GET /public/site-config``
    What ecomsbd.com may say is live (``app.site.config``). Cached 60 s in
    process and ``Cache-Control: public, s-maxage=60`` for the edge.

``POST /public/site-events``
    The site's first-party funnel beacon: ``landing_view``, ``cta_click`` and
    ``signup_started``, each with a role and a page code (and, on a
    ``cta_click``, where the button sits: WP-S2). No cookie, no visitor
    id: a visit is counted once per address per page per Dhaka day, keyed by
    an HMAC of the address (``MARKET_IP_HASH_KEY``) that is never stored. The
    body is read as text so the browser's ``sendBeacon`` needs no CORS
    preflight. Rate-limited; always answers 204 so it cannot be probed.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import APIRouter, Request, Response

from app.api.deps import DbSession, SettingsDep
from app.api.v1.market_public import client_hash
from app.common.cache import RateLimiter
from app.core.clock import business_date
from app.product_events.models import ProductEventName
from app.product_events.service import ProductEventService
from app.site.config import cached_site_config

router = APIRouter(prefix="/public", tags=["site-public"])

CACHE_CONTROL = "public, s-maxage=60, stale-while-revalidate=300"
#: Beacons per minute per address hash.
EVENTS_PER_MINUTE = 30
MAX_BODY_BYTES = 512

#: The anonymous site events, and the codes each may carry.
SITE_EVENTS: dict[str, ProductEventName] = {
    "landing_view": ProductEventName.LANDING_VIEW,
    "cta_click": ProductEventName.CTA_CLICK,
    "signup_started": ProductEventName.SIGNUP_STARTED,
}
ROLES = frozenset({"seller", "creator"})
PAGES = frozenset({"home", "sell", "earn", "fees", "how", "explore", "signup"})
LOCALES = frozenset({"en", "bn"})
#: WP-S2: where a role button sits on the page (``data-cta-pos`` on the site).
POSITIONS = frozenset({"hero", "mobile_row", "split", "final", "header"})


@router.get("/site-config", summary="What the public site may say is live")
async def site_config(response: Response, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    response.headers["Cache-Control"] = CACHE_CONTROL
    return await cached_site_config(db, settings)


def _parse(raw: bytes) -> dict[str, str] | None:
    if not raw or len(raw) > MAX_BODY_BYTES:
        return None
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(body, dict) or body.get("name") not in SITE_EVENTS:
        return None
    out = {"name": str(body["name"])}
    for key, allowed in (
        ("role", ROLES),
        ("page", PAGES),
        ("locale", LOCALES),
        ("position", POSITIONS),
    ):
        value = body.get(key)
        if isinstance(value, str) and value in allowed:
            out[key] = value
    return out


@router.post("/site-events", status_code=204, summary="First-party site funnel beacon")
async def site_event(request: Request, db: DbSession, settings: SettingsDep) -> Response:
    done = Response(status_code=204, headers={"Cache-Control": "no-store"})
    event = _parse(await request.body())
    if event is None or settings.market_ip_hash_key is None:
        return done
    visitor = client_hash(settings, request)
    limit = await RateLimiter().hit(
        "site_events", visitor, limit=EVENTS_PER_MINUTE, window_seconds=60
    )
    if not limit.allowed:
        return done
    day = business_date().isoformat()
    key = hashlib.sha256(
        "|".join(
            (
                visitor,
                day,
                event["name"],
                event.get("role", ""),
                event.get("page", ""),
                event.get("position", ""),
            )
        ).encode()
    ).hexdigest()[:40]
    await ProductEventService(db).record(
        SITE_EVENTS[event["name"]],
        # Anonymous: the platform's own workspace holds the site's funnel.
        tenant_id=settings.market_platform_tenant_id,
        props={k: v for k, v in event.items() if k != "name"},
        dedupe_key=f"site:{key}",
    )
    return done


__all__ = ["router"]
