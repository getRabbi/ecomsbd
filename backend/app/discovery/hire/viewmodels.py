"""``creator_metric_models`` (V6 spec §6.5, nightly 02:15 Dhaka): the §4.1 view model
of every creator on every proven platform, the tier priors and the format factors.

Readings, all verified (L1/L2) and per (creator, platform), newest 20:

* a hire's own post: the API reading nearest to publishing + 7 days (± 36 h);
* a portfolio video: its day-7 reading (``views_d7``, kept by ``portfolio_sync``
  when it reads a video 7–14 days old), else its latest reading if that was taken
  at least 7 days after publishing (a lifetime count: it can only overstate the
  day-7 views; the tier prior damps it); a video read younger than 7 days waits.

Writes the ``creator_metric_models`` rows (a creator who lost every reading loses
the row) and two GLOBAL stats rows on V5's ``discovery_entity_stats``:
``hire_view_tiers`` (priors) and ``hire_view_factors`` (Short ratio per platform,
learned content factors per platform and format). One bounded read; pure maths.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.logging import get_logger
from app.creator_profiles.models import PortfolioItem
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.discovery.hire.models import CreatorMetricModel
from app.discovery.hire.predict import (
    SHORT_KINDS,
    Prior,
    Sample,
    build_priors,
    learned_factor,
    posterior,
    prior_for,
    short_ratio,
)
from app.hires.models import HireDeliverable, HireSettlement
from app.metrics.models import MetricSnapshot
from app.social.models import ChannelStatus, SocialChannel
from app.social.port import withheld_platforms

__all__ = [
    "FACTORS_KEY",
    "TIERS_KEY",
    "Reading",
    "creator_metric_models",
    "day7_value",
    "nearest_day7",
    "samples_from",
    "write_models",
]

log = get_logger(__name__)

TIERS_KEY = "hire_view_tiers"
FACTORS_KEY = "hire_view_factors"
MAX_CHANNELS = 5000
ITEMS_PER_CHANNEL = 40
DAY7 = timedelta(days=7)
DAY7_SLACK = timedelta(hours=36)
HIRE_LOOKBACK = timedelta(days=400)
_VERIFIED = ("L1", "L2")


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class Reading:
    creator: str
    platform: str
    content_id: str
    kind: str
    views: int
    published_at: datetime


def day7_value(
    views: int | None,
    views_d7: int | None,
    published_at: datetime | None,
    read_at: datetime | None,
) -> int | None:
    """A portfolio video's stand-in for its day-7 views (see the module doc)."""
    if views_d7 is not None:
        return views_d7
    if views is None or published_at is None or read_at is None:
        return None
    return views if _aware(read_at) - _aware(published_at) >= DAY7 else None


def samples_from(
    readings: Sequence[Reading],
    followers: dict[tuple[str, str], int | None],
    niches: dict[str, str | None],
) -> list[Sample]:
    by_key: dict[tuple[str, str], list[Reading]] = defaultdict(list)
    for reading in readings:
        if reading.views > 0:
            by_key[(reading.creator, reading.platform)].append(reading)
    out = []
    for (creator, platform), rows in sorted(by_key.items()):
        rows.sort(key=lambda r: _aware(r.published_at), reverse=True)
        out.append(
            Sample(
                creator=creator,
                platform=platform,
                followers=followers.get((creator, platform)),
                niche=niches.get(creator),
                views=tuple(r.views for r in rows),
            )
        )
    return out


async def _channels(db: AsyncSession) -> dict[uuid.UUID, tuple[str, str, int | None]]:
    rows = await db.execute(
        sa.select(
            SocialChannel.id,
            SocialChannel.tenant_id,
            SocialChannel.platform,
            SocialChannel.followers,
        )
        .where(
            SocialChannel.status == ChannelStatus.VERIFIED,
            SocialChannel.verified_level.in_(_VERIFIED),
            # A forecast is shown to shops: no platform that keeps its numbers from them.
            SocialChannel.platform.not_in(withheld_platforms()),
        )
        .order_by(SocialChannel.created_at)
        .limit(MAX_CHANNELS)
    )
    return {cid: (str(tenant), platform, followers) for cid, tenant, platform, followers in rows}


