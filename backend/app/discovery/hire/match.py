"""Matching creators and paid briefs on the V5 discovery ports (V6 spec §4.4, H11).

* **Opportunities** (creator → briefs): ``P(apply) · P(hire | apply) · E[earnings]``.
  ``P(apply)`` is V5's Stage A (Beta priors × the viewer's affinity to the category),
  ``P(hire | apply)`` the shop's own record of hiring from its bids, ``E[earnings]`` the
  brief's fixed price or the creator's fair price up to the brief's maximum; times V5's
  seller quality, freshness and congestion (bids per place). V5's :func:`rank_feed`
  then orders: MMR, at most two briefs of a shop and four of a category in the top ten,
  exploration slots for young briefs. The rates read what the events counted
  (§2.10.12, :mod:`~app.discovery.hire.signals`): a brief seen often and opened rarely
  sinks. A young brief is owed V5's minimum impressions for 72 hours, or five bids,
  whichever comes first. Eligibility (the brief's own rules) comes first: invited,
  then open to this creator, then already answered, then not eligible, with the reasons.
* **Recommended for this brief** (brief → creators): ``P(accept invite) · VS · fit``
  over the creators who meet every requirement, MMR across niches and platforms. VS is
  §4.3's, at the creator's own package price, else their fair price. A creator without
  verified videos has no VS and gets the lower quartile of the others, so new supply is
  seen without outranking a proven creator.
* **Explore** (seller → creators): the same sketches and conservative views behind
  "Recommended", "Best value" and "Similar creators".

Ranks only: every invite goes through the ordinary invite path and its caps.
"""

from __future__ import annotations

import random
import time
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import business_date, utc_now
from app.core.config import Settings, get_settings
from app.core.errors import ConflictError
from app.creator_profiles import explore
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.discovery.features import _stats
from app.discovery.hire.models import CreatorMetricModel
from app.discovery.hire.predict import factors_for
from app.discovery.hire.prices import choose_band, fair_range, load_cells, tier_parts
from app.discovery.hire.service import Models, load_factors, load_models, view_prediction
from app.discovery.hire.signals import Counts, brief_counts
from app.discovery.hire.value import (
    Offer,
    Record,
    Score,
    margins,
    records,
    reliability,
    score_offers,
    seller_rates,
)
from app.discovery.recommend import (
    INVITE_TOP_MAX,
    POOL_TTL_SECONDS,
    CreatorPick,
    _seller_exclusions,
    _sketches,
    invite_load,
    mmr_creators,
)
from app.discovery.rerank import NEW_LISTING_HOURS, UNCERTAIN_IMPRESSIONS, rank_feed
from app.discovery.scoring import (
    Item,
    Scored,
    Viewer,
    affinity,
    beta_mean,
    congestion,
    freshness,
    level_multiplier,
    seller_quality,
    stage_a_predict,
)
from app.discovery.vectors import fallback_sketch, mean
from app.hire_campaigns.bids import BidService, Opening
from app.hire_campaigns.brief import Brief
from app.hire_campaigns.eligibility import (
    CreatorFacts,
    eligible,
    needs_funding,
    wanted_platforms,
)
from app.hire_campaigns.models import (
    BidState,
    HireCampaign,
    HireCampaignBid,
    HireCampaignInvite,
    HireCampaignItem,
)
from app.hires.terms import FlatTerms, funding_paisa, parse_terms
from app.market_ledger.modes import escrow_sellers

__all__ = [
    "FIT",
    "WHY",
    "Suggestion",
    "explore_signals",
    "invite_top",
    "opportunities",
    "recommended",
]

#: Why a brief suits a creator (chips on the Opportunities card).
FIT = ("NICHE", "GOOD_PAY", "TRUSTED_SHOP", "NEW")
#: Why a creator suits a brief (chips on the recommendation).
WHY = ("NICHE", "DISTRICT", "VERIFIED", "RELIABLE", "NEW_CREATOR")
FEED_LIMIT = 50
#: A young brief is owed exposure until it has this many bids, or V5's minimum
#: impressions (``MARKET_NEW_LISTING_MIN_IMPRESSIONS``).
OWED_BIDS = 5
MIN_IMPRESSIONS = 150
NOT_SEEN = Counts()
BIDS_PER_PLACE = 5
TRUSTED_LB = 0.8
#: A quarter of bids is hired, a quarter of invites answered, until the record says more.
HIRE_PRIOR = (1.0, 3.0)
INVITE_PRIOR = (2.0, 6.0)
INVITE_WINDOW = timedelta(days=14)
MAX_CANDIDATES = 400
MMR_POOL = 120
RECOMMEND_LIMIT = 30
RELIABLE_FROM = 0.6


