"""The two price advisors of V6 spec §4.2, with the reads they need.

* :func:`bid_advice` (creator, one open brief item and platform): the creator's
  predicted views for that format, the CPM band and the fair range, and how often
  past bids inside and above such a range were hired.
* :func:`budget_advice` (seller, before publishing): what a budget buys on these
  platforms for this format: creators at the typical price, placement views
  (P10–P90 by simulation over the creators who have view models), clicks (clicks
  per view of settled hires), orders (V5 listing conversion of the shop's deals)
  and delivered orders (the shop's delivered rate, V5 advisor).

Market data only (operator, 2026-12-09): a fair range or a budget answer needs a
benchmark cell with 30 data points, clicks need 30 settled hires with verified
clicks and orders 30 clicks; otherwise the answer says ``NOT_ENOUGH_DATA`` (or the
line is ``None``) and the apps show "not enough data yet".

Both answer with numbers and their sources; neither sets a price.
"""

from __future__ import annotations

import math
import random
import statistics
import uuid
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import business_date, utc_now
from app.db.tenancy import allow_cross_tenant
from app.discovery.hire.models import CreatorMetricModel
from app.discovery.hire.predict import factors_for
from app.discovery.hire.prices import (
    ANY,
    MIN_DATA_POINTS,
    Band,
    acceptance,
    choose_band,
    fair_range,
    load_cells,
    tier_parts,
)
from app.discovery.hire.service import load_factors, load_models, view_prediction
from app.social.port import PLATFORM_CODES

__all__ = ["bid_advice", "budget_advice", "conversion_rate", "ctr_rate"]

ACCEPTANCE_DAYS = 180
ACCEPTANCE_SCAN = 2000
POOL_MAX = 3000
NICHE_POOL_MIN = 5
DRAWS = 500


async def bid_advice(
    db: AsyncSession,
    creator_tenant_id: uuid.UUID,
    fmt: str,
    platform: str,
    *,
    past_bids: bool = True,
) -> dict[str, Any]:
    """``status``: ``NO_API`` (no views to price per view), ``NOT_ENOUGH_DATA`` (no
    benchmark cell with 30 data points: no band, no range), ``NO_PREDICTION`` (the
    band, but no verified views of this creator) or ``OK``. ``past_bids=False`` leaves out
    how often such bids were hired, and its reads."""
    out: dict[str, Any] = {
        "platform": platform,
        "format": fmt,
        "status": "NO_API",
        "prediction": None,
        "cpm": None,
        "fair": None,
        "acceptance": None,
        "min_data_points": MIN_DATA_POINTS,
    }
    if platform not in PLATFORM_CODES:
        return out  # no API, no views: nothing to price per view (H3)
    models = await load_models(db, [creator_tenant_id])
    factors = await load_factors(db)
    model = models.get((creator_tenant_id, platform))
    prediction = view_prediction(model, fmt, factors)
    out["prediction"] = prediction
    band_name, niche = tier_parts(model.tier if model else None)
    cells = await load_cells(db)
    band = choose_band(cells, platform, fmt, band_name, niche)
    if band is None:
        out["status"] = "NOT_ENOUGH_DATA"
        return out
    out["cpm"] = band.as_dict()
    if prediction is None:
        out["status"] = "NO_PREDICTION"
        return out
    out["status"] = "OK"
    fair = fair_range(int(prediction["content"]["median"]), band)
    out["fair"] = fair
    if past_bids:
        out["acceptance"] = await _acceptance(db, fmt, platform, cells, factors, fair)
    return out


