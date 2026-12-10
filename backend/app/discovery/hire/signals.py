"""Opportunities and Explore events on the V5 pipeline (V6 spec §2.10.12).

The same Redis buffer, dedupe, rollup and budgets as V5's deal events (§4.3, §1.7):
one compact line per event, folded every five minutes into ``discovery_item_daily``,
never a row per impression. Two own entity types keep V5's counters and models as they
are: ``HIRE_BRIEF`` (a creator looks at a campaign) and ``HIRE_CREATOR`` (a shop looks
at a creator). The columns read as one funnel for both:

==============  ==========================  ===============================
column          ``HIRE_BRIEF``              ``HIRE_CREATOR``
==============  ==========================  ===============================
impressions     seen in Opportunities       seen on Explore or a suggestion
opens           the brief was opened        the profile was opened
applies         a bid, application or join  an invite or a direct offer
takes           a hire was agreed           a hire was agreed
hides           the shop declined a bid     the creator declined an offer
==============  ==========================  ===============================

Clients send only what they alone know (impression, open); everything else comes from
the outbox handlers of the bid or hire itself, once per outbox event, so a counter can
never disagree with what was done. No viewer, handle or text reaches the database.

No training samples are written: briefs have no learned head until there is enough
volume to train one, and rows nobody reads would spend V5's database budget.
"""

from __future__ import annotations

import time
import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import get_cache
from app.core.clock import business_date
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.discovery.events import DEDUPE_TTL, MAX_BATCH, PLATFORMS, Event, emit

__all__ = [
    "BRIEF",
    "CREATOR",
    "SURFACES",
    "VERSION",
    "Counts",
    "Increments",
    "brief_counts",
    "count_events",
    "funnel",
    "on_bid",
    "on_hire",
    "push",
    "served",
]

log = get_logger(__name__)

BRIEF = "HIRE_BRIEF"
CREATOR = "HIRE_CREATOR"
#: Where a client may have shown something, and what it shows there.
SURFACES = {
    "opportunities": BRIEF,
    "explore": CREATOR,
    "spotlight": CREATOR,
    "brief_creators": CREATOR,
}
CLIENT_TYPES = ("impression", "open")
_COLUMN = {
    "impression": "impressions",
    "open": "opens",
    "bid": "applies",
    "apply": "applies",
    "invite": "applies",
    "hire": "takes",
    "decline": "hides",
}
#: The ranking of every V6 list (V5 invariant 7: a served list names its model).
VERSION = "hire-a1"
WINDOW_DAYS = 30

Increments = dict[tuple[date, str, uuid.UUID, str], Counter[str]]


def served() -> dict[str, str]:
    """What every ranked V6 answer carries: one id per response and the model."""
    return {"request_id": uuid.uuid4().hex[:20], "model_version": VERSION}


# --------------------------------------------------------------- producers ---


def _event(raw: dict[str, Any], viewer: uuid.UUID, shows: str, now: float) -> Event | None:
    kind, surface = str(raw.get("type") or ""), str(raw.get("surface") or "")
    if kind not in CLIENT_TYPES or SURFACES.get(surface) != shows:
        return None
    entity_id = handle = None
    if shows == BRIEF:
        try:
            entity_id = str(uuid.UUID(str(raw.get("campaign_id"))))
        except ValueError:
            return None
    else:
        handle = str(raw.get("creator_handle") or "").strip().lstrip("@").lower()
        if not 0 < len(handle) <= 24:
            return None
    platform = str(raw.get("platform") or "")
    return Event(
        type=kind,
        kind="h",
        at=now,
        viewer=str(viewer),
        slug=handle,
        surface=surface,
        platform=platform if platform in PLATFORMS else None,
        id=str(raw.get("id") or "")[:64] or None,
        entity=shows,
        entity_id=entity_id,
    )


async def push(
    viewer: uuid.UUID, shows: str, raw_events: Iterable[dict[str, Any]]
) -> dict[str, int]:
    """One client batch: ``shows`` is what this workspace kind looks at (a creator at
    briefs, a shop at creators). Anything else is rejected, not raised."""
    cache, now = get_cache(), time.time()
    accepted: list[Event] = []
    duplicate = rejected = 0
    for raw in list(raw_events)[:MAX_BATCH]:
        event = _event(raw, viewer, shows, now) if isinstance(raw, dict) else None
        if event is None:
            rejected += 1
            continue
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
    return {"accepted": await emit(accepted), "duplicate": duplicate, "rejected": rejected}


async def _emit(event_id: object, kind: str, **entities: uuid.UUID | None) -> None:
    """Once per outbox event; a counter never fails the handler that reports it."""
    found = [(entity, key) for entity, key in entities.items() if key is not None]
    try:
        if not found or not await get_cache().set_if_absent(
            f"disc:srv:{event_id}", "1", ttl_seconds=7 * 86_400
        ):
            return
        now = time.time()
        await emit(
            [
                Event(type=kind, kind="h", at=now, surface="other", entity=e, entity_id=str(k))
                for e, k in found
            ]
        )
    except Exception:
        log.warning("hire signal not emitted", exc_info=True)


