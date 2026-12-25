"""``discovery_stats_nightly`` (02:00 BDT; V5 spec §4.4, §4.8, §4.9, §8).

Writes ``discovery_entity_stats`` from source rows, every query bounded:

* LISTING: 30-day impressions/opens/takes (from ``discovery_item_daily``),
  impressions since going live, κ (the listing's Gamma–Poisson delivered rate
  over the global one, clamped to [0.3, 3]), trending z;
* CATEGORY: Beta priors for open and take rates by method of moments over
  listings with ≥ 100 impressions (fallbacks Beta(2, 38) / Beta(1, 9));
* SELLER: Wilson lower bound of the delivered rate over finished parcels
  (180 days), application approvals/declines;
* CREATOR: delivered orders and exposure in 30 contract-days (90 days);
* GLOBAL ``exposure``: exposure Gini for listings and creators (alert > 0.7).

Then it writes the ``sales`` head's samples for contracts that reached 30
days (label = delivered orders, ``exposure_days`` = days active) and rebuilds
the feature records the feeds read.

WP-M6.1 trust (:mod:`app.reviews.nightly`) runs in the same session: due
reviews revealed, Bayesian ratings, creator levels (+ history and the
``market.creator.level_changed`` event), seller badges and this month's
opt-in leaderboard. Its numbers are merged into the CREATOR and SELLER rows
and the ``leaderboard:<YYYY-MM>`` GLOBAL row; the projection rebuild at
02:15 BDT copies them to the public pages.
"""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import business_date, utc_now
from app.core.config import get_settings
from app.core.logging import get_logger
from app.discovery.budget import CHUNK_ROWS, JobBudget
from app.discovery.models import DiscoveryEntityStats, DiscoveryItemDaily, DiscoverySample
from app.discovery.scoring import (
    FALLBACK_OPEN_PRIOR,
    FALLBACK_TAKE_PRIOR,
    RATE_ALPHA0,
    RATE_BETA0,
    method_of_moments,
    wilson_lower_bound,
)

__all__ = ["discovery_stats_nightly", "gini", "trending_scores", "upsert_stats"]

log = get_logger(__name__)

PRIOR_MIN_IMPRESSIONS = 100
PRIOR_MIN_OPENS = 20
SELLER_MIN_PARCELS = 20
GINI_ALERT = 0.7
EXPOSURE_DAYS = 90


def gini(values: Sequence[float]) -> float:
    ordered = sorted(max(0.0, v) for v in values)
    n = len(ordered)
    total = sum(ordered)
    if n == 0 or total == 0:
        return 0.0
    weighted = sum((i + 1) * v for i, v in enumerate(ordered))
    return (2 * weighted) / (n * total) - (n + 1) / n


def trending_scores(
    values: dict[str, float], *, apart: frozenset[str] = frozenset()
) -> dict[str, float]:
    """§4.9: ``z = (x − μ)/σ`` with ``x = takes_24h + 3·delivered_7d/7`` across live
    listings, Bayesian-smoothed by one pseudo-observation of variance (σ² + 1).
    ``apart``: listings that get a score and do not move the average (test shops)."""
    xs = [x for key, x in values.items() if key not in apart] or list(values.values())
    if not xs:
        return {}
    mu = sum(xs) / len(xs)
    var = sum((x - mu) ** 2 for x in xs) / max(1, len(xs) - 1)
    scale = math.sqrt(var + 1.0)
    return {key: (x - mu) / scale for key, x in values.items()}


async def upsert_stats(
    db: AsyncSession, entity_type: str, rows: dict[str, dict[str, Any]], *, windows: Any = None
) -> int:
    keys = list(rows)
    written = 0
    for start in range(0, len(keys), CHUNK_ROWS):
        chunk = keys[start : start + CHUNK_ROWS]
        existing = {
            row.entity_id: row
            for row in (
                await db.scalars(
                    sa.select(DiscoveryEntityStats).where(
                        DiscoveryEntityStats.entity_type == entity_type,
                        DiscoveryEntityStats.entity_id.in_(chunk),
                    )
                )
            ).all()
        }
        for key in chunk:
            row = existing.get(key)
            if row is None:
                row = DiscoveryEntityStats(entity_type=entity_type, entity_id=key)
                db.add(row)
            row.params = rows[key]
            row.windows = (windows or {}).get(key, {}) if isinstance(windows, dict) else {}
            written += 1
        await db.flush()
    return written


