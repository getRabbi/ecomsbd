"""The hiring simulator (V6 WP-H5.4): does ranking bids by Value Score buy more?

``python -m app.discovery.hire.sim [--ci] [--seed N] [--views-in-price X]``

Synthetic creators with **latent view distributions**. Nothing a ranker reads is the
truth: each creator has a hidden ``ln(views) ~ N(μ, σ²)`` where ``μ`` depends only in
part on the followers, and a hidden probability of delivering. What is visible: the
followers, up to 20 past videos drawn from that distribution, the record of past hires
drawn from that probability, and the price they ask. Prices follow the followers (how
rate cards are written today) with noise; ``views_in_price`` moves them towards the
true views, up to a market where a price already says everything.

Each brief gets a random set of bids and a budget; the shop hires down the list while
the money lasts. The lists differ only in their order:

* ``VALUE`` — the production code: tier priors, the §4.1 posterior, the Wilson
  reliability and :func:`score_offers` (Value Score, ``AWARENESS``);
* ``PRICE`` — the cheapest first; ``FOLLOWERS`` — the biggest first;
* ``RANDOM``; and ``ORACLE``, the Value Score on the hidden truth (the ceiling).

**Delivered value** is the views of the posts that really went up: the same draws for
every order, so only the choice differs.

Gate (§8): VALUE ≥ 1.10 × PRICE and VALUE ≥ 1.10 × FOLLOWERS.
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.discovery.hire.predict import (
    LAST_N,
    Sample,
    build_priors,
    factors_for,
    posterior,
    prior_for,
)
from app.discovery.hire.value import Offer, Rates, Record, score_offers
from app.hires.terms import FlatTerms

__all__ = ["GATE", "ORDERS", "HireSimConfig", "HireSimResult", "gate_problems", "run"]

ORDERS = ("VALUE", "PRICE", "FOLLOWERS", "RANDOM", "ORACLE")
GATE = 1.10
NICHES = ("mens-fashion", "kids", "food", "tech", "beauty", "home")
_FORMAT = "DEDICATED_VIDEO"
_RATES = Rates(ctr=0.004, conversion=0.02, delivered=0.7)


@dataclass(frozen=True, slots=True)
class HireSimConfig:
    seed: int = 20261209
    creators: int = 600
    briefs: int = 400
    bids_per_brief: int = 15
    #: A brief's budget, as a multiple of its median bid.
    budget: tuple[float, float] = (2.0, 6.0)
    #: 0: prices follow followers; 1: prices follow the true views.
    views_in_price: float = 0.0

    @classmethod
    def ci(cls) -> HireSimConfig:
        return cls(creators=250, briefs=150)


@dataclass(frozen=True, slots=True)
class _Creator:
    id: str
    followers: int
    niche: str
    mu: float
    sigma: float
    delivers: float
    price_paisa: int
    videos: tuple[int, ...]
    record: Record

    def mean_views(self) -> float:
        return math.exp(self.mu + self.sigma**2 / 2)


@dataclass(frozen=True, slots=True)
class HireSimResult:
    order: str
    #: Delivered views per brief.
    delivered: float
    hires: float
    #: Delivered views per taka spent.
    per_taka: float


def _typical_mu(followers: int) -> float:
    """What a channel of this size gets on average; a creator is above or below it."""
    return math.log(400) + 0.55 * math.log(followers / 1_000)


def build_creators(config: HireSimConfig, rng: random.Random) -> list[_Creator]:
    out = []
    for i in range(config.creators):
        followers = max(1_000, int(rng.lognormvariate(math.log(25_000), 1.2)))
        typical = _typical_mu(followers)
        mu, sigma = typical + rng.gauss(0, 0.8), rng.uniform(0.3, 0.9)
        delivers = rng.betavariate(8, 2)
        w = config.views_in_price
        # ৳150 per 1,000 of the views the asker has in mind (A.1), with their own noise.
        asked = math.exp((1 - w) * typical + w * mu) * 15_000 / 1000
        price = max(5_000, round(asked * math.exp(rng.gauss(0, 0.4))))
        videos = tuple(
            max(1, round(math.exp(rng.gauss(mu, sigma)))) for _ in range(rng.randint(1, LAST_N))
        )
        started = rng.randint(0, 25)
        handed = sum(rng.random() < delivers for _ in range(started))
        late = sum(rng.random() < 0.1 for _ in range(handed))
        out.append(
            _Creator(
                id=f"c{i:04d}",
                followers=followers,
                niche=rng.choice(NICHES),
                mu=mu,
                sigma=sigma,
                delivers=delivers,
                price_paisa=price,
                videos=videos,
                record=Record(handed_in=handed, late=late, failed=started - handed),
            )
        )
    return out


def _offers(creators: Sequence[_Creator]) -> dict[str, Offer]:
    """What the production models say of each creator, from the visible data only."""
    samples = {c.id: Sample(c.id, "youtube", c.followers, c.niche, c.videos) for c in creators}
    priors = build_priors(samples.values())
    factors = factors_for(_FORMAT, "youtube", {})
    if factors is None:  # pragma: no cover - the format has views
        raise RuntimeError(_FORMAT)
    out = {}
    for c in creators:
        fit = posterior(samples[c.id].logs(), prior_for(samples[c.id].tier, priors))
        if fit is None:
            continue
        content = fit.scaled(factors.content).quantiles()
        out[c.id] = Offer(
            id=c.id,
            terms=FlatTerms(price_paisa=c.price_paisa),
            prediction={**fit.scaled(factors.placement).quantiles(), "content": content},
            record=c.record,
        )
    return out


def run(config: HireSimConfig) -> dict[str, HireSimResult]:
    rng = random.Random(config.seed)  # noqa: S311 - seeded, not security
    creators = build_creators(config, rng)
    offers = _offers(creators)
    totals = {order: [0.0, 0, 0] for order in ORDERS}  # views, hires, paisa
    for _ in range(config.briefs):
        bidders = rng.sample(creators, config.bids_per_brief)
        prices = sorted(c.price_paisa for c in bidders)
        budget = prices[len(prices) // 2] * rng.uniform(*config.budget)
        # One outcome per bidder, shared by every order.
        outcome = {
            c.id: math.exp(rng.gauss(c.mu, c.sigma)) if rng.random() < c.delivers else 0.0
            for c in bidders
        }
        shuffled = {c.id: rng.random() for c in bidders}
        scores = score_offers("AWARENESS", [offers[c.id] for c in bidders], _RATES)
        lists: dict[str, list[_Creator]] = {
            "VALUE": sorted(bidders, key=lambda c: scores[c.id].rank),
            "PRICE": sorted(bidders, key=lambda c: c.price_paisa),
            "FOLLOWERS": sorted(bidders, key=lambda c: -c.followers),
            "RANDOM": sorted(bidders, key=lambda c: shuffled[c.id]),
            "ORACLE": sorted(bidders, key=lambda c: -c.mean_views() * c.delivers / c.price_paisa),
        }
        for order, ranked in lists.items():
            left = budget
            for c in ranked:
                if c.price_paisa <= left:
                    left -= c.price_paisa
                    totals[order][0] += outcome[c.id]
                    totals[order][1] += 1
                    totals[order][2] += c.price_paisa
    return {
        order: HireSimResult(
            order=order,
            delivered=views / config.briefs,
            hires=hires / config.briefs,
            per_taka=views / (paisa / 100) if paisa else 0.0,
        )
        for order, (views, hires, paisa) in totals.items()
    }


def gate_problems(results: dict[str, HireSimResult]) -> list[str]:
    value = results["VALUE"].delivered
    return [
        f"VALUE {value:,.0f} < {GATE} x {order} {results[order].delivered:,.0f}"
        for order in ("PRICE", "FOLLOWERS")
        if value < GATE * results[order].delivered
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="V6 hiring simulator (spec WP-H5.4)")
    parser.add_argument("--ci", action="store_true")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--views-in-price", type=float, default=0.0)
    args = parser.parse_args(argv)
    config = HireSimConfig.ci() if args.ci else HireSimConfig()
    config = replace(config, views_in_price=args.views_in_price, seed=args.seed or config.seed)
    results = run(config)
    value = results["VALUE"].delivered
    print(f"{'order':<10} {'views/brief':>12} {'hires':>6} {'views/taka':>11} {'VALUE is':>9}")
    for order in ORDERS:
        r = results[order]
        print(
            f"{order:<10} {r.delivered:>12,.0f} {r.hires:>6.1f} {r.per_taka:>11.2f}"
            f" {value / r.delivered:>8.2f}x"
        )
    problems = gate_problems(results)
    print("GATE:", "PASS" if not problems else "; ".join(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