def _id(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


async def on_bid(session: AsyncSession, event: Any) -> None:
    """``hire_bid.changed``: a bid or application came in, an invite went out, a bid was
    declined."""
    payload = event.payload or {}
    name, campaign = str(payload.get("event")), _id(payload.get("campaign_id"))
    if name == "INVITED":
        creator = _id(payload.get("creator_tenant_id"))
        await _emit(event.id, "invite", **{CREATOR: creator})
    elif name == "DECLINED":
        await _emit(event.id, "decline", **{BRIEF: campaign})
    elif name == "RECEIVED":
        from app.hire_campaigns.models import BidKind, HireCampaignBid

        kind = await session.scalar(
            sa.select(HireCampaignBid.kind).where(HireCampaignBid.id == _id(payload.get("bid_id")))
        )
        await _emit(
            event.id, "apply" if kind == BidKind.APPLICATION else "bid", **{BRIEF: campaign}
        )


async def on_hire(session: AsyncSession, event: Any) -> None:
    """``hire.changed``: a direct offer, an agreement (a bid accepted, a slot taken, an
    offer accepted), an offer declined."""
    from app.hires.models import Hire

    payload = event.payload or {}
    name = str(payload.get("event"))
    if name not in ("OFFERED", "HIRED", "JOINED", "ACCEPTED", "DECLINED"):
        return
    hire = await session.get(Hire, _id(payload.get("hire_id")))
    if hire is None:
        return
    creator, brief = hire.creator_tenant_id, hire.campaign_id
    if name == "OFFERED":
        await _emit(event.id, "invite", **{CREATOR: creator})
    elif name == "DECLINED":
        await _emit(event.id, "decline", **{CREATOR: creator})
    else:
        if name == "JOINED":  # a swarm's join is the ask and the agreement at once
            await _emit(f"{event.id}:ask", "apply", **{BRIEF: brief})
        await _emit(event.id, "hire", **{BRIEF: brief, CREATOR: creator})


# ------------------------------------------------------------------ rollup ---


async def _known(db: AsyncSession, events: Sequence[Event]) -> dict[tuple[str, str], uuid.UUID]:
    """Briefs that exist and the creators behind handles: an invented id counts nothing."""
    from app.creators.models import CreatorProfile
    from app.hire_campaigns.models import HireCampaign

    briefs = {u for e in events if e.entity == BRIEF and (u := _id(e.entity_id))}
    creators = {u for e in events if e.entity == CREATOR and (u := _id(e.entity_id))}
    handles = {e.slug for e in events if e.entity == CREATOR and e.slug}
    out: dict[tuple[str, str], uuid.UUID] = {}
    with allow_cross_tenant("hire signals: which briefs and creators were seen"):
        if briefs:
            rows = await db.scalars(sa.select(HireCampaign.id).where(HireCampaign.id.in_(briefs)))
            out |= {(BRIEF, str(row)): row for row in rows.all()}
        if creators or handles:
            found = await db.execute(
                sa.select(CreatorProfile.tenant_id, CreatorProfile.handle).where(
                    sa.or_(
                        CreatorProfile.tenant_id.in_(creators), CreatorProfile.handle.in_(handles)
                    )
                )
            )
            for tenant, handle in found.all():
                out[(CREATOR, str(tenant))] = tenant
                if handle:
                    out[(CREATOR, str(handle))] = tenant
    return out


async def count_events(db: AsyncSession, events: Sequence[Event], into: Increments) -> None:
    """Fold V6 lines into the rollup's counter increments (all + the surface seen on)."""
    if not events:
        return
    known = await _known(db, events)
    for event in events:
        column = _COLUMN.get(event.type)
        entity = known.get((event.entity or "", event.entity_id or event.slug or ""))
        if column is None or entity is None or event.entity is None:
            continue
        day = business_date(at=datetime.fromtimestamp(event.at, UTC))
        for surface in {"all"} | ({event.surface} & SURFACES.keys()):
            into[(day, event.entity, entity, surface)][column] += 1


# ------------------------------------------------------------------- reads ---


@dataclass(frozen=True, slots=True)
class Counts:
    impressions: int = 0
    opens: int = 0


async def brief_counts(
    db: AsyncSession, ids: Sequence[uuid.UUID], *, days: int = WINDOW_DAYS
) -> dict[uuid.UUID, Counts]:
    """How often each brief was seen and opened in the window."""
    from app.discovery.models import DiscoveryItemDaily as Daily

    if not ids:
        return {}
    rows = await db.execute(
        sa.select(Daily.entity_id, sa.func.sum(Daily.impressions), sa.func.sum(Daily.opens))
        .where(
            Daily.entity_type == BRIEF,
            Daily.surface == "all",
            Daily.day > business_date() - timedelta(days=days),
            Daily.entity_id.in_(ids),
        )
        .group_by(Daily.entity_id)
    )
    return {key: Counts(int(seen or 0), int(opened or 0)) for key, seen, opened in rows.all()}


async def funnel(db: AsyncSession, *, days: int = WINDOW_DAYS) -> list[dict[str, Any]]:
    """Seen → opened → asked → hired / declined per list, for the pilot (admin).

    Briefs of test shops and test creators (``tenants.is_test``) are left out."""
    from app.discovery.models import DiscoveryItemDaily as Daily
    from app.hire_campaigns.models import HireCampaign
    from app.tenants.models import test_tenant_ids

    columns = (Daily.impressions, Daily.opens, Daily.applies, Daily.takes, Daily.hides)
    test_briefs = sa.select(HireCampaign.id).where(HireCampaign.tenant_id.in_(test_tenant_ids()))
    rows = await db.execute(
        sa.select(Daily.entity_type, Daily.surface, *[sa.func.sum(c) for c in columns])
        .where(
            Daily.entity_type.in_((BRIEF, CREATOR)),
            Daily.day > business_date() - timedelta(days=days),
            Daily.entity_id.not_in(test_tenant_ids()),
            Daily.entity_id.not_in(test_briefs),
        )
        .group_by(Daily.entity_type, Daily.surface)
        .order_by(Daily.entity_type, Daily.surface)
    )
    names = ("seen", "opened", "asked", "hired", "declined")
    return [
        {"entity": row[0], "surface": row[1]}
        | {name: int(value or 0) for name, value in zip(names, row[2:], strict=True)}
        for row in rows.all()
    ]