async def _acceptance(
    db: AsyncSession,
    fmt: str,
    platform: str,
    cells: dict[Any, Any],
    factors: dict[str, Any],
    fair: dict[str, int],
) -> dict[str, Any] | None:
    """Past FLAT bids on this platform and format that were decided, priced against
    each bidder's own fair middle (today's models and benchmarks)."""
    from app.hire_campaigns.models import BidState, HireCampaignBid
    from app.tenants.models import test_tenant_ids

    since = utc_now() - timedelta(days=ACCEPTANCE_DAYS)
    with allow_cross_tenant("bid advice: decided bids, counted, never shown"):
        rows = (
            await db.execute(
                sa.select(
                    HireCampaignBid.creator_tenant_id,
                    HireCampaignBid.funding_paisa,
                    HireCampaignBid.state,
                )
                .where(
                    HireCampaignBid.platform == platform,
                    HireCampaignBid.format == fmt,
                    HireCampaignBid.pricing_model == "FLAT",
                    HireCampaignBid.state.in_(
                        (BidState.ACCEPTED, BidState.DECLINED, BidState.EXPIRED)
                    ),
                    HireCampaignBid.updated_at >= since,
                    HireCampaignBid.creator_tenant_id.not_in(test_tenant_ids()),
                )
                .order_by(HireCampaignBid.updated_at.desc())
                .limit(ACCEPTANCE_SCAN)
            )
        ).all()
    if not rows:
        return None
    models = await load_models(db, {r[0] for r in rows})
    points: list[tuple[float, bool]] = []
    for creator, price, state in rows:
        model = models.get((creator, platform))
        prediction = view_prediction(model, fmt, factors)
        if prediction is None or not price:
            continue
        band_name, niche = tier_parts(model.tier if model else None)
        band = choose_band(cells, platform, fmt, band_name, niche)
        if band is None:
            continue
        mid = fair_range(int(prediction["content"]["median"]), band)["mid_paisa"]
        points.append((price / mid, state == BidState.ACCEPTED))
    return acceptance(points, fair["high_paisa"] / fair["mid_paisa"])


# --------------------------------------------------------------- budget ---


async def ctr_rate(db: AsyncSession) -> float | None:
    """Clicks per view of settled hires (verified clicks ÷ settle-day views); ``None``
    until 30 settled hires have verified clicks."""
    from app.hires.models import HireSettlement
    from app.tenants.models import test_tenant_ids

    with allow_cross_tenant("budget advice: clicks per view across settled hires"):
        hires, clicks, views = (
            await db.execute(
                sa.select(
                    sa.func.count(),
                    sa.func.coalesce(sa.func.sum(HireSettlement.clicks_verified), 0),
                    sa.func.coalesce(sa.func.sum(HireSettlement.views_settle), 0),
                ).where(
                    HireSettlement.kind == "SETTLED",
                    HireSettlement.views_settle > 0,
                    HireSettlement.clicks_verified.is_not(None),
                    HireSettlement.seller_tenant_id.not_in(test_tenant_ids()),
                )
            )
        ).one()
    if int(hires) < MIN_DATA_POINTS or not views:
        return None
    return float(clicks) / float(views)


async def conversion_rate(db: AsyncSession, seller_tenant_id: uuid.UUID) -> float | None:
    """Orders per click of the shop's own deals over 90 days (V5 counters) from 30
    clicks; with fewer, the network's from 30 clicks; else ``None``."""
    from app.discovery.models import DiscoveryItemDaily
    from app.market.models import MarketListing
    from app.tenants.models import test_tenant_ids

    since = business_date() - timedelta(days=90)
    base = sa.select(
        sa.func.coalesce(sa.func.sum(DiscoveryItemDaily.orders), 0),
        sa.func.coalesce(sa.func.sum(DiscoveryItemDaily.clicks), 0),
    ).where(
        DiscoveryItemDaily.entity_type == "LISTING",
        DiscoveryItemDaily.surface == "all",
        DiscoveryItemDaily.day >= since,
    )
    own = sa.select(MarketListing.id).where(MarketListing.tenant_id == seller_tenant_id)
    orders, clicks = (await db.execute(base.where(DiscoveryItemDaily.entity_id.in_(own)))).one()
    if int(clicks) < MIN_DATA_POINTS:
        with allow_cross_tenant("budget advice: test shops' deals are not the network's"):
            tests = sa.select(MarketListing.id).where(
                MarketListing.tenant_id.in_(test_tenant_ids())
            )
            orders, clicks = (
                await db.execute(base.where(DiscoveryItemDaily.entity_id.not_in(tests)))
            ).one()
    if int(clicks) < MIN_DATA_POINTS:
        return None
    return float(orders) / float(clicks)


