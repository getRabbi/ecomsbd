"""The two price advisors of V6 spec §4.2, with the reads they need.

* :func:`bid_advice` (creator, one open brief item and platform): the creator's
  predicted views for that format, the CPM band and the fair range, and how often
  past bids inside and above such a range were hired.
* :func:`budget_advice` (seller, before publishing): what a budget buys on these
  platforms for this format: creators at the typical price, placement views
  (P10–P90 by simulation over the creators who have view models), clicks (the CTR
  of settled hires on the seed prior), orders (V5 listing conversion of the shop's
  deals) and delivered orders (the shop's delivered rate, V5 advisor).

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
    Band,
    acceptance,
    beta_rate,
    choose_band,
    fair_range,
    load_cells,
    load_seeds,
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
    db: AsyncSession, creator_tenant_id: uuid.UUID, fmt: str, platform: str
) -> dict[str, Any]:
    seeds = load_seeds()
    out: dict[str, Any] = {
        "platform": platform,
        "format": fmt,
        "prediction": None,
        "cpm": None,
        "fair": None,
        "acceptance": None,
        "seeds_status": seeds.status,
    }
    if platform not in PLATFORM_CODES:
        return out  # no API, no views: nothing to price per view (H3)
    models = await load_models(db, [creator_tenant_id])
    factors = await load_factors(db)
    model = models.get((creator_tenant_id, platform))
    prediction = view_prediction(model, fmt, factors)
    band_name, niche = tier_parts(model.tier if model else None)
    cells = await load_cells(db)
    band = choose_band(cells, seeds, platform, fmt, band_name, niche)
    out["cpm"] = band.as_dict()
    if prediction is None:
        return out
    out["prediction"] = prediction
    fair = fair_range(int(prediction["content"]["median"]), band)
    out["fair"] = fair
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
                )
                .order_by(HireCampaignBid.updated_at.desc())
                .limit(ACCEPTANCE_SCAN)
            )
        ).all()
    if not rows:
        return None
    seeds = load_seeds()
    models = await load_models(db, {r[0] for r in rows})
    points: list[tuple[float, bool]] = []
    for creator, price, state in rows:
        model = models.get((creator, platform))
        prediction = view_prediction(model, fmt, factors)
        if prediction is None or not price:
            continue
        band_name, niche = tier_parts(model.tier if model else None)
        band = choose_band(cells, seeds, platform, fmt, band_name, niche)
        mid = fair_range(int(prediction["content"]["median"]), band)["mid_paisa"]
        points.append((price / mid, state == BidState.ACCEPTED))
    return acceptance(points, fair["high_paisa"] / fair["mid_paisa"])


# --------------------------------------------------------------- budget ---


async def ctr_rate(db: AsyncSession) -> float:
    """Clicks per view of settled hires (verified clicks ÷ settle-day views), on the seed prior."""
    from app.hires.models import HireSettlement

    seeds = load_seeds()
    with allow_cross_tenant("budget advice: clicks per view across settled hires"):
        clicks, views = (
            await db.execute(
                sa.select(
                    sa.func.coalesce(sa.func.sum(HireSettlement.clicks_verified), 0),
                    sa.func.coalesce(sa.func.sum(HireSettlement.views_settle), 0),
                ).where(
                    HireSettlement.kind == "SETTLED",
                    HireSettlement.views_settle > 0,
                    HireSettlement.clicks_verified.is_not(None),
                )
            )
        ).one()
    return beta_rate(seeds.ctr_mean_bps, seeds.ctr_weight, float(clicks), float(views))


async def conversion_rate(db: AsyncSession, seller_tenant_id: uuid.UUID) -> float:
    """Orders per click of the shop's own deals over 90 days (V5 counters), on the seed
    prior; a shop without deals gets the network's."""
    from app.discovery.models import DiscoveryItemDaily
    from app.market.models import MarketListing

    seeds = load_seeds()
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
    if not clicks:
        orders, clicks = (await db.execute(base)).one()
    return beta_rate(
        seeds.conversion_mean_bps, seeds.conversion_weight, float(orders), float(clicks)
    )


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
    from app.market.advisor import DEFAULT_DELIVERY_RATE, _delivery_rate

    seeds = load_seeds()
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
        "seeds_status": seeds.status,
    }
    if not api_platforms or factors_for(fmt, api_platforms[0], factors) is None:
        return out  # no API platform, or a format with no views of its own (UGC)
    with allow_cross_tenant("budget advice: view models of creators on these platforms"):
        models = list(
            (
                await db.scalars(
                    sa.select(CreatorMetricModel)
                    .where(CreatorMetricModel.platform.in_(api_platforms))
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
    bands: list[Band] = []
    for model in models:
        f = factors_for(fmt, model.platform, factors)
        if f is None:
            continue
        band_name, niche_name = tier_parts(model.tier)
        band = choose_band(cells, seeds, model.platform, fmt, band_name, niche_name)
        content = math.exp(model.mu) * f.content
        prices.append(fair_range(round(content), band)["mid_paisa"])
        pool.append((model.mu, model.sigma, f.placement))
        bands.append(band)
    if pool:
        typical = int(statistics.median(prices))
        k = min(len(pool), budget_paisa // typical)
        seed = f"{budget_paisa}:{fmt}:{','.join(sorted(api_platforms))}"
        rng = random.Random(seed)  # noqa: S311 - seeded, not security
        p10, median, p90 = _sum_draws(pool, k, rng) if k else (0, 0, 0)
        settled = [b for b in bands if b.source == "SETTLED"]
        out.update(
            basis="CREATORS",
            creators=k,
            typical_price_paisa=typical,
            views={"p10": p10, "median": median, "p90": p90},
            cpm={"source": "SETTLED" if len(settled) * 2 >= len(bands) else "SEED"},
        )
    else:
        band = choose_band(cells, seeds, api_platforms[0], fmt, ANY, category)
        f = factors_for(fmt, api_platforms[0], factors)
        share = f.exposure if f else 1.0
        out.update(
            basis="BENCHMARK",
            views={
                "p10": round(budget_paisa * 1000 / band.p75 * share),
                "median": round(budget_paisa * 1000 / band.median * share),
                "p90": round(budget_paisa * 1000 / band.p25 * share),
            },
            cpm=band.as_dict(),
        )
    ctr = await ctr_rate(db)
    conversion = await conversion_rate(db, seller_tenant_id)
    delivered = await _delivery_rate(db, seller_tenant_id) or DEFAULT_DELIVERY_RATE
    views = out["views"]
    out["clicks"] = _scaled(views, ctr)
    out["orders"] = _scaled(views, ctr * conversion)
    out["delivered_orders"] = _scaled(views, ctr * conversion * delivered)
    out["rates"] = {
        "ctr_bps": round(ctr * 10_000, 1),
        "conversion_bps": round(conversion * 10_000, 1),
        "delivered_bps": round(delivered * 10_000),
    }
    return out