def _active_days(
    started: datetime | None, ended: datetime | None, since: datetime, now: datetime
) -> float:
    if started is None:
        return 0.0
    start = max(started, since)
    end = min(ended or now, now)
    return max(0.0, (end - start).total_seconds() / 86_400)


async def _listing_counters(
    db: AsyncSession, listing_ids: Iterable[uuid.UUID]
) -> dict[str, dict[str, Any]]:
    today = business_date()
    since = today - timedelta(days=30)
    ids = list(listing_ids)
    out: dict[str, dict[str, Any]] = defaultdict(dict)
    for start in range(0, len(ids), CHUNK_ROWS):
        chunk = ids[start : start + CHUNK_ROWS]
        rows = (
            await db.execute(
                sa.select(
                    DiscoveryItemDaily.entity_id,
                    sa.func.sum(DiscoveryItemDaily.impressions),
                    sa.func.sum(DiscoveryItemDaily.opens),
                    sa.func.sum(DiscoveryItemDaily.takes),
                )
                .where(
                    DiscoveryItemDaily.entity_type == "LISTING",
                    DiscoveryItemDaily.surface == "all",
                    DiscoveryItemDaily.day >= since,
                    DiscoveryItemDaily.entity_id.in_(chunk),
                )
                .group_by(DiscoveryItemDaily.entity_id)
            )
        ).all()
        for entity_id, impressions, opens, takes in rows:
            out[str(entity_id)].update(
                impressions_30d=int(impressions or 0),
                opens_30d=int(opens or 0),
                takes_30d=int(takes or 0),
            )
        recent = (
            await db.execute(
                sa.select(
                    DiscoveryItemDaily.entity_id,
                    DiscoveryItemDaily.day,
                    DiscoveryItemDaily.impressions,
                    DiscoveryItemDaily.takes,
                    DiscoveryItemDaily.delivered,
                ).where(
                    DiscoveryItemDaily.entity_type == "LISTING",
                    DiscoveryItemDaily.surface == "all",
                    DiscoveryItemDaily.day >= today - timedelta(days=7),
                    DiscoveryItemDaily.entity_id.in_(chunk),
                )
            )
        ).all()
        for entity_id, day, impressions, takes, delivered in recent:
            entry = out[str(entity_id)]
            entry.setdefault("delivered_7d", 0)
            entry.setdefault("takes_24h", 0)
            entry["delivered_7d"] += int(delivered or 0)
            if day >= today - timedelta(days=1):
                entry["takes_24h"] += int(takes or 0)
            entry.setdefault("by_day", {})[day.isoformat()] = int(impressions or 0)
    return out


async def _live_listings(db: AsyncSession) -> list[tuple[uuid.UUID, uuid.UUID, str, Any]]:
    from app.db.tenancy import allow_cross_tenant
    from app.market.models import ListingStatus, MarketListing

    with allow_cross_tenant("discovery stats: every live listing"):
        return [
            (row[0], row[1], row[2], row[3])
            for row in (
                await db.execute(
                    sa.select(
                        MarketListing.id,
                        MarketListing.tenant_id,
                        MarketListing.category,
                        MarketListing.published_at,
                    ).where(MarketListing.status == ListingStatus.ACTIVE)
                )
            ).all()
        ]


