"""Pure trust rules (V5 spec §3.12, §3.13). No database, no clock.

* :func:`bayesian_rating`: the displayed rating ``(C·m + Σr)/(C + n)`` with
  ``C = 5`` and ``m`` the platform mean of the side being rated.
* :func:`creator_level`: levels 1-4 from delivered orders, the Wilson lower
  bound of the delivered rate and upheld disputes against the creator.
* :func:`seller_badges`: "Pays on time", "High delivery", "Fast reply".
* :func:`rate_band`: the delivered-rate band other people see (k ≥ 5).

Visibility multipliers live in ``app.discovery.scoring.LEVEL_VISIBILITY``;
levels change what a creator may take, never money (M8).
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from app.discovery.scoring import wilson_lower_bound

__all__ = [
    "BADGES",
    "HIRE_TAGS",
    "LEVEL_NAMES",
    "LEVEL_RULES",
    "MAX_TAGS",
    "PUBLIC_MIN_REVIEWS",
    "RATING_PRIOR_WEIGHT",
    "REPLY_DAYS",
    "REPLY_MAX",
    "REVIEW_WINDOW_DAYS",
    "TAGS",
    "LevelRule",
    "bayesian_rating",
    "creator_level",
    "level_progress",
    "rank_leaderboard",
    "rate_band",
    "rating_text",
    "seller_badges",
]

#: ``C`` in the Bayesian average (§3.12).
RATING_PRIOR_WEIGHT = 5
#: Ratings shown on public pages only from k reviews (§1.2 invariant 1).
PUBLIC_MIN_REVIEWS = 5
#: Days a contract stays open for reviews; both reviews are shown at its end.
REVIEW_WINDOW_DAYS = 14
#: An ongoing contract opens for reviews this long after its first released or
#: settled commission.
OPEN_AFTER_RELEASE_DAYS = 14
MAX_TAGS = 5
TEXT_MAX = 500
#: The reviewed side's one answer: its length, and how long after the review is shown.
REPLY_MAX = 300
REPLY_DAYS = 30

#: Tag codes by the author's side (the review is about the other side).
TAGS: dict[str, tuple[str, ...]] = {
    # A seller about a creator.
    "SELLER": (
        "GREAT_CONTENT",
        "ON_BRIEF",
        "POSTED_ON_TIME",
        "REAL_BUYERS",
        "EASY_TO_WORK_WITH",
        "SLOW_TO_POST",
        "OFF_BRIEF",
        "LOW_EFFORT",
    ),
    # A creator about a seller.
    "CREATOR": (
        "PAYS_ON_TIME",
        "GOOD_PRODUCT",
        "FAST_REPLY",
        "CLEAR_TERMS",
        "FAST_SHIPPING",
        "LATE_PAYMENT",
        "SLOW_REPLY",
        "MANY_RETURNS",
    ),
}
#: A V6 hire's tags (§3.1: quality, on time, communication, results).
HIRE_TAGS: dict[str, tuple[str, ...]] = {
    "SELLER": (
        "GREAT_CONTENT",
        "ON_BRIEF",
        "POSTED_ON_TIME",
        "GOOD_RESULTS",
        "EASY_TO_WORK_WITH",
        "SLOW_TO_POST",
        "OFF_BRIEF",
        "LOW_EFFORT",
    ),
    "CREATOR": (
        "PAYS_ON_TIME",
        "GOOD_PRODUCT",
        "FAST_REPLY",
        "CLEAR_BRIEF",
        "FAIR_CHANGES",
        "LATE_PAYMENT",
        "SLOW_REPLY",
        "MANY_CHANGES",
    ),
}


def bayesian_rating(
    total_stars: int, count: int, mean: float, *, weight: int = RATING_PRIOR_WEIGHT
) -> float | None:
    """``(C·m + Σr)/(C + n)``; ``None`` without a single review."""
    if count <= 0:
        return None
    return (weight * mean + total_stars) / (weight + count)


def rating_text(value: float | None) -> str | None:
    """One decimal, half up (``4.25`` → ``"4.3"``)."""
    if value is None:
        return None
    return f"{int(value * 10 + 0.5 + 1e-9) / 10:.1f}"


# ------------------------------------------------------------------ levels ---


@dataclass(frozen=True)
class LevelRule:
    level: int
    name: str
    min_delivered: int
    min_lower_bound: float
    #: Most upheld disputes against the creator, ``None`` for no limit.
    max_upheld: int | None


#: Highest first. A level's rule includes the dispute limit of the levels
#: below it (a Star is also a Pro).
LEVEL_RULES: tuple[LevelRule, ...] = (
    LevelRule(4, "STAR", 300, 0.70, 1),
    LevelRule(3, "PRO", 50, 0.65, 1),
    LevelRule(2, "RISING", 5, 0.50, None),
)
LEVEL_NAMES = {1: "NEW", **{rule.level: rule.name for rule in LEVEL_RULES}}


def _meets(rule: LevelRule, delivered: int, lower_bound: float, upheld: int) -> bool:
    return (
        delivered >= rule.min_delivered
        and lower_bound >= rule.min_lower_bound
        and (rule.max_upheld is None or upheld <= rule.max_upheld)
    )


def creator_level(
    delivered: int, failed: int, upheld: int, *, rules: Sequence[LevelRule] = LEVEL_RULES
) -> tuple[int, float]:
    """``(level, Wilson LB of delivered / (delivered + failed))``."""
    trials = max(0, delivered) + max(0, failed)
    lower_bound = wilson_lower_bound(max(0, delivered), trials) if trials else 0.0
    for rule in rules:
        if _meets(rule, delivered, lower_bound, upheld):
            return rule.level, lower_bound
    return 1, lower_bound


def level_progress(
    level: int,
    delivered: int,
    failed: int,
    upheld: int,
    *,
    rules: Sequence[LevelRule] = LEVEL_RULES,
) -> dict[str, Any]:
    """What the next level needs, for the Studio's progress card."""
    _, lower_bound = creator_level(delivered, failed, upheld, rules=rules)
    above = sorted((r for r in rules if r.level > level), key=lambda r: r.level)
    current = {
        "delivered": delivered,
        "failed": failed,
        "lower_bound": round(lower_bound, 4),
        "upheld_disputes": upheld,
    }
    if not above:
        return {**current, "next": None}
    rule = above[0]
    return {
        **current,
        "next": {
            "level": rule.level,
            "name": rule.name,
            "min_delivered": rule.min_delivered,
            "min_lower_bound": rule.min_lower_bound,
            "max_upheld": rule.max_upheld,
            "delivered_to_go": max(0, rule.min_delivered - delivered),
        },
    }