def _sum_draws(
    pool: list[tuple[float, float, float]], k: int, rng: random.Random
) -> tuple[int, int, int]:
    """P10, median and P90 of the total placement views of ``k`` creators drawn from
    ``pool`` (``(μ, σ, placement factor)`` each), by simulation."""
    draws = max(100, min(DRAWS, 100_000 // max(1, k)))
    totals = []
    for _ in range(draws):
        team = rng.sample(pool, k)
        totals.append(sum(math.exp(rng.gauss(mu, sigma)) * f for mu, sigma, f in team))
    totals.sort()
    return (
        round(totals[int(0.1 * (draws - 1))]),
        round(statistics.median(totals)),
        round(totals[int(0.9 * (draws - 1))]),
    )


def _scaled(views: dict[str, int], rate: float) -> dict[str, int]:
    return {k: round(v * rate) for k, v in views.items()}


async def budget_advice(
    db: AsyncSession,
    seller_tenant_id: uuid.UUID,
    *,
    budget_paisa: int,
    fmt: str,
    platforms: list[str],
    category: str | None,
) -> dict[str, Any]:
    """``status``: ``NO_VIEWS`` (no API platform, or a format with no views of its
    own), ``NOT_ENOUGH_DATA`` (no platform-format cell with 30 data points) or ``OK``;
    clicks and orders are ``None`` while their rates lack 30 data points."""
    from app.market.advisor import DEFAULT_DELIVERY_RATE, _delivery_rate

    api_platforms = [p for p in platforms if p in PLATFORM_CODES]
    factors = await load_factors(db)
    cells = await load_cells(db)
    out: dict[str, Any] = {
        "budget_paisa": budget_paisa,
        "format": fmt,
        "platforms": api_platforms,
        "basis": None,
        "creators": None,
        "typical_price_paisa": None,
        "views": None,
        "clicks": None,
        "orders": None,
        "delivered_orders": None,
        "cpm": None,
        "rates": None,
        "status": "NO_VIEWS",
        "min_data_points": MIN_DATA_POINTS,
    }
    if not api_platforms or factors_for(fmt, api_platforms[0], factors) is None:
        return out  # no API platform, or a format with no views of its own (UGC)
    gates: dict[str, Band] = {
        p: found
        for p in api_platforms
        if (found := choose_band(cells, p, fmt, ANY, category)) is not None
    }
    answering = [p for p in api_platforms if p in gates]
    if not answering:
        out["status"] = "NOT_ENOUGH_DATA"
        return out
    out["status"] = "OK"
    gate = gates[answering[0]]
    with allow_cross_tenant("budget advice: view models of creators on these platforms"):
        models = list(
            (
                await db.scalars(
                    sa.select(CreatorMetricModel)
                    .where(CreatorMetricModel.platform.in_(answering))
                    .order_by(CreatorMetricModel.computed_at.desc())
                    .limit(POOL_MAX)
                )
            ).all()
        )
    if category:
        niche = [m for m in models if tier_parts(m.tier)[1] == category]
        if len(niche) >= NICHE_POOL_MIN:
            models = niche
    pool: list[tuple[float, float, float]] = []
    prices: list[int] = []
    for model in models:
        f = factors_for(fmt, model.platform, factors)
        band: Band | None = None
        if f is not None:
            band_name, niche_name = tier_parts(model.tier)
            band = choose_band(cells, model.platform, fmt, band_name, niche_name)
        if f is None or band is None:
            continue
        content = math.exp(model.mu) * f.content
        prices.append(fair_range(round(content), band)["mid_paisa"])
        pool.append((model.mu, model.sigma, f.placement))
    out["cpm"] = gate.as_dict()
    if pool:
        typical = int(statistics.median(prices))
        k = min(len(pool), budget_paisa // typical)
        seed = f"{budget_paisa}:{fmt}:{','.join(sorted(api_platforms))}"
        rng = random.Random(seed)  # noqa: S311 - seeded, not security
        p10, median, p90 = _sum_draws(pool, k, rng) if k else (0, 0, 0)
        out.update(
            basis="CREATORS",
            creators=k,
            typical_price_paisa=typical,
            views={"p10": p10, "median": median, "p90": p90},
        )
    else:
        f = factors_for(fmt, answering[0], factors)
        share = f.exposure if f else 1.0
        out.update(
            basis="BENCHMARK",
            views={
                "p10": round(budget_paisa * 1000 / gate.p75 * share),
                "median": round(budget_paisa * 1000 / gate.median * share),
                "p90": round(budget_paisa * 1000 / gate.p25 * share),
            },
        )
    ctr = await ctr_rate(db)
    conversion = await conversion_rate(db, seller_tenant_id)
    delivered = await _delivery_rate(db, seller_tenant_id) or DEFAULT_DELIVERY_RATE
    views = out["views"]
    if ctr is not None:
        out["clicks"] = _scaled(views, ctr)
        if conversion is not None:
            out["orders"] = _scaled(views, ctr * conversion)
            out["delivered_orders"] = _scaled(views, ctr * conversion * delivered)
    out["rates"] = {
        "ctr_bps": None if ctr is None else round(ctr * 10_000, 1),
        "conversion_bps": None if conversion is None else round(conversion * 10_000, 1),
        "delivered_bps": round(delivered * 10_000),
    }
    return out