def _sketch(stored: Any, niches: Sequence[str]) -> Any:
    if stored is not None:
        return stored
    return mean([fallback_sketch(n) for n in niches]) if niches else None


# ------------------------------------------------------------ opportunities ---


def _places(campaign: HireCampaign) -> int:
    if campaign.slots:
        return max(1, campaign.slots - campaign.slots_filled)
    return max(1, campaign.budget_paisa // campaign.per_creator_max_paisa)


def _fixed_price(campaign: HireCampaign) -> int:
    """The brief's own price or cap; 0 when creators name theirs (or commission only)."""
    fixed = campaign.brief.get("fixed_terms")
    return funding_paisa(parse_terms(fixed)) if fixed else 0


def _earnings(campaign: HireCampaign, fair: int | None) -> int:
    """What the creator can expect from this brief, in paisa."""
    if price := _fixed_price(campaign):
        return price
    if fair is not None:
        return min(fair, campaign.per_creator_max_paisa)
    return campaign.per_creator_max_paisa // 2


def score_opening(
    viewer: Viewer,
    opening: Opening,
    *,
    fair: int | None,
    seller_lb: float | None,
    hired: int,
    decided: int,
    now: datetime,
    seen: Counts = NOT_SEEN,
    min_impressions: int = MIN_IMPRESSIONS,
) -> Scored:
    """Pure: one brief for one creator (the module doc has the formula)."""
    campaign = opening.campaign
    age = now - (campaign.published_at or campaign.created_at)
    item = Item(
        id=str(campaign.id),
        seller_id=str(campaign.tenant_id),
        category=campaign.category,
        sketch=fallback_sketch(campaign.category),
        age_days=age.total_seconds() / 86_400,
        live_hours=age.total_seconds() / 3_600,
        # Five bids are worth the whole minimum: the brief has found its creators.
        live_impressions=max(seen.impressions, min_impressions * opening.bids // OWED_BIDS),
        seller_lb=seller_lb,
    )
    # Only a complete count moves the rates. An app that sends no events yet adds bids
    # without the impressions and opens behind them, and successes alone would flatter.
    if seen.impressions >= seen.opens >= opening.bids:
        item.impressions, item.opens, item.takes = seen.impressions, seen.opens, opening.bids
    p_open, p_take, _sales, fit = stage_a_predict(viewer, item)
    # After the rates: nobody counted these impressions, the number only tells
    # ``rank_feed`` that a brief with bids needs no exploration slot any more.
    if opening.bids >= OWED_BIDS:
        item.impressions = max(item.impressions, UNCERTAIN_IMPRESSIONS)
    p_hire = 1.0 if campaign.pricing_mode == "SWARM" else beta_mean(*HIRE_PRIOR, hired, decided)
    earnings = _earnings(campaign, fair)
    expected = p_open * p_take * p_hire * earnings
    score = (
        expected
        * seller_quality(seller_lb)
        * freshness(item.age_days)
        * congestion(opening.bids, BIDS_PER_PLACE * _places(campaign))
    )
    return Scored(
        item=item,
        score=score,
        p_open=p_open,
        p_take=p_take,
        sales=p_hire,
        value_creator=expected,
        value_seller=0.0,
        affinity=fit,
    )


def fit_chips(
    viewer: Viewer, campaign: HireCampaign, scored: Scored, fair: int | None
) -> list[str]:
    out = []
    if campaign.category in viewer.niches:
        out.append("NICHE")
    if fair is not None and (_fixed_price(campaign) or campaign.per_creator_max_paisa) >= fair:
        out.append("GOOD_PAY")
    if scored.item.seller_lb is not None and scored.item.seller_lb >= TRUSTED_LB:
        out.append("TRUSTED_SHOP")
    if scored.item.live_hours <= NEW_LISTING_HOURS:
        out.append("NEW")
    return out


async def _fair_prices(
    db: AsyncSession, creator_tenant_id: uuid.UUID, briefs: Iterable[tuple[str, Brief]]
) -> dict[str, int]:
    """The creator's fair price for the best-paid placement each brief asks for."""
    models = await load_models(db, [creator_tenant_id])
    if not models:
        return {}
    factors, cells = await load_factors(db), await load_cells(db)
    out: dict[str, int] = {}
    for key, brief in briefs:
        prices = [
            price
            for item in brief.items
            for platform in item.platforms
            if (
                price := _fair(
                    models.get((creator_tenant_id, platform)), item.format, factors, cells
                )
            )
        ]
        if prices:
            out[key] = max(p["mid_paisa"] for p in prices)
    return out


def _fair(
    model: CreatorMetricModel | None, fmt: str, factors: dict[str, Any], cells: Any
) -> dict[str, int] | None:
    prediction = view_prediction(model, fmt, factors)
    if model is None or prediction is None:
        return None
    band = choose_band(cells, model.platform, fmt, *tier_parts(model.tier))
    if band is None:
        return None  # not enough market data for a fair price: none is invented
    return fair_range(int(prediction["content"]["median"]), band)


async def _hire_records(
    db: AsyncSession, sellers: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, int]]:
    """``(hired, decided)`` bids per shop."""
    decided = (BidState.ACCEPTED, BidState.DECLINED, BidState.EXPIRED)
    with allow_cross_tenant("opportunities: how often a shop hires from its bids"):
        rows = await db.execute(
            sa.select(
                HireCampaignBid.seller_tenant_id,
                sa.func.count().filter(HireCampaignBid.state == str(BidState.ACCEPTED)),
                sa.func.count(),
            )
            .where(
                HireCampaignBid.seller_tenant_id.in_(sellers),
                HireCampaignBid.state.in_([str(s) for s in decided]),
            )
            .group_by(HireCampaignBid.seller_tenant_id)
        )
    return {seller: (int(hired), int(total)) for seller, hired, total in rows.all()}


async def opportunities(
    db: AsyncSession, settings: Settings, creator_tenant_id: uuid.UUID, *, limit: int = FEED_LIMIT
) -> list[tuple[Opening, list[str]]]:
    """Open briefs for this creator with their fit chips; the same order all day."""
    openings = await BidService(db, settings).openings(creator_tenant_id)
    if not openings:
        return []
    now = utc_now()
    profile = await db.scalar(
        sa.select(CreatorProfile).where(CreatorProfile.tenant_id == creator_tenant_id)
    )
    niches = list(profile.niches or []) if profile else []
    sketches = await _sketches(db, [str(creator_tenant_id)])
    viewer = Viewer(
        id=str(creator_tenant_id),
        level=profile.level if profile else 1,
        niches=tuple(niches),
        interest=_sketch(sketches.get(str(creator_tenant_id)), niches),
    )
    fair = await _fair_prices(
        db, creator_tenant_id, [(str(o.campaign.id), o.brief) for o in openings]
    )
    sellers = {o.campaign.tenant_id for o in openings}
    trust = await _stats(db, "SELLER", [str(s) for s in sellers])
    hires = await _hire_records(db, sellers)
    seen = await brief_counts(db, [o.campaign.id for o in openings])
    owed = settings.market_new_listing_min_impressions
    scored: dict[str, Scored] = {}
    for opening in openings:
        campaign = opening.campaign
        stats = trust.get(str(campaign.tenant_id))
        hired, decided = hires.get(campaign.tenant_id, (0, 0))
        scored[str(campaign.id)] = score_opening(
            viewer,
            opening,
            fair=fair.get(str(campaign.id)),
            seller_lb=(stats.params or {}).get("delivered_lb") if stats else None,
            hired=hired,
            decided=decided,
            now=now,
            seen=seen.get(campaign.id, NOT_SEEN),
            min_impressions=owed,
        )

    seed = f"{creator_tenant_id}:{business_date()}"
    rng = random.Random(seed)  # noqa: S311 - exploration, not security
    by_id = {str(o.campaign.id): o for o in openings}

    def ranked(group: list[Opening], *, explore_slots: bool) -> list[Opening]:
        entries = [scored[str(o.campaign.id)] for o in group]
        order = rank_feed(
            viewer,
            entries,
            k=len(entries),
            rng=rng,
            min_impressions=owed,
            explore=explore_slots,
        )
        return [by_id[s.item.id] for s in order]

    invited = [o for o in openings if o.invited and not o.reasons and not o.answered]
    open_to_me = [o for o in openings if not o.invited and not o.reasons and not o.answered]
    answered = [o for o in openings if not o.reasons and o.answered]
    closed = [o for o in openings if o.reasons]
    closed.sort(key=lambda o: not o.invited)
    order = [
        *ranked(invited, explore_slots=False),
        *ranked(open_to_me, explore_slots=True),
        *answered,
        *closed,
    ]
    return [
        (
            o,
            fit_chips(
                viewer,
                o.campaign,
                scored[str(o.campaign.id)],
                fair.get(str(o.campaign.id)),
            ),
        )
        for o in order[:limit]
    ]


# ------------------------------------------------- recommended for a brief ---


@dataclass(slots=True)
class Suggestion:
    tenant_id: uuid.UUID
    row: explore.Row
    districts: list[str]
    platform: str | None = None
    format: str | None = None
    price_paisa: int | None = None
    #: ``RATE_CARD`` (their package) | ``FAIR`` (their fair price) | ``BRIEF`` (fixed).
    price_source: str | None = None
    prediction: dict[str, Any] | None = None
    value: Score | None = None
    chips: list[str] = field(default_factory=list)
    score: float = 0.0
    invite_capped: bool = False

    def view(self) -> dict[str, Any]:
        return {
            "handle": self.row.handle,
            "display_name": self.row.display_name,
            "level": self.row.level,
            "rating": self.row.rating,
            "rating_avg": self.row.rating_avg,
            "reviews": self.row.reviews,
            "niches": self.row.niches,
            "platform": self.platform,
            "format": self.format,
            "price_paisa": self.price_paisa,
            "price_source": self.price_source,
            "prediction": self.prediction,
            "value": self.value.as_dict() if self.value else None,
            "why": list(self.chips),
            "invite_capped": self.invite_capped,
        }


def facts_of(row: explore.Row, profile: CreatorProfile) -> CreatorFacts:
    """The brief's requirements against proven numbers, from the public projection."""
    proven = [s for s in row.stats if s.get("source") in ("L1", "L2")]
    followers: dict[str, int] = {}
    medians: dict[str, int] = {}
    for stat in proven:
        platform = str(stat["platform"])
        followers[platform] = max(followers.get(platform, 0), int(stat.get("followers") or 0))
        if stat.get("median_views"):
            medians[platform] = max(medians.get(platform, 0), int(stat["median_views"]))
    return CreatorFacts(
        onboarded=profile.onboarding_completed_at is not None,
        adult=profile.adult_attested_at is not None,
        available=row.open_now(),
        level=profile.level,
        niches=frozenset(profile.niches or []),
        districts=frozenset(profile.audience_districts or []),
        languages=frozenset(profile.languages or []),
        followers=followers,
        median_views=medians,
    )


def _package_price(row: explore.Row, fmt: str, platform: str | None) -> int | None:
    """The creator's cheapest FLAT package for this placement."""
    prices = []
    for package in row.packages:
        if package.get("format") != fmt or package.get("platform") not in (None, platform):
            continue
        terms = parse_terms(package["terms"])
        if isinstance(terms, FlatTerms):
            prices.append(terms.price_paisa)
    return min(prices) if prices else None


async def _invite_record(
    db: AsyncSession, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, int, int, int]]:
    """``(invited, answered with a bid, recent, today)`` per creator, all shops."""
    now = utc_now()
    answered = sa.exists().where(
        HireCampaignBid.campaign_id == HireCampaignInvite.campaign_id,
        HireCampaignBid.creator_tenant_id == HireCampaignInvite.creator_tenant_id,
    )
    with allow_cross_tenant("recommended creators: invites, counted"):
        rows = await db.execute(
            sa.select(
                HireCampaignInvite.creator_tenant_id,
                sa.func.count(),
                sa.func.count().filter(answered),
                sa.func.count().filter(
                    sa.not_(answered), HireCampaignInvite.created_at >= now - INVITE_WINDOW
                ),
                sa.func.count().filter(HireCampaignInvite.created_at >= now - timedelta(hours=24)),
            )
            .where(HireCampaignInvite.creator_tenant_id.in_(ids))
            .group_by(HireCampaignInvite.creator_tenant_id)
        )
    return {c: (int(n), int(a), int(r), int(t)) for c, n, a, r, t in rows.all()}


