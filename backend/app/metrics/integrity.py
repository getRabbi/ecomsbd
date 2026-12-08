"""View-integrity rules (V6 spec §2.4, V5 §3.10 style, WP-H3.3). Pure and deterministic:
each returns ``None`` or the reason's numbers, so a flag can be explained.

* ``VIEW_SPIKE``: views gained in any 24 h window > 5 × the creator's median daily
  views on that platform, with engagement below the creator's own P10.
* ``ENGAGEMENT_ANOMALY``: (likes + comments) / views more than 3 standard deviations
  below the creator's last 20 videos.
* ``REGION_MISMATCH``: Bangladesh share < 30 % when the brief asked for Bangladesh
  (only where a platform gives an audience breakdown; none does yet).
* ``RECHECK_DROP``: the H4 formula, applied at the recheck (H3.4).

The creator baseline is their proven channel's videos (portfolio, API-read). With too
few of them a rule stays silent: no baseline, no flag.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

__all__ = [
    "MIN_BASELINE_ENGAGEMENT",
    "MIN_BASELINE_VIEWS",
    "MIN_VIEWS_FOR_RATIO",
    "Baseline",
    "Reading",
    "baseline",
    "engagement_anomaly",
    "max_gain_24h",
    "recheck_drop",
    "region_mismatch",
    "view_spike",
]

#: Videos needed before a rule may fire (fewer: silent).
MIN_BASELINE_VIEWS = 3
MIN_BASELINE_ENGAGEMENT = 5
#: Below this many views an engagement ratio says nothing.
MIN_VIEWS_FOR_RATIO = 100
SPIKE_TIMES = 5
ANOMALY_Z = -3.0
BD_SHARE_MIN = 0.30


@dataclass(frozen=True, slots=True)
class Reading:
    read_at: datetime
    views: int
    likes: int = 0
    comments: int = 0

    @property
    def ratio(self) -> float | None:
        if self.views < MIN_VIEWS_FOR_RATIO:
            return None
        return (self.likes + self.comments) / self.views


@dataclass(frozen=True, slots=True)
class Baseline:
    #: Median of views per day of age over the last 10 videos (None: too few).
    median_daily_views: float | None
    #: P10, mean and standard deviation of engagement over the last 20 videos.
    engagement_p10: float | None
    engagement_mean: float | None
    engagement_std: float | None


def baseline(videos: list[dict[str, Any]], now: datetime) -> Baseline:
    """``videos``: the creator's API-read videos on the platform, newest first, each
    with ``views``, ``likes``, ``comments`` and ``published_at``."""
    daily = []
    for video in videos[:10]:
        published = video.get("published_at")
        views = video.get("views")
        if published is None or views is None:
            continue
        age_days = max(1.0, (now - published) / timedelta(days=1))
        daily.append(views / age_days)
    ratios = [
        r
        for v in videos[:20]
        if (
            r := Reading(
                now, int(v.get("views") or 0), int(v.get("likes") or 0), int(v.get("comments") or 0)
            ).ratio
        )
        is not None
    ]
    p10 = mean = std = None
    if len(ratios) >= MIN_BASELINE_ENGAGEMENT:
        ordered = sorted(ratios)
        p10 = ordered[max(0, int(0.1 * (len(ordered) - 1)))]
        mean = statistics.fmean(ratios)
        std = statistics.pstdev(ratios)
    return Baseline(
        median_daily_views=statistics.median(daily) if len(daily) >= MIN_BASELINE_VIEWS else None,
        engagement_p10=p10,
        engagement_mean=mean,
        engagement_std=std,
    )


def max_gain_24h(published_at: datetime, readings: list[Reading]) -> int:
    """The most views gained inside any 24 h, counting from 0 views at publishing."""
    points = [(published_at, 0), *sorted((r.read_at, r.views) for r in readings)]
    best = 0
    for j, (at, views) in enumerate(points):
        start = at - timedelta(hours=24)
        earliest = next(v for t, v in points[: j + 1] if t >= start)
        best = max(best, views - earliest)
    return best


def view_spike(
    published_at: datetime, readings: list[Reading], base: Baseline
) -> dict[str, Any] | None:
    if not readings or base.median_daily_views is None or base.engagement_p10 is None:
        return None
    latest = max(readings, key=lambda r: r.read_at)
    ratio = latest.ratio
    gain = max_gain_24h(published_at, readings)
    limit = SPIKE_TIMES * base.median_daily_views
    if gain > limit and ratio is not None and ratio < base.engagement_p10:
        return {
            "gain_24h": gain,
            "limit": round(limit, 1),
            "engagement": round(ratio, 5),
            "engagement_p10": round(base.engagement_p10, 5),
        }
    return None


def engagement_anomaly(readings: list[Reading], base: Baseline) -> dict[str, Any] | None:
    if not readings or base.engagement_mean is None or not base.engagement_std:
        return None
    ratio = max(readings, key=lambda r: r.read_at).ratio
    if ratio is None:
        return None
    z = (ratio - base.engagement_mean) / base.engagement_std
    if z < ANOMALY_Z:
        return {"engagement": round(ratio, 5), "z": round(z, 2)}
    return None


def region_mismatch(bd_share: float | None, *, wants_bd: bool) -> dict[str, Any] | None:
    if not wants_bd or bd_share is None or bd_share >= BD_SHARE_MIN:
        return None
    return {"bd_share": round(bd_share, 3), "minimum": BD_SHARE_MIN}


def recheck_drop(v_settle: int, v_recheck: int, drop_bps: int) -> dict[str, Any] | None:
    """H4: more than ``drop_bps`` of the settle-day views gone at the recheck."""
    if v_settle <= 0 or v_recheck * 10_000 >= v_settle * (10_000 - drop_bps):
        return None
    return {"v_settle": v_settle, "v_recheck": v_recheck, "drop_bps": drop_bps}
