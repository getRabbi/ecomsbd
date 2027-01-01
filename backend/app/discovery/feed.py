"""Creator feeds (V5 spec §4.2, §4.9; WP-M5.3/M5.4).

``FeedService.feed(surface)``:

1. **Candidates** (≤ 400), each tagged with the generator that found it:
   following → co-take → embedding (IVF on the interest vector) → niche →
   trending → fresh.
2. **Filters**: live and approved (the public projection), in stock, valid
   dates, not overdue (demotion 0), ``min_level``, districts, capacity, not
   already contracted, not hidden, not a self-deal.
3. **Scoring** with the active ranker (Stage A, or Stage B's ACTIVE heads).
4. **Re-ranking**: MMR, caps, exploration slots with logged propensities.
5. **Serve**: ``model_version``, ``request_id``, per item ``position``,
   ``source`` and 1-2 reason chips; the served list goes to Redis for the
   rollup (positions, propensities, interleaving teams).
6. **Cache**: the top 100 per (viewer, surface) for ``DISCOVERY_FEED_CACHE_SECONDS``;
   cursor pagination over it; invalidated on take/hide/save/apply.

Trending, New and Following rank their own pools (§4.9); Similar and Search
reuse the filters and Stage A scores.
"""

from __future__ import annotations

import base64
import hashlib
import json
import random
import re
import time
import uuid
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import sqlalchemy as sa
import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import get_cache
from app.core.clock import business_date, utc_now
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode, ValidationError
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.discovery.events import store_served
from app.discovery.features import ViewerContext, item_from_record, listing_records, viewer_context
from app.discovery.index import PyIvfIndex, neighbours_of
from app.discovery.learned import team_draft
from app.discovery.models import NeighborKind
from app.discovery.ranker import Ranker, interleave_candidate, select_ranker
from app.discovery.rerank import rank_feed
from app.discovery.scoring import (
    STAGE_A_VERSION,
    Item,
    Scored,
    Viewer,
    reason_codes,
    score_items,
)

__all__ = [
    "FEED_SURFACES",
    "FeedEntry",
    "FeedPage",
    "FeedService",
    "chip_text",
    "invalidate_viewer",
]

log = get_logger(__name__)

FEED_SURFACES = ("for_you", "trending", "new", "following")
CACHE_SIZE = 100
PAGE_SIZE = 20
MAX_CANDIDATES = 400
SIMILAR_SIZE = 12
_SYNONYMS = Path(__file__).resolve().parent / "synonyms.yaml"


@dataclass(slots=True)
class FeedEntry:
    listing_id: str
    position: int
    source: str
    chips: list[str] = field(default_factory=list)
    explore: bool = False
    propensity: float = 1.0
    team: str | None = None
    #: Analytics M2: ``listing`` (a deal), ``new_from_followed``, ``shop`` (a carousel of
    #: ``entity_ids``) or ``paid_work`` (open briefs, or "Early access" while V6 is off).
    item_kind: str = "listing"
    entity_ids: list[str] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)


#: Analytics M2 blending (For You).
FOLLOWING_TOP10_MAX = 3
SHOP_EVERY = 8
PAID_EVERY = 6
SHOPS_PER_CAROUSEL = 6
NEW_FROM_FOLLOWED_DAYS = 14