async def _portfolio(
    db: AsyncSession, channels: dict[uuid.UUID, tuple[str, str, int | None]]
) -> list[Reading]:
    out: list[Reading] = []
    ids = list(channels)
    for start in range(0, len(ids), 500):
        rows = await db.execute(
            sa.select(
                PortfolioItem.channel_row_id,
                PortfolioItem.content_id,
                PortfolioItem.kind,
                PortfolioItem.views,
                PortfolioItem.views_d7,
                PortfolioItem.published_at,
                PortfolioItem.stats_read_at,
            ).where(
                PortfolioItem.channel_row_id.in_(ids[start : start + 500]),
                PortfolioItem.source_level.in_(_VERIFIED),
                PortfolioItem.available.is_(True),
                PortfolioItem.published_at.is_not(None),
            )
        )
        kept: dict[uuid.UUID, int] = defaultdict(int)
        for channel_id, content_id, kind, views, d7, published, read_at in sorted(
            rows.all(), key=lambda r: _aware(r[5]), reverse=True
        ):
            if channel_id is None or kept[channel_id] >= ITEMS_PER_CHANNEL:
                continue
            value = day7_value(views, d7, published, read_at)
            if value is None:
                continue
            kept[channel_id] += 1
            tenant, platform, _followers = channels[channel_id]
            out.append(Reading(tenant, platform, content_id, kind, int(value), published))
    return out


async def _hire_readings(db: AsyncSession, now: datetime) -> list[Reading]:
    """The verified reading nearest to publishing + 7 days of every hire post."""
    rows = await db.execute(
        sa.select(
            MetricSnapshot.creator_tenant_id,
            MetricSnapshot.platform,
            MetricSnapshot.content_id,
            MetricSnapshot.views,
            MetricSnapshot.read_at,
            HireDeliverable.published_at,
        )
        .join(HireDeliverable, HireDeliverable.id == MetricSnapshot.deliverable_id)
        .where(
            MetricSnapshot.available.is_(True),
            MetricSnapshot.source_level.in_(_VERIFIED),
            MetricSnapshot.platform.not_in(withheld_platforms()),
            MetricSnapshot.views.is_not(None),
            HireDeliverable.published_at.is_not(None),
            HireDeliverable.published_at >= now - HIRE_LOOKBACK,
        )
    )
    return nearest_day7(rows.tuples().all())


def nearest_day7(rows: Iterable[Sequence[Any]]) -> list[Reading]:
    """``(creator, platform, content_id, views, read_at, published_at)`` → per post the
    reading nearest to publishing + 7 days, if one is within 36 hours of it."""
    best: dict[tuple[str, str, str], tuple[timedelta, Reading]] = {}
    for creator, platform, content_id, views, read_at, published in rows:
        gap = abs(_aware(read_at) - (_aware(published) + DAY7))
        if gap > DAY7_SLACK:
            continue
        key = (str(creator), platform, content_id)
        reading = Reading(str(creator), platform, content_id, "hire", int(views), published)
        if key not in best or gap < best[key][0]:
            best[key] = (gap, reading)
    return [reading for _gap, reading in sorted(best.values(), key=lambda b: b[1].content_id)]


async def _settled_pairs(db: AsyncSession) -> list[tuple[str, str, str, int]]:
    """``(creator, platform, format, settle-day views)`` of settled hires."""
    from app.hires.models import Hire

    rows = await db.execute(
        sa.select(Hire.creator_tenant_id, Hire.platform, Hire.format, HireSettlement.views_settle)
        .join(HireSettlement, HireSettlement.hire_id == Hire.id)
        .where(
            HireSettlement.kind == "SETTLED",
            HireSettlement.views_settle.is_not(None),
            Hire.platform.is_not(None),
        )
    )
    return [(str(c), str(p), str(f), int(v or 0)) for c, p, f, v in rows.all()]


