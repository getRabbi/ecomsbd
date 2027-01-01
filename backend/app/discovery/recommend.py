"""Seller-side recommendations (V5 spec §4.8, §4.9; WP-M5.4).

* **Recommended creators** for one listing:
  ``R(u|l) = p_take · s · Md · Q_creator · G_load · L_level`` (× 1.05 while
  the creator has a referral boost, WP-M6.3) with
  ``Q_creator = 0.6 + 0.4·WilsonLB(delivered rate)`` and
  ``G_load = 1/(1 + (open_invites_u/10)²)``, then MMR across niches so the
  top of the list is not ten creators of the same niche. Candidates (≤ 400):
  niche match ∪ the nearest interest sketches ∪ the best delivered record,
  from at most 5,000 onboarded creators (one bounded read, §1.7).
* **Lookalike creators**: the nearest sketches to one creator (by default the
  seller's best creator by delivered commission base).
* **Invite top N** (``market_auto_invite``, STARTER+): invites the best
  recommended creators through the ordinary invite path, so every invite rule
  holds (consent, self-deal, ``MARKET_INVITES_PER_CREATOR_DAILY`` per creator
  across sellers) plus the seller's ``max_auto_invites_daily`` per listing.

Recommendations never show a creator's money, contact or private data: name,
handle, level, niches and audience districts, as the invite card does.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import get_cache
from app.core.clock import business_date, utc_now
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.logging import get_logger
from app.creators.referrals import REFERRAL_BOOST, boosted_creators
from app.db.tenancy import allow_cross_tenant
from app.discovery.models import DiscoveryEmbedding, DiscoveryItemDaily, EmbeddingEntity
from app.discovery.scoring import (
    Item,
    Viewer,
    level_multiplier,
    stage_a_predict,
    wilson_lower_bound,
)
from app.discovery.vectors import fallback_sketch, mean, unit_cosine, unpack_f16

__all__ = [
    "CreatorPick",
    "invite_top",
    "lookalike_creators",
    "newest_live_listing",
    "recommended_creators",
]

log = get_logger(__name__)

MAX_CREATORS_READ = 5000
MAX_CANDIDATES = 400
MMR_MU = 0.3
RECOMMEND_LIMIT = 30
#: How long the process keeps the creators to choose from (see ``_pool``).
POOL_TTL_SECONDS = 300
INVITE_TOP_MAX = 10
_SELLER_CHIPS: dict[str, tuple[str, str]] = {
    "AUDIENCE_MATCH": ("Audience: {cat}", "অডিয়েন্স: {cat_bn}"),
    "DISTRICT_MATCH": ("Audience in your districts", "আপনার জেলায় অডিয়েন্স"),
    "DELIVERED_80": ("Delivered rate 80%+", "ডেলিভারি রেট ৮০%+"),
    "NEW_CREATOR": ("New creator", "নতুন ক্রিয়েটর"),
    "TOP_LEVEL": ("Level {level}", "লেভেল {level}"),
    "LOOKALIKE": ("Like your best creator", "আপনার সেরা ক্রিয়েটরের মতো"),
}


@dataclass(slots=True)
class CreatorPick:
    tenant_id: str
    handle: str
    name: str
    level: int
    niches: list[str]
    districts: list[str]
    score: float = 0.0
    chips: list[str] = field(default_factory=list)
    open_invites: int = 0
    invite_capped: bool = False
    sketch: Any = None
    #: WP-M6.3: an unexpired referral boost (never shown to the seller).
    boosted: bool = False
    #: Has a photo, a channel and the blue tick: a shop may meet them in a list.
    shown: bool = True

    def view(self, category: str | None = None) -> dict[str, Any]:
        from app.market.taxonomy import get_taxonomy

        found = get_taxonomy().get(category) if category else None
        chips = []
        for code in self.chips:
            en, bn = _SELLER_CHIPS[code]
            chips.append(
                {
                    "code": code,
                    "en": en.format(cat=found.name_en if found else "", level=self.level),
                    "bn": bn.format(cat_bn=found.name_bn if found else "", level=self.level),
                }
            )
        return {
            "handle": self.handle,
            "name": self.name,
            "level": self.level,
            "niches": self.niches,
            "audience_districts": self.districts,
            "reason_chips": chips,
            "invite_capped": self.invite_capped,
        }


# ------------------------------------------------------------- reading ---


async def _creators(
    db: AsyncSession,
    exclude: set[str],
    *,
    verified: bool = False,
    joined: dict[str, datetime] | None = None,
    test: set[str] | None = None,
) -> list[CreatorPick]:
    """``verified``: only approved (R3) workspaces. ``joined`` and ``test`` are filled with
    when each finished onboarding and which are test workspaces, from the same read."""
    from app.creators.models import CreatorProfile
    from app.market.visibility import profile_shown
    from app.tenants.models import NetworkStatus, Tenant

    stmt = (
        sa.select(
            CreatorProfile.tenant_id,
            CreatorProfile.handle,
            CreatorProfile.display_name,
            CreatorProfile.level,
            CreatorProfile.niches,
            CreatorProfile.audience_districts,
            sa.and_(profile_shown(), Tenant.network_status == NetworkStatus.APPROVED.value).label(
                "shown"
            ),
            CreatorProfile.onboarding_completed_at,
            Tenant.is_test,
        )
        .join(Tenant, Tenant.id == CreatorProfile.tenant_id)
        .where(
            CreatorProfile.onboarding_completed_at.is_not(None),
            CreatorProfile.handle.is_not(None),
        )
        .order_by(CreatorProfile.updated_at.desc())
        .limit(MAX_CREATORS_READ)
    )
    if verified:
        stmt = stmt.where(Tenant.network_status == NetworkStatus.APPROVED.value)
    with allow_cross_tenant("discovery: onboarded creators to recommend"):
        found = (await db.execute(stmt)).all()
    if joined is not None:
        joined.update({str(r.tenant_id): r.onboarding_completed_at for r in found})
    if test is not None:
        test.update(str(r.tenant_id) for r in found if r.is_test)
    rows = [tuple(r)[:7] for r in found]
    return [
        CreatorPick(
            tenant_id=str(tenant_id),
            handle=str(handle),
            name=str(name or handle),
            level=int(level or 1),
            niches=list(niches or []),
            districts=list(districts or []),
            shown=bool(shown),
        )
        for tenant_id, handle, name, level, niches, districts, shown in rows
        if str(tenant_id) not in exclude
    ]


async def _sketches(db: AsyncSession, ids: Sequence[str]) -> dict[str, Any]:
    """Interest sketch per creator (else the profile sketch)."""
    out: dict[str, Any] = {}
    for start in range(0, len(ids), 1000):
        rows = (
            await db.execute(
                sa.select(
                    DiscoveryEmbedding.entity_type,
                    DiscoveryEmbedding.entity_id,
                    DiscoveryEmbedding.sketch,
                ).where(
                    DiscoveryEmbedding.entity_type.in_(
                        [
                            str(EmbeddingEntity.CREATOR_INTEREST),
                            str(EmbeddingEntity.CREATOR_PROFILE),
                        ]
                    ),
                    DiscoveryEmbedding.entity_id.in_(list(ids[start : start + 1000])),
                )
            )
        ).all()
        for _type, entity_id, raw in sorted(rows, key=lambda r: r[0] != "CREATOR_INTEREST"):
            out.setdefault(str(entity_id), unpack_f16(raw))
    return out


async def _creator_records(db: AsyncSession, ids: Sequence[str]) -> dict[str, dict[str, float]]:
    """90-day delivered / returns per creator (server events) and 30-day stats."""
    from app.discovery.features import _stats

    since = business_date() - timedelta(days=90)
    out: dict[str, dict[str, float]] = {}
    uuids = [uuid.UUID(i) for i in ids]
    for start in range(0, len(uuids), 1000):
        rows = (
            await db.execute(
                sa.select(
                    DiscoveryItemDaily.entity_id,
                    sa.func.sum(DiscoveryItemDaily.delivered),
                    sa.func.sum(DiscoveryItemDaily.returns),
                )
                .where(
                    DiscoveryItemDaily.entity_type == "CREATOR",
                    DiscoveryItemDaily.surface == "all",
                    DiscoveryItemDaily.day >= since,
                    DiscoveryItemDaily.entity_id.in_(uuids[start : start + 1000]),
                )
                .group_by(DiscoveryItemDaily.entity_id)
            )
        ).all()
        for entity_id, delivered, returns in rows:
            out[str(entity_id)] = {
                "delivered_90d": float(delivered or 0),
                "returns_90d": float(returns or 0),
            }
    stats = await _stats(db, "CREATOR", list(ids))
    for key, row in stats.items():
        entry = out.setdefault(key, {})
        entry["delivered"] = float((row.params or {}).get("delivered", 0))
        entry["exposure_30d"] = float((row.params or {}).get("exposure_30d", 0.0))
    return out


@dataclass(frozen=True, slots=True)
class _Pool:
    """Every onboarded creator with what the ranking reads about them."""

    creators: tuple[CreatorPick, ...]
    records: dict[str, dict[str, float]]
    boosted: frozenset[str]


_POOL: tuple[float, _Pool] | None = None


async def _pool(db: AsyncSession) -> _Pool:
    """The creators to choose from: the same for every seller, so the process keeps it.

    Read per request it cost five round trips of ~180 ms on every Seller Home.
    Profiles, sketches and delivery records change by the hour or slower; what a
    seller must see at once (who is on the deal, who was just invited) is still
    read per request. Copy a pick before changing it. Off in tests.
    """
    global _POOL
    keep = get_settings().read_cache_ttl > 0
    now = time.monotonic()
    if keep and _POOL is not None and now - _POOL[0] < POOL_TTL_SECONDS:
        return _POOL[1]
    creators = [c for c in await _creators(db, set()) if c.shown]
    ids = [c.tenant_id for c in creators]
    sketches = await _sketches(db, ids)
    for pick in creators:
        pick.sketch = sketches.get(pick.tenant_id)
        if pick.sketch is None and pick.niches:
            pick.sketch = mean([fallback_sketch(n) for n in pick.niches])
    pool = _Pool(
        creators=tuple(creators),
        records=await _creator_records(db, ids) if ids else {},
        boosted=frozenset(await boosted_creators(db, ids)) if ids else frozenset(),
    )
    if keep:
        _POOL = (now, pool)
    return pool


async def _open_invites(
    db: AsyncSession, ids: Sequence[str]
) -> tuple[dict[str, int], dict[str, int]]:
    """PENDING invites per creator, and creators already at today's invite cap."""
    from app.market.deal_models import InviteState, MarketInvite

    pending: dict[str, int] = {}
    today: dict[str, int] = {}
    since = utc_now() - timedelta(days=1)
    uuids = [uuid.UUID(i) for i in ids]
    with allow_cross_tenant("discovery: invite load per creator"):
        for start in range(0, len(uuids), 1000):
            rows = (
                await db.execute(
                    sa.select(
                        MarketInvite.creator_tenant_id,
                        sa.func.count().filter(MarketInvite.state == str(InviteState.PENDING)),
                        sa.func.count().filter(MarketInvite.created_at >= since),
                    )
                    .where(MarketInvite.creator_tenant_id.in_(uuids[start : start + 1000]))
                    .group_by(MarketInvite.creator_tenant_id)
                )
            ).all()
            for creator, open_count, day_count in rows:
                pending[str(creator)] = int(open_count or 0)
                today[str(creator)] = int(day_count or 0)
    return pending, today


