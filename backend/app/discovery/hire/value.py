"""Value Score of a bid (V6 spec §4.3, Appendix A.3): what the seller gets per taka.

``VS = value × R / price`` with

* **value** by objective, always from the conservative P25 of the predicted
  placement views: ``AWARENESS`` the views; ``TRAFFIC`` the expected clicks;
  ``SALES`` the expected delivered orders × ``Md`` (the seller's margin per delivered
  order, V5). ``Md`` counts only when every item of the brief has one, so two bids on
  one brief are never compared in different units;
* **R**, the reliability: ``WilsonLB(on time) × WilsonLB(completed)``. A creator with
  fewer than five finished hires is **new**: at least 0.5, labelled, so one early
  hire never ranks below none;
* **price**, what the bid is expected to cost at those views: FLAT its price, CPM and
  CPC the rate × the predicted count up to the cap (the unused cap comes back, §2.10.7).

Badges: ``BEST_VALUE`` (top VS), ``SAFEST`` (top reliability among creators who are
not new), ``MOST_REACH`` (top predicted median). The score ranks; it moves no money.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.tenancy import allow_cross_tenant
from app.discovery.hire.advice import conversion_rate, ctr_rate
from app.discovery.scoring import wilson_lower_bound
from app.hires.terms import (
    AnyTerms,
    CpcTerms,
    CpmTerms,
    FlatPlusCpmTerms,
    FlatTerms,
    HybridTerms,
)

__all__ = [
    "BADGES",
    "Offer",
    "Rates",
    "Record",
    "Score",
    "expected_cost",
    "margins",
    "records",
    "reliability",
    "score_offers",
    "seller_rates",
    "value_of",
]

BADGES = ("BEST_VALUE", "SAFEST", "MOST_REACH")
NEW_BELOW = 5
NEW_FLOOR = 0.5


@dataclass(slots=True)
class Record:
    """One creator's finished hires, from recorded facts."""

    handed_in: int = 0
    late: int = 0
    removed: int = 0
    #: Started hires the creator did not finish: cancelled by them, cancelled because
    #: they were late, or rejected after the last round.
    failed: int = 0

    @property
    def on_time(self) -> int:
        return max(0, self.handed_in - self.late)

    @property
    def completed(self) -> int:
        return max(0, self.handed_in - self.removed)

    @property
    def trials(self) -> int:
        return self.handed_in + self.failed


def reliability(record: Record) -> tuple[float, bool]:
    """``(R, new)``."""
    product = wilson_lower_bound(record.on_time, record.handed_in) * wilson_lower_bound(
        record.completed, record.trials
    )
    if record.trials < NEW_BELOW:
        return max(NEW_FLOOR, product), True
    return product, False


@dataclass(frozen=True, slots=True)
class Rates:
    #: ``None`` until 30 data points exist (no seed prior, spec §4.2).
    ctr: float | None
    conversion: float | None
    delivered: float


def value_of(objective: str, views: float, rates: Rates, margin_paisa: int | None) -> float:
    """An unknown rate is left out: it is the same for every bid of one shop's brief, so
    the order of the bids and the suggested team do not change."""
    ctr = 1.0 if rates.ctr is None else rates.ctr
    if objective == "TRAFFIC":
        return views * ctr
    if objective == "SALES":
        conversion = 1.0 if rates.conversion is None else rates.conversion
        orders = views * ctr * conversion * rates.delivered
        return orders * (margin_paisa / 100 if margin_paisa else 1.0)
    return views


def expected_cost(terms: AnyTerms, content_views: float, clicks: float) -> float:
    """What the hire's own money comes to at these counts, in paisa (CPA: 0)."""
    if isinstance(terms, FlatTerms):
        return float(terms.price_paisa)
    if isinstance(terms, CpmTerms):
        return min(terms.cap_paisa, terms.rate_per_1000_paisa * content_views / 1000)
    if isinstance(terms, FlatPlusCpmTerms):
        return min(
            terms.cap_paisa, terms.base_paisa + terms.rate_per_1000_paisa * content_views / 1000
        )
    if isinstance(terms, CpcTerms):
        return min(terms.cap_paisa, terms.rate_per_click_paisa * clicks)
    if isinstance(terms, HybridTerms):
        return expected_cost(terms.base, content_views, clicks)
    return 0.0


def _paid_per_click(terms: AnyTerms) -> bool:
    base = terms.base if isinstance(terms, HybridTerms) else terms
    return isinstance(base, CpcTerms)


@dataclass(slots=True)
class Offer:
    """One bid as the score sees it; ``prediction`` is ``view_prediction()``'s."""

    id: str
    terms: AnyTerms
    prediction: dict[str, Any] | None
    record: Record
    margin_paisa: int | None = None


