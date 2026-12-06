"""Simulation benchmark (V5 spec §4.11): the proof gate before real traffic.

``python -m app.discovery.sim [--ci] [--seed N]`` builds a synthetic market with
known ground truth and runs four rankers through the same 30 days of feeds,
each in its own copy of the world (their feedback loops differ):

* ``RANDOM`` — random eligible listings;
* ``POPULAR`` — the global smoothed take rate, no personalisation;
* ``STAGE_A`` — the production Bayesian ranker: candidates → :func:`score_items`
  → :func:`rank_feed` (MMR, caps, exploration slots), stats updated nightly;
* ``STAGE_B`` — the production learned heads (:mod:`app.discovery.learned`),
  retrained on the simulated logs every other night, Stage A until it has data.

Truth: 12 categories in a 16-d latent space; a creator's latent mixes three
niche centres; ``p_take = σ(a·⟨u,l⟩ + b_l)`` and ``p_open = σ(a_o·⟨u,l⟩ + o_l)``;
seller delivery rates ~ Beta(8, 3); a take ships Poisson(λ_u·q_l) orders over
30 days, each delivered with the seller's rate. What the rankers see is noisy:
a listing's "embedding" is its latent plus noise, a creator starts from the
mean of their niche categories and learns by the §4.4 EMA.

Metrics: **EDCI** (expected delivered commission per 1,000 impressions, from
the truth of what was shown), **NDCG@10** against the true value order,
exposure **Gini** over listings, and the share of **new listings** reaching the
minimum impressions within 72 simulated hours.

Gate (§4.11): STAGE_A ≥ 1.15 × POPULAR on EDCI; STAGE_B ≥ 1.05 × STAGE_A after
day 14; STAGE_A Gini ≤ 0.6; ≥ 95% of new listings reach the minimum.
"""

from __future__ import annotations

import argparse
import math
import random
import sys
import time
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.discovery.learned import (
    LinearHead,
    Row,
    base_margins,
    beats,
    evaluate,
    featurize,
    head_ready,
    listing_feature_ids,
    loss_key,
    one_chunk,
    recalibrate,
    sampled_offset,
    viewer_feature_ids,
)
from app.discovery.rerank import rank_feed
from app.discovery.scoring import (
    FALLBACK_OPEN_PRIOR,
    FALLBACK_TAKE_PRIOR,
    Item,
    Viewer,
    method_of_moments,
    score_items,
    update_interest,
    wilson_lower_bound,
)
from app.discovery.vectors import mean, normalise, unit_cosine

__all__ = ["GATE", "SimConfig", "SimResult", "gate_problems", "run", "run_all"]

RANKERS = ("RANDOM", "POPULAR", "STAGE_A", "STAGE_B")
GATE = {
    "stage_a_vs_popular_edci": 1.15,
    "stage_b_vs_stage_a_edci": 1.05,
    "max_gini": 0.6,
    "new_listing_reach": 0.95,
}


@dataclass(frozen=True, slots=True)
class SimConfig:
    creators: int = 500
    listings: int = 800
    new_listings: int = 80
    sellers: int = 200
    categories: int = 12
    dim: int = 16
    days: int = 30
    feed_size: int = 20
    #: Stage B is compared from this day (§4.11 "after simulated day 14").
    compare_from_day: int = 15
    #: Stage B trains from this day, then every other night; a head serves only
    #: once :func:`head_ready` (§4.5, positives scaled to the market's size).
    train_from_day: int = 14
    head_min_positives: int = 2000
    min_impressions: int = 150
    negative_keep_rate: float = 0.2
    propensity_draws: int = 2
    seed: int = 20261207

    @classmethod
    def ci(cls) -> SimConfig:
        """Small enough for CI (< 60 s), same shape."""
        return cls(
            creators=120,
            listings=200,
            new_listings=20,
            sellers=50,
            days=22,
            compare_from_day=12,
            train_from_day=11,
            min_impressions=60,
            head_min_positives=250,
        )


