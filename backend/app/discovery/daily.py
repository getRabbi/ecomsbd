"""Five matches a day (Marketplace V2, D9): a short list that stays the same all day.

Taken from the feed that already ranks: creators for a shop, deals for a creator. The list
is new at 09:00 Dhaka. Nobody comes back within :data:`AGAIN_DAYS` days while the feed has
others; once it has none left they may. Fewer than five is fine.

The lists live in the cache, a small key per workspace and day. If the cache is emptied the
day's list is made again from the feed, and the last week is forgotten: nothing else is lost.
What a person did with a pick (passed, saved, invited, took) comes from the interactions
the ordinary buttons write, so a second device shows the same.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator, Iterable
from dataclasses import asdict
from datetime import date, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import get_cache
from app.core.clock import DHAKA
from app.core.config import Settings
from app.core.logging import get_logger
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.discovery.models import DiscoveryInteraction, InteractionKind
from app.market.models import MarketPublicCreator

__all__ = ["AGAIN_DAYS", "PER_DAY", "creators_for", "deals_for", "marks", "match_day", "picks"]

log = get_logger(__name__)

PER_DAY = 5
AGAIN_DAYS = 7
NEW_AT_HOUR = 9
_KEEP_SECONDS = (AGAIN_DAYS + 2) * 86_400


def match_day(now: datetime) -> tuple[date, datetime]:
    """``(the day whose list shows now, when the next one starts)``."""
    local = now.astimezone(DHAKA)
    starts = local.replace(hour=NEW_AT_HOUR, minute=0, second=0, microsecond=0)
    if local < starts:
        starts -= timedelta(days=1)
    return starts.date(), (starts + timedelta(days=1)).astimezone(now.tzinfo)


def _key(viewer: uuid.UUID, day: date) -> str:
    return f"disc:daily:{viewer}:{day.isoformat()}"


async def picks(
    viewer: uuid.UUID, now: datetime, ranked: AsyncIterator[dict[str, Any]]
) -> tuple[list[dict[str, Any]], datetime]:
    """Today's list and when the next one starts. ``ranked`` (items with an ``id``, best
    first) is read only when the day has no list yet, and no further than needed."""
    day, next_at = match_day(now)
    cache = get_cache()
    keys = [_key(viewer, day - timedelta(days=n)) for n in range(AGAIN_DAYS + 1)]
    try:
        stored = await cache.get_many(keys)
    except Exception:
        log.warning("daily picks: the cache did not answer", exc_info=True)
        stored = [None] * len(keys)
    if stored[0]:
        return json.loads(stored[0]), next_at
    lately = {item["id"] for raw in stored[1:] if raw for item in json.loads(raw)}
    fresh: dict[str, dict[str, Any]] = {}
    again: dict[str, dict[str, Any]] = {}
    async for item in ranked:
        (again if item["id"] in lately else fresh).setdefault(item["id"], item)
        if len(fresh) == PER_DAY:
            break
    today = list((fresh or again).values())[:PER_DAY]
    if not today:
        return [], next_at
    try:
        raw = json.dumps(today, default=str)
        if not await cache.set_if_absent(keys[0], raw, ttl_seconds=_KEEP_SECONDS):
            # Two screens asked at once: the first list is the day's.
            raw = await cache.get(keys[0]) or raw
        return json.loads(raw), next_at
    except Exception:
        log.warning("daily picks: not kept", exc_info=True)
        return today, next_at


async def _with_page(db: AsyncSession, ids: Iterable[str | None]) -> set[str]:
    """Those of these creators that have a public page."""
    wanted = [uuid.UUID(i) for i in ids if i]
    if not wanted:
        return set()
    with allow_cross_tenant("daily picks: creators with a public page"):
        rows = await db.scalars(
            sa.select(CreatorProfile.tenant_id)
            .join(MarketPublicCreator, MarketPublicCreator.id == CreatorProfile.id)
            .where(CreatorProfile.tenant_id.in_(wanted))
        )
    return {str(i) for i in rows.all()}


async def creators_for(
    db: AsyncSession, settings: Settings, shop: uuid.UUID
) -> AsyncIterator[dict[str, Any]]:
    """The shop's "For you" feed, creator by creator: those with a public page now. One who
    closed it or is blocked is still in the feed, and would take one of the five places."""
    from app.discovery.seller_feed import SellerFeedService

    service, cursor = SellerFeedService(db, settings), None
    while True:
        page = await service.feed(shop, "for_you", cursor=cursor)
        public = await _with_page(db, [c.creator_tenant_id for c in page["cards"]])
        for card in page["cards"]:
            if card.creator_tenant_id in public:
                yield {**asdict(card), "id": card.creator_tenant_id, "request": page["request_id"]}
        cursor = page["next_cursor"]
        if cursor is None:
            return


async def deals_for(
    db: AsyncSession, settings: Settings, creator: uuid.UUID
) -> AsyncIterator[dict[str, Any]]:
    """The creator's "For you" feed, deal by deal; a test shop's only for a test creator."""
    from app.discovery.feed import FeedService
    from app.market.visibility import hidden_listing_ids

    hidden = {str(i) for i in await hidden_listing_ids(db, creator)}
    service, cursor = FeedService(db, settings), None
    while True:
        page = await service.feed(creator, "for_you", cursor=cursor)
        for entry in page.entries:
            if entry.item_kind in ("listing", "new_from_followed") and (
                entry.listing_id not in hidden
            ):
                yield {**asdict(entry), "id": entry.listing_id, "request": page.request_id}
        cursor = page.next_cursor
        if cursor is None:
            return


_UNDO = {
    InteractionKind.UNSAVE_CREATOR: InteractionKind.SAVE_CREATOR,
    InteractionKind.UNHIDE_CREATOR: InteractionKind.HIDE_CREATOR,
    InteractionKind.UNSAVE: InteractionKind.SAVE,
    InteractionKind.UNHIDE: InteractionKind.HIDE,
}
_MARK = {
    InteractionKind.SAVE_CREATOR: "saved",
    InteractionKind.HIDE_CREATOR: "passed",
    InteractionKind.INVITE_CREATOR: "invited",
    InteractionKind.SAVE: "saved",
    InteractionKind.HIDE: "passed",
    InteractionKind.TAKE: "taken",
    InteractionKind.APPLY: "applied",
}


async def marks(
    db: AsyncSession, viewer: uuid.UUID, ids: Iterable[str], *, creators: bool
) -> dict[str, set[str]]:
    """``{id: {"saved", "passed", "invited" | "taken", "applied"}}``: what this workspace
    did with these creators (or deals), undone things left out."""
    act = DiscoveryInteraction
    target = act.target_tenant_id if creators else act.listing_id
    wanted = [uuid.UUID(i) for i in ids]
    out: dict[str, set[str]] = {str(i): set() for i in wanted}
    if not wanted:
        return out
    rows = await db.execute(
        sa.select(act.kind, target)
        .where(
            act.tenant_id == viewer,
            target.in_(wanted),
            act.kind.in_([str(k) for k in (*_UNDO, *_MARK)]),
        )
        .order_by(act.occurred_at, act.id)
    )
    for kind, about in rows.tuples():
        kind = InteractionKind(kind)
        if kind in _UNDO:
            out[str(about)].discard(_MARK[_UNDO[kind]])
        else:
            out[str(about)].add(_MARK[kind])
    return out
