"""Stage A: the day-0 Bayesian ranker (V5 spec §4.1, §4.4, Appendix A).

Pure functions over two small records, :class:`Item` (a listing as the
ranker sees it) and :class:`Viewer` (a creator), so the production feed and
the simulator (:mod:`app.discovery.sim`) run the same code.

For creator ``u`` and listing ``l``::

    V = p_open · p_take · s · e                (creator earnings per impression)
    W = p_take · s · Md                        (seller contribution per impression)
    Score = V · W_norm^0.3 · p_accept^γ · Q_seller · F_fresh · G_sat
            · H_fatigue · L_level · demotion

* ``p_open``/``p_take``: Beta posterior means (category prior) × affinity
  ``a = clamp(0.5 + cos(interest, listing), 0.2, 1.5)``.
* ``s = λ_u · κ_l``: Gamma–Poisson creator rate (prior 1, 2; exposure in
  30 contract-days) × the listing multiplier.
* ``e``: commission per delivered order; ``Md``: the seller's margin after
  commission and fee (internal only, never shown).

The learned ranker (Stage B) swaps ``p_open``, ``p_take`` and ``s`` for its
heads' predictions through ``predict`` and keeps every multiplier.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from statistics import median
from typing import Any

from app.discovery.vectors import Vector, normalise, unit_cosine

__all__ = [
    "FALLBACK_OPEN_PRIOR",
    "FALLBACK_TAKE_PRIOR",
    "STAGE_A_VERSION",
    "Item",
    "Predict",
    "Scored",
    "Viewer",
    "affinity",
    "auto_approve_ok",
    "beta_mean",
    "congestion",
    "creator_rate",
    "fatigue",
    "freshness",
    "level_multiplier",
    "method_of_moments",
    "reason_codes",
    "score_items",
    "seller_quality",
    "stage_a_predict",
    "update_interest",
    "wilson_lower_bound",
]

STAGE_A_VERSION = "stage_a_v1"
#: ≈ 5% open rate, 10% take-per-open (§4.4 fallbacks).
FALLBACK_OPEN_PRIOR = (2.0, 38.0)
FALLBACK_TAKE_PRIOR = (1.0, 9.0)
#: Gamma–Poisson prior (Appendix A.5): mean 0.5 delivered per 30 contract-days.
RATE_ALPHA0 = 1.0
RATE_BETA0 = 2.0
W_EXPONENT = 0.3
GAMMA_ACCEPT = 1.0
LEVEL_VISIBILITY = {1: 1.00, 2: 1.05, 3: 1.10, 4: 1.15}
AUTO_APPROVE_MIN_LEVEL = 2


# ------------------------------------------------------------- estimators ---


def beta_mean(alpha: float, beta: float, successes: float, trials: float) -> float:
    failures = max(0.0, trials - successes)
    return (alpha + max(0.0, successes)) / (alpha + beta + max(0.0, successes) + failures)


def method_of_moments(rates: Sequence[float]) -> tuple[float, float] | None:
    """A Beta prior from observed rates (Appendix A.5); ``None`` when degenerate."""
    if len(rates) < 2:
        return None
    m = sum(rates) / len(rates)
    v = sum((r - m) ** 2 for r in rates) / (len(rates) - 1)
    if not 0 < m < 1 or v <= 0 or v >= m * (1 - m):
        return None
    common = m * (1 - m) / v - 1
    alpha, beta = m * common, (1 - m) * common
    if alpha <= 0 or beta <= 0:
        return None
    # Keep the prior weak: at most 200 pseudo-observations.
    scale = min(1.0, 200.0 / (alpha + beta))
    return alpha * scale, beta * scale


def wilson_lower_bound(successes: int, trials: int, z: float = 1.96) -> float:
    """Appendix A.4: 9/10 → 0.596, 80/100 → 0.711."""
    if trials <= 0:
        return 0.0
    p = successes / trials
    z2 = z * z
    centre = p + z2 / (2 * trials)
    spread = z * math.sqrt(p * (1 - p) / trials + z2 / (4 * trials * trials))
    return (centre - spread) / (1 + z2 / trials)


def creator_rate(delivered: float, exposure_30d: float) -> float:
    """λ = (α0 + delivered) / (β0 + exposure); A.5: 12 over 3 → 2.6."""
    return (RATE_ALPHA0 + max(0.0, delivered)) / (RATE_BETA0 + max(0.0, exposure_30d))


def seller_quality(lower_bound: float | None) -> float:
    """``Q_seller = 0.5 + 0.7·LB`` in [0.5, 1.2]; unknown sellers sit in the middle."""
    if lower_bound is None:
        return 0.85
    return max(0.5, min(1.2, 0.5 + 0.7 * lower_bound))


def freshness(age_days: float) -> float:
    """A.12: t = 0 → 1.5, 1 → 1.358, 3 → 1.184, 7 → 1.048."""
    return 1.0 + 0.5 * math.exp(-max(0.0, age_days) / 3.0)


def congestion(active: int, capacity: int | None) -> float:
    """A.12: x = 0 → 1.0, 0.5 → 0.8, 1 → 0.5, 2 → 0.2. No capacity: no congestion."""
    if not capacity:
        return 1.0
    x = active / capacity
    return 1.0 / (1.0 + x * x)


def fatigue(views_without_action: int) -> float:
    if views_without_action <= 1:
        return 1.0
    return float(0.7 ** (views_without_action - 1))


def level_multiplier(level: int) -> float:
    return LEVEL_VISIBILITY.get(level, 1.0)


# ---------------------------------------------------------------- records ---


@dataclass(slots=True)
class Item:
    """A listing as the ranker sees it (features pre-joined, §4.12)."""

    id: str
    seller_id: str
    category: str
    deal_mode: str = "OPEN"
    #: ``e(l)``: commission per delivered order at the average item revenue.
    per_delivered_paisa: int = 0
    #: ``Md(l)``: seller margin after commission and fee, per delivered order.
    margin_paisa: int = 0
    price_paisa: int = 0
    rate_bps: int = 0
    has_discount: bool = False
    age_days: float = 30.0
    #: 30-day window counters, all surfaces.
    impressions: int = 0
    opens: int = 0
    takes: int = 0
    open_prior: tuple[float, float] = FALLBACK_OPEN_PRIOR
    take_prior: tuple[float, float] = FALLBACK_TAKE_PRIOR
    #: Listing sales multiplier ``κ_l`` in [0.3, 3].
    kappa: float = 1.0
    seller_lb: float | None = None
    seller_approved: int = 0
    seller_declined: int = 0
    active_contracts: int = 0
    capacity: int | None = None
    min_level: int = 1
    districts: tuple[str, ...] = ()
    auto_approve: dict[str, Any] = field(default_factory=dict)
    sketch: Vector | None = None
    #: × 1 normally; × 0.3 flagged/overdue; × 0 removed.
    demotion: float = 1.0
    #: Impressions since the listing went live, and hours since then (§4.8).
    live_impressions: int = 0
    live_hours: float = 1_000.0
    trending_z: float = 0.0


@dataclass(slots=True)
class Viewer:
    """A creator as the ranker sees them."""

    id: str
    level: int = 1
    niches: tuple[str, ...] = ()
    districts: tuple[str, ...] = ()
    interest: Vector | None = None
    delivered: float = 0.0
    exposure_30d: float = 0.0
    #: listing id → feed views without any action.
    views: dict[str, int] = field(default_factory=dict)


@dataclass(slots=True)
class Scored:
    item: Item
    score: float
    p_open: float
    p_take: float
    sales: float
    value_creator: float
    value_seller: float
    affinity: float
    chips: list[str] = field(default_factory=list)
    source: str = ""
    position: int = 0
    propensity: float = 1.0
    explore: bool = False


#: ``(viewer, item) -> (p_open, p_take, s)``; Stage B installs its heads here.
Predict = Callable[[Viewer, Item], tuple[float, float, float]]


def auto_approve_ok(item: Item, viewer: Viewer) -> bool:
    rule = item.auto_approve or {}
    # Listings B3: a requirements rule (niches/platforms/min_followers) never auto-approves.
    if not rule or set(rule) & {"niches", "platforms", "min_followers"}:
        return False
    min_level = max(AUTO_APPROVE_MIN_LEVEL, int(rule.get("min_level") or 1))
    if viewer.level < min_level:
        return False
    districts = rule.get("districts")
    return not districts or bool(set(districts) & set(viewer.districts))


def affinity(viewer: Viewer, item: Item) -> float:
    if viewer.interest is not None and item.sketch is not None:
        base = unit_cosine(viewer.interest, item.sketch)
    else:
        base = 0.5 if item.category in viewer.niches else 0.0
    return max(0.2, min(1.5, 0.5 + base))


def stage_a_predict(
    viewer: Viewer, item: Item, *, rng: random.Random | None = None
) -> tuple[float, float, float, float]:
    """``(p_open, p_take, s, affinity)``; with ``rng`` the rates are Thompson draws."""
    a = affinity(viewer, item)
    oa, ob = item.open_prior
    ta, tb = item.take_prior
    if rng is None:
        p_open = beta_mean(oa, ob, item.opens, item.impressions)
        p_take = beta_mean(ta, tb, item.takes, item.opens)
    else:
        p_open = rng.betavariate(oa + item.opens, ob + max(0, item.impressions - item.opens))
        p_take = rng.betavariate(ta + item.takes, tb + max(0, item.opens - item.takes))
    sales = creator_rate(viewer.delivered, viewer.exposure_30d) * item.kappa
    return min(1.0, p_open * a), min(1.0, p_take * a), sales, a


def _p_accept(viewer: Viewer, item: Item) -> float:
    if item.deal_mode != "APPROVAL":
        return 1.0
    if auto_approve_ok(item, viewer):
        return 0.95
    return beta_mean(1.0, 1.0, item.seller_approved, item.seller_approved + item.seller_declined)


def _multipliers(viewer: Viewer, item: Item) -> float:
    return (
        seller_quality(item.seller_lb)
        * freshness(item.age_days)
        * congestion(item.active_contracts, item.capacity)
        * fatigue(viewer.views.get(item.id, 0))
        * level_multiplier(viewer.level)
        * item.demotion
    )


def score_items(
    viewer: Viewer,
    items: Sequence[Item],
    *,
    predict: Predict | None = None,
    rng: random.Random | None = None,
) -> list[Scored]:
    """Score every candidate for one viewer (unsorted).

    ``predict`` replaces the Bayesian rates (Stage B); ``rng`` turns them into
    Thompson draws (exploration slots).
    """
    raw: list[tuple[Item, float, float, float, float, float, float]] = []
    for item in items:
        if predict is not None:
            p_open, p_take, sales = predict(viewer, item)
            a = affinity(viewer, item)
        else:
            p_open, p_take, sales, a = stage_a_predict(viewer, item, rng=rng)
        v = p_open * p_take * sales * max(0, item.per_delivered_paisa)
        w = p_take * sales * max(1, item.margin_paisa)
        raw.append((item, p_open, p_take, sales, a, v, w))
    positive = [w for *_, w in raw if w > 0]
    w_median = median(positive) if positive else 1.0
    out: list[Scored] = []
    for item, p_open, p_take, sales, a, v, w in raw:
        w_norm = (w / w_median) if w_median > 0 else 1.0
        score = (
            v
            * (w_norm**W_EXPONENT if w_norm > 0 else 0.0)
            * _p_accept(viewer, item) ** GAMMA_ACCEPT
            * _multipliers(viewer, item)
        )
        out.append(
            Scored(
                item=item,
                score=score,
                p_open=p_open,
                p_take=p_take,
                sales=sales,
                value_creator=v,
                value_seller=w,
                affinity=a,
            )
        )
    return out


# ---------------------------------------------------------------- reasons ---


def reason_codes(viewer: Viewer, scored: Scored, *, high_commission_paisa: int) -> list[str]:
    """1-2 reason chips from what drove the score (§5.1.5). Codes; clients word them."""
    item = scored.item
    codes: list[str] = []
    if scored.source == "following":
        codes.append("FOLLOWING")
    if item.category in viewer.niches and scored.affinity >= 0.9:
        codes.append("AUDIENCE_MATCH")
    if item.seller_lb is not None and item.seller_lb >= 0.8:
        codes.append("DELIVERED_80")
    if item.age_days < 7:
        codes.append("NEW")
    if high_commission_paisa and item.per_delivered_paisa >= high_commission_paisa:
        codes.append("HIGH_COMMISSION")
    if scored.source == "trending" or item.trending_z >= 2.0:
        codes.append("TRENDING")
    if scored.source == "co_take":
        codes.append("SIMILAR_CREATORS")
    if not codes:
        codes.append("AUDIENCE_MATCH" if item.category in viewer.niches else "EXPLORE")
    return codes[:2]


# --------------------------------------------------------------- interest ---

INTEREST_ETA = 0.1
#: §4.4: open 1, save 2, share 2, take 4, delivered sale 8, hide −2.
ACTION_WEIGHTS = {
    "open": 1.0,
    "save": 2.0,
    "share": 2.0,
    "take": 4.0,
    "delivered": 8.0,
    "hide": -2.0,
}


def update_interest(current: Vector | None, item: Vector | None, action: str) -> Vector | None:
    """The online EMA ``v ← normalise((1 − η)·v + η·w_a·v_item)`` (Appendix A.11)."""
    weight = ACTION_WEIGHTS.get(action, 0.0)
    if not weight or item is None or not len(item):
        return current
    if current is None or len(current) != len(item):
        return normalise(item) if weight > 0 else current
    return normalise(
        (1 - INTEREST_ETA) * c + INTEREST_ETA * weight * x
        for c, x in zip(current, item, strict=True)
    )
