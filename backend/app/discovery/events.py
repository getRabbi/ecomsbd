"""Discovery signals (V5 spec §4.3): validation and the Redis buffer.

Three producers write one compact JSON line each to the list ``disc:ev``:

* **client** events from ``POST /v1/discovery/events`` (a creator's app or
  web): ``impression`` (≥ 50% visible for ≥ 1 s, once per item per session),
  ``open``, ``dwell``, ``share_click``, ``copy_link``, ``copy_caption``,
  ``search``. Idempotent by ``client_event_id`` (a 24-hour dedupe key).
* **action** events written by the endpoints that perform the action — save,
  unsave, hide, take, apply, follow — so a counter can never disagree with
  what was done (clients do not send those);
* **server** events from services: ``link_click``, ``order_attributed``,
  ``delivered``, ``returned``, ``commission_released``, ``review_submitted``.
* **anonymous** events from the public pages: aggregate counters only.
* **hire** events (V6, kind ``h``): campaigns and creators instead of deals, written by
  :mod:`app.discovery.hire.signals` into the same buffer.

The rollup (:mod:`app.discovery.rollup`) folds the buffer into counters,
interactions and samples every five minutes. Raw events are never stored one
row each. Every key has a TTL; the buffer refuses new lines above
:data:`MAX_BUFFER` (≈ 30 MB) rather than grow Redis without bound.

Nothing here may fail the request that produced the event: a Redis error is
logged and the event dropped (counters, never money).
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from app.common.cache import get_cache
from app.core.logging import get_logger

__all__ = [
    "ACTION_TYPES",
    "ANONYMOUS_TYPES",
    "BUFFER_KEY",
    "CLIENT_TYPES",
    "ENTITY_KINDS",
    "HIDE_REASONS",
    "ITEM_KINDS",
    "SELLER_HIDE_REASONS",
    "SELLER_SURFACES",
    "SERVER_TYPES",
    "SURFACES",
    "Event",
    "emit",
    "emit_action",
    "emit_server",
    "load_served",
    "push_client_events",
    "store_served",
]

log = get_logger(__name__)

BUFFER_KEY = "disc:ev"
BUFFER_TTL = 2 * 86_400
#: ≈ 300 B a line: ~60 MB at the cap, far inside the §1.7 300 MB Redis budget.
MAX_BUFFER = 200_000
DEDUPE_TTL = 86_400
SERVED_TTL = 86_400
MAX_BATCH = 50

CLIENT_TYPES = frozenset(
    {"impression", "open", "dwell", "share_click", "copy_link", "copy_caption", "search"}
)
ACTION_TYPES = frozenset(
    {
        "save",
        "unsave",
        "hide",
        "unhide",
        "take",
        "apply",
        "follow_seller",
        # Analytics M2: interest in paid work while V6 is off (an action, never an error).
        "paid_interest",
        # Analytics M5-M7: what a seller does with a creator card.
        "invite_creator",
        "save_creator",
        "unsave_creator",
        "follow_creator",
        "unfollow_creator",
        "hide_creator",
        "unhide_creator",
        "message_creator",
    }
)
SERVER_TYPES = frozenset(
    {
        "link_click",
        "order_attributed",
        "delivered",
        "returned",
        "commission_released",
        "review_submitted",
    }
)
ANONYMOUS_TYPES = frozenset({"impression", "open", "share_click", "copy_link"})
SURFACES = frozenset(
    {
        "for_you",
        "trending",
        "new",
        "following",
        "search",
        "similar",
        "deal",
        "storefront",
        "public",
        "digest",
        "push",
        "home",
        "paid_work",
        # Analytics M5: the seller surfaces.
        "seller_for_you",
        "seller_following",
        "seller_new",
        "seller_saved",
        "seller_home",
        # Marketplace V2: the Today rail and the picks of the day, for both sides.
        "today",
        "matches",
        "seller_today",
        "seller_matches",
        "other",
    }
)
SELLER_SURFACES = frozenset(
    {
        "seller_for_you",
        "seller_following",
        "seller_new",
        "seller_saved",
        "seller_home",
        "seller_today",
        "seller_matches",
    }
)
#: Analytics M2: what a card is. Deals and new-from-followed are listings; the rest
#: carry their own id as ``entity_id`` (a shop or a creator workspace, a paid-work brief).
ITEM_KINDS = frozenset({"listing", "new_from_followed", "shop", "paid_work", "creator"})
ENTITY_KINDS = {"shop": "SHOP", "paid_work": "PAID_WORK", "creator": "CREATOR"}
HIDE_REASONS = frozenset({"NOT_MY_NICHE", "COMMISSION_LOW", "SELLER_TRUST", "ALREADY_PROMOTED"})
#: Analytics M6: why a seller passes on a creator.
SELLER_HIDE_REASONS = frozenset(
    {"NOT_MY_PRODUCT", "TOO_SMALL", "FAR_FROM_MY_BUYERS", "ALREADY_WORK_WITH"}
)
DWELL_BUCKETS = ("0-2", "2-5", "5-15", "15-60", "60+")
PLATFORMS = frozenset({"web", "android", "ios"})


@dataclass(slots=True)
class Event:
    """One buffered line (short keys keep the buffer small)."""

    type: str
    kind: str  # c(lient) / a(ction) / s(erver) / p(ublic) / h(ire, V6)
    at: float
    viewer: str | None = None
    listing: str | None = None
    slug: str | None = None
    seller: str | None = None
    surface: str = "other"
    request_id: str | None = None
    position: int | None = None
    extra: str | None = None
    platform: str | None = None
    value_paisa: int = 0
    id: str | None = None
    #: V6 only: what was seen (``HIRE_BRIEF`` or ``HIRE_CREATOR``) instead of a listing.
    entity: str | None = None
    entity_id: str | None = None

    def dumps(self) -> str:
        raw = {
            "t": self.type,
            "k": self.kind,
            "at": round(self.at, 3),
            "v": self.viewer,
            "l": self.listing,
            "g": self.slug,
            "sl": self.seller,
            "s": self.surface,
            "r": self.request_id,
            "p": self.position,
            "x": self.extra,
            "pf": self.platform,
            "vp": self.value_paisa or None,
            "id": self.id,
            "et": self.entity,
            "e": self.entity_id,
        }
        return json.dumps({k: v for k, v in raw.items() if v is not None}, separators=(",", ":"))

    @classmethod
    def loads(cls, line: str) -> Event | None:
        try:
            raw = json.loads(line)
            return cls(
                type=str(raw["t"]),
                kind=str(raw["k"]),
                at=float(raw["at"]),
                viewer=raw.get("v"),
                listing=raw.get("l"),
                slug=raw.get("g"),
                seller=raw.get("sl"),
                surface=str(raw.get("s") or "other"),
                request_id=raw.get("r"),
                position=raw.get("p"),
                extra=raw.get("x"),
                platform=raw.get("pf"),
                value_paisa=int(raw.get("vp") or 0),
                id=raw.get("id"),
                entity=raw.get("et"),
                entity_id=raw.get("e"),
            )
        except (ValueError, KeyError, TypeError):
            return None


def _uuid_or_none(value: object) -> str | None:
    if value is None:
        return None
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        return None


async def emit(events: Sequence[Event]) -> int:
    """Append to the buffer; returns how many were accepted (0 on any Redis trouble)."""
    if not events:
        return 0
    cache = get_cache()
    try:
        if await cache.list_length(BUFFER_KEY) >= MAX_BUFFER:
            log.error("discovery event buffer is full; events dropped", extra={"n": len(events)})
            return 0
        await cache.list_push(BUFFER_KEY, [e.dumps() for e in events], ttl_seconds=BUFFER_TTL)
    except Exception:
        log.warning("discovery events not buffered", exc_info=True)
        return 0
    return len(events)


async def emit_action(
    action: str,
    *,
    viewer: uuid.UUID,
    listing_id: uuid.UUID | None = None,
    seller_id: uuid.UUID | None = None,
    surface: str | None = None,
    request_id: str | None = None,
    position: int | None = None,
    extra: str | None = None,
    entity: str | None = None,
    entity_id: uuid.UUID | None = None,
) -> None:
    if action not in ACTION_TYPES:
        raise ValueError(f"not an action event: {action}")
    await emit(
        [
            Event(
                type=action,
                kind="a",
                at=time.time(),
                viewer=str(viewer),
                listing=str(listing_id) if listing_id else None,
                seller=str(seller_id) if seller_id else None,
                surface=surface if surface in SURFACES else "other",
                request_id=(request_id or None) and str(request_id)[:40],
                position=position,
                extra=extra,
                entity=entity,
                entity_id=str(entity_id) if entity_id else None,
            )
        ]
    )


async def emit_server(
    kind: str,
    *,
    listing_id: uuid.UUID | None,
    creator_tenant_id: uuid.UUID | None,
    value_paisa: int = 0,
) -> None:
    """A service-side signal (§4.3 server events). Best effort, never raises."""
    if kind not in SERVER_TYPES:
        raise ValueError(f"not a server event: {kind}")
    await emit(
        [
            Event(
                type=kind,
                kind="s",
                at=time.time(),
                viewer=str(creator_tenant_id) if creator_tenant_id else None,
                listing=str(listing_id) if listing_id else None,
                value_paisa=max(0, int(value_paisa)),
            )
        ]
    )


def _client_event(raw: dict[str, Any], viewer: uuid.UUID, now: float) -> Event | None:
    kind = str(raw.get("type") or "")
    if kind not in CLIENT_TYPES:
        return None
    item_kind = str(raw.get("item_kind") or "listing")
    if item_kind not in ITEM_KINDS:
        return None
    listing = _uuid_or_none(raw.get("listing_id"))
    entity: str | None = None
    entity_id: str | None = None
    if item_kind in ENTITY_KINDS:
        # A shop, paid-work or creator card: never counted on a listing.
        entity, entity_id, listing = (
            ENTITY_KINDS[item_kind],
            _uuid_or_none(raw.get("entity_id")),
            None,
        )
        if entity_id is None or kind == "search":
            return None
    elif kind != "search" and listing is None:
        return None
    surface = str(raw.get("surface") or "other")
    extra: str | None = None
    if kind == "dwell":
        bucket = str(raw.get("dwell_bucket") or "")
        if bucket not in DWELL_BUCKETS:
            return None
        extra = bucket
    elif kind == "search":
        query_hash = str(raw.get("query_hash") or "")[:64]
        if not query_hash.isalnum():
            return None
        extra = query_hash
    position = raw.get("position")
    platform = str(raw.get("platform") or "")
    return Event(
        type=kind,
        kind="c",
        at=now,
        viewer=str(viewer),
        listing=listing,
        surface=surface if surface in SURFACES else "other",
        request_id=str(raw.get("request_id") or "")[:40] or None,
        position=int(position) if isinstance(position, int) and 0 < position <= 500 else None,
        extra=extra,
        platform=platform if platform in PLATFORMS else None,
        id=str(raw.get("id") or "")[:64] or None,
        entity=entity,
        entity_id=entity_id,
    )


async def push_client_events(
    viewer: uuid.UUID, raw_events: Iterable[dict[str, Any]], *, anonymous: bool = False
) -> dict[str, int]:
    """Validate, dedupe by ``client_event_id`` and buffer one batch.

    Returns ``{accepted, duplicate, rejected}``. Unknown types, action types
    (their endpoints count them) and malformed ids are rejected, not raised:
    an old client must never lose the rest of its batch.
    """
    cache = get_cache()
    now = time.time()
    accepted: list[Event] = []
    duplicate = rejected = 0
    for raw in list(raw_events)[:MAX_BATCH]:
        if not isinstance(raw, dict):
            rejected += 1
            continue
        event = _client_event(raw, viewer, now)
        if event is None or (anonymous and event.type not in ANONYMOUS_TYPES):
            rejected += 1
            continue
        if anonymous:
            event.kind = "p"
            event.viewer = None
            event.surface = "public"
            event.slug = str(raw.get("listing_slug") or "")[:80] or None
        if event.id:
            try:
                fresh = await cache.set_if_absent(
                    f"disc:dd:{viewer}:{event.id}", "1", ttl_seconds=DEDUPE_TTL
                )
            except Exception:
                fresh = True
            if not fresh:
                duplicate += 1
                continue
        accepted.append(event)
    stored = await emit(accepted)
    return {"accepted": stored, "duplicate": duplicate, "rejected": rejected}


async def store_served(request_id: str, meta: dict[str, Any]) -> None:
    """What a feed served (model version, positions, propensities, teams), for the rollup."""
    try:
        await get_cache().set(
            f"disc:served:{request_id}",
            json.dumps(meta, separators=(",", ":")),
            ttl_seconds=SERVED_TTL,
        )
    except Exception:
        log.warning("discovery served list not stored", exc_info=True)


async def load_served(request_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    ids = sorted({r for r in request_ids if r})
    if not ids:
        return {}
    try:
        values = await get_cache().get_many([f"disc:served:{r}" for r in ids])
    except Exception:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for request_id, value in zip(ids, values, strict=True):
        if value:
            try:
                out[request_id] = json.loads(value)
            except ValueError:
                continue
    return out
