"""When a published post is read (V6 spec §2.4, WP-H3.3). Pure.

+1 h (the live check), +1 d, +3 d, +7 d, every day up to the settle day, the settle
day itself and the recheck (A.1's day 30, ``settlement.recheck_due``). Nothing after
the recheck: the money is decided by then.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.hires.settlement import recheck_due, settle_due
from app.hires.terms import parse_terms
from app.metrics.models import ReadingPurpose

__all__ = ["Schedule", "schedule_for"]

LIVE_CHECK = timedelta(hours=1)


class Schedule:
    def __init__(self, published_at: datetime, settle_at: datetime, recheck_at: datetime) -> None:
        self.published_at = published_at
        self.settle_at = settle_at
        self.recheck_at = recheck_at
        times = {published_at + LIVE_CHECK, settle_at, recheck_at}
        times |= {published_at + timedelta(days=d) for d in (1, 3, 7)}
        days = max(0, (settle_at - published_at).days)
        times |= {published_at + timedelta(days=d) for d in range(1, days + 1)}
        self.times = sorted(t for t in times if t <= recheck_at)

    def next_after(self, moment: datetime) -> datetime | None:
        """The first reading strictly after ``moment``; ``None`` after the recheck."""
        return next((t for t in self.times if t > moment), None)

    def purpose(self, slot: datetime) -> ReadingPurpose:
        if slot == self.recheck_at:
            return ReadingPurpose.RECHECK
        if slot == self.settle_at:
            return ReadingPurpose.SETTLE
        if slot == self.published_at + LIVE_CHECK:
            return ReadingPurpose.LIVE_CHECK
        return ReadingPurpose.SCHEDULE


def schedule_for(
    terms_raw: dict[str, Any], published_at: datetime, *, recheck_days: int = 30
) -> Schedule:
    terms = parse_terms(terms_raw)
    return Schedule(
        published_at,
        settle_due(terms, published_at),
        recheck_due(terms, published_at, recheck_days=recheck_days),
    )