@dataclass(slots=True)
class SimResult:
    ranker: str
    edci: float
    edci_late: float
    ndcg10: float
    gini: float
    new_reach: float
    impressions: int
    seconds: float
    #: STAGE_B: Stage A's late EDCI on the same requests and state.
    edci_late_baseline: float | None = None

    def row(self) -> str:
        same = (
            f", Stage A same state {self.edci_late_baseline:,.0f}"
            if self.edci_late_baseline is not None
            else ""
        )
        return (
            f"| {self.ranker} | {self.edci:,.0f} (late {self.edci_late:,.0f}{same}) | "
            f"{self.ndcg10:.3f} | {self.gini:.3f} | {self.new_reach:.0%} |"
        )


# ------------------------------------------------------------------ world ---


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-z))


def _unit(rng: random.Random, dim: int) -> list[float]:
    return list(normalise(rng.gauss(0, 1) for _ in range(dim)))


@dataclass(slots=True)
class _Listing:
    id: str
    seller: int
    category: str
    latent: list[float]
    observed: list[float]
    open_bias: float
    take_bias: float
    quality: float
    price_paisa: int
    rate_bps: int
    margin_paisa: int
    arrival_day: int
    age_at_start: float
    capacity: int | None = None


@dataclass(slots=True)
class _Creator:
    id: str
    latent: list[float]
    niches: tuple[str, ...]
    rate: float


@dataclass(slots=True)
class _World:
    config: SimConfig
    categories: list[str]
    listings: list[_Listing]
    creators: list[_Creator]
    seller_delivery: list[float]
    a_take: float = 3.0
    a_open: float = 2.0

    def truth(self, creator: _Creator, listing: _Listing) -> tuple[float, float, float, float]:
        """``(p_open, p_take, delivered orders in 30 days, commission per delivered)``."""
        inner = sum(a * b for a, b in zip(creator.latent, listing.latent, strict=True))
        p_open = _sigmoid(self.a_open * inner + listing.open_bias)
        p_take = _sigmoid(self.a_take * inner + listing.take_bias)
        shipped = creator.rate * listing.quality * (0.6 + 0.4 * max(0.0, inner))
        delivered = shipped * self.seller_delivery[listing.seller]
        commission = listing.price_paisa * listing.rate_bps // 10_000
        return p_open, p_take, delivered, commission

    def value(self, creator: _Creator, listing: _Listing) -> float:
        p_open, p_take, delivered, commission = self.truth(creator, listing)
        return p_open * p_take * delivered * commission


def build_world(config: SimConfig) -> _World:
    rng = random.Random(config.seed)  # noqa: S311 - seeded, not security
    names = [f"cat{i:02d}" for i in range(config.categories)]
    centres = {name: _unit(rng, config.dim) for name in names}
    seller_delivery = [rng.betavariate(8, 3) for _ in range(config.sellers)]
    listings: list[_Listing] = []
    total = config.listings + config.new_listings
    for i in range(total):
        category = names[i % len(names)]
        latent = list(normalise(c + 0.6 * rng.gauss(0, 1) for c in centres[category]))
        observed = list(normalise(x + 0.2 * rng.gauss(0, 1) for x in latent))
        price = int(math.exp(rng.gauss(math.log(80_000), 0.5)))
        rate = rng.randrange(800, 2600, 100)
        margin = int(price * (0.42 - rate * 1.2 / 10_000)) - 10_000
        new = i >= config.listings
        listings.append(
            _Listing(
                id=f"l{i:04d}",
                seller=rng.randrange(config.sellers),
                category=category,
                latent=latent,
                observed=observed,
                open_bias=rng.gauss(-2.4, 0.5),
                take_bias=rng.gauss(-2.3, 0.6),
                quality=math.exp(rng.gauss(0.0, 0.4)),
                price_paisa=price,
                rate_bps=rate,
                margin_paisa=margin,
                arrival_day=(
                    1 + (i - config.listings) * (config.days - 4) // max(1, config.new_listings)
                    if new
                    else 0
                ),
                age_at_start=0.0 if new else rng.uniform(7, 60),
                capacity=None if rng.random() < 0.4 else rng.randrange(10, 61),
            )
        )
    creators: list[_Creator] = []
    for i in range(config.creators):
        niches = tuple(rng.sample(names, 3))
        mix = [
            1.0 * a + 0.6 * b + 0.4 * c + 0.3 * rng.gauss(0, 1)
            for a, b, c in zip(*(centres[n] for n in niches), strict=True)
        ]
        creators.append(
            _Creator(
                id=f"c{i:04d}",
                latent=list(normalise(mix)),
                niches=niches,
                rate=rng.gammavariate(2.0, 0.6),
            )
        )
    return _World(config, names, listings, creators, seller_delivery)


