"""Discovery notifications: new-match pushes and the 10:00 digest
(V5 spec §4.9 "Notifications/digest", §3.15; WP-M5.7). Flag ``market_digest_enabled``.

A deal that goes live is queued once (``queue_new_match``). Every 10 minutes
``discovery_new_matches`` scores it for the onboarded creators it fits (level,
districts, not the seller's own workspace, category not muted) with Stage A's
expected creator earnings from the match, ``EV = p_take · s · e`` (paisa), and
decides per creator (:func:`decide`):

* ``PUSH`` when ``EV ≥ θ`` (:data:`PUSH_THETA_PAISA`), it is not market quiet
  hours (21:00-09:00 BDT), and none of the workspace's members has had
  :data:`MATCH_PUSHES_PER_PERSON_DAY` (2) match pushes today. The count is per
  **person** across every workspace they belong to, so a seller who is also a
  creator does not get twice the pushes. The notification dispatcher then
  applies ``MARKET_PUSH_DAILY_CAP`` (3) per person to every market push.
* ``DIGEST`` otherwise (kept up to 3 days, the best 20 per creator);
* ``DROP`` when the category is muted or the value is negligible.

``market_digest`` (10:00 BDT) sends each creator their top 3 held-back matches
still open to them, and each seller their to-dos: pending applications,
sample requests and unpaid statements. A workspace mutes deal categories in
``Tenant.settings["discovery_muted_categories"]`` and the digest with
``Tenant.settings["discovery_digest_off"]``; the kinds can also be muted in the
ordinary notification preferences.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterable, Sequence
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import RateLimiter, get_cache
from app.core.clock import business_date, utc_now
from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant

__all__ = [
    "DIGEST_OFF_KEY",
    "MATCH_PUSHES_PER_PERSON_DAY",
    "MUTED_KEY",
    "PUSH_THETA_PAISA",
    "decide",
    "discovery_new_matches",
    "in_quiet_hours",
    "market_digest",
    "queue_new_match",
]

log = get_logger(__name__)

#: Expected creator earnings from the match (paisa) worth an interruption: ৳15.
PUSH_THETA_PAISA = 1500
#: Below this the match is not even digest material (৳0.50).
DIGEST_FLOOR_PAISA = 50
MATCH_PUSHES_PER_PERSON_DAY = 2
MUTED_KEY = "discovery_muted_categories"
DIGEST_OFF_KEY = "discovery_digest_off"
QUEUE_KEY = "disc:nmq"
QUEUE_TTL = 2 * 86_400
POOL_KEY = "disc:dg:{tenant}"
POOL_INDEX = "disc:dgi"
POOL_TTL = 3 * 86_400
POOL_MAX = 20
LISTINGS_PER_RUN = 20
TOP_CREATORS_PER_LISTING = 200
DIGEST_SIZE = 3


def in_quiet_hours(now: Any = None) -> bool:
    local = (now or utc_now()) + timedelta(hours=6)
    return local.hour >= 21 or local.hour < 9


def decide(
    value_paisa: float,
    *,
    muted: bool,
    quiet: bool,
    pushed_today: int,
    theta: float = PUSH_THETA_PAISA,
    cap: int = MATCH_PUSHES_PER_PERSON_DAY,
) -> str:
    """``PUSH`` / ``DIGEST`` / ``DROP`` for one (creator, new deal)."""
    if muted or value_paisa < DIGEST_FLOOR_PAISA:
        return "DROP"
    if value_paisa >= theta and not quiet and pushed_today < cap:
        return "PUSH"
    return "DIGEST"


def _person_key(user_id: object) -> str:
    return f"disc:np:{user_id}:{business_date().isoformat()}"


async def queue_new_match(listing_id: uuid.UUID) -> None:
    """Once per deal: the first time it is seen live."""
    cache = get_cache()
    try:
        if await cache.set_if_absent(f"disc:nmq:seen:{listing_id}", "1", ttl_seconds=30 * 86_400):
            await cache.list_push(QUEUE_KEY, [str(listing_id)], ttl_seconds=QUEUE_TTL)
    except Exception:
        log.warning("new match not queued", exc_info=True)


async def _members(db: AsyncSession, tenant_ids: Iterable[str]) -> dict[str, list[str]]:
    from app.tenants.models import TenantUser

    ids = [uuid.UUID(t) for t in tenant_ids]
    out: dict[str, list[str]] = {}
    with allow_cross_tenant("discovery: who belongs to a creator workspace"):
        for start in range(0, len(ids), 1000):
            rows = (
                await db.execute(
                    sa.select(TenantUser.tenant_id, TenantUser.user_id).where(
                        TenantUser.tenant_id.in_(ids[start : start + 1000]),
                        TenantUser.is_active.is_(True),
                    )
                )
            ).all()
            for tenant_id, user_id in rows:
                out.setdefault(str(tenant_id), []).append(str(user_id))
    return out


async def _tenant_settings(
    db: AsyncSession, tenant_ids: Iterable[str]
) -> dict[str, dict[str, Any]]:
    from app.tenants.models import Tenant

    ids = [uuid.UUID(t) for t in tenant_ids]
    out: dict[str, dict[str, Any]] = {}
    for start in range(0, len(ids), 1000):
        rows = (
            await db.execute(
                sa.select(Tenant.id, Tenant.settings).where(
                    Tenant.id.in_(ids[start : start + 1000])
                )
            )
        ).all()
        for tenant_id, settings in rows:
            out[str(tenant_id)] = dict(settings or {})
    return out


async def _pushed(people: Iterable[str]) -> dict[str, int]:
    cache = get_cache()
    out: dict[str, int] = {}
    for person in set(people):
        try:
            out[person] = int(await cache.get(_person_key(person)) or 0)
        except Exception:
            out[person] = MATCH_PUSHES_PER_PERSON_DAY
    return out


async def _pool_add(tenant_id: str, listing_id: str, value: float) -> None:
    cache = get_cache()
    key = POOL_KEY.format(tenant=tenant_id)
    try:
        raw = await cache.get(key)
        pool: list[dict[str, Any]] = json.loads(raw) if raw else []
        pool = [p for p in pool if p.get("l") != listing_id]
        pool.append({"l": listing_id, "v": round(value, 2), "at": utc_now().isoformat()})
        pool = sorted(pool, key=lambda p: p["v"], reverse=True)[:POOL_MAX]
        await cache.set(key, json.dumps(pool, separators=(",", ":")), ttl_seconds=POOL_TTL)
        await cache.list_push(POOL_INDEX, [tenant_id], ttl_seconds=POOL_TTL)
    except Exception:
        log.warning("digest pool not written", exc_info=True)


async def _flag_on(db: AsyncSession) -> bool:
    from app.common.feature_flags import FeatureFlagService, FlagKey

    return await FeatureFlagService(db).is_enabled(FlagKey.MARKET_DIGEST_ENABLED)


async def _match_listing(db: AsyncSession, listing_id: uuid.UUID) -> dict[str, int]:
    """Score one new live deal for the creators it fits; push, pool or drop each."""
    from app.discovery.features import item_from_record, listing_records
    from app.discovery.recommend import (
        _creator_records,
        _creators,
        _seller_exclusions,
        _sketches,
        _viewer,
    )
    from app.discovery.scoring import stage_a_predict
    from app.discovery.vectors import fallback_sketch, mean
    from app.market.models import MarketListing, MarketPublicListing
    from app.market.notify import _notify
    from app.tenants.models import test_tenant_ids

    counts = {"push": 0, "digest": 0, "drop": 0}
    public = await db.scalar(
        sa.select(MarketPublicListing).where(MarketPublicListing.id == listing_id)
    )
    if public is None:
        return counts
    with allow_cross_tenant("discovery: the seller of a new deal"):
        listing = await db.get(MarketListing, listing_id)
    if listing is None:
        return counts
    settings = get_settings()
    records = await listing_records(db, settings, [listing_id])
    if str(listing_id) not in records:
        return counts
    item = item_from_record(records[str(listing_id)])
    exclude = await _seller_exclusions(db, listing.tenant_id, listing_id)
    # A test shop's deal is hidden from real creators: only test creators hear of it.
    tests = {str(tenant_id) for tenant_id in await db.scalars(test_tenant_ids())}
    only = tests if str(listing.tenant_id) in tests else None
    creators = [
        c
        for c in await _creators(db, exclude)
        if (only is None or c.tenant_id in only)
        and c.level >= item.min_level
        and (not item.districts or set(item.districts) & set(c.districts))
    ]
    if not creators:
        return counts
    sketches = await _sketches(db, [c.tenant_id for c in creators])
    for pick in creators:
        pick.sketch = sketches.get(pick.tenant_id) or (
            mean([fallback_sketch(n) for n in pick.niches]) if pick.niches else None
        )
    crecords = await _creator_records(db, [c.tenant_id for c in creators])
    for pick in creators:
        _p_open, p_take, sales, _a = stage_a_predict(
            _viewer(pick, crecords.get(pick.tenant_id, {})), item
        )
        pick.score = p_take * sales * item.per_delivered_paisa
    top = sorted(creators, key=lambda c: c.score, reverse=True)[:TOP_CREATORS_PER_LISTING]
    members = await _members(db, [c.tenant_id for c in top])
    tenant_settings = await _tenant_settings(db, [c.tenant_id for c in top])
    pushed = await _pushed(p for c in top for p in members.get(c.tenant_id, []))
    quiet = in_quiet_hours()
    cache = get_cache()
    for pick in top:
        people = members.get(pick.tenant_id, [])
        muted = item.category in (tenant_settings.get(pick.tenant_id, {}).get(MUTED_KEY) or [])
        choice = decide(
            pick.score,
            muted=muted,
            quiet=quiet,
            pushed_today=max((pushed.get(p, 0) for p in people), default=0),
        )
        if choice == "PUSH":
            from app.discovery.feed import chip_text

            chip = chip_text(
                "AUDIENCE_MATCH" if item.category in pick.niches else "NEW", item.category
            )
            await _notify(
                uuid.UUID(pick.tenant_id),
                kind="MARKET_NEW_MATCH",
                params={
                    "deal": listing.title_en,
                    "deal_bn": listing.title_bn or listing.title_en,
                    "per_order_paisa": item.per_delivered_paisa,
                    "reason": chip["en"],
                    "reason_bn": chip["bn"],
                },
                dedupe_key=f"nm:{listing_id}:{pick.tenant_id}",
                entity_type="market_listing",
                entity_id=listing_id,
                target={
                    "route": "market_studio_feed",
                    "listing_id": str(listing_id),
                    "surface": "push",
                },
            )
            for person in people:
                pushed[person] = pushed.get(person, 0) + 1
                try:
                    await cache.incr_with_ttl(_person_key(person), ttl_seconds=2 * 86_400)
                except Exception:
                    log.warning("match push counter not written", exc_info=True)
        elif choice == "DIGEST":
            await _pool_add(pick.tenant_id, str(listing_id), pick.score)
        counts[choice.lower()] += 1
    return counts


async def discovery_new_matches(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Every 10 minutes: score newly live deals for creators (push, digest or drop)."""
    from app.db.session import system_session

    async with system_session("discovery: new-match flag") as db:
        if not await _flag_on(db):
            return {"skipped": "market_digest_enabled off"}
    report: dict[str, Any] = {"listings": 0, "push": 0, "digest": 0, "drop": 0}
    async with RateLimiter().lock("discovery_new_matches", ttl_seconds=900) as acquired:
        if not acquired:
            return {"skipped": "locked"}
        ids = await get_cache().list_pop(QUEUE_KEY, LISTINGS_PER_RUN)
        for raw in ids:
            try:
                listing_id = uuid.UUID(raw)
            except ValueError:
                continue
            async with system_session("discovery: new match") as db:
                counts = await _match_listing(db, listing_id)
            report["listings"] += 1
            for key, value in counts.items():
                report[key] += value
    if report["listings"]:
        log.info("discovery new matches", extra=report)
    return report


