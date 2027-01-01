"""The seller feed (Analytics M3-M8): creators matched to what a shop sells, as a feed.

Built from :mod:`app.discovery.recommend` (not a second engine):

1. **Candidates** (≤ 400), across the seller's live listings: niche match ∪ the nearest
   sketches to each listing and to the SHOP sketch ∪ the best delivered record ∪
   lookalikes of the seller's top 2 creators ∪ followed creators ∪ creators onboarded
   in the last 14 days.
2. **Filters**: verified (R3), onboarded, not self, not hidden by this seller (90 days),
   not already on the listing the card invites to, a test creator only for a test shop.
3. **Score** = max over listings of ``R(u|l)``; that listing is the card's "Invite to".
   A shop with no listing is matched by its SHOP sketch and category. A creator shown
   to many shops today is damped (``G_load`` across sellers); creators like one this
   seller hid are demoted.
4. **Re-rank**: MMR across niches, then exploration slots for new creators (Thompson
   sampling with a logged propensity, like :mod:`app.discovery.rerank`).
5. **Cards** from real data only: best match, a post that sold (≥ 5 delivered within
   7 days of the creator's own post; the other shop is never named), like your best
   creator, new on ecomsbd, following activity; one category benchmark per 10 cards
   (only with ≥ 5 shops behind it, none named). Every card has 1-3 reason chips and
   2-3 "Why this?" reasons from real features.
6. **Cache**: the top 100 per (seller, surface); cursor pages of 20.

What is the same for every shop (:class:`Crowd`) is kept ready by the process; what is the
shop's own is read in two round trips. Read one by one it was some twenty, four seconds.

Stage A serves until a seller head (``invite``, ``s_sales``) is ACTIVE and
``market_learned_ranker_enabled`` is on (:func:`seller_heads`).
"""

from __future__ import annotations

import asyncio
import base64
import json
import math
import random
import time
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import get_cache
from app.core.clock import business_date, utc_now
from app.core.config import Settings, get_settings
from app.core.errors import ValidationError
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.discovery.events import store_served
from app.discovery.models import (
    DiscoveryEmbedding,
    DiscoveryInteraction,
    DiscoveryItemDaily,
    DiscoverySample,
    EmbeddingEntity,
    InteractionKind,
)
from app.discovery.recommend import (
    CreatorPick,
    _creator_records,
    _creators,
    _open_invites,
    _sketches,
    best_creators,
    mmr_creators,
    score_creator,
)
from app.discovery.rerank import beta_draw
from app.discovery.scoring import STAGE_A_VERSION, Item
from app.discovery.vectors import fallback_sketch, mean, unit_cosine, unpack_f16

__all__ = [
    "SELLER_FEED_SURFACES",
    "SellerCard",
    "SellerFeedService",
    "blend_benchmarks",
    "explore_slots",
    "invalidate_seller",
    "seller_samples",
    "start_crowd_keeper",
]

log = get_logger(__name__)

SELLER_FEED_SURFACES = ("for_you", "following", "new", "saved", "home")
EVENT_SURFACE = {s: f"seller_{s}" for s in SELLER_FEED_SURFACES}
CACHE_SIZE = 100
PAGE_SIZE = 20
HOME_SIZE = 3
MAX_CANDIDATES = 400
NEAREST_PER_SOURCE = 100
NEW_DAYS = 14
HIDE_DAYS = 90
#: Creators like one this seller hid (sketch cosine ≥ 0.9) score half.
SIMILAR_HIDDEN_COSINE = 0.9
SIMILAR_HIDDEN_DEMOTE = 0.5
#: Fairness: shown in the top 20 of more sellers than this today → damped.
DAILY_SHOWN_CAP = 150
#: The crowd is read again this often, and used until it is this old.
CROWD_SECONDS = 240.0
CROWD_KEPT_SECONDS = 900.0
EXPLORE_POSITIONS = (4, 9, 14, 19)
PROPENSITY_DRAWS = 8
POST_SOLD_MIN = 5
POST_SOLD_DAYS = 7
BENCHMARK_EVERY = 10
BENCHMARK_MIN_SHOPS = 5
FOLLOW_ACTIVITY_DAYS = 14
SELLER_FEED_VERSION = f"{STAGE_A_VERSION}:sf"

KINDS = ("FOLLOWING", "POST_SOLD", "LOOKALIKE", "NEW", "BEST_MATCH")


@dataclass(slots=True)
class SellerCard:
    kind: str
    creator_tenant_id: str | None = None
    position: int = 0
    score: float = 0.0
    listing_id: str | None = None
    chips: list[str] = field(default_factory=list)
    reasons: list[dict[str, Any]] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)
    source: str = "match"
    explore: bool = False
    propensity: float = 1.0