# ------------------------------------------------------------ simulation ---


@dataclass(slots=True)
class _State:
    impressions: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    opens: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    takes: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    live_impressions: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    reach_hit: dict[str, bool] = field(default_factory=dict)
    taken: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    views: dict[str, dict[str, int]] = field(default_factory=lambda: defaultdict(dict))
    interest: dict[str, list[float]] = field(default_factory=dict)
    #: (day, creator, listing, shipped, delivered) scheduled order outcomes.
    pending: list[tuple[int, str, str, int, int]] = field(default_factory=list)
    creator_delivered: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    creator_contract_days: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    listing_delivered: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    listing_contract_days: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    seller_shipped: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    seller_delivered: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    contracts: list[tuple[str, str, int]] = field(default_factory=list)
    open_prior: dict[str, tuple[float, float]] = field(default_factory=dict)
    take_prior: dict[str, tuple[float, float]] = field(default_factory=dict)
    #: (day, row) training logs; heads train on the last TRAIN_WINDOW_DAYS.
    open_rows: list[tuple[int, Row]] = field(default_factory=list)
    take_rows: list[tuple[int, Row]] = field(default_factory=list)
    heads: dict[str, LinearHead] = field(default_factory=dict)


def _gini(values: Sequence[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    total = sum(ordered)
    if n == 0 or total == 0:
        return 0.0
    weighted = sum((i + 1) * v for i, v in enumerate(ordered))
    return (2 * weighted) / (n * total) - (n + 1) / n


def _category_centroids(world: _World) -> dict[str, list[float]]:
    by_cat: dict[str, list[list[float]]] = defaultdict(list)
    for listing in world.listings:
        by_cat[listing.category].append(listing.observed)
    return {cat: list(mean(vectors) or []) for cat, vectors in by_cat.items()}


def _items(world: _World, state: _State, day: int, live: list[_Listing]) -> dict[str, Item]:
    kappa_global = (1 + sum(state.listing_delivered.values())) / (
        2 + sum(state.listing_contract_days.values()) / 30
    )
    items: dict[str, Item] = {}
    for listing in live:
        rate = (1 + state.listing_delivered[listing.id]) / (
            2 + state.listing_contract_days[listing.id] / 30
        )
        shipped = state.seller_shipped[listing.seller]
        commission = listing.price_paisa * listing.rate_bps // 10_000
        live_days = day - listing.arrival_day
        items[listing.id] = Item(
            id=listing.id,
            seller_id=str(listing.seller),
            category=listing.category,
            per_delivered_paisa=commission,
            margin_paisa=listing.margin_paisa,
            price_paisa=listing.price_paisa,
            rate_bps=listing.rate_bps,
            age_days=listing.age_at_start + live_days,
            impressions=state.impressions[listing.id],
            opens=state.opens[listing.id],
            takes=state.takes[listing.id],
            open_prior=state.open_prior.get(listing.category, FALLBACK_OPEN_PRIOR),
            take_prior=state.take_prior.get(listing.category, FALLBACK_TAKE_PRIOR),
            kappa=max(0.3, min(3.0, rate / kappa_global)) if kappa_global > 0 else 1.0,
            seller_lb=(
                wilson_lower_bound(state.seller_delivered[listing.seller], shipped)
                if shipped >= 5
                else None
            ),
            sketch=listing.observed,
            live_impressions=state.live_impressions[listing.id],
            active_contracts=state.takes[listing.id],
            capacity=listing.capacity,
            live_hours=(live_days * 24.0 + 12.0) if listing.arrival_day > 0 else 10_000.0,
        )
    return items


def _nightly(world: _World, state: _State) -> None:
    by_cat_open: dict[str, list[float]] = defaultdict(list)
    by_cat_take: dict[str, list[float]] = defaultdict(list)
    for listing in world.listings:
        imps = state.impressions[listing.id]
        if imps >= 100:
            by_cat_open[listing.category].append(state.opens[listing.id] / imps)
            if state.opens[listing.id] >= 10:
                by_cat_take[listing.category].append(
                    state.takes[listing.id] / state.opens[listing.id]
                )
    for cat in world.categories:
        prior = method_of_moments(by_cat_open[cat])
        if prior:
            state.open_prior[cat] = prior
        prior = method_of_moments(by_cat_take[cat])
        if prior:
            state.take_prior[cat] = prior


TRAIN_WINDOW_DAYS = 12


def _train(state: _State, sales_rows: list[tuple[int, Row]], day: int, config: SimConfig) -> None:
    """The nightly job and the promotion rule, simulated (§4.5).

    Train on the window up to yesterday, validate on today's rows; a head
    serves only while it beats Stage A on the validation day (NE ≥ 1% better,
    calibration in range), the same bar ``discovery_eval`` sets for real
    traffic. The head already serving is re-checked on the same day and kept
    if it still wins and the new one does not.
    """
    logs = {"open": state.open_rows, "take": state.take_rows, "sales": sales_rows}
    for head_name, logged in logs.items():
        positives = sum(1 for _when, row in logged if row.label > 0)
        if not head_ready(
            positives, day, min_positives=config.head_min_positives, min_days=config.train_from_day
        ):
            continue
        train = [row for when, row in logged if day - TRAIN_WINDOW_DAYS < when < day]
        validation = [row for when, row in logged if when == day]
        keep = config.negative_keep_rate if head_name == "open" else 1.0
        head = LinearHead(head_name)
        head.train(one_chunk(train), epochs=3)
        stage_a = evaluate(LinearHead(head_name), validation, keep_rate=keep)
        contenders = [head]
        if head_name in state.heads:
            contenders.append(state.heads[head_name])
        winners = [
            (evaluate(h, validation, keep_rate=keep)[loss_key(head_name)], i, h)
            for i, h in enumerate(contenders)
            if beats(head_name, evaluate(h, validation, keep_rate=keep), stage_a)
        ]
        if winners:
            state.heads[head_name] = min(winners)[2]
        else:
            state.heads.pop(head_name, None)


def run(world: _World, ranker: str) -> SimResult:
    config = world.config
    started = time.monotonic()
    rng = random.Random(config.seed * 13 + RANKERS.index(ranker))  # noqa: S311 - seeded, not security
    state = _State()
    centroids = _category_centroids(world)
    creators = {c.id: c for c in world.creators}
    listings = {item.id: item for item in world.listings}
    for creator in world.creators:
        state.interest[creator.id] = list(mean([centroids[n] for n in creator.niches]) or [])
    total_value = 0.0
    total_imps = 0
    late_value = 0.0
    late_imps = 0
    #: Stage B only: Stage A's feed for the same request and state (counterfactual).
    shadow_value = 0.0
    shadow_imps = 0
    ndcg_sum = 0.0
    ndcg_n = 0
    sales_rows: list[tuple[int, Row]] = []

    for day in range(config.days):
        live = [item for item in world.listings if item.arrival_day <= day]
        items = _items(world, state, day, live)
        popular = sorted(
            items.values(), key=lambda it: (it.takes + 1) / (it.impressions + 50), reverse=True
        )
        listing_ids = (
            {lid: listing_feature_ids(it) for lid, it in items.items()}
            if ranker == "STAGE_B"
            else {}
        )
        predict = _predictor(state, config, listing_ids) if ranker == "STAGE_B" else None
        sims: dict[tuple[str, str], float] = {}
        for creator in world.creators:
            taken = state.taken[creator.id]
            eligible = [
                it
                for lid, it in items.items()
                if lid not in taken and (not it.capacity or it.active_contracts < it.capacity)
            ]
            viewer = Viewer(
                id=creator.id,
                niches=creator.niches,
                interest=state.interest[creator.id],
                delivered=state.creator_delivered[creator.id],
                exposure_30d=state.creator_contract_days[creator.id] / 30,
                views=state.views[creator.id],
            )
            if ranker == "RANDOM":
                shown = rng.sample(eligible, min(config.feed_size, len(eligible)))
            elif ranker == "POPULAR":
                open_ids = {it.id for it in eligible}
                shown = [it for it in popular if it.id in open_ids][: config.feed_size]
            else:
                candidates = _candidates(viewer, eligible, config)
                scored = score_items(viewer, candidates, predict=predict)
                ranked = rank_feed(
                    viewer,
                    scored,
                    k=config.feed_size,
                    rng=rng,
                    min_impressions=config.min_impressions,
                    propensity_draws=config.propensity_draws,
                    explore_pool=30,
                    similarity_cache=sims,
                )
                shown = [s.item for s in ranked]
                if predict is not None and day >= config.compare_from_day:
                    baseline = rank_feed(
                        viewer,
                        score_items(viewer, candidates),
                        k=config.feed_size,
                        rng=random.Random(rng.random()),  # noqa: S311 - seeded, not security
                        min_impressions=config.min_impressions,
                        propensity_draws=config.propensity_draws,
                        explore_pool=30,
                        similarity_cache=sims,
                    )
                    for entry in baseline:
                        shadow_value += world.value(creator, listings[entry.item.id])
                        shadow_imps += 1
            # NDCG@10 against the true value order of everything eligible
            # (on a third of the feeds: the metric, not the market, is sampled).
            if (day + int(creator.id[1:])) % 3 == 0:
                truth = {it.id: world.value(creator, listings[it.id]) for it in eligible}
                ideal = sorted(truth.values(), reverse=True)[:10]
                idcg = sum(v / math.log2(i + 2) for i, v in enumerate(ideal))
                dcg = sum(truth[it.id] / math.log2(i + 2) for i, it in enumerate(shown[:10]))
                if idcg > 0:
                    ndcg_sum += dcg / idcg
                    ndcg_n += 1
            for position, item in enumerate(shown, start=1):
                listing = listings[item.id]
                p_open, p_take, delivered, commission = world.truth(creator, listing)
                value = p_open * p_take * delivered * commission
                total_value += value
                total_imps += 1
                if day >= config.compare_from_day:
                    late_value += value
                    late_imps += 1
                state.impressions[item.id] += 1
                if listing.arrival_day > 0 and day - listing.arrival_day < 3:
                    state.live_impressions[item.id] += 1
                    if state.live_impressions[item.id] >= config.min_impressions:
                        state.reach_hit[item.id] = True
                features = (
                    featurize(
                        viewer,
                        item,
                        position=position,
                        listing_ids=listing_ids[item.id],
                        viewer_ids=viewer_feature_ids(viewer),
                    )
                    if ranker == "STAGE_B"
                    else None
                )
                margins = base_margins(viewer, item) if features is not None else {}
                opened = rng.random() < p_open
                if features is not None and (opened or rng.random() < config.negative_keep_rate):
                    state.open_rows.append(
                        (
                            day,
                            Row(
                                features,
                                1.0 if opened else 0.0,
                                1.0 if opened else 1 / config.negative_keep_rate,
                                offset=sampled_offset(margins["open"], config.negative_keep_rate),
                            ),
                        )
                    )
                if not opened:
                    state.views[creator.id][item.id] = state.views[creator.id].get(item.id, 0) + 1
                    continue
                state.opens[item.id] += 1
                state.interest[creator.id] = list(
                    update_interest(state.interest[creator.id], listing.observed, "open")
                    or state.interest[creator.id]
                )
                took = rng.random() < p_take
                if features is not None:
                    state.take_rows.append(
                        (day, Row(features, 1.0 if took else 0.0, offset=margins["take"]))
                    )
                if not took:
                    continue
                state.takes[item.id] += 1
                taken.add(item.id)
                state.interest[creator.id] = list(
                    update_interest(state.interest[creator.id], listing.observed, "take")
                    or state.interest[creator.id]
                )
                shipped_rate = (
                    creator.rate
                    * listing.quality
                    * (
                        0.6
                        + 0.4
                        * max(
                            0.0,
                            sum(a * b for a, b in zip(creator.latent, listing.latent, strict=True)),
                        )
                    )
                )
                shipped = _poisson(rng, shipped_rate)
                delivered_n = sum(
                    1
                    for _ in range(shipped)
                    if rng.random() < world.seller_delivery[listing.seller]
                )
                state.contracts.append((creator.id, item.id, day))
                if features is not None:
                    sales_rows.append(
                        (
                            day,
                            Row(features, float(delivered_n), 1.0, 30.0, offset=margins["sales"]),
                        )
                    )
                for k in range(shipped):
                    when = day + 1 + rng.randrange(30)
                    state.pending.append(
                        (when, creator.id, item.id, 1, 1 if k < delivered_n else 0)
                    )
        # End of day: outcomes due today, contract exposure, stats, training.
        due = [p for p in state.pending if p[0] <= day]
        state.pending = [p for p in state.pending if p[0] > day]
        for _when, creator_id, listing_id, shipped_n, delivered_n in due:
            listing = listings[listing_id]
            state.seller_shipped[listing.seller] += shipped_n
            state.seller_delivered[listing.seller] += delivered_n
            state.creator_delivered[creator_id] += delivered_n
            state.listing_delivered[listing_id] += delivered_n
            if delivered_n:
                state.interest[creator_id] = list(
                    update_interest(state.interest[creator_id], listing.observed, "delivered")
                    or state.interest[creator_id]
                )
        for creator_id, listing_id, _start in state.contracts:
            state.creator_contract_days[creator_id] += 1
            state.listing_contract_days[listing_id] += 1
        _nightly(world, state)
        if ranker == "STAGE_B" and day >= config.train_from_day and day % 2 == 0:
            _train(state, sales_rows, day, config)

    new_ids = [
        item.id
        for item in world.listings
        if item.arrival_day > 0 and item.arrival_day <= config.days - 3
    ]
    reach = sum(1 for lid in new_ids if state.reach_hit.get(lid)) / len(new_ids) if new_ids else 1.0
    exposure = [
        float(state.impressions[item.id])
        for item in world.listings
        if item.arrival_day < config.days
    ]
    del creators
    return SimResult(
        ranker=ranker,
        edci=1000 * total_value / max(1, total_imps) / 100,
        edci_late=1000 * late_value / max(1, late_imps) / 100,
        ndcg10=ndcg_sum / max(1, ndcg_n),
        gini=_gini(exposure),
        new_reach=reach,
        impressions=total_imps,
        seconds=time.monotonic() - started,
        edci_late_baseline=(1000 * shadow_value / shadow_imps / 100 if shadow_imps else None),
    )


def _poisson(rng: random.Random, lam: float) -> int:
    threshold = math.exp(-lam)
    k, p = 0, 1.0
    while True:
        p *= rng.random()
        if p <= threshold:
            return k
        k += 1


def _candidates(viewer: Viewer, eligible: list[Item], config: SimConfig) -> list[Item]:
    """The §4.2 generators, simulated: niche match ∪ nearest by sketch ∪ fresh ∪ trending."""
    by_cos = sorted(eligible, key=lambda it: unit_cosine(viewer.interest, it.sketch), reverse=True)
    chosen: dict[str, Item] = {it.id: it for it in by_cos[:120]}
    for it in eligible:
        if it.category in viewer.niches or it.age_days < 7:
            chosen.setdefault(it.id, it)
    trending = sorted(eligible, key=lambda it: it.takes, reverse=True)[:40]
    for it in trending:
        chosen.setdefault(it.id, it)
    return list(chosen.values())[:400]


def _predictor(  # type: ignore[no-untyped-def]
    state: _State, config: SimConfig, listing_ids: dict[str, tuple[int, ...]]
):
    heads = state.heads
    if not heads:
        return None
    open_head = heads.get("open")
    take_head = heads.get("take")
    sales_head = heads.get("sales")

    viewer_cache: dict[str, tuple[int, ...]] = {}

    def predict(viewer: Viewer, item: Item) -> tuple[float, float, float]:
        cached = viewer_cache.get(viewer.id)
        if cached is None:
            cached = viewer_cache[viewer.id] = viewer_feature_ids(viewer)
        ids = featurize(
            viewer, item, position=1, listing_ids=listing_ids[item.id], viewer_ids=cached
        )
        margins = base_margins(viewer, item)
        # A head that is not ready serves Stage A's own estimate (its base margin).
        if open_head is not None:
            p_open = recalibrate(
                open_head.predict(
                    ids, offset=sampled_offset(margins["open"], config.negative_keep_rate)
                ),
                config.negative_keep_rate,
            )
        else:
            p_open = 1 / (1 + math.exp(-margins["open"]))
        if take_head is not None:
            p_take = take_head.predict(ids, offset=margins["take"])
        else:
            p_take = 1 / (1 + math.exp(-margins["take"]))
        if sales_head is not None:
            sales = sales_head.predict(ids, offset=margins["sales"])
        else:
            sales = math.exp(margins["sales"])
        return p_open, p_take, sales

    return predict


def run_all(config: SimConfig) -> dict[str, SimResult]:
    world = build_world(config)
    return {name: run(world, name) for name in RANKERS}


def gate_problems(results: dict[str, SimResult]) -> list[str]:
    problems: list[str] = []
    a, b, pop = results["STAGE_A"], results["STAGE_B"], results["POPULAR"]
    if a.edci < GATE["stage_a_vs_popular_edci"] * pop.edci:
        problems.append(f"STAGE_A EDCI {a.edci:.0f} < 1.15 x POPULAR {pop.edci:.0f}")
    baseline = b.edci_late_baseline if b.edci_late_baseline is not None else a.edci_late
    if b.edci_late < GATE["stage_b_vs_stage_a_edci"] * baseline:
        problems.append(
            f"STAGE_B late EDCI {b.edci_late:.0f} < 1.05 x STAGE_A {baseline:.0f} (same state)"
        )
    if a.gini > GATE["max_gini"]:
        problems.append(f"STAGE_A exposure Gini {a.gini:.3f} > 0.6")
    if a.new_reach < GATE["new_listing_reach"]:
        problems.append(f"STAGE_A new-listing reach {a.new_reach:.0%} < 95%")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ecomsbd discovery simulation (§4.11)")
    parser.add_argument("--ci", action="store_true", help="the small CI configuration")
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args(argv)
    config = SimConfig.ci() if args.ci else SimConfig()
    if args.seed is not None:
        config = SimConfig(
            **{**{f: getattr(config, f) for f in config.__slots__}, "seed": args.seed}
        )
    results = run_all(config)
    print(
        "| Ranker | EDCI (BDT per 1,000 impressions) | NDCG@10 | Gini | New-listing min reached |"
    )
    print("|---|---|---|---|---|")
    for result in results.values():
        print(result.row())
    problems = gate_problems(results)
    for problem in problems:
        print(f"GATE FAIL: {problem}")
    if not problems:
        print("GATE PASS")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
