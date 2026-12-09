"""Pure profile statistics (V6 spec §3.1). Verified readings only; every number
carries its source label, and too few readings give ``None``, never a guess."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

__all__ = ["MIN_VIDEOS", "Reading", "engagement_bps", "median", "median_views", "price_from_paisa"]

#: A median over fewer videos says nothing about a channel.
MIN_VIDEOS = 3
LAST_N = 10
_OLDEST = datetime.min


@dataclass(frozen=True, slots=True)
class Reading:
    views: int | None
    likes: int | None
    comments: int | None
    source_level: str
    published_at: datetime | None

    @property
    def verified(self) -> bool:
        return self.source_level in ("L1", "L2") and self.views is not None


def median(values: Sequence[int]) -> int | None:
    """The lower-rounded median, in whole units."""
    ordered = sorted(values)
    if not ordered:
        return None
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) // 2


def _last(readings: Sequence[Reading]) -> list[Reading]:
    verified = [r for r in readings if r.verified]
    verified.sort(
        key=lambda r: r.published_at.replace(tzinfo=None) if r.published_at else _OLDEST,
        reverse=True,
    )
    return verified[:LAST_N]


def median_views(readings: Sequence[Reading]) -> int | None:
    """Median views of the last 10 verified videos; ``None`` under three."""
    last = _last(readings)
    return median([int(r.views or 0) for r in last]) if len(last) >= MIN_VIDEOS else None


def engagement_bps(readings: Sequence[Reading]) -> int | None:
    """``(likes + comments) / views`` over the same videos, in basis points."""
    last = _last(readings)
    views = sum(int(r.views or 0) for r in last)
    if len(last) < MIN_VIDEOS or views <= 0:
        return None
    return sum(int(r.likes or 0) + int(r.comments or 0) for r in last) * 10_000 // views


def price_from_paisa(prices: Sequence[int]) -> int | None:
    """The lowest fixed price on the card (CPM/CPC rates are not comparable)."""
    return min(prices) if prices else None