async def _candidates(
    db: AsyncSession, settings: Settings, campaign: HireCampaign, brief: Brief
) -> list[Suggestion]:
    """Everyone public who meets every requirement and is not on the brief yet."""
    rows = {r.handle: r for r in await explore.load(db) if r.hire_open}
    exclude = {uuid.UUID(t) for t in await _seller_exclusions(db, campaign.tenant_id, None)}
    with allow_cross_tenant("recommended creators: who may work on this brief"):
        for model in (HireCampaignInvite, HireCampaignBid):
            exclude |= set(
                (
                    await db.scalars(
                        sa.select(model.creator_tenant_id).where(model.campaign_id == campaign.id)
                    )
                ).all()
            )
        profiles = (
            await db.scalars(
                sa.select(CreatorProfile)
                .where(
                    CreatorProfile.onboarding_completed_at.is_not(None),
                    CreatorProfile.adult_attested_at.is_not(None),
                    CreatorProfile.storefront_enabled,
                    CreatorProfile.handle.is_not(None),
                )
                .order_by(CreatorProfile.updated_at.desc())
                .limit(explore.MAX_SCAN)
            )
        ).all()
    platforms = wanted_platforms(brief)
    direct = needs_funding(brief) and not await escrow_sellers(db, settings, [campaign.tenant_id])
    out = []
    for profile in profiles:
        row = rows.get(str(profile.handle))
        if row is None or profile.tenant_id in exclude:
            continue
        if platforms and not any(row.on(p) for p in platforms):
            continue
        if eligible(facts_of(row, profile), brief.requirements, platforms, direct=direct):
            continue
        out.append(Suggestion(profile.tenant_id, row, list(profile.audience_districts or [])))
    return out