def blend_feed(
    deals: Sequence[FeedEntry],
    shop_carousels: Sequence[FeedEntry],
    paid: Sequence[FeedEntry],
) -> list[FeedEntry]:
    """Each kind is ranked on its own, then placed by slot rules: at most 3 Following
    items in the top 10, one shop carousel per 8 items, at most one paid-work card per
    6 items. Deals keep their order; a Following item held back from the top 10 comes
    right after it."""
    from collections import deque

    queue = deque(deals)
    held: list[FeedEntry] = []
    shops = deque(shop_carousels)
    briefs = deque(paid)
    out: list[FeedEntry] = []
    following_top10 = 0
    last_paid = -PAID_EVERY
    while queue or held:
        position = len(out) + 1
        if position > 10 and held:
            queue.extendleft(reversed(held))
            held = []
        if position % SHOP_EVERY == 0 and shops:
            out.append(shops.popleft())
            continue
        if position % PAID_EVERY == 0 and briefs and position - last_paid >= PAID_EVERY:
            out.append(briefs.popleft())
            last_paid = position
            continue
        if not queue:
            # Nothing else to put between them: the rest of the Following items go now.
            out.extend(held)
            held = []
            continue
        entry = queue.popleft()
        if entry.source == "following" and position <= 10:
            if following_top10 >= FOLLOWING_TOP10_MAX:
                held.append(entry)
                continue
            following_top10 += 1
        out.append(entry)
    for position, entry in enumerate(out, start=1):
        entry.position = position
    return out


@dataclass(slots=True)
class FeedPage:
    request_id: str
    model_version: str
    surface: str
    entries: list[FeedEntry]
    next_cursor: str | None
    cached: bool = False
    saved: set[str] = field(default_factory=set)


def _cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode().rstrip("=")


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        value = int(base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode()))
    except ValueError:
        return 0
    return max(0, min(value, CACHE_SIZE))


def _key(viewer: uuid.UUID, surface: str) -> str:
    return f"disc:feed:{viewer}:{surface}"


async def invalidate_viewer(viewer: uuid.UUID) -> None:
    """Drop every cached surface of one creator (take, hide, save, apply)."""
    cache = get_cache()
    for surface in (*FEED_SURFACES, "similar"):
        try:
            await cache.delete(_key(viewer, surface))
        except Exception:
            return


# ------------------------------------------------------------------ chips ---

_CHIPS: dict[str, tuple[str, str]] = {
    "AUDIENCE_MATCH": ("Your audience: {cat}", "আপনার অডিয়েন্স: {cat_bn}"),
    "DELIVERED_80": ("Delivered rate 80%+", "ডেলিভারি রেট ৮০%+"),
    "NEW": ("New", "নতুন"),
    "HIGH_COMMISSION": ("High commission", "বেশি কমিশন"),
    "TRENDING": ("Trending", "ট্রেন্ডিং"),
    "SIMILAR_CREATORS": ("Creators like you took this", "আপনার মতো ক্রিয়েটররা নিয়েছেন"),
    "FOLLOWING": ("From a seller you follow", "আপনার ফলো করা সেলার"),
    "EXPLORE": ("Something new to try", "নতুন কিছু দেখুন"),
    "SIMILAR_DEAL": ("Similar to this deal", "এই ডিলের মতো"),
    "SEARCH_MATCH": ("Matches your search", "আপনার সার্চের সাথে মিলেছে"),
}


def chip_text(code: str, category: str | None = None) -> dict[str, str]:
    from app.market.taxonomy import get_taxonomy

    en, bn = _CHIPS.get(code, _CHIPS["EXPLORE"])
    found = get_taxonomy().get(category) if category else None
    return {
        "code": code,
        "en": en.format(cat=found.name_en if found else (category or ""), cat_bn=""),
        "bn": bn.format(cat=found.name_en if found else "", cat_bn=found.name_bn if found else ""),
    }


# --------------------------------------------------------------- service ---