async def _contracts(db: AsyncSession, since: datetime) -> list[tuple[Any, ...]]:
    from app.market.deal_models import MarketContract

    out: list[tuple[Any, ...]] = []
    last = uuid.UUID(int=0)
    while True:
        rows = (
            await db.execute(
                sa.select(
                    MarketContract.id,
                    MarketContract.creator_tenant_id,
                    MarketContract.listing_id,
                    MarketContract.seller_tenant_id,
                    MarketContract.started_at,
                    MarketContract.ended_at,
                )
                .where(
                    sa.or_(MarketContract.ended_at.is_(None), MarketContract.ended_at >= since),
                    MarketContract.id > last,
                )
                .order_by(MarketContract.id)
                .limit(CHUNK_ROWS)
            )
        ).all()
        if not rows:
            break
        out.extend(tuple(row) for row in rows)
        last = rows[-1][0]
        if len(rows) < CHUNK_ROWS:
            break
    return out


async def _delivered(db: AsyncSession, since: datetime) -> list[tuple[Any, ...]]:
    """``(contract_id, creator, earned_at)`` of commissions that reached EARNED."""
    from app.commissions.models import CommissionState, MarketCommission

    earned = [
        CommissionState.EARNED,
        CommissionState.RELEASABLE,
        CommissionState.RELEASED,
        CommissionState.STATEMENTED,
        CommissionState.SETTLED,
        CommissionState.PAID_OUT,
    ]
    out: list[tuple[Any, ...]] = []
    last = uuid.UUID(int=0)
    while True:
        rows = (
            await db.execute(
                sa.select(
                    MarketCommission.id,
                    MarketCommission.contract_id,
                    MarketCommission.creator_tenant_id,
                    MarketCommission.earned_at,
                )
                .where(
                    MarketCommission.state.in_([str(s) for s in earned]),
                    MarketCommission.earned_at >= since,
                    MarketCommission.id > last,
                )
                .order_by(MarketCommission.id)
                .limit(CHUNK_ROWS)
            )
        ).all()
        if not rows:
            break
        out.extend((contract, creator, at) for _, contract, creator, at in rows)
        last = rows[-1][0]
        if len(rows) < CHUNK_ROWS:
            break
    return out


async def _seller_stats(db: AsyncSession, sellers: set[uuid.UUID]) -> dict[str, dict[str, Any]]:
    from app.consignments.models import Consignment, ConsignmentStatus
    from app.market.deal_models import ApplicationState, MarketApplication

    finished = [str(s) for s in ConsignmentStatus if s.is_terminal]
    delivered = [str(s) for s in ConsignmentStatus if s.is_terminal and s.produces_collectible]
    since = utc_now() - timedelta(days=180)
    out: dict[str, dict[str, Any]] = {}
    ids = sorted(sellers)
    for start in range(0, len(ids), 500):
        chunk = ids[start : start + 500]
        rows = (
            await db.execute(
                sa.select(
                    Consignment.tenant_id,
                    sa.func.count(),
                    sa.func.count().filter(Consignment.status.in_(delivered)),
                )
                .where(
                    Consignment.tenant_id.in_(chunk),
                    Consignment.status.in_(finished),
                    Consignment.created_at >= since,
                )
                .group_by(Consignment.tenant_id)
            )
        ).all()
        for tenant_id, total, ok in rows:
            total, ok = int(total or 0), int(ok or 0)
            out[str(tenant_id)] = {
                "parcels": total,
                "delivered": ok,
                "delivered_lb": (
                    round(wilson_lower_bound(ok, total), 4) if total >= SELLER_MIN_PARCELS else None
                ),
            }
        decisions = (
            await db.execute(
                sa.select(
                    MarketApplication.seller_tenant_id, MarketApplication.state, sa.func.count()
                )
                .where(
                    MarketApplication.seller_tenant_id.in_(chunk),
                    MarketApplication.state.in_(
                        [str(ApplicationState.APPROVED), str(ApplicationState.DECLINED)]
                    ),
                )
                .group_by(MarketApplication.seller_tenant_id, MarketApplication.state)
            )
        ).all()
        for tenant_id, state, count in decisions:
            entry = out.setdefault(str(tenant_id), {"delivered_lb": None})
            key = "approved" if state == ApplicationState.APPROVED else "declined"
            entry[key] = int(count or 0)
    return out