# ------------------------------------------------------------------ digest ---


async def _creator_digest(db: AsyncSession, tenant_ids: Sequence[str]) -> int:
    from app.discovery.features import viewer_context
    from app.market.models import MarketPublicListing
    from app.market.notify import _notify

    cache = get_cache()
    settings_by_tenant = await _tenant_settings(db, tenant_ids)
    sent = 0
    today = business_date().isoformat()
    for tenant_id in tenant_ids:
        try:
            raw = await cache.get(POOL_KEY.format(tenant=tenant_id))
            await cache.delete(POOL_KEY.format(tenant=tenant_id))
        except Exception:
            log.warning("digest pool not read", exc_info=True)
            continue
        if not raw or settings_by_tenant.get(tenant_id, {}).get(DIGEST_OFF_KEY):
            continue
        pool = json.loads(raw)
        context = await viewer_context(db, uuid.UUID(tenant_id))
        wanted = [
            p["l"]
            for p in pool
            if p["l"] not in context.contracted and p["l"] not in context.hidden
        ]
        if not wanted:
            continue
        live = {
            str(row.id): row
            for row in (
                await db.scalars(
                    sa.select(MarketPublicListing).where(
                        MarketPublicListing.id.in_([uuid.UUID(i) for i in wanted])
                    )
                )
            ).all()
        }
        top = [live[i] for i in wanted if i in live][:DIGEST_SIZE]
        if not top:
            continue
        await _notify(
            uuid.UUID(tenant_id),
            kind="MARKET_DIGEST",
            params={
                "side": "CREATOR",
                "count": len(top),
                "first": top[0].title_en,
                "first_bn": top[0].title_bn or top[0].title_en,
            },
            dedupe_key=f"dg:{tenant_id}:{today}",
            entity_type="market_listing",
            entity_id=top[0].id,
            target={
                "route": "market_studio_feed",
                "surface": "digest",
                "listing_ids": [str(t.id) for t in top],
            },
        )
        sent += 1
    return sent