async def _seller_exclusions(
    db: AsyncSession, seller_tenant_id: uuid.UUID, listing_id: uuid.UUID | None
) -> set[str]:
    """The seller's owners' own creator workspaces, creators already on this deal, and for a
    real shop the test creators (``tenants.is_test``)."""
    from app.market.deal_models import ContractStatus, InviteState, MarketContract, MarketInvite
    from app.tenants.models import TenantRole, TenantUser, test_tenant_ids

    with allow_cross_tenant("discovery: who a seller cannot be recommended"):
        owners = sa.select(TenantUser.user_id).where(
            TenantUser.tenant_id == seller_tenant_id, TenantUser.role == str(TenantRole.OWNER)
        )
        who = [
            sa.select(TenantUser.tenant_id).where(
                TenantUser.user_id.in_(owners), TenantUser.role == str(TenantRole.OWNER)
            ),
            test_tenant_ids().where(sa.literal(seller_tenant_id).not_in(test_tenant_ids())),
        ]
        if listing_id is not None:
            who += [
                sa.select(MarketContract.creator_tenant_id).where(
                    MarketContract.listing_id == listing_id,
                    MarketContract.status.in_((ContractStatus.ACTIVE, ContractStatus.PAUSED)),
                ),
                sa.select(MarketInvite.creator_tenant_id).where(
                    MarketInvite.listing_id == listing_id,
                    MarketInvite.state == str(InviteState.PENDING),
                ),
            ]
        # One round trip for all the lists.
        rows = (await db.execute(sa.union_all(*who))).all()
    return {str(tenant_id) for (tenant_id,) in rows}