def factors(
    readings: Sequence[Reading],
    settled: Sequence[tuple[str, str, str, int]],
    medians: dict[tuple[str, str], int],
) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    shorts: dict[str, list[int]] = defaultdict(list)
    others: dict[str, list[int]] = defaultdict(list)
    for r in readings:
        if r.kind == "hire":
            continue
        (shorts if r.kind in SHORT_KINDS else others)[r.platform].append(r.views)
    for platform in sorted(set(shorts) | set(others)):
        ratio = short_ratio(shorts[platform], others[platform])
        out[f"{platform}:SHORT"] = {
            "factor": None if ratio is None else round(ratio, 4),
            "n": len(shorts[platform]),
        }
    pairs: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for creator, platform, fmt, views in settled:
        median = medians.get((creator, platform))
        if median:
            pairs[f"{platform}:{fmt}"].append((views, median))
    for key, values in sorted(pairs.items()):
        learned = learned_factor(values)
        out[key] = {"factor": None if learned is None else round(learned, 4), "n": len(values)}
    return out


async def write_models(db: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    """Read every verified reading, fit, and write the rows (system session)."""
    now = now or utc_now()
    with allow_cross_tenant("creator view models: verified readings across creators"):
        channels = await _channels(db)
        readings = await _portfolio(db, channels)
        hire = await _hire_readings(db, now)
        known = {(r.creator, r.platform, r.content_id) for r in hire}
        readings = [r for r in readings if (r.creator, r.platform, r.content_id) not in known]
        readings.extend(hire)
        followers: dict[tuple[str, str], int | None] = {}
        for tenant, platform, count in channels.values():
            current = followers.get((tenant, platform))
            followers[(tenant, platform)] = max(int(count or 0), int(current or 0))
        creators = {r.creator for r in readings}
        niches: dict[str, str | None] = {}
        if creators:
            for tenant_id, profile_niches in (
                await db.execute(
                    sa.select(CreatorProfile.tenant_id, CreatorProfile.niches).where(
                        CreatorProfile.tenant_id.in_([uuid.UUID(c) for c in creators])
                    )
                )
            ).tuples():
                listed = list(profile_niches or [])
                niches[str(tenant_id)] = str(listed[0]) if listed else None
        samples = samples_from(readings, followers, niches)
        priors = build_priors(samples)
        existing = {
            (str(row.creator_tenant_id), row.platform): row
            for row in (await db.scalars(sa.select(CreatorMetricModel))).all()
        }
        medians: dict[tuple[str, str], int] = {}
        written = 0
        for sample in samples:
            prior = prior_for(sample.tier, priors)
            fit = posterior(sample.logs(), prior)
            if fit is None:
                continue
            key = (sample.creator, sample.platform)
            row = existing.pop(key, None)
            if row is None:
                row = CreatorMetricModel(
                    creator_tenant_id=uuid.UUID(sample.creator), platform=sample.platform
                )
                db.add(row)
            row.tier = sample.tier
            row.prior_key = prior.key if prior else None
            row.followers = sample.followers
            row.n = fit.n
            row.mu_e6 = CreatorMetricModel.scaled(fit.mu)
            row.sigma_e6 = CreatorMetricModel.scaled(fit.sigma)
            row.p10_views, row.p25_views, row.median_views = fit.p10, fit.p25, fit.median
            row.p75_views, row.p90_views = fit.p75, fit.p90
            row.computed_at = now
            medians[key] = fit.median
            written += 1
        for stale in existing.values():
            await db.delete(stale)
        learned = factors(readings, await _settled_pairs(db), medians)
        await db.flush()
    from app.discovery.stats import upsert_stats

    await upsert_stats(
        db,
        "GLOBAL",
        {
            TIERS_KEY: {
                "updated_at": now.isoformat(),
                "priors": {k: p.as_dict() for k, p in sorted(priors.items())},
            },
            FACTORS_KEY: {"updated_at": now.isoformat(), "factors": learned},
        },
    )
    return {
        "readings": len(readings),
        "models": written,
        "removed": len(existing),
        "tiers": len(priors),
    }


def priors_from(raw: dict[str, Any]) -> dict[str, Prior]:
    return {k: Prior.from_dict(k, v) for k, v in (raw.get("priors") or {}).items()}


async def creator_metric_models(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """02:15 Dhaka (after ``portfolio_sync`` at 01:30 and the V5 stats at 02:00)."""
    from app.db.session import system_session

    async with system_session("hire intelligence: creator view models") as db:
        report = await write_models(db)
    log.info("creator metric models", extra=report)
    return report
