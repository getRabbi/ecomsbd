"""``discovery_rollup`` (every 5 minutes; V5 spec §4.3, WP-M5.1).

Pops the Redis buffer in chunks and folds each chunk into:

* ``discovery_item_daily`` counters per (BDT day, listing, surface) plus the
  ``all`` surface the ranking reads, and per creator for server events;
  anonymous public-page events count on the ``public`` surface only; V6's
  campaign and creator events count under their own entity types
  (:mod:`app.discovery.hire.signals`) and go no further;
* ``discovery_interactions`` for share/copy events (save, hide, take, apply and
  follow are written by their endpoints);
* ``discovery_samples``: **every positive** (an open for the ``open`` head, a
  take for the ``take`` head) and negatives kept at rate ``w`` with weight
  ``1/w``: an impression without an open, an open without a take. Keeping is a
  deterministic hash of the event, so a replay keeps the same rows. ``w``
  follows the DB size guard (halved at CUT, nothing at HARD).
* the creator's interest vector (the §4.4 EMA) and the feed fatigue counts.

Impressions are never stored one row each.
"""

from __future__ import annotations

import hashlib
import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import RateLimiter, get_cache
from app.core.clock import business_date
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.discovery.budget import JobBudget, current_db_state, sample_rate
from app.discovery.events import BUFFER_KEY, Event, load_served
from app.discovery.models import (
    DiscoveryEmbedding,
    DiscoveryInteraction,
    DiscoveryItemDaily,
    DiscoverySample,
    EmbeddingEntity,
    InteractionKind,
)

__all__ = ["CHUNK", "FoldResult", "discovery_rollup", "fold", "keep_negative"]

log = get_logger(__name__)

CHUNK = 2000
MAX_CHUNKS = 50

_COUNTER = {
    "impression": "impressions",
    "open": "opens",
    "save": "saves",
    "share_click": "shares",
    "copy_link": "shares",
    "copy_caption": "shares",
    "take": "takes",
    "apply": "applies",
    "hide": "hides",
    "link_click": "clicks",
    "order_attributed": "orders",
    "delivered": "delivered",
    "returned": "returns",
}
_SERVER_CREATOR = {"link_click", "order_attributed", "delivered", "returned"}
#: Analytics M2/M5: cards that are not listings (shop, paid work, a creator on the
#: seller feed) count on their own entity row. A seller's invite is the seller side's
#: "take"; interest in paid work while V6 is off is its "apply".
_ENTITY_COUNTER = {
    "impression": "impressions",
    "open": "opens",
    "share_click": "shares",
    "copy_link": "shares",
    "save_creator": "saves",
    "hide_creator": "hides",
    "invite_creator": "takes",
    "paid_interest": "applies",
    "hide": "hides",
}
_INTERACTION = {
    "share_click": InteractionKind.SHARE,
    "copy_link": InteractionKind.COPY_LINK,
    "copy_caption": InteractionKind.COPY_CAPTION,
}
#: Events that move the creator's interest vector (§4.4 weights in scoring).
_EMA_ACTION = {
    "open": "open",
    "save": "save",
    "share_click": "share",
    "take": "take",
    "delivered": "delivered",
    "hide": "hide",
}
_RESETS_FATIGUE = {"open", "save", "share_click", "copy_link", "take", "apply", "hide"}


