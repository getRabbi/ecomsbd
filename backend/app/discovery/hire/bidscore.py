"""A campaign's bids with their predictions and Value Scores (spec §4.1, §4.3), and
the suggested team among them (§4.5). Read by the seller's bid table only: bids stay
sealed from every other creator (H2).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.discovery.hire.service import load_factors, load_models, view_prediction
from app.discovery.hire.team import Candidate, Team, celf
from app.discovery.hire.value import (
    Offer,
    Score,
    margins,
    records,
    score_offers,
    seller_rates,
)
from app.hire_campaigns.models import (
    OPEN_BIDS,
    HireCampaign,
    HireCampaignBid,
    HireCampaignItem,
)
from app.hires.models import Hire, HireState
from app.hires.terms import parse_terms

__all__ = ["SORTS", "BidScores", "Person", "people", "remaining_budget", "score_bids", "sort_bids"]

SORTS = ("newest", "value", "price", "views")
_NOT_HIRED = (HireState.DECLINED, HireState.EXPIRED, HireState.CANCELLED)


@dataclass(frozen=True, slots=True)
class Person:
    handle: str | None
    name: str | None
    niches: tuple[str, ...]
    districts: tuple[str, ...]


@dataclass(slots=True)
class BidScores:
    predictions: dict[uuid.UUID, dict[str, Any] | None] = field(default_factory=dict)
    scores: dict[uuid.UUID, Score] = field(default_factory=dict)
    people: dict[uuid.UUID, Person] = field(default_factory=dict)

    def team(self, rows: Sequence[HireCampaignBid], budget_paisa: int) -> Team:
        """Among open bids with a score; the budget has to cover what each one funds."""
        pool = []
        for row in rows:
            score, who = self.scores.get(row.id), self.people.get(row.creator_tenant_id)
            if score is None or row.state not in OPEN_BIDS:
                continue
            pool.append(
                Candidate(
                    id=str(row.id),
                    creator=str(row.creator_tenant_id),
                    value=score.value,
                    price_paisa=row.funding_paisa,
                    platform=row.platform,
                    niches=who.niches if who else (),
                    districts=who.districts if who else (),
                )
            )
        return celf(pool, budget_paisa)


async def people(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, Person]:
    """What the invite card shows of a creator: handle, name, niches, audience districts."""
    if not ids:
        return {}
    with allow_cross_tenant("bid table: the bidders' public handles"):
        rows = await db.execute(
            sa.select(
                CreatorProfile.tenant_id,
                CreatorProfile.handle,
                CreatorProfile.display_name,
                CreatorProfile.niches,
                CreatorProfile.audience_districts,
            ).where(CreatorProfile.tenant_id.in_(ids))
        )
    return {
        tenant: Person(handle, name, tuple(niches or ()), tuple(districts or ()))
        for tenant, handle, name, niches, districts in rows.all()
    }


async def score_bids(
    db: AsyncSession,
    settings: Settings,
    campaign: HireCampaign,
    items: Sequence[HireCampaignItem],
    rows: Sequence[HireCampaignBid],
) -> BidScores:
    out = BidScores()
    if not rows:
        return out
    creators = {r.creator_tenant_id for r in rows}
    out.people = await people(db, creators)
    models = await load_models(db, creators)
    if not models:
        return out
    factors = await load_factors(db)
    for row in rows:
        model = models.get((row.creator_tenant_id, row.platform or ""))
        out.predictions[row.id] = view_prediction(model, row.format, factors)
    live = [r for r in rows if r.state in OPEN_BIDS and out.predictions[r.id] is not None]
    if not live:
        return out
    finished = await records(db, {r.creator_tenant_id for r in live})
    md = (
        await margins(db, settings, {i.id: i.listing_id for i in items})
        if campaign.objective == "SALES"
        else {}
    )
    offers = [
        Offer(
            id=str(r.id),
            terms=parse_terms(r.terms),
            prediction=out.predictions[r.id],
            record=finished[r.creator_tenant_id],
            margin_paisa=md.get(r.item_id),
        )
        for r in live
    ]
    rates = await seller_rates(db, campaign.tenant_id)
    scored = score_offers(str(campaign.objective), offers, rates)
    out.scores = {uuid.UUID(key): score for key, score in scored.items()}
    return out


def sort_bids(
    rows: Sequence[HireCampaignBid], scores: BidScores, sort: str
) -> list[HireCampaignBid]:
    """``newest`` is the order given; the unknown comes last, in that order."""
    last = float("inf")

    def key(row: HireCampaignBid) -> float:
        if sort == "value":
            score = scores.scores.get(row.id)
            return score.rank if score else last
        if sort == "price":
            return row.funding_paisa or last
        prediction = scores.predictions.get(row.id)
        return -prediction["median"] if prediction else last

    return [*rows] if sort == "newest" else sorted(rows, key=key)


async def remaining_budget(db: AsyncSession, campaign: HireCampaign) -> int:
    """The brief's budget less what its hires already fund."""
    used = await db.scalar(
        sa.select(sa.func.coalesce(sa.func.sum(Hire.funding_paisa), 0)).where(
            Hire.campaign_id == campaign.id, Hire.state.not_in([str(s) for s in _NOT_HIRED])
        )
    )
    return max(0, campaign.budget_paisa - int(used or 0))