@dataclass(slots=True)
class Score:
    #: The value before the price (× R): what the team optimizer adds up.
    value: float
    score: float
    cost_paisa: int
    views_per_taka: float
    reliability: float
    new: bool
    record: Record
    reach: int
    rank: int = 0
    badges: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "score": round(self.score, 4),
            "rank": self.rank,
            "expected_cost_paisa": self.cost_paisa,
            "views_per_taka": round(self.views_per_taka, 2),
            "reliability": round(self.reliability, 2),
            "new": self.new,
            "on_time": {"done": self.record.on_time, "of": self.record.handed_in},
            "badges": list(self.badges),
        }


def score_offers(objective: str, offers: Sequence[Offer], rates: Rates) -> dict[str, Score]:
    """Every offer with a prediction and a cost, ranked; the rest have no score."""
    out: dict[str, Score] = {}
    for offer in offers:
        p = offer.prediction
        if p is None:
            continue
        views = float(p["p25"])
        if rates.ctr is None and _paid_per_click(offer.terms):
            continue  # a price per click needs clicks per view: not enough data yet
        clicks = views * (rates.ctr or 0.0)
        cost = expected_cost(offer.terms, float(p["content"]["p25"]), clicks)
        if cost <= 0:
            continue  # commission only: nothing to divide by
        r, new = reliability(offer.record)
        value = value_of(objective, views, rates, offer.margin_paisa) * r
        out[offer.id] = Score(
            value=value,
            score=value / (cost / 100),
            cost_paisa=round(cost),
            views_per_taka=views / (cost / 100),
            reliability=r,
            new=new,
            record=offer.record,
            reach=int(p["median"]),
        )
    ordered = sorted(out.items(), key=lambda kv: (-kv[1].score, kv[0]))
    for rank, (_key, score) in enumerate(ordered, start=1):
        score.rank = rank
    if len(ordered) >= 2:  # a badge compares; one bid has nothing to beat
        ordered[0][1].badges.append("BEST_VALUE")
        known = [s for _k, s in ordered if not s.new]
        if known:
            max(known, key=lambda s: (s.reliability, s.score)).badges.append("SAFEST")
        max((s for _k, s in ordered), key=lambda s: (s.reach, s.score)).badges.append("MOST_REACH")
    return out


# ------------------------------------------------------------------- reads ---


async def records(db: AsyncSession, creator_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Record]:
    """Finished work per creator across every shop: counts only."""
    from app.hires.models import DeliverableState, Hire, HireDeliverable, HireEvent, HireState

    ids = sorted(set(creator_ids))
    out = {i: Record() for i in ids}
    if not ids:
        return out
    d = HireDeliverable
    done = sa.or_(d.published_at.is_not(None), d.files_delivered_at.is_not(None))
    late_cancel = sa.exists().where(
        HireEvent.hire_id == Hire.id, HireEvent.event == "LATE_CANCELLED"
    )
    with allow_cross_tenant("value score: each bidder's finished hires, counted"):
        rows = await db.execute(
            sa.select(
                Hire.creator_tenant_id,
                sa.func.count().filter(done),
                sa.func.count().filter(done, d.published_late.is_(True)),
                sa.func.count().filter(done, d.removed_at.is_not(None)),
                sa.func.count().filter(sa.not_(done), d.state == str(DeliverableState.REJECTED)),
            )
            .join(d, d.hire_id == Hire.id)
            .where(Hire.creator_tenant_id.in_(ids))
            .group_by(Hire.creator_tenant_id)
        )
        for creator, handed, late, removed, rejected in rows.all():
            out[creator] = Record(int(handed), int(late), int(removed), int(rejected))
        gone = await db.execute(
            sa.select(Hire.creator_tenant_id, sa.func.count())
            .where(
                Hire.creator_tenant_id.in_(ids),
                Hire.state == str(HireState.CANCELLED),
                Hire.started_at.is_not(None),
                sa.or_(Hire.ended_by == "CREATOR", late_cancel),
            )
            .group_by(Hire.creator_tenant_id)
        )
        for creator, count in gone.all():
            out[creator].failed += int(count)
    return out


async def seller_rates(db: AsyncSession, seller_tenant_id: uuid.UUID) -> Rates:
    from app.market.advisor import DEFAULT_DELIVERY_RATE, _delivery_rate

    return Rates(
        ctr=await ctr_rate(db),
        conversion=await conversion_rate(db, seller_tenant_id),
        delivered=await _delivery_rate(db, seller_tenant_id) or DEFAULT_DELIVERY_RATE,
    )


async def margins(
    db: AsyncSession, settings: Settings, listings: dict[uuid.UUID, uuid.UUID | None]
) -> dict[uuid.UUID, int | None]:
    """``Md`` per brief item (V5 feature records), or none at all unless every item has one."""
    from app.discovery.features import listing_records

    nothing: dict[uuid.UUID, int | None] = dict.fromkeys(listings)
    wanted = [i for i in listings.values() if i is not None]
    if not wanted or len(wanted) < len(listings):
        return nothing
    found = await listing_records(db, settings, wanted)
    out: dict[uuid.UUID, int | None] = {}
    for item, listing in listings.items():
        margin = int((found.get(str(listing)) or {}).get("md") or 0)
        if margin <= 0:
            return nothing
        out[item] = margin
    return out