# ------------------------------------------------------------- scoring ---


def creator_quality(delivered: float, returns: float) -> float:
    """``Q_creator = 0.6 + 0.4·WilsonLB(delivered / (delivered + returns))``; 0.8 when unknown."""
    trials = int(delivered + returns)
    if trials <= 0:
        return 0.8
    return 0.6 + 0.4 * wilson_lower_bound(int(delivered), trials)


def invite_load(open_invites: int) -> float:
    """``G_load = 1/(1 + (open/10)²)``: 0 → 1, 10 → 0.5, 20 → 0.2."""
    x = open_invites / 10.0
    return 1.0 / (1.0 + x * x)


def _niche_similarity(a: CreatorPick, b: CreatorPick) -> float:
    left, right = set(a.niches), set(b.niches)
    jaccard = len(left & right) / len(left | right) if left | right else 0.0
    cosine = unit_cosine(a.sketch, b.sketch) if a.sketch is not None and b.sketch is not None else 0
    return 0.5 * jaccard + 0.5 * cosine


def mmr_creators(picks: Sequence[CreatorPick], k: int, mu: float = MMR_MU) -> list[CreatorPick]:
    """Greedy MMR across niches: ``argmax [R/max R − μ·max sim]``."""
    pool = sorted(picks, key=lambda p: p.score, reverse=True)
    if not pool:
        return []
    top = pool[0].score or 1.0
    chosen: list[CreatorPick] = []
    while pool and len(chosen) < k:
        best_index = 0
        best_value = float("-inf")
        for index, pick in enumerate(pool[:MAX_CANDIDATES]):
            penalty = max((_niche_similarity(pick, c) for c in chosen), default=0.0)
            value = pick.score / top - mu * penalty
            if value > best_value:
                best_index, best_value = index, value
        chosen.append(pool.pop(best_index))
    return chosen