def keep_negative(key: str, rate: float) -> bool:
    """Deterministic Bernoulli(rate) from a hash: replays keep the same rows."""
    if rate <= 0:
        return False
    if rate >= 1:
        return True
    digest = hashlib.blake2b(key.encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") / 2**64 < rate


@dataclass(slots=True)
class FoldResult:
    counters: int = 0
    interactions: int = 0
    positives: int = 0
    negatives: int = 0
    interests: int = 0
    events: int = 0
    by_head: Counter[str] = field(default_factory=Counter)

    def as_dict(self) -> dict[str, int]:
        return {
            "events": self.events,
            "counter_rows": self.counters,
            "interactions": self.interactions,
            "positives": self.positives,
            "negatives": self.negatives,
            "interests": self.interests,
        }


def _day(at: float) -> date:
    return business_date(at=datetime.fromtimestamp(at, UTC))


def _uuid(value: str | None) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


async def _resolve_slugs(db: AsyncSession, events: Sequence[Event]) -> None:
    from app.market.models import MarketPublicListing

    slugs = {e.slug for e in events if e.kind == "p" and e.slug and not e.listing}
    if not slugs:
        return
    mapping = dict(
        (
            await db.execute(
                sa.select(MarketPublicListing.slug, MarketPublicListing.id).where(
                    MarketPublicListing.slug.in_(slugs)
                )
            )
        )
        .tuples()
        .all()
    )
    for event in events:
        if event.kind == "p" and event.slug and not event.listing and event.slug in mapping:
            event.listing = str(mapping[event.slug])


async def _write_counters(
    db: AsyncSession,
    increments: dict[tuple[date, str, uuid.UUID, str], Counter[str]],
) -> int:
    if not increments:
        return 0
    days = {key[0] for key in increments}
    ids = {key[2] for key in increments}
    existing = {
        (row.day, row.entity_type, row.entity_id, row.surface): row
        for row in (
            await db.scalars(
                sa.select(DiscoveryItemDaily).where(
                    DiscoveryItemDaily.day.in_(days), DiscoveryItemDaily.entity_id.in_(ids)
                )
            )
        ).all()
    }
    for key, counts in increments.items():
        row = existing.get(key)
        if row is None:
            day, entity_type, entity_id, surface = key
            row = DiscoveryItemDaily(
                day=day, entity_type=entity_type, entity_id=entity_id, surface=surface
            )
            for name in _COUNTER.values():
                setattr(row, name, 0)
            row.delivered_value_paisa = 0
            db.add(row)
            existing[key] = row
        for name, value in counts.items():
            setattr(row, name, int(getattr(row, name) or 0) + value)
    await db.flush()
    return len(increments)


async def _viewers(db: AsyncSession, ids: set[str]) -> dict[str, Any]:
    """Light creator records for feature hashing (profile, stats, interest)."""
    from app.creators.models import CreatorProfile
    from app.db.tenancy import allow_cross_tenant
    from app.discovery.features import _interest, _stats
    from app.discovery.scoring import Viewer

    tenant_ids = [u for i in ids if (u := _uuid(i)) is not None]
    if not tenant_ids:
        return {}
    with allow_cross_tenant("discovery rollup: creator features for samples"):
        profiles = {
            str(row.tenant_id): row
            for row in (
                await db.scalars(
                    sa.select(CreatorProfile).where(CreatorProfile.tenant_id.in_(tenant_ids))
                )
            ).all()
        }
    stats = await _stats(db, "CREATOR", [str(t) for t in tenant_ids])
    out: dict[str, Viewer] = {}
    for tenant_id in tenant_ids:
        key = str(tenant_id)
        profile = profiles.get(key)
        niches = tuple(profile.niches or []) if profile else ()
        interest, _ = await _interest(db, tenant_id, niches)
        params = stats[key].params if key in stats else {}
        out[key] = Viewer(
            id=key,
            level=profile.level if profile else 1,
            niches=niches,
            districts=tuple(profile.audience_districts or []) if profile else (),
            interest=interest,
            delivered=float(params.get("delivered", 0)),
            exposure_30d=float(params.get("exposure_30d", 0.0)),
        )
    return out


async def fold(
    db: AsyncSession, settings: Settings, events: Sequence[Event], *, rate: float | None = None
) -> FoldResult:
    """Fold one chunk of buffered events into the database (system session)."""
    from app.discovery.features import (
        bump_fatigue,
        bump_listing_counters,
        item_from_record,
        listing_records,
    )
    from app.discovery.hire.signals import count_events
    from app.discovery.learned import base_margins, featurize
    from app.discovery.scoring import update_interest
    from app.discovery.vectors import pack_f16

    result = FoldResult(events=len(events))
    if not events:
        return result
    if rate is None:
        rate = sample_rate(settings, await current_db_state())
    await _resolve_slugs(db, events)

    increments: dict[tuple[date, str, uuid.UUID, str], Counter[str]] = defaultdict(Counter)
    await count_events(db, [e for e in events if e.kind == "h"], increments)
    events = [e for e in events if e.kind != "h"]
    listing_deltas: dict[str, Counter[str]] = defaultdict(Counter)
    fatigue: dict[str, dict[str, int | None]] = defaultdict(dict)
    interactions: list[DiscoveryInteraction] = []
    opened: set[tuple[str, str, str]] = set()
    taken: set[tuple[str, str]] = set()
    for event in events:
        if event.type == "open" and event.viewer and event.listing:
            opened.add((event.viewer, event.listing, event.request_id or ""))
        if event.type == "take" and event.viewer and event.listing:
            taken.add((event.viewer, event.listing))

    for event in events:
        entity_id = _uuid(event.entity_id)
        column = _ENTITY_COUNTER.get(event.type)
        if event.entity and entity_id is not None and column and event.kind in ("c", "a"):
            surfaces = (
                {event.surface} if event.surface.startswith("seller_") else {event.surface, "all"}
            )
            for surface in surfaces:
                increments[(_day(event.at), event.entity, entity_id, surface)][column] += 1
            continue
        counter = _COUNTER.get(event.type)
        listing_id = _uuid(event.listing)
        day = _day(event.at)
        if counter and listing_id is not None:
            # Anonymous public-page events (kind "p") are aggregate counters on
            # their own surface only: the ranking reads "all" and the listing
            # deltas, and anyone can post anonymous opens (WP-M7.2 review).
            anonymous = event.kind == "p"
            for surface in {"public"} if anonymous else {event.surface, "all"}:
                bucket = increments[(day, "LISTING", listing_id, surface)]
                bucket[counter] += 1
                if event.type == "delivered":
                    bucket["delivered_value_paisa"] += event.value_paisa
            if not anonymous:
                listing_deltas[str(listing_id)][counter] += 1
        viewer_id = _uuid(event.viewer)
        if event.kind == "s" and event.type in _SERVER_CREATOR and viewer_id is not None:
            bucket = increments[(day, "CREATOR", viewer_id, "all")]
            bucket[_COUNTER[event.type]] += 1
            if event.type == "delivered":
                bucket["delivered_value_paisa"] += event.value_paisa
        if event.kind == "c" and event.type in _INTERACTION and viewer_id and listing_id:
            interactions.append(
                DiscoveryInteraction(
                    tenant_id=viewer_id,
                    kind=str(_INTERACTION[event.type]),
                    listing_id=listing_id,
                    surface=event.surface,
                    occurred_at=datetime.fromtimestamp(event.at, UTC),
                )
            )
        if event.viewer and event.listing and event.kind in ("c", "a"):
            if event.type == "impression":
                current = fatigue[event.viewer].get(event.listing, 0)
                if current is not None:
                    fatigue[event.viewer][event.listing] = current + 1
            elif event.type in _RESETS_FATIGUE:
                fatigue[event.viewer][event.listing] = None

    result.counters = await _write_counters(db, increments)
    for row in interactions:
        db.add(row)
    result.interactions = len(interactions)

    # ------------------------------------------------------------- samples ---
    open_events = [e for e in events if e.kind == "c" and e.type == "open"]
    impression_events = [e for e in events if e.kind == "c" and e.type == "impression"]
    take_events = [e for e in events if e.kind == "a" and e.type == "take"]
    candidates: list[tuple[str, Event, int, float]] = []  # head, event, label, weight
    for event in open_events:
        candidates.append(("open", event, 1, 1.0))
        if (event.viewer or "", event.listing or "") not in taken and keep_negative(
            f"take:{event.viewer}:{event.listing}:{event.request_id}:{event.at}", rate
        ):
            candidates.append(("take", event, 0, 1.0 / rate))
    for event in take_events:
        candidates.append(("take", event, 1, 1.0))
    for event in impression_events:
        key = (event.viewer or "", event.listing or "", event.request_id or "")
        if key in opened:
            continue
        if keep_negative(f"open:{event.id or ''}:{event.viewer}:{event.listing}:{event.at}", rate):
            candidates.append(("open", event, 0, 1.0 / rate))
    candidates = [c for c in candidates if c[1].viewer and _uuid(c[1].listing)]
    if rate <= 0:
        # HARD size state (§1.7): no sample rows at all, positives included.
        candidates = []
    ema_events = [
        e
        for e in events
        if e.type in _EMA_ACTION and e.viewer and e.listing and e.kind in ("c", "a", "s")
    ]
    needed_listings = {uuid.UUID(c[1].listing or "") for c in candidates} | {
        uuid.UUID(e.listing or "") for e in ema_events if _uuid(e.listing)
    }
    records = (
        await listing_records(db, settings, sorted(needed_listings)) if needed_listings else {}
    )
    viewers = await _viewers(
        db, {c[1].viewer or "" for c in candidates} | {e.viewer or "" for e in ema_events}
    )
    served = await load_served(
        [c[1].request_id or "" for c in candidates] + [e.request_id or "" for e in take_events]
    )
    await _credit_interleave(take_events, served)
    for head, event, label, weight in candidates:
        record = records.get(event.listing or "")
        viewer = viewers.get(event.viewer or "")
        if record is None or viewer is None:
            continue
        item = item_from_record(record)
        at = datetime.fromtimestamp(event.at, UTC)
        local_hour = (at.hour + 6) % 24
        meta = served.get(event.request_id or "", {})
        entry = (meta.get("items") or {}).get(event.listing or "") or []
        ids = featurize(
            viewer,
            item,
            surface=event.surface,
            hour=local_hour,
            weekday=business_date(at=at).weekday(),
            platform=event.platform or "web",
            position=event.position or (entry[0] if entry else 1),
        )
        margin = base_margins(viewer, item)[head]
        db.add(
            DiscoverySample(
                head=head,
                viewer_tenant_id=uuid.UUID(event.viewer or ""),
                listing_id=uuid.UUID(event.listing or ""),
                feature_ids=ids,
                label=label,
                weight_milli=round(weight * 1000),
                position=event.position or (entry[0] if entry else None),
                model_version=meta.get("mv"),
                propensity_ppm=entry[1] if len(entry) > 1 else None,
                base_milli=round(margin * 1000),
                served_at=at,
            )
        )
        if label:
            result.positives += 1
        else:
            result.negatives += 1
        result.by_head[head] += 1

    # ------------------------------------------------------------ interest ---
    if ema_events:
        updated: dict[str, Any] = {}
        for event in sorted(ema_events, key=lambda e: e.at):
            viewer = viewers.get(event.viewer or "")
            record = records.get(event.listing or "")
            if viewer is None or record is None:
                continue
            current = updated.get(viewer.id, viewer.interest)
            item = item_from_record(record)
            updated[viewer.id] = update_interest(current, item.sketch, _EMA_ACTION[event.type])
        for owner, vector in updated.items():
            if vector is None:
                continue
            stored = await db.scalar(
                sa.select(DiscoveryEmbedding).where(
                    DiscoveryEmbedding.entity_type == str(EmbeddingEntity.CREATOR_INTEREST),
                    DiscoveryEmbedding.entity_id == owner,
                )
            )
            if stored is None:
                stored = DiscoveryEmbedding(
                    entity_type=str(EmbeddingEntity.CREATOR_INTEREST),
                    entity_id=owner,
                    model="interest-ema",
                    dim=len(vector),
                    sketch_version=1,
                    text_hash="",
                )
                db.add(stored)
            stored.sketch = pack_f16(vector)
            result.interests += 1
    await db.flush()
    await bump_listing_counters(
        {
            k: dict(v)
            for k, v in listing_deltas.items()
            if v.get("impressions") or v.get("opens") or v.get("takes")
        }
    )
    await bump_fatigue(fatigue)
    return result


async def _credit_interleave(takes: Sequence[Event], served: dict[str, dict[str, Any]]) -> None:
    """A take on an interleaved request is a win for the team that placed the deal."""
    from app.discovery.train import record_interleave

    for event in takes:
        meta = served.get(event.request_id or "") or {}
        versions = meta.get("il") or []
        entry = (meta.get("items") or {}).get(event.listing or "") or []
        team = entry[3] if len(entry) > 3 else None
        if not versions or team not in ("candidate", "control"):
            continue
        for version in versions:
            await record_interleave(str(version), str(team))


async def discovery_rollup(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 (every 5 min): drain the buffer in chunks within the job budget."""
    from app.db.session import system_session

    settings = get_settings()
    budget = JobBudget.for_job("discovery_rollup", settings)
    totals: Counter[str] = Counter()
    async with RateLimiter().lock("discovery_rollup", ttl_seconds=900) as acquired:
        if not acquired:
            return {"skipped": "locked"}
        cache = get_cache()
        for _ in range(MAX_CHUNKS):
            lines = await cache.list_pop(BUFFER_KEY, CHUNK)
            if not lines:
                break
            events = [e for line in lines if (e := Event.loads(line)) is not None]
            async with system_session("discovery: rollup") as db:
                result = await fold(db, settings, events)
            totals.update(result.as_dict())
            if len(lines) < CHUNK or budget.exhausted():
                break
    report: dict[str, Any] = {**dict(totals), **budget.report()}
    if totals:
        log.info("discovery rollup", extra={k: v for k, v in report.items() if v is not None})
    return report