def _offers(
    campaign: HireCampaign,
    items: Sequence[HireCampaignItem],
    who: Suggestion,
    models: Models,
    factors: dict[str, Any],
    cells: Any,
    record: Record,
    md: dict[uuid.UUID, int | None],
) -> tuple[list[tuple[Offer, dict[str, Any]]], bool]:
    """What this creator could be hired for, and whether the brief cannot afford them."""
    fixed = campaign.brief.get("fixed_terms")
    out: list[tuple[Offer, dict[str, Any]]] = []
    too_dear = False
    for item in items:
        for platform in item.platforms or []:
            model = models.get((who.tenant_id, platform))
            prediction = view_prediction(model, item.format, factors)
            if prediction is None:
                continue
            if fixed:
                terms, source = parse_terms(fixed), "BRIEF"
            else:
                price, source = _package_price(who.row, item.format, platform), "RATE_CARD"
                if price is None:
                    fair = _fair(model, item.format, factors, cells)
                    if fair is None:
                        continue
                    low, price = fair["low_paisa"], fair["mid_paisa"]
                    if low <= campaign.per_creator_max_paisa:
                        price = min(price, campaign.per_creator_max_paisa)
                    source = "FAIR"
                if price > campaign.per_creator_max_paisa:
                    too_dear = True
                    continue
                terms = FlatTerms(price_paisa=price)
            offer = Offer(
                id=f"{who.tenant_id}:{item.id}:{platform}",
                terms=terms,
                prediction=prediction,
                record=record,
                margin_paisa=md.get(item.id),
            )
            out.append((offer, {"platform": platform, "format": item.format, "source": source}))
    return out, too_dear and not out