async def _trust(
    db: AsyncSession,
    now: datetime,
    sellers: set[uuid.UUID],
    seller_rows: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """WP-M6.1: reviews, ratings, levels, badges and the leaderboard, as
    ``{"CREATOR": {...}, "SELLER": {...}, "board": {...}, ...}``."""
    from app.creators.models import CreatorLevelHistory
    from app.reviews import nightly

    revealed = await nightly.reveal_due(db, now)
    rated = await nightly.ratings(db, now)
    before = int(await db.scalar(sa.select(sa.func.count()).select_from(CreatorLevelHistory)) or 0)
    levels = await nightly.creator_levels(db, now)
    after = int(await db.scalar(sa.select(sa.func.count()).select_from(CreatorLevelHistory)) or 0)
    board, ranks = await nightly.leaderboard(db, now)
    creators: dict[str, dict[str, Any]] = {}
    for key in set(levels) | set(rated["CREATOR"]):
        creators[key] = {
            **levels.get(key, {}),
            **rated["CREATOR"].get(key, {}),
            "leaderboard": ranks.get(key),
        }
    rated_sellers = {uuid.UUID(key) for key in rated["SELLER"]}
    trust = await nightly.seller_trust(db, sellers | rated_sellers, seller_rows, now)
    for key, values in rated["SELLER"].items():
        trust.setdefault(key, {}).update(values)
    return {
        "CREATOR": creators,
        "SELLER": trust,
        "board": board,
        "levels_changed": after - before,
        "revealed": revealed,
    }


async def _sales_samples(
    db: AsyncSession,
    contracts: Sequence[tuple[Any, ...]],
    delivered_by_contract: dict[Any, list[Any]],
) -> int:
    """One ``sales`` row per contract once it reached 30 days (or ended sooner)."""
    from app.discovery.features import item_from_record, listing_records
    from app.discovery.learned import featurize
    from app.discovery.rollup import _viewers

    now = utc_now()
    due: list[tuple[Any, ...]] = []
    for contract_id, creator, listing, _seller, started, ended in contracts:
        if started is None:
            continue
        age = (now - started).total_seconds() / 86_400
        if 30 <= age < 31 or (ended is not None and (now - ended).total_seconds() < 86_400):
            due.append((contract_id, creator, listing, started, ended))
    if not due:
        return 0
    existing = set(
        (
            await db.execute(
                sa.select(DiscoverySample.viewer_tenant_id, DiscoverySample.listing_id).where(
                    DiscoverySample.head == "sales",
                    DiscoverySample.listing_id.in_({row[2] for row in due}),
                )
            )
        )
        .tuples()
        .all()
    )
    settings = get_settings()
    records = await listing_records(db, settings, sorted({row[2] for row in due}))
    viewers = await _viewers(db, {str(row[1]) for row in due})
    written = 0
    from app.discovery.learned import base_margins

    for contract_id, creator, listing, started, ended in due:
        if (creator, listing) in existing:
            continue
        record = records.get(str(listing))
        viewer = viewers.get(str(creator))
        if record is None or viewer is None:
            continue
        item = item_from_record(record)
        window_end = min(started + timedelta(days=30), ended or now, now)
        days = max(1, round((window_end - started).total_seconds() / 86_400))
        label = sum(
            1 for at in delivered_by_contract.get(contract_id, []) if at and at <= window_end
        )
        db.add(
            DiscoverySample(
                head="sales",
                viewer_tenant_id=creator,
                listing_id=listing,
                feature_ids=featurize(viewer, item, surface="for_you"),
                label=label,
                weight_milli=1000,
                exposure_days=days,
                base_milli=round(base_margins(viewer, item)["sales"] * 1000),
                served_at=started,
            )
        )
        written += 1
    await db.flush()
    return written


async def discovery_stats_nightly(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 (02:00 BDT)."""
    import json

    from app.common.cache import get_cache
    from app.db.session import system_session
    from app.discovery.features import LISTING_TTL, build_listing_records
    from app.tenants.models import test_tenant_ids

    settings = get_settings()
    budget = JobBudget.for_job("discovery_stats_nightly", settings)
    now = utc_now()
    since = now - timedelta(days=EXPOSURE_DAYS)
    report: dict[str, Any] = {}
    async with system_session("discovery: nightly stats") as db:
        live = await _live_listings(db)
        counters = await _listing_counters(db, [row[0] for row in live])
        contracts = await _contracts(db, since)
        delivered = await _delivered(db, since)

        delivered_by_contract: dict[Any, list[Any]] = defaultdict(list)
        for contract_id, _creator, earned_at in delivered:
            delivered_by_contract[contract_id].append(earned_at)
        listing_of = {row[0]: row[2] for row in contracts}
        # A test shop's deals keep their own numbers and stay out of every shared one.
        tests = set(await db.scalars(test_tenant_ids()))
        apart = frozenset(
            {str(row[0]) for row in live if row[1] in tests}
            | {str(row[2]) for row in contracts if row[3] in tests}
        )
        creator_delivered: dict[str, int] = defaultdict(int)
        creator_exposure: dict[str, float] = defaultdict(float)
        listing_delivered: dict[str, int] = defaultdict(int)
        listing_exposure: dict[str, float] = defaultdict(float)
        for _contract, creator, listing, _seller, started, ended in contracts:
            days = _active_days(started, ended, since, now)
            creator_exposure[str(creator)] += days / 30
            listing_exposure[str(listing)] += days / 30
        for contract_id, creator, _at in delivered:
            creator_delivered[str(creator)] += 1
            listing = listing_of.get(contract_id)
            if listing is not None:
                listing_delivered[str(listing)] += 1
        global_rate = (
            RATE_ALPHA0 + sum(n for key, n in listing_delivered.items() if key not in apart)
        ) / (RATE_BETA0 + sum(n for key, n in listing_exposure.items() if key not in apart))

        # Category priors from listings with enough impressions.
        open_rates: dict[str, list[float]] = defaultdict(list)
        take_rates: dict[str, list[float]] = defaultdict(list)
        for listing_id, _seller, category, _published in live:
            if str(listing_id) in apart:
                continue
            entry = counters.get(str(listing_id), {})
            imps = entry.get("impressions_30d", 0)
            opens = entry.get("opens_30d", 0)
            if imps >= PRIOR_MIN_IMPRESSIONS:
                open_rates[category].append(opens / imps)
            if opens >= PRIOR_MIN_OPENS:
                take_rates[category].append(entry.get("takes_30d", 0) / opens)
        categories = {row[2] for row in live}
        category_rows = {
            category: {
                "open_prior": list(method_of_moments(open_rates[category]) or FALLBACK_OPEN_PRIOR),
                "take_prior": list(method_of_moments(take_rates[category]) or FALLBACK_TAKE_PRIOR),
                "listings": len(open_rates[category]),
            }
            for category in categories
        }
        report["categories"] = await upsert_stats(db, "CATEGORY", category_rows)

        trend_inputs = {
            str(listing_id): counters.get(str(listing_id), {}).get("takes_24h", 0)
            + 3 * counters.get(str(listing_id), {}).get("delivered_7d", 0) / 7
            for listing_id, *_ in live
        }
        trending = trending_scores(trend_inputs, apart=apart)
        listing_rows: dict[str, dict[str, Any]] = {}
        for listing_id, _seller, _category, published in live:
            key = str(listing_id)
            entry = counters.get(key, {})
            rate = (RATE_ALPHA0 + listing_delivered.get(key, 0)) / (
                RATE_BETA0 + listing_exposure.get(key, 0.0)
            )
            live_impressions = 0
            if published is not None:
                start_day = business_date(at=published)
                live_impressions = sum(
                    count
                    for day, count in (entry.get("by_day") or {}).items()
                    if day >= start_day.isoformat()
                )
            listing_rows[key] = {
                "impressions_30d": entry.get("impressions_30d", 0),
                "opens_30d": entry.get("opens_30d", 0),
                "takes_30d": entry.get("takes_30d", 0),
                "live_impressions": live_impressions,
                "delivered": listing_delivered.get(key, 0),
                "exposure_30d": round(listing_exposure.get(key, 0.0), 3),
                "kappa": round(max(0.3, min(3.0, rate / global_rate)), 4) if global_rate else 1.0,
                "trending_z": round(trending.get(key, 0.0), 4),
            }
        report["listings"] = await upsert_stats(db, "LISTING", listing_rows)
        if budget.exhausted():
            return {**report, **budget.report()}

        sellers = {row[1] for row in live} | {row[3] for row in contracts}
        seller_rows = await _seller_stats(db, sellers)
        trust = await _trust(db, now, sellers, seller_rows)
        for seller, values in trust["SELLER"].items():
            seller_rows.setdefault(seller, {"delivered_lb": None}).update(values)
        report["sellers"] = await upsert_stats(db, "SELLER", seller_rows)
        creators = set(creator_exposure) | set(creator_delivered) | set(trust["CREATOR"])
        report["creators"] = await upsert_stats(
            db,
            "CREATOR",
            {
                creator: {
                    "delivered": creator_delivered.get(creator, 0),
                    "exposure_30d": round(creator_exposure.get(creator, 0.0), 3),
                    **trust["CREATOR"].get(creator, {}),
                }
                for creator in creators
            },
        )
        report["leaderboard"] = await upsert_stats(
            db, "GLOBAL", {f"leaderboard:{trust['board']['month']}": trust["board"]}
        )
        report["levels_changed"] = trust["levels_changed"]
        report["reviews_revealed"] = trust["revealed"]
        # WP-M6.3: referral boosts follow the same night's commission states.
        from app.creators.referrals import qualify_referrals

        report["referrals"] = await qualify_referrals(db, now)
        listing_gini = gini(
            [float(row["impressions_30d"]) for key, row in listing_rows.items() if key not in apart]
        )
        started_30d: dict[str, int] = defaultdict(int)
        for _contract, creator, _listing, seller, started, _ended in contracts:
            if seller in tests or creator in tests:
                continue
            if started and started >= now - timedelta(days=30):
                started_30d[str(creator)] += 1
        creator_gini = gini([float(v) for v in started_30d.values()])
        exposure = {
            "listing_gini": round(listing_gini, 4),
            "creator_gini": round(creator_gini, 4),
            "day": business_date().isoformat(),
        }
        await upsert_stats(db, "GLOBAL", {"exposure": exposure})
        if listing_gini > GINI_ALERT or creator_gini > GINI_ALERT:
            log.error("discovery exposure Gini above 0.7", extra=exposure)
        report["exposure"] = exposure
        report["sales_samples"] = await _sales_samples(db, contracts, delivered_by_contract)
        # Analytics M5: the seller heads' samples (invite accepted; delivered in 30 days).
        from app.discovery.seller_feed import seller_samples

        report["seller_samples"] = await seller_samples(db, now)

    # Fresh feature records for every live listing (chunks of 500).
    cache = get_cache()
    refreshed = 0
    ids = [row[0] for row in live]
    for start in range(0, len(ids), 500):
        if budget.exhausted():
            break
        async with system_session("discovery: feature records") as db:
            records = await build_listing_records(db, settings, ids[start : start + 500])
        for key, record in records.items():
            try:
                await cache.set(f"mkt:f:l:{key}", json.dumps(record), ttl_seconds=LISTING_TTL)
            except Exception:
                break
            refreshed += 1
    report["records"] = refreshed
    report.update(budget.report())
    log.info("discovery stats", extra={k: v for k, v in report.items() if not isinstance(v, dict)})
    return report