class FeedService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    # ----------------------------------------------------------- candidates ---

    async def _public_ids(
        self,
        *,
        categories: Sequence[str] | None = None,
        since_days: int | None = None,
        sellers: Sequence[str] | None = None,
        limit: int = 150,
    ) -> list[str]:
        from app.market.models import MarketListing, MarketPublicListing

        stmt = sa.select(MarketPublicListing.id)
        if categories is not None:
            if not categories:
                return []
            stmt = stmt.where(MarketPublicListing.category.in_(list(categories)))
        if since_days is not None:
            stmt = stmt.where(
                MarketPublicListing.published_at >= utc_now() - timedelta(days=since_days)
            )
        if sellers is not None:
            if not sellers:
                return []
            with allow_cross_tenant("discovery: followed sellers' live listings"):
                ids = (
                    await self._db.scalars(
                        sa.select(MarketListing.id).where(
                            MarketListing.tenant_id.in_([uuid.UUID(s) for s in sellers])
                        )
                    )
                ).all()
            stmt = stmt.where(MarketPublicListing.id.in_(ids))
        rows = (
            await self._db.scalars(
                stmt.order_by(
                    MarketPublicListing.published_at.desc().nulls_last(), MarketPublicListing.id
                ).limit(limit)
            )
        ).all()
        return [str(row) for row in rows]

    async def _trending_ids(self, limit: int = 300) -> list[str]:
        cache = get_cache()
        try:
            raw = await cache.get("disc:trending")
            if raw:
                return list(json.loads(raw))[:limit]
        except Exception:
            log.debug("discovery cache skipped", exc_info=True)
        from app.discovery.models import DiscoveryEntityStats

        rows = (
            await self._db.execute(
                sa.select(DiscoveryEntityStats.entity_id, DiscoveryEntityStats.params).where(
                    DiscoveryEntityStats.entity_type == "LISTING"
                )
            )
        ).all()
        ranked = sorted(
            (
                (entity_id, float((params or {}).get("trending_z", 0.0)))
                for entity_id, params in rows
            ),
            key=lambda pair: pair[1],
            reverse=True,
        )
        ids = [entity_id for entity_id, z in ranked if z > 0][:limit]
        try:
            await cache.set("disc:trending", json.dumps(ids), ttl_seconds=3600)
        except Exception:
            log.debug("discovery cache skipped", exc_info=True)
        return ids

    async def candidates(self, context: ViewerContext) -> dict[str, str]:
        """``listing id → source`` for For You, at most 400 (§4.2 step 1)."""
        out: dict[str, str] = {}

        def add(ids: Sequence[str], source: str) -> None:
            for listing_id in ids:
                if len(out) >= MAX_CANDIDATES:
                    return
                out.setdefault(listing_id, source)

        add(
            await self._public_ids(sellers=sorted(context.following), limit=50)
            if context.following
            else [],
            "following",
        )
        if context.recent_takes:
            neighbours = await neighbours_of(
                self._db,
                NeighborKind.CO_TAKE,
                [uuid.UUID(t) for t in context.recent_takes],
                limit=10,
            )
            add([n for n, _score, _of in neighbours][:50], "co_take")
        if context.viewer.interest is not None:
            nearest = await PyIvfIndex().query(self._db, context.viewer.interest, limit=150)
            add([listing for listing, _ in nearest], "embedding")
        add(await self._public_ids(categories=list(context.viewer.niches), limit=150), "niche")
        add((await self._trending_ids())[:50], "trending")
        add(await self._public_ids(since_days=7, limit=100), "fresh")
        return out

    # -------------------------------------------------------------- filters ---

    @staticmethod
    def _blocked(context: ViewerContext, item: Item) -> str | None:
        """The rule that keeps this deal from this creator; None = they can take it."""
        if item.demotion <= 0:
            return "UNAVAILABLE"
        if item.id in context.contracted:
            return "TAKEN"
        if item.id in context.hidden:
            return "HIDDEN"
        if item.seller_id in context.self_sellers:
            return "OWN"
        if context.viewer.level < item.min_level:
            return "LEVEL"
        if item.districts and not set(item.districts) & set(context.viewer.districts):
            return "AREA"
        return "FULL" if item.capacity and item.active_contracts >= item.capacity else None

    async def why_empty(
        self, tenant_id: uuid.UUID, surface: str, *, unseen: Collection[uuid.UUID]
    ) -> str:
        """Why this feed has no deal, as one code the apps have words for.

        ``NOT_FOLLOWING``, ``NO_DEALS`` (none is live here; ``unseen`` are the ones this
        viewer must not know of), the rule that keeps most of them away (:meth:`_blocked`),
        ``SETUP`` (they have not said their topics or places) or ``NO_MATCH``."""
        context = await viewer_context(self._db, tenant_id)
        following = surface == "following"
        if following and not context.following:
            return "NOT_FOLLOWING"
        live = await self._public_ids(
            sellers=sorted(context.following) if following else None,
            since_days=7 if surface == "new" else None,
            limit=300,
        )
        ids = [i for i in map(uuid.UUID, live) if i not in unseen]
        records = await listing_records(self._db, self._settings, ids)
        now = utc_now()
        why = Counter(
            self._blocked(context, item_from_record(r, now=now)) for r in records.values()
        )
        if not why:
            return "NO_DEALS"
        if why[None]:
            return "NO_MATCH" if context.viewer.niches else "SETUP"
        code = why.most_common(1)[0][0] or "NO_DEALS"
        return "SETUP" if code == "AREA" and not context.viewer.districts else code

    async def items(self, context: ViewerContext, listing_ids: Sequence[str]) -> list[Item]:
        ids = [uuid.UUID(i) for i in dict.fromkeys(listing_ids)]
        records = await listing_records(self._db, self._settings, ids)
        now = utc_now()
        items = [item_from_record(records[str(i)], now=now) for i in ids if str(i) in records]
        return [item for item in items if self._blocked(context, item) is None]

    # -------------------------------------------------------------- ranking ---

    @staticmethod
    def _context(surface: str, platform: str | None) -> dict[str, Any]:
        local = utc_now() + timedelta(hours=6)
        return {
            "surface": surface,
            "hour": local.hour,
            "weekday": business_date().weekday(),
            "platform": platform or "web",
        }

    def _chips(self, context: ViewerContext, ranked: Sequence[Scored]) -> None:
        commissions = sorted(s.item.per_delivered_paisa for s in ranked)
        high = commissions[int(len(commissions) * 0.75)] if commissions else 0
        for entry in ranked:
            entry.chips = reason_codes(context.viewer, entry, high_commission_paisa=high)

    async def _rank_for_you(
        self, context: ViewerContext, platform: str | None
    ) -> tuple[str, list[FeedEntry], list[str]]:
        """Version, entries and the INTERLEAVE head versions that took part (if any)."""
        sources = await self.candidates(context)
        items = await self.items(context, list(sources))
        ranker: Ranker = await select_ranker(self._db)
        ctx = self._context("for_you", platform)
        rng = random.Random()  # noqa: S311 - exploration, not security
        ranked = self._ranked(context, items, sources, ranker, ctx, rng)
        challenger = await interleave_candidate(self._db, context.tenant_id, ranker)
        if challenger is None:
            return (
                ranker.version,
                await self._blend(context, [self._entry(s) for s in ranked], ranked),
                [],
            )
        other = self._ranked(context, items, sources, challenger, ctx, rng)
        merged, team = team_draft(
            [s.item.id for s in ranked], [s.item.id for s in other], CACHE_SIZE, rng
        )
        by_id = {s.item.id: s for s in (*other, *ranked)}
        entries = []
        for position, listing_id in enumerate(merged, start=1):
            entry = self._entry(by_id[listing_id])
            entry.position = position
            entry.team = "control" if team[listing_id] == "A" else "candidate"
            entries.append(entry)
        interleaved = [
            model.version
            for model, _head in getattr(challenger, "heads", {}).values()
            if model.status == "INTERLEAVE"
        ]
        entries = await self._blend(context, entries, [*ranked, *other])
        return f"il:{challenger.version}"[:40], entries, interleaved

    async def _blend(
        self, context: ViewerContext, entries: list[FeedEntry], scored: Sequence[Scored]
    ) -> list[FeedEntry]:
        """Analytics M2: mark new-from-followed deals, add the shop carousels and the paid
        work, then place them by the slot rules (:func:`blend_feed`)."""
        age = {s.item.id: s.item.age_days for s in scored}
        for entry in entries:
            if (
                entry.source == "following"
                and age.get(entry.listing_id, 999.0) <= NEW_FROM_FOLLOWED_DAYS
            ):
                entry.item_kind = "new_from_followed"
        try:
            shops = await self._shop_carousels(context, scored)
            paid = await self._paid_work(context)
        except Exception:  # pragma: no cover - extras never break the deals
            log.warning("discovery feed extras skipped", exc_info=True)
            shops, paid = [], []
        return blend_feed(entries, shops, paid)

    async def _shop_carousels(
        self, context: ViewerContext, scored: Sequence[Scored]
    ) -> list[FeedEntry]:
        """Shops you may like: mean of a shop's top-3 live-listing scores for this creator
        × its trust (0.8 + 0.2 × delivered lower bound, 0.9 unknown), shops already
        followed (and the creator's own) left out."""
        from app.discovery.models import DiscoveryEntityStats

        per_shop: dict[str, list[float]] = {}
        for s in scored:
            seller = s.item.seller_id
            if not seller or seller in context.following or seller in context.self_sellers:
                continue
            per_shop.setdefault(seller, []).append(s.score)
        if not per_shop:
            return []
        trust_rows = (
            await self._db.execute(
                sa.select(DiscoveryEntityStats.entity_id, DiscoveryEntityStats.params).where(
                    DiscoveryEntityStats.entity_type == "SELLER",
                    DiscoveryEntityStats.entity_id.in_(list(per_shop)),
                )
            )
        ).all()
        trust = {
            str(entity_id): 0.8 + 0.2 * float((params or {}).get("delivered_lb") or 0.5)
            for entity_id, params in trust_rows
        }
        ranked = sorted(
            per_shop,
            key=lambda shop: (
                (sum(sorted(per_shop[shop], reverse=True)[:3]) / min(3, len(per_shop[shop])))
                * trust.get(shop, 0.9)
            ),
            reverse=True,
        )
        return [
            FeedEntry(
                listing_id=f"shops:{i}",
                position=0,
                source="shops",
                item_kind="shop",
                entity_ids=ranked[i : i + SHOPS_PER_CAROUSEL],
            )
            for i in range(0, min(len(ranked), 4 * SHOPS_PER_CAROUSEL), SHOPS_PER_CAROUSEL)
        ]

    async def _paid_work(self, context: ViewerContext) -> list[FeedEntry]:
        """Open briefs matched to the creator while campaigns are OPEN for them; else one
        "Early access" card whose button records interest only (it never errors)."""
        from app.network.features import network_features
        from app.tenants.models import Tenant

        status = await self._db.scalar(
            sa.select(Tenant.network_status).where(Tenant.id == context.tenant_id)
        )
        features = await network_features(
            self._db, tenant_id=context.tenant_id, kind="CREATOR", network_status=str(status)
        )
        if features.get("campaigns") == "OPEN":
            from app.discovery.hire.match import opportunities

            openings = await opportunities(self._db, self._settings, context.tenant_id, limit=12)
            return [
                FeedEntry(
                    listing_id=f"paid:{opening.campaign.id}",
                    position=0,
                    source="paid_work",
                    item_kind="paid_work",
                    entity_ids=[str(opening.campaign.id)],
                    params={"state": "OPEN", "chips": list(chips)},
                )
                for opening, chips in openings
                if not opening.answered and not opening.reasons
            ]
        return [
            FeedEntry(
                listing_id="paid:early",
                position=0,
                source="paid_work",
                item_kind="paid_work",
                params={"state": "EARLY_ACCESS"},
            )
        ]

    def _ranked(
        self,
        context: ViewerContext,
        items: Sequence[Item],
        sources: dict[str, str],
        ranker: Ranker,
        ctx: dict[str, Any],
        rng: random.Random,
    ) -> list[Scored]:
        scored = score_items(context.viewer, items, predict=ranker.predictor(ctx))
        for entry in scored:
            entry.source = sources.get(entry.item.id, "niche")
        ranked = rank_feed(
            context.viewer,
            scored,
            k=CACHE_SIZE,
            rng=rng,
            min_impressions=self._settings.market_new_listing_min_impressions,
        )
        self._chips(context, ranked)
        return ranked

    @staticmethod
    def _entry(scored: Scored) -> FeedEntry:
        return FeedEntry(
            listing_id=scored.item.id,
            position=scored.position,
            source=scored.source,
            chips=list(scored.chips),
            explore=scored.explore,
            propensity=scored.propensity,
        )

    async def _rank_pool(
        self,
        context: ViewerContext,
        ids: Sequence[str],
        source: str,
        *,
        order: str,
        platform: str | None,
    ) -> list[FeedEntry]:
        items = await self.items(context, ids)
        scored = score_items(context.viewer, items)
        for entry in scored:
            entry.source = source
        if order == "trending":
            rank = {listing_id: i for i, listing_id in enumerate(ids)}
            scored.sort(key=lambda s: (rank.get(s.item.id, 10**6), -s.score))
        elif order == "newest":
            scored.sort(key=lambda s: (round(s.item.age_days), -s.score))
        else:
            scored.sort(key=lambda s: s.score, reverse=True)
        scored = scored[:CACHE_SIZE]
        for position, entry in enumerate(scored, start=1):
            entry.position = position
        self._chips(context, scored)
        return [self._entry(s) for s in scored]

    # ----------------------------------------------------------------- feed ---

    async def feed(
        self,
        tenant_id: uuid.UUID,
        surface: str,
        *,
        cursor: str | None = None,
        platform: str | None = None,
    ) -> FeedPage:
        if surface not in FEED_SURFACES:
            raise ValidationError(
                "Unknown feed",
                details={"field": "surface", "reason": "unknown"},
                message_bn="অজানা ফিড",
            )
        offset = _offset(cursor)
        cache = get_cache()
        key = _key(tenant_id, surface)
        try:
            raw = await cache.get(key) if self._settings.discovery_feed_cache_seconds else None
        except Exception:
            raw = None
        if raw:
            stored = json.loads(raw)
            entries = [FeedEntry(**entry) for entry in stored["entries"]]
            context_saved: set[str] = set(stored.get("saved") or [])
            return self._page(
                stored["request_id"],
                stored["model_version"],
                surface,
                entries,
                offset,
                cached=True,
                saved=context_saved,
            )
        started = time.monotonic()
        context = await viewer_context(self._db, tenant_id)
        version = STAGE_A_VERSION
        interleaved: list[str] = []
        try:
            if surface == "for_you":
                version, entries, interleaved = await self._rank_for_you(context, platform)
            elif surface == "trending":
                entries = await self._rank_pool(
                    context,
                    await self._trending_ids(),
                    "trending",
                    order="trending",
                    platform=platform,
                )
                version = f"{STAGE_A_VERSION}:trending"
            elif surface == "new":
                entries = await self._rank_pool(
                    context,
                    await self._public_ids(since_days=7, limit=300),
                    "fresh",
                    order="score",
                    platform=platform,
                )
            else:
                entries = await self._rank_pool(
                    context,
                    await self._public_ids(sellers=sorted(context.following), limit=300)
                    if context.following
                    else [],
                    "following",
                    order="newest",
                    platform=platform,
                )
        except AppError:
            raise
        except Exception as exc:  # pragma: no cover - surfaced as a retryable 503
            log.error("discovery feed failed", exc_info=True)
            raise AppError(code=ErrorCode.DISCOVERY_UNAVAILABLE) from exc
        request_id = uuid.uuid4().hex
        await store_served(
            request_id,
            {
                "mv": version,
                "viewer": str(tenant_id),
                "surface": surface,
                "il": interleaved,
                "items": {
                    e.listing_id: [e.position, round(e.propensity * 1_000_000), e.source, e.team]
                    for e in entries
                },
            },
        )
        if self._settings.discovery_feed_cache_seconds:
            try:
                await cache.set(
                    key,
                    json.dumps(
                        {
                            "request_id": request_id,
                            "model_version": version,
                            "entries": [asdict(e) for e in entries],
                            "saved": sorted(context.saved),
                        }
                    ),
                    ttl_seconds=self._settings.discovery_feed_cache_seconds,
                )
            except Exception:
                log.debug("discovery cache write skipped", exc_info=True)
        log.info(
            "discovery feed built",
            extra={
                "surface": surface,
                "items": len(entries),
                "ms": round((time.monotonic() - started) * 1000),
                "model_version": version,
            },
        )
        return self._page(request_id, version, surface, entries, offset, saved=context.saved)

    @staticmethod
    def _page(
        request_id: str,
        version: str,
        surface: str,
        entries: list[FeedEntry],
        offset: int,
        *,
        cached: bool = False,
        saved: set[str] | None = None,
    ) -> FeedPage:
        page = entries[offset : offset + PAGE_SIZE]
        nxt = offset + PAGE_SIZE
        return FeedPage(
            request_id=request_id,
            model_version=version,
            surface=surface,
            entries=page,
            next_cursor=_cursor(nxt) if nxt < len(entries) else None,
            cached=cached,
            saved=saved or set(),
        )

    # -------------------------------------------------------------- similar ---

    async def similar(self, tenant_id: uuid.UUID | None, listing_id: uuid.UUID) -> FeedPage:
        """§4.9 Similar deals: co-take ∪ sketch neighbours, filtered, Stage A order."""
        co_take = await neighbours_of(self._db, NeighborKind.CO_TAKE, [listing_id], limit=20)
        sketch = await neighbours_of(self._db, NeighborKind.SKETCH, [listing_id], limit=20)
        strength: dict[str, float] = {}
        source: dict[str, str] = {}
        for kind, rows in (("co_take", co_take), ("similar", sketch)):
            for neighbour, score, _of in rows:
                if neighbour == str(listing_id):
                    continue
                if score > strength.get(neighbour, -1.0):
                    strength[neighbour] = score
                source.setdefault(neighbour, kind)
        if not strength:
            # No neighbours yet (new deal, no embeddings): the same category.
            from app.market.models import MarketPublicListing

            category = await self._db.scalar(
                sa.select(MarketPublicListing.category).where(MarketPublicListing.id == listing_id)
            )
            for other in await self._public_ids(
                categories=[category] if category else [], limit=40
            ):
                if other != str(listing_id):
                    strength[other] = 0.0
                    source[other] = "similar"
        if tenant_id is not None:
            context = await viewer_context(self._db, tenant_id)
        else:
            context = ViewerContext(viewer=Viewer(id="anonymous"), tenant_id=uuid.UUID(int=0))
        items = await self.items(context, list(strength))
        scored = score_items(context.viewer, items)
        scored.sort(key=lambda s: (strength.get(s.item.id, 0.0), s.score), reverse=True)
        entries = []
        for position, entry in enumerate(scored[:SIMILAR_SIZE], start=1):
            entry.position = position
            entries.append(
                FeedEntry(
                    listing_id=entry.item.id,
                    position=position,
                    source=source.get(entry.item.id, "similar"),
                    chips=["SIMILAR_DEAL"],
                )
            )
        return FeedPage(
            request_id=uuid.uuid4().hex,
            model_version=f"{STAGE_A_VERSION}:similar",
            surface="similar",
            entries=entries,
            next_cursor=None,
            saved=context.saved,
        )

    # --------------------------------------------------------------- search ---

    async def search(
        self, tenant_id: uuid.UUID, query: str, *, cursor: str | None = None
    ) -> FeedPage:
        """Keyword (normalised bn/en + Banglish synonyms) ∪ semantic, re-ranked by Score."""
        terms = expand_query(query)
        if not terms:
            raise ValidationError(
                "Type something to search",
                details={"field": "q", "reason": "empty"},
                message_bn="খোঁজার জন্য কিছু লিখুন",
            )
        from app.market.models import MarketPublicListing

        clauses = [MarketPublicListing.search_text.contains(term) for term in terms[:24]]
        keyword = [
            str(row)
            for row in (
                await self._db.scalars(
                    sa.select(MarketPublicListing.id).where(sa.or_(*clauses)).limit(200)
                )
            ).all()
        ]
        semantic = await self._semantic(query)
        sources = dict.fromkeys(keyword, "search")
        for listing_id in semantic:
            sources.setdefault(listing_id, "semantic")
        context = await viewer_context(self._db, tenant_id)
        items = await self.items(context, list(sources))
        scored = score_items(context.viewer, items)
        keyword_set = set(keyword)
        scored.sort(key=lambda s: (s.item.id in keyword_set, s.score), reverse=True)
        entries = [
            FeedEntry(
                listing_id=s.item.id,
                position=i,
                source=sources.get(s.item.id, "search"),
                chips=["SEARCH_MATCH"],
            )
            for i, s in enumerate(scored[:CACHE_SIZE], start=1)
        ]
        offset = _offset(cursor)
        return self._page(
            uuid.uuid4().hex,
            f"{STAGE_A_VERSION}:search",
            "search",
            entries,
            offset,
            saved=context.saved,
        )

    async def _semantic(self, query: str) -> list[str]:
        from app.common.feature_flags import FeatureFlagService, FlagKey
        from app.discovery.embeddings import (
            EmbeddingUnavailableError,
            build_embedding_client,
            estimate_tokens,
        )
        from app.discovery.vectors import pack_f16, sketch_of, unpack_f16

        if not await FeatureFlagService(self._db).is_enabled(FlagKey.MARKET_EMBEDDINGS_ENABLED):
            return []
        normalised = " ".join(query.casefold().split())
        key = f"disc:q:{hashlib.sha256(normalised.encode()).hexdigest()[:32]}"
        cache = get_cache()
        sketch = None
        try:
            raw = await cache.get(key)
            if raw:
                sketch = unpack_f16(base64.b64decode(raw))
        except Exception:
            sketch = None
        if sketch is None:
            client = build_embedding_client(self._settings)
            if client is None:
                return []
            from app.discovery.embeddings import _reserve

            if not await _reserve(self._settings, estimate_tokens(normalised), business_date()):
                return []
            try:
                vector = (await client.embed([normalised]))[0]
            except EmbeddingUnavailableError:
                return []
            sketch = sketch_of(vector)
            try:
                await cache.set(
                    key, base64.b64encode(pack_f16(sketch)).decode(), ttl_seconds=7 * 86_400
                )
            except Exception:
                log.debug("discovery cache write skipped", exc_info=True)
        return [listing for listing, _ in await PyIvfIndex().query(self._db, sketch, limit=100)]


@lru_cache(maxsize=1)
def _synonym_groups() -> tuple[tuple[str, ...], ...]:
    from app.market.taxonomy import fold, get_taxonomy

    raw = yaml.safe_load(_SYNONYMS.read_text(encoding="utf-8"))
    groups = [tuple(fold(str(word)) for word in group) for group in raw.get("groups") or []]
    for category in get_taxonomy().listable():
        groups.append(
            tuple(
                fold(word)
                for word in (category.slug.replace("-", " "), category.name_en, category.name_bn)
            )
        )
    return tuple(groups)


def expand_query(query: str) -> list[str]:
    """Folded query words and phrases plus every synonym in their groups."""
    from app.market.taxonomy import fold

    text = fold(query)[:120]
    if not text:
        return []
    words = [w for w in re.split(r"[\s,;/]+", text) if len(w) >= 2]
    terms: list[str] = [text, *words]
    for group in _synonym_groups():
        if any(word == text or word in words or (" " in word and word in text) for word in group):
            terms.extend(group)
    return list(dict.fromkeys(t for t in terms if t))