async def _new_creator_matches(db: AsyncSession) -> dict[str, int]:
    """Verified creators who finished onboarding in the last day and whose niches include a
    category the seller has a live deal in; test creators count only for test shops."""
    from datetime import timedelta

    from app.creators.models import CreatorProfile
    from app.market.models import ListingStatus, MarketListing
    from app.tenants.models import NetworkStatus, Tenant

    since = utc_now() - timedelta(days=1)
    with allow_cross_tenant("discovery: new creators matching sellers' deals"):
        creators = (
            await db.execute(
                sa.select(CreatorProfile.niches, Tenant.is_test)
                .join(Tenant, Tenant.id == CreatorProfile.tenant_id)
                .where(
                    CreatorProfile.onboarding_completed_at >= since,
                    Tenant.network_status == NetworkStatus.APPROVED.value,
                )
            )
        ).all()
        if not creators:
            return {}
        listings = (
            await db.execute(
                sa.select(MarketListing.tenant_id, MarketListing.category, Tenant.is_test)
                .join(Tenant, Tenant.id == MarketListing.tenant_id)
                .where(MarketListing.status == ListingStatus.ACTIVE.value)
                .distinct()
            )
        ).all()
    categories: dict[str, set[str]] = {}
    test_shop: dict[str, bool] = {}
    for tenant_id, category, is_test in listings:
        categories.setdefault(str(tenant_id), set()).add(category)
        test_shop[str(tenant_id)] = bool(is_test)
    out: dict[str, int] = {}
    for seller, cats in categories.items():
        n = sum(
            1
            for niches, is_test in creators
            if (not is_test or test_shop[seller]) and cats & set(niches or [])
        )
        if n:
            out[seller] = n
    return out