# ------------------------------------------------------------------ badges ---

PAYS_ON_TIME = "PAYS_ON_TIME"
HIGH_DELIVERY = "HIGH_DELIVERY"
FAST_REPLY = "FAST_REPLY"
BADGES: tuple[str, ...] = (PAYS_ON_TIME, HIGH_DELIVERY, FAST_REPLY)

ON_TIME_STATEMENTS = 3
ON_TIME_DAYS = 3
HIGH_DELIVERY_PARCELS = 50
HIGH_DELIVERY_LB = 0.75
FAST_REPLY_THREADS = 10
FAST_REPLY_MINUTES = 120


def seller_badges(
    *,
    on_time_statements: int,
    overdue_now: bool,
    escrow_funded: bool,
    parcels: int,
    delivered: int,
    reply_minutes: Iterable[float],
) -> list[str]:
    """§3.12. "Pays on time" is withheld while a statement is overdue."""
    badges: list[str] = []
    if not overdue_now and (on_time_statements >= ON_TIME_STATEMENTS or escrow_funded):
        badges.append(PAYS_ON_TIME)
    if (
        parcels >= HIGH_DELIVERY_PARCELS
        and wilson_lower_bound(max(0, delivered), parcels) >= HIGH_DELIVERY_LB
    ):
        badges.append(HIGH_DELIVERY)
    replies = list(reply_minutes)
    if len(replies) >= FAST_REPLY_THREADS and statistics.median(replies) < FAST_REPLY_MINUTES:
        badges.append(FAST_REPLY)
    return badges


def rate_band(delivered: int, total: int, *, k: int = 5) -> str | None:
    """``<60% · 60–70% · 70–80% · 80–90% · 90%+``; ``None`` below k."""
    if total < k or total <= 0:
        return None
    rate = delivered / total
    if rate >= 0.9:
        return "90%+"
    for floor in (0.8, 0.7, 0.6):
        if rate >= floor:
            return f"{int(floor * 100)}–{int(floor * 100) + 10}%"
    return "<60%"


# ------------------------------------------------------------- leaderboard ---


def rank_leaderboard(values: dict[str, tuple[int, int]]) -> list[tuple[str, int, int]]:
    """``{creator: (delivered value paisa, delivered orders)}`` → ranked
    ``(creator, value, orders)``: value, then orders, then id (stable)."""
    rows = [(key, value, orders) for key, (value, orders) in values.items() if value > 0]
    rows.sort(key=lambda row: (-row[1], -row[2], row[0]))
    return rows