def _viewer(pick: CreatorPick, record: dict[str, float]) -> Viewer:
    return Viewer(
        id=pick.tenant_id,
        level=pick.level,
        niches=tuple(pick.niches),
        districts=tuple(pick.districts),
        interest=pick.sketch,
        delivered=record.get("delivered", 0.0),
        exposure_30d=record.get("exposure_30d", 0.0),
    )


def score_creator(pick: CreatorPick, item: Item, record: dict[str, float]) -> float:
    """``R(u|l)`` (§4.9). ``Md`` falls back to the commission when the margin is unknown."""
    viewer = _viewer(pick, record)
    _p_open, p_take, sales, _affinity = stage_a_predict(viewer, item)
    margin = max(item.margin_paisa, item.per_delivered_paisa, 1) / 100.0
    quality = creator_quality(record.get("delivered_90d", 0.0), record.get("returns_90d", 0.0))
    return (
        p_take
        * sales
        * margin
        * quality
        * invite_load(pick.open_invites)
        * level_multiplier(pick.level)
        * (REFERRAL_BOOST if pick.boosted else 1.0)
    )


def _chips(pick: CreatorPick, item: Item, record: dict[str, float]) -> list[str]:
    chips: list[str] = []
    if item.category in pick.niches:
        chips.append("AUDIENCE_MATCH")
    if item.districts and set(item.districts) & set(pick.districts):
        chips.append("DISTRICT_MATCH")
    delivered, returns = record.get("delivered_90d", 0.0), record.get("returns_90d", 0.0)
    if delivered + returns >= 5 and delivered / (delivered + returns) >= 0.8:
        chips.append("DELIVERED_80")
    if pick.level >= 3:
        chips.append("TOP_LEVEL")
    if not record.get("delivered") and not record.get("exposure_30d"):
        chips.append("NEW_CREATOR")
    return chips[:2]


