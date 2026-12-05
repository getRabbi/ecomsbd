"""Re-ranking (V5 spec §4.2 step 4, §4.8, Appendix A.11).

1. **Greedy MMR**: pick ``argmax [Score_i / max Score − μ · max_{j∈picked} sim(i, j)]``
   with ``μ = 0.3``; ``sim = 1`` for the same seller, else
   ``0.5·[same category] + 0.5·cos_sketch``. Hard caps in the top 10: at most
   2 per seller and 4 per category (relaxed only when nothing else is left).
2. **Exploration slots** at positions 3, 6, 10, 15, 20, filled by Thompson
   sampling among uncertain candidates. A newly live listing that has not yet
   had ``MARKET_NEW_LISTING_MIN_IMPRESSIONS`` within 72 hours gets a boost that
   grows with time until it is met, then stops (§4.8). The slot's propensity is
   the share of repeated independent draws the chosen item wins.

Deterministic slots carry propensity 1. Pure functions; the simulator uses them.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.discovery.scoring import Item, Scored, Viewer
from app.discovery.vectors import unit_cosine

__all__ = [
    "EXPLORE_POSITIONS",
    "MMR_MU",
    "UNCERTAIN_IMPRESSIONS",
    "beta_draw",
    "explore_boost",
    "is_uncertain",
    "mmr",
    "rank_feed",
    "similarity",
]

EXPLORE_POSITIONS = (3, 6, 10, 15, 20)
MMR_MU = 0.3
SELLER_CAP_TOP = 2
CATEGORY_CAP_TOP = 4
CAP_WINDOW = 10
#: Below this many 30-day impressions a listing's rates are still uncertain.
UNCERTAIN_IMPRESSIONS = 300
NEW_LISTING_HOURS = 72.0
#: Candidates the MMR loop considers (keeps p95 inside §4.12 at 400 candidates).
MMR_POOL = 160
EXPLORE_POOL = 60
PROPENSITY_DRAWS = 8


def similarity(a: Item, b: Item) -> float:
    if a.seller_id == b.seller_id:
        return 1.0
    same = 1.0 if a.category == b.category else 0.0
    return 0.5 * same + 0.5 * max(0.0, unit_cosine(a.sketch, b.sketch))


def mmr(
    scored: Sequence[Scored],
    k: int,
    *,
    mu: float = MMR_MU,
    cache: dict[tuple[str, str], float] | None = None,
) -> list[Scored]:
    pool = sorted(scored, key=lambda s: s.score, reverse=True)[: max(min(MMR_POOL, 4 * k), k, 60)]
    if not pool:
        return []
    top = pool[0].score if pool[0].score > 0 else 1.0
    max_sim = [0.0] * len(pool)
    taken = [False] * len(pool)
    sellers: Counter[str] = Counter()
    categories: Counter[str] = Counter()
    picked: list[Scored] = []
    while len(picked) < min(k, len(pool)):
        best, best_value, relaxed = -1, float("-inf"), -1
        relaxed_value = float("-inf")
        in_window = len(picked) < CAP_WINDOW
        for i, candidate in enumerate(pool):
            if taken[i]:
                continue
            value = candidate.score / top - mu * max_sim[i]
            capped = in_window and (
                sellers[candidate.item.seller_id] >= SELLER_CAP_TOP
                or categories[candidate.item.category] >= CATEGORY_CAP_TOP
            )
            if capped:
                if value > relaxed_value:
                    relaxed, relaxed_value = i, value
                continue
            if value > best_value:
                best, best_value = i, value
        if best < 0:
            best = relaxed
        if best < 0:
            break
        taken[best] = True
        chosen = pool[best]
        picked.append(chosen)
        sellers[chosen.item.seller_id] += 1
        categories[chosen.item.category] += 1
        for j, other in enumerate(pool):
            if not taken[j]:
                if cache is None:
                    sim = similarity(chosen.item, other.item)
                else:
                    key = (chosen.item.id, other.item.id)
                    sim = cache.get(key, -1.0)
                    if sim < 0:
                        sim = cache[key] = similarity(chosen.item, other.item)
                if sim > max_sim[j]:
                    max_sim[j] = sim
    return picked


def is_uncertain(item: Item, *, min_impressions: int) -> bool:
    return item.impressions < UNCERTAIN_IMPRESSIONS or needs_exposure(
        item, min_impressions=min_impressions
    )


def needs_exposure(item: Item, *, min_impressions: int) -> bool:
    return item.live_hours <= NEW_LISTING_HOURS and item.live_impressions < min_impressions


def explore_boost(item: Item, *, min_impressions: int) -> float:
    """Grows with the hours a new listing has waited, times its shortfall; 1 once met.

    ×10 at go-live, ×100 after 36 hours, ×1,000 at 72 hours (times the share of
    the minimum still missing), so an eligible audience sees it in time.
    """
    if not min_impressions or not needs_exposure(item, min_impressions=min_impressions):
        return 1.0
    shortfall = 1.0 - item.live_impressions / min_impressions
    growth = 10.0 ** (1.0 + 2.0 * min(1.0, item.live_hours / NEW_LISTING_HOURS))
    return 1.0 + growth * shortfall


@dataclass(slots=True)
class _Arm:
    """One exploration candidate: its Beta posteriors and fixed factors.

    Exploration learns **rates**, so a slot's Thompson draw is the sampled
    ``p_open · p_take`` times the viewer's affinity² and the new-listing boost,
    not the money value: commission and margin are known, and weighting by them
    would never explore a modest deal (exposure fairness, §4.8). ``const`` (the
    boosted mean score) only chooses which promising arms join the pool.
    """

    id: str
    const: float
    explore_weight: float
    open_ab: tuple[float, float]
    take_ab: tuple[float, float]

    def draw(self, rng: random.Random) -> float:
        p_open = beta_draw(rng, *self.open_ab)
        p_take = beta_draw(rng, *self.take_ab)
        return self.explore_weight * p_open * p_take


def beta_draw(rng: random.Random, a: float, b: float) -> float:
    """A Beta(a, b) draw; the normal approximation once both parameters are ≥ 10."""
    if a < 10.0 or b < 10.0:
        return rng.betavariate(a, b)
    total = a + b
    mean = a / total
    sd = math.sqrt(mean * (1.0 - mean) / (total + 1.0))
    return min(1.0, max(1e-9, rng.gauss(mean, sd)))


def _arm(scored: Scored, boost: float) -> _Arm:
    item = scored.item
    oa, ob = item.open_prior
    ta, tb = item.take_prior
    open_ab = (oa + item.opens, ob + max(0, item.impressions - item.opens))
    take_ab = (ta + item.takes, tb + max(0, item.opens - item.takes))
    mean_open = open_ab[0] / (open_ab[0] + open_ab[1])
    mean_take = take_ab[0] / (take_ab[0] + take_ab[1])
    denominator = mean_open * mean_take**1.3
    const = scored.score * boost
    del denominator, mean_open, mean_take
    weight = boost * scored.affinity * scored.affinity * item.demotion
    return _Arm(item.id, const, weight, open_ab, take_ab)


def _thompson_pick(arms: Sequence[_Arm], rng: random.Random) -> str | None:
    best, best_value = None, -1.0
    for arm in arms:
        value = arm.draw(rng)
        if value > best_value:
            best, best_value = arm.id, value
    return best


def rank_feed(
    viewer: Viewer,
    scored: Sequence[Scored],
    *,
    k: int,
    rng: random.Random,
    min_impressions: int,
    explore_positions: Sequence[int] = EXPLORE_POSITIONS,
    explore: bool = True,
    propensity_draws: int = PROPENSITY_DRAWS,
    explore_pool: int = EXPLORE_POOL,
    similarity_cache: dict[tuple[str, str], float] | None = None,
) -> list[Scored]:
    """MMR order with exploration slots; sets ``position`` and ``propensity``."""
    del viewer  # the scores already carry the viewer; kept for the port's shape
    ordered = mmr(scored, k, cache=similarity_cache)
    by_id = {s.item.id: s for s in scored}
    arms: list[_Arm] = []
    for entry in scored:
        if is_uncertain(entry.item, min_impressions=min_impressions) and entry.score > 0:
            arms.append(_arm(entry, explore_boost(entry.item, min_impressions=min_impressions)))
    # The pool is the *most uncertain* candidates (fewest impressions: their
    # rates are least known), plus a third chosen by boosted mean score, plus
    # every listing still owed its new-listing minimum (§4.8). Thompson
    # sampling then picks among them, so exploration reaches the long tail
    # while preferring the promising.
    owed = [
        arm for arm in arms if needs_exposure(by_id[arm.id].item, min_impressions=min_impressions)
    ]
    by_mean = sorted(arms, key=lambda arm: arm.const, reverse=True)[: max(1, explore_pool // 3)]
    by_doubt = sorted(arms, key=lambda arm: (by_id[arm.id].item.impressions, arm.id))
    arms = list({arm.id: arm for arm in (*owed, *by_mean, *by_doubt)}.values())[:explore_pool]

    final: list[Scored] = []
    used: set[str] = set()
    queue = iter(ordered)
    positions = set(explore_positions) if explore else set()
    while len(final) < k:
        position = len(final) + 1
        if position in positions:
            pool = [arm for arm in arms if arm.id not in used]
            chosen = _thompson_pick(pool, rng)
            if chosen is not None:
                wins = sum(
                    1 for _ in range(propensity_draws) if _thompson_pick(pool, rng) == chosen
                )
                picked = by_id[chosen]
                final.append(
                    replace(
                        picked,
                        chips=list(picked.chips),
                        position=position,
                        propensity=max(1, wins) / max(1, propensity_draws),
                        explore=True,
                    )
                )
                used.add(chosen)
                continue
        nxt = next((s for s in queue if s.item.id not in used), None)
        if nxt is None:
            rest = [by_id[arm.id] for arm in arms if arm.id not in used]
            if not rest:
                break
            nxt = rest[0]
        final.append(replace(nxt, position=position, propensity=1.0, explore=False))
        used.add(nxt.item.id)
    return final