async def recommended(
    db: AsyncSession,
    settings: Settings,
    campaign: HireCampaign,
    items: Sequence[HireCampaignItem],
    *,
    limit: int = RECOMMEND_LIMIT,
) -> list[Suggestion]:
    brief = Brief.model_validate(campaign.brief)
    people = await _candidates(db, settings, campaign, brief)
    if not people:
        return []
    item = Item(
        id=str(campaign.id),
        seller_id=str(campaign.tenant_id),
        category=campaign.category,
        sketch=fallback_sketch(campaign.category),
    )
    sketches = await _sketches(db, [str(p.tenant_id) for p in people])
    fits: dict[uuid.UUID, float] = {}
    vectors: dict[uuid.UUID, Any] = {}
    for p in people:
        vectors[p.tenant_id] = _sketch(sketches.get(str(p.tenant_id)), p.row.niches)
        fits[p.tenant_id] = affinity(
            Viewer(id=str(p.tenant_id), niches=tuple(p.row.niches), interest=vectors[p.tenant_id]),
            item,
        )
    people.sort(key=lambda p: (-fits[p.tenant_id], p.row.handle))
    people = people[:MAX_CANDIDATES]
    ids = [p.tenant_id for p in people]
    models, finished = await load_models(db, ids), await records(db, ids)
    factors, cells = await load_factors(db), await load_cells(db)
    invites = await _invite_record(db, ids)
    md = (
        await margins(db, settings, {i.id: i.listing_id for i in items})
        if campaign.objective == "SALES"
        else {}
    )
    offers: dict[str, tuple[Offer, dict[str, Any]]] = {}
    affordable: list[Suggestion] = []
    for p in people:
        found, too_dear = _offers(
            campaign, items, p, models, factors, cells, finished[p.tenant_id], md
        )
        if too_dear:
            continue
        affordable.append(p)
        offers.update({offer.id: (offer, about) for offer, about in found})
    rates = await seller_rates(db, campaign.tenant_id)
    scores = score_offers(str(campaign.objective), [o for o, _ in offers.values()], rates)
    best: dict[uuid.UUID, str] = {}
    for key, _score in sorted(scores.items(), key=lambda kv: kv[1].rank):
        best.setdefault(uuid.UUID(key.split(":", 1)[0]), key)
    known = sorted(scores[key].score for key in best.values())
    unproven = known[len(known) // 4] if known else 1.0
    for p in affordable:
        record = finished[p.tenant_id]
        chosen = best.get(p.tenant_id)
        worth = unproven * reliability(record)[0]
        if chosen is not None:
            offer, about = offers[chosen]
            p.value, p.prediction = scores[chosen], offer.prediction
            p.value.badges = []  # badges compare bids, not suggestions
            p.platform, p.format, p.price_source = (
                about["platform"],
                about["format"],
                about["source"],
            )
            p.price_paisa = funding_paisa(offer.terms)
            worth = p.value.score
        got, answered, recent, today = invites.get(p.tenant_id, (0, 0, 0, 0))
        p.invite_capped = today >= settings.market_invites_per_creator_daily
        p.score = (
            beta_mean(*INVITE_PRIOR, answered, got)
            * invite_load(recent)
            * worth
            * fits[p.tenant_id]
            * level_multiplier(p.row.level)
        )
        p.chips = _why(p, campaign, brief, record)
    return _diverse(affordable, vectors, limit)


def _why(p: Suggestion, campaign: HireCampaign, brief: Brief, record: Record) -> list[str]:
    out = []
    if campaign.category in p.row.niches:
        out.append("NICHE")
    if brief.requirements.districts and set(brief.requirements.districts) & set(p.districts):
        out.append("DISTRICT")
    if p.prediction is not None:
        out.append("VERIFIED")
    r, new = reliability(record)
    if not new and r >= RELIABLE_FROM:
        out.append("RELIABLE")
    if new:
        out.append("NEW_CREATOR")
    return out


def _diverse(
    people: Sequence[Suggestion], vectors: dict[uuid.UUID, Any], limit: int
) -> list[Suggestion]:
    """V5's MMR across niches, with the platform as one more; today's capped go last."""
    by_id = {str(p.tenant_id): p for p in people}
    picks = [
        CreatorPick(
            tenant_id=str(p.tenant_id),
            handle=p.row.handle,
            name=p.row.display_name,
            level=p.row.level,
            niches=[*p.row.niches, *([f"platform:{p.platform}"] if p.platform else [])],
            districts=p.districts,
            score=p.score,
            sketch=vectors.get(p.tenant_id),
        )
        for p in sorted(people, key=lambda p: (-p.score, p.row.handle))[:MMR_POOL]
    ]
    ordered = [by_id[pick.tenant_id] for pick in mmr_creators(picks, limit)]
    return sorted(ordered, key=lambda p: p.invite_capped)


async def invite_top(
    db: AsyncSession,
    settings: Settings,
    campaign: HireCampaign,
    items: Sequence[HireCampaignItem],
    *,
    count: int,
    note: str | None = None,
) -> dict[str, Any]:
    """Invite the best ``count`` (≤ 10) through the ordinary path, with V5's caps:
    the STARTER entitlement, the daily cap per brief and the one per creator."""
    from app.entitlements.catalog import Entitlement
    from app.entitlements.service import EntitlementService

    await EntitlementService(db, settings=settings).require(
        campaign.tenant_id, Entitlement.MARKET_AUTO_INVITE
    )
    cap = settings.market_auto_invites_per_listing_daily
    used = await db.scalar(
        sa.select(sa.func.count())
        .select_from(HireCampaignInvite)
        .where(
            HireCampaignInvite.campaign_id == campaign.id,
            HireCampaignInvite.created_at >= utc_now() - timedelta(hours=24),
        )
    )
    room = cap - int(used or 0)
    if room <= 0:
        raise ConflictError(
            "This brief has sent its invites for today",
            details={"reason": "auto_invite_cap", "limit": cap},
            message_bn="এই ব্রিফের আজকের আমন্ত্রণ শেষ",
        )
    wanted = min(max(1, count), INVITE_TOP_MAX, room)
    service = BidService(db, settings)
    sent: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    for p in await recommended(db, settings, campaign, items):
        if len(sent) >= wanted:
            break
        if p.invite_capped:
            continue
        result = await service.invite(campaign, [p.row.handle], note)
        sent.extend(result["sent"])
        skipped.extend(result["skipped"])
    return {"sent": sent, "skipped": skipped}


# ------------------------------------------------------------------ explore ---


@dataclass(slots=True)
class Signals:
    """Per public handle: the creator's sketch and the conservative views per platform."""

    sketches: dict[str, Any] = field(default_factory=dict)
    p25: dict[str, dict[str, int]] = field(default_factory=dict)


#: The last answers of :func:`explore_signals`: a real shop and a test shop see two lists.
_SIGNALS: dict[frozenset[tuple[str, tuple[str, ...]]], tuple[float, Signals]] = {}
_SIGNALS_KEPT = 4


async def explore_signals(
    db: AsyncSession, rows: Sequence[explore.Row], *, renew: bool = False
) -> Signals:
    """The same for every shop and learned by the hour, so the process keeps it (as the
    creator pool of ``recommend``): four round trips. Who is on the list is read each time.
    Read only: copy before changing. ``renew``: read them now, so that no request has to
    (``seller_feed._keep_crowd``). Off in tests."""
    if not rows:
        return Signals()
    keep = get_settings().read_cache_ttl > 0
    key = frozenset((r.handle, tuple(map(str, r.niches))) for r in rows)
    now = time.monotonic()
    kept = _SIGNALS.get(key) if keep and not renew else None
    if kept is not None and now - kept[0] < POOL_TTL_SECONDS:
        return kept[1]
    found = await _explore_signals(db, rows)
    if keep:
        while len(_SIGNALS) >= _SIGNALS_KEPT and key not in _SIGNALS:
            del _SIGNALS[next(iter(_SIGNALS))]
        _SIGNALS[key] = (now, found)
    return found


async def _explore_signals(db: AsyncSession, rows: Sequence[explore.Row]) -> Signals:
    handles = {r.handle: r for r in rows}
    with allow_cross_tenant("explore: the creators behind public handles"):
        found = await db.execute(
            sa.select(CreatorProfile.tenant_id, CreatorProfile.handle)
            .where(CreatorProfile.handle.is_not(None))
            .order_by(CreatorProfile.updated_at.desc())
            .limit(2 * explore.MAX_SCAN)
        )
        tenants = {t: str(h) for t, h in found.all() if h in handles}
    sketches = await _sketches(db, [str(t) for t in tenants])
    out = Signals()
    for tenant, handle in tenants.items():
        out.sketches[handle] = _sketch(sketches.get(str(tenant)), handles[handle].niches)
    factors = await load_factors(db)
    for (tenant, platform), model in (await load_models(db, tenants)).items():
        # What a dedicated video gets in a weak week: comparable across creators.
        f = factors_for("DEDICATED_VIDEO", platform, factors)
        out.p25.setdefault(tenants[tenant], {})[platform] = round(
            model.p25_views * (f.content if f else 1.0)
        )
    return out