async def _listing_item(
    db: AsyncSession, settings: Settings, seller_tenant_id: uuid.UUID, listing_id: uuid.UUID
) -> Item:
    from app.discovery.features import item_from_record, listing_records
    from app.market.models import MarketListing

    listing = await db.get(MarketListing, listing_id)
    if listing is None or listing.tenant_id != seller_tenant_id:
        raise NotFoundError("Listing not found")
    records = await listing_records(db, settings, [listing_id])
    record = records.get(str(listing_id))
    if record is None:
        return Item(id=str(listing_id), seller_id=str(seller_tenant_id), category=listing.category)
    return item_from_record(record)


async def newest_live_listing(db: AsyncSession, seller_tenant_id: uuid.UUID) -> Any | None:
    """The deal Seller Home shows creators for: the first live one on the shop's list."""
    from app.market.models import ListingStatus, MarketListing

    # The row, not its id: while the caller holds it, ``_listing_item`` reads nothing more.
    return await db.scalar(
        sa.select(MarketListing)
        .where(
            MarketListing.tenant_id == seller_tenant_id,
            MarketListing.status == ListingStatus.ACTIVE,
        )
        .order_by(MarketListing.created_at.desc())
        .limit(1)
    )


async def recommended_creators(
    db: AsyncSession,
    settings: Settings,
    seller_tenant_id: uuid.UUID,
    listing_id: uuid.UUID,
    *,
    limit: int = RECOMMEND_LIMIT,
) -> tuple[Item, list[CreatorPick]]:
    """The best creators for one of the seller's listings, MMR across niches."""
    item = await _listing_item(db, settings, seller_tenant_id, listing_id)
    exclude = await _seller_exclusions(db, seller_tenant_id, listing_id)
    pool = await _pool(db)
    creators = [c for c in pool.creators if c.tenant_id not in exclude]
    if not creators:
        return item, []
    listing_sketch = item.sketch if item.sketch is not None else fallback_sketch(item.category)
    eligible = [
        c
        for c in creators
        if c.level >= item.min_level
        and (not item.districts or set(item.districts) & set(c.districts))
    ]
    niche = [c for c in eligible if item.category in c.niches]
    nearest = sorted(
        (c for c in eligible if c.sketch is not None),
        key=lambda c: unit_cosine(c.sketch, listing_sketch),
        reverse=True,
    )[:200]
    chosen: dict[str, CreatorPick] = {}
    for pick in [*niche[:250], *nearest]:
        if len(chosen) >= MAX_CANDIDATES:
            break
        chosen.setdefault(pick.tenant_id, replace(pick))
    pending, today = await _open_invites(db, list(chosen))
    for key, pick in chosen.items():
        pick.open_invites = pending.get(key, 0)
        pick.boosted = key in pool.boosted
        pick.invite_capped = today.get(key, 0) >= settings.market_invites_per_creator_daily
        record = pool.records.get(key, {})
        pick.score = score_creator(pick, item, record)
        pick.chips = _chips(pick, item, record)
    ranked = mmr_creators(list(chosen.values()), limit)
    # Creators at today's invite cap stay visible (the seller may chat) but last.
    ranked.sort(key=lambda p: p.invite_capped)
    return item, ranked


def best_creators(seller_tenant_id: uuid.UUID) -> sa.Select[Any]:
    """``(creator, earned)`` of the creator who earned most with this shop."""
    from app.commissions.models import CommissionState, MarketCommission

    earned = [
        str(s)
        for s in (
            CommissionState.EARNED,
            CommissionState.RELEASABLE,
            CommissionState.RELEASED,
            CommissionState.STATEMENTED,
            CommissionState.SETTLED,
            CommissionState.PAID_OUT,
        )
    ]
    return (
        sa.select(MarketCommission.creator_tenant_id, sa.func.sum(MarketCommission.base_paisa))
        .where(
            MarketCommission.seller_tenant_id == seller_tenant_id,
            MarketCommission.state.in_(earned),
        )
        .group_by(MarketCommission.creator_tenant_id)
        .order_by(sa.func.sum(MarketCommission.base_paisa).desc())
        .limit(1)
    )