def _cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode().rstrip("=")


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        value = int(base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode()))
    except ValueError:
        return 0
    return max(0, min(value, CACHE_SIZE + CACHE_SIZE // BENCHMARK_EVERY))


def _key(seller: uuid.UUID, surface: str) -> str:
    return f"disc:sfeed:{seller}:{surface}"


async def invalidate_seller(seller: uuid.UUID) -> None:
    cache = get_cache()
    for surface in SELLER_FEED_SURFACES:
        try:
            await cache.delete(_key(seller, surface))
        except Exception:
            return


# ------------------------------------------------------------- pure parts ---


def explore_slots(
    ranked: list[SellerCard],
    arms: dict[str, tuple[float, float]],
    rng: random.Random,
    positions: Sequence[int] = EXPLORE_POSITIONS,
) -> list[SellerCard]:
    """Put new creators into the exploration slots by Thompson sampling on their seller-
    feed open rate (Beta(1 + opens, 1 + impressions − opens)). Each pick logs its
    propensity: the share of ``PROPENSITY_DRAWS`` independent draws it would win."""
    out = list(ranked)
    by_id = {c.creator_tenant_id: c for c in out}
    pool = {cid: ab for cid, ab in arms.items() if cid in by_id}
    for position in positions:
        if not pool or position > len(out):
            break

        def winner() -> str:
            return max(pool, key=lambda cid: beta_draw(rng, *pool[cid]))

        picked = winner()
        wins = sum(1 for _ in range(PROPENSITY_DRAWS) if winner() == picked)
        card = by_id[picked]
        out.remove(card)
        card.explore = True
        card.propensity = max(wins, 1) / PROPENSITY_DRAWS
        out.insert(position - 1, card)
        pool.pop(picked)
    for index, card in enumerate(out, start=1):
        card.position = index
    return out


def blend_benchmarks(cards: list[SellerCard], benchmark: SellerCard | None) -> list[SellerCard]:
    """One benchmark card after every ``BENCHMARK_EVERY`` creator cards."""
    if benchmark is None:
        return cards
    out: list[SellerCard] = []
    for index, card in enumerate(cards, start=1):
        out.append(card)
        if index % BENCHMARK_EVERY == 0:
            out.append(SellerCard(kind="BENCHMARK", params=dict(benchmark.params)))
    return out


def card_kind(*, following_activity: bool, post_sold: bool, lookalike: bool, new: bool) -> str:
    if following_activity:
        return "FOLLOWING"
    if post_sold:
        return "POST_SOLD"
    if lookalike:
        return "LOOKALIKE"
    if new:
        return "NEW"
    return "BEST_MATCH"


def percentile_rank(value: float, population: Sequence[float]) -> int | None:
    """Top N % (1 = the best) of ``value`` among ``population``; ``None`` when empty."""
    if not population:
        return None
    better = sum(1 for v in population if v > value)
    return max(1, math.ceil((better + 1) * 100 / len(population)))


# ------------------------------------------------------------------- crowd ---


@dataclass(frozen=True, slots=True)
class Crowd:
    """What the ranking reads about creators, the same for every shop. Read only: copy a
    pick before changing it."""

    #: Onboarded creators of verified (R3) workspaces, with their sketch.
    creators: tuple[CreatorPick, ...]
    #: Of those, the test workspaces: only a test shop sees them.
    test: frozenset[str]
    #: Joined in the last :data:`NEW_DAYS` days, and how their cards did (Beta counts).
    new: dict[str, datetime]
    arms: dict[str, tuple[float, float]]
    records: dict[str, dict[str, float]]
    open_invites: dict[str, int]
    sold: dict[str, dict[str, Any]]
    activity: dict[str, dict[str, Any]]
    #: (category, shop, commission per delivered order) of every live deal of a real shop.
    rates: tuple[tuple[str, uuid.UUID, int], ...]


_CROWD: tuple[float, Crowd] | None = None


async def crowd(db: AsyncSession, settings: Settings, *, renew: bool = False) -> Crowd:
    """Kept by the process, which reads it again in the background (:func:`_keep_crowd`), so
    no request waits for it. Who may still be shown is checked on every read of the cards
    (``creator_cards``). Off in tests."""
    global _CROWD
    keep = get_settings().read_cache_ttl > 0
    now = time.monotonic()
    if keep and not renew and _CROWD is not None and now - _CROWD[0] < CROWD_KEPT_SECONDS:
        return _CROWD[1]
    found = await SellerFeedService(db, settings).read_crowd()
    if keep:
        _CROWD = (now, found)
    return found


async def _keep_crowd(settings: Settings) -> None:
    from app.creator_profiles import explore
    from app.db.session import system_session
    from app.discovery.hire.match import explore_signals
    from app.market.today import renew_about_creators

    while True:
        try:
            async with system_session("creator lists: what is the same for every shop") as db:
                await crowd(db, settings, renew=True)
                for exclude_test in (True, False):
                    rows = await explore.load(db, exclude_test=exclude_test)
                    await explore_signals(db, rows, renew=True)
                await renew_about_creators(db, settings)
        except Exception:  # the next request reads it itself
            log.warning("the creator lists were not renewed", exc_info=True)
        await asyncio.sleep(CROWD_SECONDS)


def start_crowd_keeper(settings: Settings) -> asyncio.Task[None]:
    return asyncio.get_running_loop().create_task(_keep_crowd(settings), name="crowd-keeper")


# ----------------------------------------------------------------- service ---


@dataclass
class _Seller:
    tenant_id: uuid.UUID
    is_test: bool
    category: str | None
    listings: list[Item]
    listing_titles: dict[str, str]
    shop_item: Item
    hidden: set[str]
    saved: list[str]
    following: set[str]
    follows_me: set[str]
    own: set[str]
    on_listing: dict[str, set[str]]
    top: list[str]
    districts: list[str]


class SellerFeedService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    # --------------------------------------------------------------- context ---

    async def _context(self, seller: uuid.UUID) -> _Seller:
        """The shop's own side of the match, in two round trips (its listings' records come
        from the cache)."""
        from app.discovery.features import item_from_record, listing_records
        from app.market.models import ListingStatus, MarketListing, SellerMarketSettings
        from app.tenants.models import Tenant

        db = self._db
        with allow_cross_tenant("seller feed: the shop, its sketch and its live listings"):
            shop = (
                await db.execute(
                    sa.select(
                        Tenant.is_test,
                        SellerMarketSettings.shop_category,
                        DiscoveryEmbedding.sketch,
                        MarketListing.id,
                        MarketListing.category,
                        MarketListing.title_en,
                    )
                    .select_from(Tenant)
                    .outerjoin(SellerMarketSettings, SellerMarketSettings.tenant_id == Tenant.id)
                    .outerjoin(
                        DiscoveryEmbedding,
                        sa.and_(
                            DiscoveryEmbedding.entity_type == str(EmbeddingEntity.SHOP),
                            DiscoveryEmbedding.entity_id == str(seller),
                        ),
                    )
                    .outerjoin(
                        MarketListing,
                        sa.and_(
                            MarketListing.tenant_id == Tenant.id,
                            MarketListing.status == ListingStatus.ACTIVE.value,
                        ),
                    )
                    .where(Tenant.id == seller)
                )
            ).all()
        is_test, shop_category, shop_raw = tuple(shop[0])[:3] if shop else (False, None, None)
        rows = [r for r in shop if r.id is not None]
        records = await listing_records(db, self._settings, [r.id for r in rows]) if rows else {}
        listings: list[Item] = []
        for r in rows:
            record = records.get(str(r.id))
            listings.append(
                item_from_record(record)
                if record is not None
                else Item(id=str(r.id), seller_id=str(seller), category=r.category)
            )
        category = shop_category or (rows[0].category if rows else None)
        shop_sketch = (
            unpack_f16(shop_raw)
            if shop_raw
            else mean([li.sketch for li in listings if li.sketch is not None])
        )
        if shop_sketch is None:
            shop_sketch = fallback_sketch(category or "shop")
        shop_item = Item(id=f"shop:{seller}", seller_id=str(seller), category=category or "")
        shop_item.sketch = shop_sketch
        facts = await self._facts(seller)
        since = utc_now() - timedelta(days=HIDE_DAYS)
        hidden: set[str] = set()
        saved: dict[str, datetime] = {}
        for f in sorted(facts["act"], key=lambda f: f.at):
            key = str(f.who)
            if f.word == InteractionKind.HIDE_CREATOR and _aware(f.at) >= since:
                hidden.add(key)
            elif f.word == InteractionKind.UNHIDE_CREATOR:
                hidden.discard(key)
            elif f.word == InteractionKind.SAVE_CREATOR:
                saved[key] = f.at
            elif f.word == InteractionKind.UNSAVE_CREATOR:
                saved.pop(key, None)
        own = {str(f.who) for f in facts["own"]}
        on_listing: dict[str, set[str]] = {li.id: set() for li in listings}
        for f in facts["on"]:
            on_listing.setdefault(str(f.listing), set()).add(str(f.who))
        best = sorted(facts["top"], key=lambda f: -f.n) or facts["best"]
        districts = [d for li in listings for d in (li.districts or [])] or [
            f.word for f in sorted(facts["district"], key=lambda f: -f.n)
        ]
        return _Seller(
            tenant_id=seller,
            is_test=bool(is_test),
            category=category,
            listings=listings,
            listing_titles={str(r.id): r.title_en for r in rows},
            shop_item=shop_item,
            hidden=hidden,
            saved=[k for k, _ in sorted(saved.items(), key=lambda kv: kv[1], reverse=True)],
            following={str(f.who) for f in facts["following"]},
            follows_me={str(f.who) for f in facts["follower"]},
            own=own,
            on_listing=on_listing,
            top=[str(f.who) for f in best],
            districts=list(dict.fromkeys(districts)),
        )

    async def _facts(self, seller: uuid.UUID) -> dict[str, list[Any]]:
        """Rows ``(tag, word, listing, who, at, n)`` by tag, all lists in one round trip:
        what the shop did with creators, who follows whom, its owners' own creator
        workspaces, who is on or invited to a live listing, its best creators and where
        its buyers live."""
        from app.attribution.models import AttributionStatus, MarketOrderAttribution
        from app.commissions.models import CommissionState, MarketCommission
        from app.creators.models import MarketFollow
        from app.market.deal_models import (
            ContractStatus,
            InviteState,
            MarketContract,
            MarketInvite,
        )
        from app.market.models import ListingStatus, MarketListing
        from app.tenants.models import TenantRole, TenantUser

        act = DiscoveryInteraction
        nothing = {
            "word": sa.cast(sa.null(), sa.String(64)),
            "listing": sa.cast(sa.null(), sa.Uuid()),
            "who": sa.cast(sa.null(), sa.Uuid()),
            "at": sa.cast(sa.null(), act.occurred_at.type),
            "n": sa.cast(sa.null(), sa.BigInteger()),
        }

        def rows(tag: str, **columns: Any) -> sa.Select[Any]:
            shown = {**nothing, **columns}
            return sa.select(
                sa.literal(tag, sa.String(12)).label("tag"),
                *(value.label(name) for name, value in shown.items()),
            )

        def ranked(tag: str, name: str, found: sa.Select[Any]) -> sa.Select[Any]:
            """A list with an order and a limit of its own goes in as a subquery."""
            sub = found.subquery()
            return rows(tag, **{name: sub.c[0], "n": sa.cast(sub.c[1], sa.BigInteger())})

        live = sa.select(MarketListing.id).where(
            MarketListing.tenant_id == seller, MarketListing.status == ListingStatus.ACTIVE.value
        )
        owner = TenantUser.role == str(TenantRole.OWNER)
        earned = sa.func.sum(MarketCommission.base_paisa)
        lists = [
            rows("act", word=act.kind, who=act.target_tenant_id, at=act.occurred_at).where(
                act.tenant_id == seller,
                act.target_tenant_id.is_not(None),
                act.kind.in_(
                    [
                        str(InteractionKind.HIDE_CREATOR),
                        str(InteractionKind.UNHIDE_CREATOR),
                        str(InteractionKind.SAVE_CREATOR),
                        str(InteractionKind.UNSAVE_CREATOR),
                    ]
                ),
            ),
            rows("following", who=MarketFollow.followee_tenant_id).where(
                MarketFollow.tenant_id == seller
            ),
            rows("follower", who=MarketFollow.tenant_id).where(
                MarketFollow.followee_tenant_id == seller
            ),
            rows("own", who=TenantUser.tenant_id).where(
                owner,
                TenantUser.user_id.in_(
                    sa.select(TenantUser.user_id).where(TenantUser.tenant_id == seller, owner)
                ),
            ),
            rows(
                "on", listing=MarketContract.listing_id, who=MarketContract.creator_tenant_id
            ).where(
                MarketContract.listing_id.in_(live),
                MarketContract.status.in_((ContractStatus.ACTIVE, ContractStatus.PAUSED)),
            ),
            rows("on", listing=MarketInvite.listing_id, who=MarketInvite.creator_tenant_id).where(
                MarketInvite.listing_id.in_(live), MarketInvite.state == str(InviteState.PENDING)
            ),
            ranked(
                "top",
                "who",
                sa.select(MarketCommission.creator_tenant_id, earned)
                .where(
                    MarketCommission.seller_tenant_id == seller,
                    MarketCommission.state != CommissionState.VOID.value,
                    MarketCommission.earned_at.is_not(None),
                )
                .group_by(MarketCommission.creator_tenant_id)
                .order_by(earned.desc())
                .limit(2),
            ),
            ranked("best", "who", best_creators(seller)),
            ranked(
                "district",
                "word",
                sa.select(MarketOrderAttribution.district, sa.func.count())
                .where(
                    MarketOrderAttribution.seller_tenant_id == seller,
                    MarketOrderAttribution.status == AttributionStatus.ACTIVE.value,
                    MarketOrderAttribution.district.is_not(None),
                )
                .group_by(MarketOrderAttribution.district)
                .order_by(sa.func.count().desc())
                .limit(3),
            ),
        ]
        out: dict[str, list[Any]] = defaultdict(list)
        with allow_cross_tenant("seller feed: one shop's creators, follows and record"):
            for row in (await self._db.execute(sa.union_all(*lists))).all():
                out[row.tag].append(row)
        return out

    # ---------------------------------------------------------------- crowd ---

    async def read_crowd(self) -> Crowd:
        """Every read that does not depend on the shop."""
        from app.market.models import MarketListing, MarketPublicListing
        from app.tenants.models import test_tenant_ids

        db = self._db
        joined: dict[str, datetime] = {}
        test: set[str] = set()
        everyone = await _creators(db, set(), verified=True, joined=joined, test=test)
        creators = [c for c in everyone if c.shown]
        ids = [c.tenant_id for c in creators]
        if not ids:
            return Crowd((), frozenset(), {}, {}, {}, {}, {}, {}, ())
        sketches = await _sketches(db, ids)
        for pick in creators:
            pick.sketch = sketches.get(pick.tenant_id)
            if pick.sketch is None and pick.niches:
                pick.sketch = mean([fallback_sketch(n) for n in pick.niches])
        since = utc_now() - timedelta(days=NEW_DAYS)
        new = {i: _aware(at) for i, at in joined.items() if _aware(at) >= since}
        with allow_cross_tenant("seller feed: category commission benchmark"):
            rates = (
                await db.execute(
                    sa.select(
                        MarketPublicListing.category,
                        MarketListing.tenant_id,
                        MarketPublicListing.per_delivered_paisa,
                    )
                    .join(MarketListing, MarketListing.id == MarketPublicListing.id)
                    .where(
                        MarketPublicListing.per_delivered_paisa > 0,
                        MarketListing.tenant_id.not_in(test_tenant_ids()),
                    )
                )
            ).all()
        pending, _today = await _open_invites(db, ids)
        return Crowd(
            creators=tuple(creators),
            test=frozenset(test),
            new=new,
            arms=await self._arms(list(new)),
            records=await _creator_records(db, ids),
            open_invites=pending,
            sold=await self.post_sold(ids),
            activity=await self._following_activity(ids),
            rates=tuple((c, t, int(p)) for c, t, p in rates),
        )

    async def _shown_today(self, ids: Sequence[str]) -> dict[str, int]:
        day = business_date().isoformat()
        try:
            raw = await get_cache().get_many([f"disc:sf:shown:{day}:{i}" for i in ids])
        except Exception:
            return {}
        return {i: int(v) for i, v in zip(ids, raw, strict=False) if v}

    async def _mark_shown(self, ids: Sequence[str]) -> None:
        day = business_date().isoformat()
        cache = get_cache()
        for i in ids:
            try:
                await cache.incr_with_ttl(f"disc:sf:shown:{day}:{i}", ttl_seconds=2 * 86_400)
            except Exception:
                return

    async def _arms(self, ids: Sequence[str]) -> dict[str, tuple[float, float]]:
        if not ids:
            return {}
        since = business_date() - timedelta(days=30)
        rows = (
            await self._db.execute(
                sa.select(
                    DiscoveryItemDaily.entity_id,
                    sa.func.sum(DiscoveryItemDaily.impressions),
                    sa.func.sum(DiscoveryItemDaily.opens),
                )
                .where(
                    DiscoveryItemDaily.entity_type == "CREATOR",
                    DiscoveryItemDaily.surface.like("seller_%"),
                    DiscoveryItemDaily.day >= since,
                    DiscoveryItemDaily.entity_id.in_([uuid.UUID(i) for i in ids]),
                )
                .group_by(DiscoveryItemDaily.entity_id)
            )
        ).all()
        seen = {str(t): (int(i or 0), int(o or 0)) for t, i, o in rows}
        return {
            i: (
                1.0 + seen.get(i, (0, 0))[1],
                1.0 + max(0, seen.get(i, (0, 0))[0] - seen.get(i, (0, 0))[1]),
            )
            for i in ids
        }

    async def post_sold(
        self, ids: Sequence[str], *, posted_within: int = 120
    ) -> dict[str, dict[str, Any]]:
        """The creator's own post with ≥ 5 delivered orders within 7 days of it (any shop,
        never named), of the last ``posted_within`` days. ``delivered`` is for the order and
        for phone apps that already read it; a new screen shows ``band``."""
        from bisect import bisect_left

        from app.market.analytics_report import platform_of_channel
        from app.market.deal_models import MarketContractPost
        from app.market.projections import band

        if not ids:
            return {}
        since = utc_now() - timedelta(days=posted_within)
        with allow_cross_tenant("seller feed: creators' posts that sold"):
            posts = (
                await self._db.execute(
                    sa.select(
                        MarketContractPost.creator_tenant_id,
                        MarketContractPost.contract_id,
                        MarketContractPost.platform,
                        MarketContractPost.posted_at,
                    ).where(
                        MarketContractPost.creator_tenant_id.in_([uuid.UUID(i) for i in ids]),
                        MarketContractPost.posted_at >= since,
                    )
                )
            ).all()
            times = await _delivered_times(self._db, sorted({p.contract_id for p in posts}), since)
        best: dict[str, dict[str, Any]] = {}
        for creator, contract, platform, posted in posts:
            at = _aware(posted)
            series = times.get(contract, [])
            n = bisect_left(series, at + timedelta(days=POST_SOLD_DAYS)) - bisect_left(series, at)
            key = str(creator)
            if n >= POST_SOLD_MIN and n > best.get(key, {}).get("delivered", 0):
                best[key] = {
                    "platform": platform_of_channel(platform),
                    "delivered": n,
                    "band": band(n),
                    "days": POST_SOLD_DAYS,
                    "posted_at": at.isoformat(),
                }
        return best

    async def _following_activity(self, ids: Sequence[str]) -> dict[str, dict[str, Any]]:
        from app.market.deal_models import MarketContract, MarketContractPost

        if not ids:
            return {}
        since = utc_now() - timedelta(days=FOLLOW_ACTIVITY_DAYS)
        uuids = [uuid.UUID(i) for i in ids]
        out: dict[str, dict[str, Any]] = {}
        with allow_cross_tenant("seller feed: followed creators' new posts and deals"):
            for creator, n, last in (
                await self._db.execute(
                    sa.select(
                        MarketContractPost.creator_tenant_id,
                        sa.func.count(),
                        sa.func.max(MarketContractPost.posted_at),
                    )
                    .where(
                        MarketContractPost.creator_tenant_id.in_(uuids),
                        MarketContractPost.posted_at >= since,
                    )
                    .group_by(MarketContractPost.creator_tenant_id)
                )
            ).all():
                out.setdefault(str(creator), {"posts": 0, "deals": 0, "last": None})
                out[str(creator)].update(posts=int(n), last=_aware(last).isoformat())
            for creator, n, last in (
                await self._db.execute(
                    sa.select(
                        MarketContract.creator_tenant_id,
                        sa.func.count(),
                        sa.func.max(MarketContract.started_at),
                    )
                    .where(
                        MarketContract.creator_tenant_id.in_(uuids),
                        MarketContract.started_at >= since,
                    )
                    .group_by(MarketContract.creator_tenant_id)
                )
            ).all():
                entry = out.setdefault(str(creator), {"posts": 0, "deals": 0, "last": None})
                entry["deals"] = int(n)
                stamp = _aware(last).isoformat()
                entry["last"] = max(entry["last"] or stamp, stamp)
        return out

    # ----------------------------------------------------------------- build ---

    async def build(self, seller: uuid.UUID, surface: str) -> list[SellerCard]:
        ctx = await self._context(seller)
        known = await crowd(self._db, self._settings)
        exclude = ctx.own | ctx.hidden | (set() if ctx.is_test else known.test)
        creators = [replace(c) for c in known.creators if c.tenant_id not in exclude]
        by_id = {c.tenant_id: c for c in creators}
        if not by_id:
            return []
        # Of every creator, the shop's own workspaces and the hidden ones included.
        sketch_of = {c.tenant_id: c.sketch for c in known.creators}
        hidden_sketches = [sketch_of[i] for i in ctx.hidden if sketch_of.get(i) is not None]
        new = {i: at for i, at in known.new.items() if i in by_id}

        sources: dict[str, str] = {}

        def add(ids: Sequence[str], source: str) -> None:
            for i in ids:
                if len(sources) >= MAX_CANDIDATES:
                    return
                if i in by_id:
                    sources.setdefault(i, source)

        if surface == "following":
            add(sorted(ctx.following), "following")
        elif surface == "saved":
            add(ctx.saved, "saved")
        elif surface == "new":
            add(sorted(new, key=lambda i: new[i], reverse=True), "new")
        else:
            add(sorted(ctx.following), "following")
            targets = ctx.listings or [ctx.shop_item]
            for item in targets:
                add([c.tenant_id for c in creators if item.category in c.niches][:80], "niche")
            with_sketch = [c for c in creators if c.sketch is not None]
            for item in [*ctx.listings, ctx.shop_item]:
                anchor = item.sketch if item.sketch is not None else fallback_sketch(item.category)
                nearest = sorted(
                    with_sketch, key=lambda c: unit_cosine(c.sketch, anchor), reverse=True
                )[:NEAREST_PER_SOURCE]
                add([c.tenant_id for c in nearest], "embedding")
            sold_most = {i: known.records.get(i, {}).get("delivered_90d", 0.0) for i in by_id}
            add(
                sorted((i for i, n in sold_most.items() if n), key=lambda i: -sold_most[i])[:50],
                "delivered",
            )
            for seed in ctx.top:
                seed_sketch = sketch_of.get(seed)
                if seed_sketch is None:
                    continue
                look = sorted(
                    (c for c in with_sketch if c.tenant_id != seed),
                    key=lambda c: unit_cosine(c.sketch, seed_sketch),
                    reverse=True,
                )[:50]
                add([c.tenant_id for c in look], f"lookalike:{seed}")
            add(sorted(new, key=lambda i: new[i], reverse=True), "new")

        ids = list(sources)
        if not ids:
            return []
        records = {i: known.records[i] for i in ids if i in known.records}
        shown = await self._shown_today(ids)
        heads = await seller_heads(self._db)
        cards: list[SellerCard] = []
        picks: dict[str, CreatorPick] = {}
        for cid in ids:
            pick = by_id[cid]
            pick.open_invites = known.open_invites.get(cid, 0)
            record = records.get(cid, {})
            best_score, best_listing = -1.0, None
            if ctx.listings:
                for item in ctx.listings:
                    if cid in ctx.on_listing.get(item.id, set()):
                        continue
                    value = score_creator(pick, item, record)
                    if value > best_score:
                        best_score, best_listing = value, item.id
                if best_listing is None and surface == "for_you":
                    continue  # already on every listing this shop has
            else:
                best_score = score_creator(pick, ctx.shop_item, record)
            score = max(best_score, 0.0)
            if heads:
                trials = record.get("delivered_90d", 0.0) + record.get("returns_90d", 0.0)
                score *= learned_multiplier(
                    heads,
                    pair_feature_ids(
                        category=ctx.category,
                        seller_districts=ctx.districts,
                        niches=pick.niches,
                        districts=pick.districts,
                        level=pick.level,
                        delivered_rate=(
                            record.get("delivered_90d", 0.0) / trials if trials >= 5 else None
                        ),
                    ),
                )
            n = shown.get(cid, 0)
            score *= 1.0 / (1.0 + (n / DAILY_SHOWN_CAP) ** 2)
            if pick.sketch is not None and any(
                unit_cosine(pick.sketch, h) >= SIMILAR_HIDDEN_COSINE for h in hidden_sketches
            ):
                score *= SIMILAR_HIDDEN_DEMOTE
            pick.score = score
            picks[cid] = pick
            cards.append(
                SellerCard(
                    kind="BEST_MATCH",
                    creator_tenant_id=cid,
                    score=score,
                    listing_id=best_listing,
                    source=sources[cid],
                )
            )
        if surface in ("for_you", "home"):
            order = [p.tenant_id for p in mmr_creators(list(picks.values()), CACHE_SIZE)]
            by_card = {c.creator_tenant_id: c for c in cards}
            ranked = [by_card[i] for i in order]
            fresh = [c.creator_tenant_id for c in ranked if c.creator_tenant_id in new]
            ranked = explore_slots(
                ranked,
                {i: known.arms[i] for i in fresh if i in known.arms},
                random.Random(),  # noqa: S311
            )
        elif surface == "saved":
            ranked = cards
        else:
            ranked = sorted(cards, key=lambda c: c.score, reverse=True)
        ranked = ranked[:CACHE_SIZE]

        top_ids = [c.creator_tenant_id or "" for c in ranked]
        sold = {i: known.sold[i] for i in top_ids if i in known.sold}
        activity = {
            i: known.activity[i] for i in top_ids if i in ctx.following and i in known.activity
        }
        delivered_rates = {
            i: r.get("delivered_90d", 0.0)
            / (r.get("delivered_90d", 0.0) + r.get("returns_90d", 0.0))
            for i, r in records.items()
            if r.get("delivered_90d", 0.0) + r.get("returns_90d", 0.0) >= 5
        }
        population = list(delivered_rates.values())
        names = {c.tenant_id: c.name for c in known.creators}
        for position, card in enumerate(ranked, start=1):
            cid = card.creator_tenant_id or ""
            pick = picks[cid]
            like_seed = (
                card.source.split(":", 1)[1] if card.source.startswith("lookalike:") else None
            )
            card.kind = card_kind(
                following_activity=cid in activity,
                post_sold=cid in sold,
                lookalike=like_seed is not None,
                new=cid in new,
            )
            if card.kind == "FOLLOWING":
                card.params = dict(activity[cid])
            elif card.kind == "POST_SOLD":
                card.params = dict(sold[cid])
            elif card.kind == "LOOKALIKE" and like_seed:
                card.params = {"like": names.get(like_seed, "")}
            elif card.kind == "NEW":
                card.params = {"joined": new[cid].date().isoformat()}
            if card.listing_id:
                card.params["listing_title"] = ctx.listing_titles.get(card.listing_id, "")
            card.reasons = reasons_for(
                pick,
                listing=next((i for i in ctx.listings if i.id == card.listing_id), ctx.shop_item),
                seller_districts=ctx.districts,
                delivered_rank=(
                    percentile_rank(delivered_rates[cid], population)
                    if cid in delivered_rates
                    else None
                ),
                you_follow=cid in ctx.following,
                follows_you=cid in ctx.follows_me,
                like=card.params.get("like"),
                sold=sold.get(cid),
                new_since=new.get(cid),
            )
            card.chips = [r["code"] for r in card.reasons][:3]
            card.position = position
        if surface in ("for_you",):
            others = [
                (shop, rate)
                for category, shop, rate in known.rates
                if category == ctx.category and shop != seller
            ]
            ranked = blend_benchmarks(
                ranked, benchmark_card(ctx.category, others) if ctx.category else None
            )
        for position, card in enumerate(ranked, start=1):
            card.position = position
        return ranked

    # ------------------------------------------------------------------ feed ---

    async def feed(
        self, seller: uuid.UUID, surface: str, *, cursor: str | None = None
    ) -> dict[str, Any]:
        if surface not in SELLER_FEED_SURFACES:
            raise ValidationError(
                "Unknown feed",
                details={"field": "surface", "reason": "unknown"},
                message_bn="অজানা ফিড",
            )
        source_surface = "for_you" if surface == "home" else surface
        offset = _offset(cursor)
        cache = get_cache()
        key = _key(seller, source_surface)
        stored = None
        try:
            raw = await cache.get(key) if self._settings.discovery_feed_cache_seconds else None
            stored = json.loads(raw) if raw else None
        except Exception:
            stored = None
        if stored is None:
            cards = await self.build(seller, source_surface)
            request_id = uuid.uuid4().hex
            await store_served(
                request_id,
                {
                    "mv": SELLER_FEED_VERSION,
                    "viewer": str(seller),
                    "surface": EVENT_SURFACE[source_surface],
                    "items": {
                        c.creator_tenant_id: [
                            c.position,
                            round(c.propensity * 1_000_000),
                            c.source,
                            None,
                        ]
                        for c in cards
                        if c.creator_tenant_id
                    },
                },
            )
            await self._mark_shown([c.creator_tenant_id for c in cards[:20] if c.creator_tenant_id])
            stored = {"request_id": request_id, "cards": [asdict(c) for c in cards]}
            if self._settings.discovery_feed_cache_seconds:
                try:
                    await cache.set(
                        key,
                        json.dumps(stored, default=str),
                        ttl_seconds=self._settings.discovery_feed_cache_seconds,
                    )
                except Exception:
                    log.debug("seller feed cache write skipped", exc_info=True)
            cached = False
        else:
            cached = True
        cards = [SellerCard(**c) for c in stored["cards"]]
        size = HOME_SIZE if surface == "home" else PAGE_SIZE
        if surface == "home":
            cards = [c for c in cards if c.kind != "BENCHMARK"]
            offset = 0
        page = cards[offset : offset + size]
        nxt = offset + size
        return {
            "request_id": stored["request_id"],
            "model_version": SELLER_FEED_VERSION,
            "surface": surface,
            "event_surface": EVENT_SURFACE[surface],
            "cards": page,
            "next_cursor": _cursor(nxt) if surface != "home" and nxt < len(cards) else None,
            "cached": cached,
        }


def benchmark_card(category: str, rows: Sequence[tuple[Any, int]]) -> SellerCard | None:
    """p25–p75 of per-delivered commission in a category, only with ≥ 5 shops."""
    per_shop: dict[str, list[int]] = defaultdict(list)
    for shop, paisa in rows:
        per_shop[str(shop)].append(int(paisa))
    if len(per_shop) < BENCHMARK_MIN_SHOPS:
        return None
    values = sorted(sorted(v)[len(v) // 2] for v in per_shop.values())
    low = values[max(0, round(0.25 * (len(values) - 1)))]
    high = values[round(0.75 * (len(values) - 1))]
    return SellerCard(
        kind="BENCHMARK",
        params={"category": category, "low_paisa": low, "high_paisa": high, "shops": len(values)},
    )


def reasons_for(
    pick: CreatorPick,
    *,
    listing: Item,
    seller_districts: Sequence[str],
    delivered_rank: int | None,
    you_follow: bool,
    follows_you: bool,
    like: str | None,
    sold: dict[str, Any] | None,
    new_since: datetime | None,
) -> list[dict[str, Any]]:
    """2-3 plain reasons, each from a real feature (M4). The client words them."""
    out: list[dict[str, Any]] = []
    if sold:
        out.append({"code": "POST_SOLD", "params": dict(sold)})
    if listing.category and listing.category in pick.niches:
        out.append({"code": "NICHE_MATCH", "params": {"category": listing.category}})
    elif pick.sketch is not None and listing.sketch is not None:
        match = round(max(0.0, unit_cosine(pick.sketch, listing.sketch)) * 100)
        if match >= 50:
            out.append({"code": "MATCH", "params": {"pct": match}})
    overlap = [d for d in pick.districts if d in set(seller_districts)][:3]
    if overlap:
        out.append({"code": "DISTRICTS", "params": {"districts": overlap}})
    if delivered_rank is not None and delivered_rank <= 25:
        out.append({"code": "DELIVERED_TOP", "params": {"top_pct": delivered_rank}})
    if like:
        out.append({"code": "LIKE", "params": {"name": like}})
    if you_follow:
        out.append({"code": "YOU_FOLLOW", "params": {}})
    if follows_you:
        out.append({"code": "FOLLOWS_YOU", "params": {}})
    if new_since is not None:
        out.append({"code": "NEW", "params": {"joined": new_since.date().isoformat()}})
    return out[:3]


def _aware(value: datetime) -> datetime:
    from datetime import UTC

    return value if value.tzinfo else value.replace(tzinfo=UTC)


async def _delivered_times(
    db: AsyncSession, contracts: Sequence[uuid.UUID], since: datetime
) -> dict[uuid.UUID, list[datetime]]:
    """Order times of delivered creator orders per contract (sorted), for "a post that sold"."""
    from app.attribution.models import AttributionStatus, MarketOrderAttribution
    from app.market import analytics as an

    out: dict[uuid.UUID, list[datetime]] = defaultdict(list)
    for start in range(0, len(contracts), 500):
        for contract, at in (
            await db.execute(
                sa.select(
                    MarketOrderAttribution.contract_id, MarketOrderAttribution.order_created_at
                ).where(
                    MarketOrderAttribution.contract_id.in_(list(contracts[start : start + 500])),
                    MarketOrderAttribution.status == AttributionStatus.ACTIVE.value,
                    MarketOrderAttribution.last_consignment_status.in_(an.DELIVERED),
                    MarketOrderAttribution.order_created_at >= since,
                )
            )
        ).all():
            out[contract].append(_aware(at))
    for series in out.values():
        series.sort()
    return dict(out)


# ------------------------------------------------------------ seller heads ---


def _rate_bucket(rate: float | None) -> str:
    if rate is None:
        return "none"
    return str(min(9, int(rate * 10)))


def pair_feature_ids(
    *,
    category: str | None,
    seller_districts: Sequence[str],
    niches: Sequence[str],
    districts: Sequence[str],
    level: int,
    delivered_rate: float | None,
) -> list[int]:
    """Hashed features of one (seller, creator) pair for the seller heads (M5). No buyer
    data: the shop's category and districts, the creator's niches, level and record."""
    from app.discovery.learned import hash_feature

    category = category or "none"
    overlap = len(set(districts) & set(seller_districts))
    names = [
        "sf:bias",
        f"sf:cat:{category}",
        f"sf:lvl:{min(level, 5)}",
        f"sf:niche_match:{int(category in niches)}",
        f"sf:districts:{min(overlap, 3)}",
        f"sf:dr:{_rate_bucket(delivered_rate)}",
        *[f"sf:cxn:{category}:{n}" for n in list(niches)[:5]],
    ]
    return sorted({hash_feature(n) for n in names})


async def _pair_features(
    db: AsyncSession, pairs: set[tuple[uuid.UUID, uuid.UUID]]
) -> dict[tuple[uuid.UUID, uuid.UUID], list[int]]:
    from app.attribution.models import MarketOrderAttribution
    from app.creators.models import CreatorProfile
    from app.market.models import MarketListing, SellerMarketSettings

    sellers = sorted({s for s, _c in pairs})
    creators = sorted({c for _s, c in pairs})
    category: dict[uuid.UUID, str | None] = {}
    listing_category: dict[uuid.UUID, str] = {}
    for tid, cat in (
        await db.execute(
            sa.select(SellerMarketSettings.tenant_id, SellerMarketSettings.shop_category).where(
                SellerMarketSettings.tenant_id.in_(sellers)
            )
        )
    ).all():
        category[tid] = cat
    for tid, cat in (
        await db.execute(
            sa.select(MarketListing.tenant_id, MarketListing.category).where(
                MarketListing.tenant_id.in_(sellers)
            )
        )
    ).all():
        listing_category.setdefault(tid, cat)
    for tid, cat in listing_category.items():
        if not category.get(tid):
            category[tid] = cat
    seller_districts: dict[uuid.UUID, list[str]] = defaultdict(list)
    for tid, district in (
        await db.execute(
            sa.select(MarketOrderAttribution.seller_tenant_id, MarketOrderAttribution.district)
            .where(
                MarketOrderAttribution.seller_tenant_id.in_(sellers),
                MarketOrderAttribution.district.is_not(None),
            )
            .group_by(MarketOrderAttribution.seller_tenant_id, MarketOrderAttribution.district)
        )
    ).all():
        seller_districts[tid].append(district)
    profiles = {
        tid: (list(n or []), list(d or []), int(lvl or 1))
        for tid, n, d, lvl in (
            await db.execute(
                sa.select(
                    CreatorProfile.tenant_id,
                    CreatorProfile.niches,
                    CreatorProfile.audience_districts,
                    CreatorProfile.level,
                ).where(CreatorProfile.tenant_id.in_(creators))
            )
        ).all()
    }
    records = await _creator_records(db, [str(c) for c in creators])
    out: dict[tuple[uuid.UUID, uuid.UUID], list[int]] = {}
    for seller, creator in pairs:
        if creator not in profiles:
            continue
        niches, districts, level = profiles[creator]
        record = records.get(str(creator), {})
        trials = record.get("delivered_90d", 0.0) + record.get("returns_90d", 0.0)
        out[(seller, creator)] = pair_feature_ids(
            category=category.get(seller),
            seller_districts=seller_districts.get(seller, []),
            niches=niches,
            districts=districts,
            level=level,
            delivered_rate=record.get("delivered_90d", 0.0) / trials if trials >= 5 else None,
        )
    return out


async def seller_heads(db: AsyncSession) -> dict[str, Any]:
    """ACTIVE seller heads while ``market_learned_ranker_enabled`` is on; else none, and
    Stage A (``R(u|l)``) serves. SHADOW and INTERLEAVE heads are never served here."""
    from app.common.feature_flags import FeatureFlagService, FlagKey
    from app.discovery.learned import SELLER_HEADS
    from app.discovery.models import DiscoveryModel, ModelStatus
    from app.discovery.ranker import load_head

    if not await FeatureFlagService(db).is_enabled(FlagKey.MARKET_LEARNED_RANKER_ENABLED):
        return {}
    rows = (
        await db.scalars(
            sa.select(DiscoveryModel).where(
                DiscoveryModel.status == ModelStatus.ACTIVE.value,
                DiscoveryModel.head.in_(list(SELLER_HEADS)),
            )
        )
    ).all()
    out: dict[str, Any] = {}
    for model in rows:
        head = await load_head(model)
        if head is not None:
            out[model.head] = head
    return out


def learned_multiplier(heads: dict[str, Any], ids: Sequence[int]) -> float:
    """How an ACTIVE seller head moves Stage A: × (0.5 + p(accept)) × (1 + expected sales)."""
    value = 1.0
    if "invite" in heads:
        value *= 0.5 + heads["invite"].predict(ids)
    if "s_sales" in heads:
        value *= 1.0 + heads["s_sales"].predict(ids)
    return value


# --------------------------------------------------------------- samples ---


async def seller_samples(db: AsyncSession, now: datetime) -> dict[str, int]:
    """Nightly (system session): one ``invite`` sample per invite decided in the last day
    (label: accepted) and one ``s_sales`` sample per contract that reached 30 days or ended
    (label: delivered orders from that creator within 30 days). Viewer = the seller,
    item = the creator workspace."""
    from app.attribution.models import AttributionStatus, MarketOrderAttribution
    from app.market.deal_models import InviteState, MarketContract, MarketInvite

    out = {"invite": 0, "s_sales": 0}
    since = now - timedelta(days=1)
    decided = (
        await db.execute(
            sa.select(
                MarketInvite.seller_tenant_id,
                MarketInvite.creator_tenant_id,
                MarketInvite.state,
                MarketInvite.created_at,
            ).where(
                MarketInvite.updated_at >= since,
                MarketInvite.state.in_(
                    [s.value for s in InviteState if s.value != InviteState.PENDING.value]
                ),
            )
        )
    ).all()
    contracts = (
        await db.execute(
            sa.select(
                MarketContract.id,
                MarketContract.seller_tenant_id,
                MarketContract.creator_tenant_id,
                MarketContract.started_at,
                MarketContract.ended_at,
            ).where(
                sa.or_(
                    sa.and_(
                        MarketContract.started_at <= now - timedelta(days=30),
                        MarketContract.started_at > now - timedelta(days=31),
                    ),
                    MarketContract.ended_at >= since,
                )
            )
        )
    ).all()
    pairs = {(r[0], r[1]) for r in decided} | {(r[1], r[2]) for r in contracts}
    if not pairs:
        return out
    features = await _pair_features(db, pairs)
    existing = set(
        (
            await db.execute(
                sa.select(
                    DiscoverySample.head,
                    DiscoverySample.viewer_tenant_id,
                    DiscoverySample.listing_id,
                    DiscoverySample.served_at,
                ).where(
                    DiscoverySample.head.in_(["invite", "s_sales"]),
                    DiscoverySample.served_at >= now - timedelta(days=62),
                )
            )
        )
        .tuples()
        .all()
    )
    for seller, creator, state, created in decided:
        key = ("invite", seller, creator, _aware(created))
        if key in existing or (seller, creator) not in features:
            continue
        db.add(
            DiscoverySample(
                head="invite",
                viewer_tenant_id=seller,
                listing_id=creator,
                feature_ids=features[(seller, creator)],
                label=1 if state == InviteState.ACCEPTED.value else 0,
                weight_milli=1000,
                base_milli=0,
                served_at=_aware(created),
            )
        )
        out["invite"] += 1
    for contract, seller, creator, started, ended in contracts:
        if started is None or (seller, creator) not in features:
            continue
        started = _aware(started)
        key = ("s_sales", seller, creator, started)
        if key in existing:
            continue
        window_end = min(started + timedelta(days=30), _aware(ended) if ended else now, now)
        label = int(
            await db.scalar(
                sa.select(sa.func.count()).where(
                    MarketOrderAttribution.contract_id == contract,
                    MarketOrderAttribution.status == AttributionStatus.ACTIVE.value,
                    MarketOrderAttribution.last_consignment_status.in_(
                        ["DELIVERED", "PARTIAL_DELIVERED"]
                    ),
                    MarketOrderAttribution.order_created_at < window_end,
                )
            )
            or 0
        )
        db.add(
            DiscoverySample(
                head="s_sales",
                viewer_tenant_id=seller,
                listing_id=creator,
                feature_ids=features[(seller, creator)],
                label=label,
                weight_milli=1000,
                exposure_days=max(1, round((window_end - started).total_seconds() / 86_400)),
                base_milli=0,
                served_at=started,
            )
        )
        out["s_sales"] += 1
    await db.flush()
    return out
