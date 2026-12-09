"""The suggested team for a budget (V6 spec §4.5, Appendix A.4). Pure.

Choose creators ``S`` maximising ``F(S) = Σ value − audience overlap`` with
``Σ price ≤ B``. Half of a creator's value is their own; the other half is shared, a
third each, with creators on the same platform, in the same niche and in the same
district, and a shared part counts **once** (the largest)::

    F(S) = Σ_c ½·v_c + Σ_k max_{c ∈ S} s(c, k)

So two creators with the same platform, niche and district lose half of the smaller
value (penalty 0.5), two with nothing in common lose nothing, and adding a creator
never lowers ``F``: it is monotone and submodular (a sum plus maxima), which is what
the guarantee needs. An unknown niche or district overlaps with nobody.

**CELF** (Leskovec et al., KDD 2007): a lazy greedy by value per taka and one by
value alone, each skipping who no longer fits; the better of the two is at least
``½(1 − 1/e) ≈ 0.316`` of the optimum.
"""

from __future__ import annotations

import heapq
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations

__all__ = ["GUARANTEE", "Candidate", "Team", "brute_force", "celf", "overlap", "team_value"]

#: ``½(1 − 1/e)``.
GUARANTEE = 0.3160602794142788
SHARED = 0.5


@dataclass(frozen=True, slots=True)
class Candidate:
    id: str
    creator: str
    value: float
    price_paisa: int
    platform: str | None = None
    niches: tuple[str, ...] = ()
    districts: tuple[str, ...] = ()

    def shares(self) -> dict[str, float]:
        """The shared half of the value, by audience key."""
        part = self.value * SHARED / 3
        out: dict[str, float] = {}
        for name, values in (
            ("platform", (self.platform,) if self.platform else ()),
            ("niche", tuple(dict.fromkeys(self.niches))),
            ("district", tuple(dict.fromkeys(self.districts))),
        ):
            for value in values or (f"only:{self.creator}",):
                out[f"{name}:{value}"] = part / max(1, len(values))
        return out


@dataclass(frozen=True, slots=True)
class Team:
    ids: tuple[str, ...]
    value: float
    price_paisa: int
    #: The same people's value if no audience overlapped.
    alone: float
    #: ``F`` evaluations (the lazy queue's saving is visible here).
    evaluations: int = 0


def team_value(team: Iterable[Candidate]) -> float:
    best: dict[str, float] = {}
    total = 0.0
    for c in team:
        total += c.value * (1 - SHARED)
        for key, share in c.shares().items():
            best[key] = max(best.get(key, 0.0), share)
    return total + sum(best.values())


def overlap(a: Candidate, b: Candidate) -> float:
    """The part of the smaller value lost when both are hired (0.0 – 0.5)."""
    smaller = min(a.value, b.value)
    if smaller <= 0:
        return 0.0
    return (a.value + b.value - team_value([a, b])) / smaller


class _Chosen:
    """The team so far, with the best share per audience key (gains in O(keys))."""

    def __init__(self) -> None:
        self.members: list[Candidate] = []
        self.best: dict[str, float] = {}

    def gain(self, c: Candidate) -> float:
        return c.value * (1 - SHARED) + sum(
            max(0.0, share - self.best.get(key, 0.0)) for key, share in c.shares().items()
        )

    def add(self, c: Candidate) -> None:
        self.members.append(c)
        for key, share in c.shares().items():
            self.best[key] = max(self.best.get(key, 0.0), share)


def _greedy(
    pool: Sequence[Candidate], budget: int, *, per_taka: bool
) -> tuple[list[Candidate], int]:
    chosen = _Chosen()
    left, evaluations = budget, 0

    def key(c: Candidate) -> float:
        gain = chosen.gain(c)
        return gain / c.price_paisa if per_taka else gain

    heap: list[tuple[float, str, int, Candidate]] = []
    for c in pool:
        evaluations += 1
        heap.append((-key(c), c.id, 0, c))
    heapq.heapify(heap)
    while heap:
        _old, ident, seen, c = heapq.heappop(heap)
        if c.price_paisa > left:
            continue  # the budget only shrinks: it will never fit
        if seen == len(chosen.members):  # the bound is this round's: nobody can beat it
            chosen.add(c)
            left -= c.price_paisa
            continue
        evaluations += 1
        heapq.heappush(heap, (-key(c), ident, len(chosen.members), c))
    return chosen.members, evaluations


def _usable(candidates: Iterable[Candidate], budget: int) -> list[Candidate]:
    return [c for c in candidates if c.value > 0 and 0 < c.price_paisa <= budget]


def _team(members: Sequence[Candidate], evaluations: int = 0) -> Team:
    return Team(
        ids=tuple(c.id for c in members),
        value=team_value(members),
        price_paisa=sum(c.price_paisa for c in members),
        alone=sum(c.value for c in members),
        evaluations=evaluations,
    )


def celf(candidates: Iterable[Candidate], budget_paisa: int) -> Team:
    """The better of the two greedies; the cheaper team when both are worth the same."""
    pool = _usable(candidates, budget_paisa)
    by_taka, first = _greedy(pool, budget_paisa, per_taka=True)
    by_value, second = _greedy(pool, budget_paisa, per_taka=False)
    teams = [_team(by_taka, first + second), _team(by_value, first + second)]
    return max(teams, key=lambda t: (t.value, -t.price_paisa))


def brute_force(candidates: Iterable[Candidate], budget_paisa: int) -> Team:
    """The optimum by trying every subset: tests only (≤ 12 creators)."""
    pool = _usable(candidates, budget_paisa)
    if len(pool) > 12:
        raise ValueError("brute force is for at most 12 creators")
    best = _team([])
    for size in range(1, len(pool) + 1):
        for members in combinations(pool, size):
            if sum(c.price_paisa for c in members) <= budget_paisa:
                team = _team(members)
                if team.value > best.value:
                    best = team
    return best