async def lookalike_creators(
    db: AsyncSession,
    settings: Settings,
    seller_tenant_id: uuid.UUID,
    *,
    handle: str | None = None,
    limit: int = RECOMMEND_LIMIT,
) -> tuple[CreatorPick | None, list[CreatorPick]]:
    """Nearest creators to ``handle`` (default: the seller's best creator)."""
    from app.creators.models import CreatorProfile

    if handle:
        with allow_cross_tenant("discovery: a lookalike seed by handle"):
            seed_id = await db.scalar(
                sa.select(CreatorProfile.tenant_id).where(
                    CreatorProfile.handle == handle.strip().lower().lstrip("@")
                )
            )
        if seed_id is None:
            raise NotFoundError("Creator not found")
    else:
        seed_id = await db.scalar(best_creators(seller_tenant_id))
        if seed_id is None:
            return None, []
    exclude = await _seller_exclusions(db, seller_tenant_id, None)
    creators = await _creators(db, set())
    by_id = {c.tenant_id: c for c in creators}
    seed = by_id.get(str(seed_id))
    if seed is None:
        return None, []
    sketches = await _sketches(db, list(by_id))
    for pick in creators:
        pick.sketch = sketches.get(pick.tenant_id)
        if pick.sketch is None and pick.niches:
            pick.sketch = mean([fallback_sketch(n) for n in pick.niches])
    if seed.sketch is None:
        return seed, []
    others = [
        c
        for c in creators
        if c.shown
        and c.tenant_id != seed.tenant_id
        and c.tenant_id not in exclude
        and c.sketch is not None
    ]
    for pick in others:
        pick.score = unit_cosine(seed.sketch, pick.sketch)
        pick.chips = ["LOOKALIKE"]
    others.sort(key=lambda p: p.score, reverse=True)
    top = others[:limit]
    _pending, today = await _open_invites(db, [p.tenant_id for p in top])
    for pick in top:
        pick.invite_capped = (
            today.get(pick.tenant_id, 0) >= settings.market_invites_per_creator_daily
        )
    return seed, top


# --------------------------------------------------------------- invites ---


def _auto_key(listing_id: uuid.UUID) -> str:
    return f"disc:ainv:{listing_id}:{business_date().isoformat()}"


async def invite_top(
    db: AsyncSession,
    settings: Settings,
    seller_tenant_id: uuid.UUID,
    listing_id: uuid.UUID,
    *,
    count: int,
    user_id: uuid.UUID,
    terms: dict[str, Any] | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Invite the best ``count`` (≤ 10) recommended creators (entitlement ``market_auto_invite``)."""
    from app.entitlements.catalog import Entitlement
    from app.entitlements.service import EntitlementService
    from app.market.contracts import ContractService
    from app.market.models import SellerMarketSettings

    await EntitlementService(db, settings=settings).require(
        seller_tenant_id, Entitlement.MARKET_AUTO_INVITE
    )
    count = max(1, min(INVITE_TOP_MAX, count))
    seller_settings = await db.scalar(
        sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == seller_tenant_id)
    )
    daily_cap = min(
        settings.market_auto_invites_per_listing_daily,
        seller_settings.max_auto_invites_daily if seller_settings else 20,
    )
    cache = get_cache()
    try:
        used = int(await cache.get(_auto_key(listing_id)) or 0)
    except Exception:
        used = 0
    room = max(0, daily_cap - used)
    if room <= 0:
        raise ConflictError(
            "This deal has sent its auto invites for today",
            details={"reason": "auto_invite_cap", "limit": daily_cap},
            message_bn="এই ডিলের আজকের অটো আমন্ত্রণ শেষ",
        )
    _item, ranked = await recommended_creators(
        db, settings, seller_tenant_id, listing_id, limit=RECOMMEND_LIMIT
    )
    service = ContractService(db, settings)
    results: list[dict[str, Any]] = []
    sent = 0
    for pick in ranked:
        if sent >= min(count, room):
            break
        if pick.invite_capped:
            continue
        try:
            async with db.begin_nested():
                invite = await service.invite(
                    seller_tenant_id,
                    listing_id,
                    handle=pick.handle,
                    terms_raw=terms,
                    note=note,
                    user_id=user_id,
                )
        except AppError as error:
            results.append({"handle": pick.handle, "ok": False, "code": error.code})
            continue
        sent += 1
        results.append({"handle": pick.handle, "ok": True, "invite_id": str(invite.id)})
        try:
            await cache.incr_with_ttl(_auto_key(listing_id), ttl_seconds=2 * 86_400)
        except Exception:
            log.warning("auto invite counter not written", exc_info=True)
    return {"sent": sent, "remaining_today": max(0, room - sent), "items": results}