async def _seller_digest(db: AsyncSession) -> int:
    from app.market.deal_models import (
        ApplicationState,
        MarketApplication,
        MarketSampleRequest,
        SampleState,
    )
    from app.market.notify import _notify
    from app.market_ledger.models import UNPAID_STATEMENT_STATES, MarketStatement

    todo: dict[str, dict[str, int]] = {}
    with allow_cross_tenant("discovery: sellers' open creator to-dos"):
        for key, model, column, state in (
            (
                "applications",
                MarketApplication,
                MarketApplication.seller_tenant_id,
                MarketApplication.state == str(ApplicationState.PENDING),
            ),
            (
                "samples",
                MarketSampleRequest,
                MarketSampleRequest.seller_tenant_id,
                MarketSampleRequest.state == str(SampleState.PENDING),
            ),
            (
                "statements",
                MarketStatement,
                MarketStatement.seller_tenant_id,
                MarketStatement.state.in_([str(s) for s in UNPAID_STATEMENT_STATES]),
            ),
        ):
            rows = (
                await db.execute(
                    sa.select(column, sa.func.count())
                    .select_from(model)
                    .where(state)
                    .group_by(column)
                )
            ).all()
            for tenant_id, count in rows:
                todo.setdefault(str(tenant_id), {})[key] = int(count or 0)
    # Analytics M10: "N new creators match your deals" joins the same once-a-day notice.
    for tenant_id, count in (await _new_creator_matches(db)).items():
        todo.setdefault(tenant_id, {})["new_matches"] = count
    settings_by_tenant = await _tenant_settings(db, todo)
    today = business_date().isoformat()
    sent = 0
    for tenant_id, counts in todo.items():
        if settings_by_tenant.get(tenant_id, {}).get(DIGEST_OFF_KEY) or not any(counts.values()):
            continue
        await _notify(
            uuid.UUID(tenant_id),
            kind="MARKET_DIGEST",
            params={"side": "SELLER", **counts},
            dedupe_key=f"dg:{tenant_id}:{today}",
            entity_type="market_digest",
            entity_id=None,
            target={"route": "market_seller", "surface": "digest"},
        )
        sent += 1
    return sent


async def market_digest(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 (10:00 BDT): the creator digest and the seller to-dos."""
    from app.db.session import system_session

    async with system_session("discovery: digest flag") as db:
        if not await _flag_on(db):
            return {"skipped": "market_digest_enabled off"}
    report: dict[str, Any] = {"creators": 0, "sellers": 0}
    async with RateLimiter().lock("market_digest", ttl_seconds=1800) as acquired:
        if not acquired:
            return {"skipped": "locked"}
        cache = get_cache()
        seen: list[str] = []
        while True:
            batch = await cache.list_pop(POOL_INDEX, 2000)
            seen.extend(batch)
            if len(batch) < 2000 or len(seen) >= 50_000:
                break
        creators = list(dict.fromkeys(seen))
        for start in range(0, len(creators), 200):
            async with system_session("discovery: creator digest") as db:
                report["creators"] += await _creator_digest(db, creators[start : start + 200])
        async with system_session("discovery: seller to-dos") as db:
            report["sellers"] = await _seller_digest(db)
    log.info("market digest", extra=report)
    return report
