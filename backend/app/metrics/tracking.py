"""Following the numbers of the TikTok videos a creator chose or handed in.

This is for the screens. Settlement reads ``metric_snapshots`` on its own fixed schedule
(:mod:`app.metrics.snapshots`), and nothing here writes there, so following a video more
closely can never change what is paid or when.

* **How often:** by the video's age (``TIKTOK_TRACK_*``): every 10 minutes on the first
  day, 45 minutes in the first week, 4 hours after that, until day 30 (a paid post at least
  until its recheck). TikTok does not say how old its own counts are, so every screen shows
  when a number was read. After the window the nightly ``portfolio_sync`` still reads it.
* **How:** due videos are read per connected account, up to 20 in one call, one run per
  account at a time, at most ``TIKTOK_TRACK_MAX_CALLS`` calls a run. No database session is
  open during a call.
* **When it fails:** the last numbers stay, with the time they were read. The next try waits
  longer each time (up to 6 hours). A number TikTok left out is never written as 0, and a
  video it no longer returns is marked unavailable, not zero.
* **What is kept:** a reading when a number changed, else one an hour; after 8 days the last
  one of each day (:func:`thin_readings`).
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

from app.common.cache import RateLimiter
from app.core.clock import utc_now
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.creator_profiles.models import PortfolioItem
from app.creator_profiles.service import apply_reading
from app.db.session import system_session
from app.metrics.models import VideoReading
from app.social import tiktok
from app.social.models import ConnectionStatus, SocialChannel, SocialConnection
from app.social.port import ContentRef, SocialError, StatsReading

__all__ = [
    "MAX_TRACKED",
    "Point",
    "derived",
    "follow",
    "health",
    "interval",
    "read_items",
    "series",
    "store_failure",
    "store_readings",
    "thin_readings",
    "tiktok_track",
]

log = get_logger(__name__)

#: Videos of one creator followed closely; the others are read once a night. A paid post
#: always counts among the first.
MAX_TRACKED = 20
_BATCH = 20
_MAX_WAIT = timedelta(hours=6)
_KEEP_EVERY = timedelta(hours=1)
_DENSE = timedelta(days=8)
#: A number read this many intervals ago is shown as old.
_STALE_AFTER = 3
_NIGHTLY = timedelta(hours=26)
#: A reading lands a few seconds after its run started, so ten minutes later is just after a
#: run and would wait for the next one: 15 minutes instead of 10. Due this soon counts as due.
_EARLY = timedelta(minutes=2)


def _aware(value: datetime) -> datetime:
    """SQLite gives naive times back; they are UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def interval(
    published_at: datetime | None, now: datetime, settings: Settings, *, paid: bool = False
) -> timedelta | None:
    """The time until the next reading, or ``None`` when following has ended."""
    if published_at is None:
        return timedelta(minutes=settings.tiktok_track_later_minutes)
    age = now - _aware(published_at)
    days = settings.tiktok_track_days
    if paid:
        days = max(days, settings.hire_recheck_days + 1)
    if age >= timedelta(days=days):
        return None
    if age < timedelta(days=1):
        return timedelta(minutes=settings.tiktok_track_first_day_minutes)
    if age < timedelta(days=7):
        return timedelta(minutes=settings.tiktok_track_first_week_minutes)
    return timedelta(minutes=settings.tiktok_track_later_minutes)


def plan(row: PortfolioItem, now: datetime, settings: Settings) -> None:
    """The next reading of a followed video after a good one."""
    wait = interval(row.published_at, now, settings, paid=row.hire_id is not None)
    row.next_read_at = None if wait is None else now + wait


async def follow(
    db: AsyncSession, rows: Sequence[PortfolioItem], now: datetime, settings: Settings
) -> None:
    """Start following videos just added, as far as the creator's places go."""
    if not rows:
        return
    ids = [r.id for r in rows]
    used = await db.scalar(
        sa.select(sa.func.count())
        .select_from(PortfolioItem)
        .where(
            PortfolioItem.tenant_id == rows[0].tenant_id,
            PortfolioItem.platform == tiktok.PLATFORM,
            PortfolioItem.next_read_at.is_not(None),
            PortfolioItem.id.not_in(ids),
        )
    )
    places = MAX_TRACKED - int(used or 0)
    for row in rows:
        if row.hire_id is not None or places > 0:
            plan(row, now, settings)
            places -= row.next_read_at is not None


# --------------------------------------------------------------- storing ---


def _apply(row: PortfolioItem, reading: StatsReading, level: str) -> bool:
    """One answer about one video; whether a number changed. What TikTok left out keeps its
    last value, and an unavailable video keeps all of them."""
    if not reading.available:
        row.available = False
        return False
    before = (row.views, row.likes, row.comments, row.shares)
    source = row.source_level
    apply_reading(row, reading, level)
    row.views = reading.views if reading.views is not None else before[0]
    row.likes = reading.likes if reading.likes is not None else before[1]
    row.comments = reading.comments if reading.comments is not None else before[2]
    row.shares = reading.shares if reading.shares is not None else before[3]
    if reading.views is None and before[0] is not None:
        row.source_level = source
    row.duration_seconds = reading.duration_seconds or row.duration_seconds
    if reading.cover_url is not None:
        row.cover_url, row.cover_read_at = reading.cover_url, reading.read_at
    return (row.views, row.likes, row.comments, row.shares) != before


async def store_readings(
    db: AsyncSession,
    rows: Sequence[PortfolioItem],
    readings: Iterable[StatsReading],
    *,
    level: str,
    now: datetime,
    settings: Settings,
) -> int:
    """Write TikTok's answers to these videos; the number read. Runs in any session."""
    found = {r.ref.content_id: r for r in readings}
    mine = [r for r in rows if r.content_id in found]
    if not mine:
        return 0
    newest = {
        item_id: _aware(at)
        for item_id, at in (
            await db.execute(
                sa.select(VideoReading.item_id, sa.func.max(VideoReading.read_at))
                .where(
                    VideoReading.tenant_id.in_({r.tenant_id for r in mine}),
                    VideoReading.item_id.in_([r.id for r in mine]),
                )
                .group_by(VideoReading.item_id)
            )
        ).tuples()
        if at is not None
    }
    for row in mine:
        reading = found[row.content_id]
        changed = _apply(row, reading, level)
        followed = row.next_read_at is not None
        if not reading.available:
            # Private, removed or no longer public. It may come back: ask again, less often.
            _wait_longer(row, "NOT_RETURNED", now, settings)
            continue
        row.read_failures, row.read_error = 0, None
        if followed:
            plan(row, now, settings)
        last = newest.get(row.id)
        # The same moment twice (two readers at once) is one reading.
        if last is None or (last < now and (changed or now - last >= _KEEP_EVERY)):
            db.add(
                VideoReading(
                    tenant_id=row.tenant_id,
                    item_id=row.id,
                    views=reading.views,
                    likes=reading.likes,
                    comments=reading.comments,
                    shares=reading.shares,
                    read_at=now,
                )
            )
    await db.flush()
    return len(mine)


def _wait_longer(row: PortfolioItem, reason: str, now: datetime, settings: Settings) -> None:
    row.read_failures = (row.read_failures or 0) + 1
    row.read_error = reason[:40]
    if row.next_read_at is None:
        return
    base = interval(row.published_at, now, settings, paid=row.hire_id is not None)
    if base is None:
        row.next_read_at = None
        return
    wait = base * 2 ** min(row.read_failures, 8)
    row.next_read_at = now + max(base, min(wait, _MAX_WAIT))


async def store_failure(
    db: AsyncSession,
    rows: Sequence[PortfolioItem],
    reason: str,
    now: datetime,
    settings: Settings,
) -> None:
    """TikTok did not answer: every number stays as it is, the next try waits longer."""
    for row in rows:
        _wait_longer(row, reason, now, settings)
    await db.flush()


# --------------------------------------------------------------- reading ---


def _ref(row: PortfolioItem, account: str | None) -> ContentRef:
    return ContentRef(row.platform, row.content_id, row.kind, row.url, account)


async def read_items(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID, rows: Sequence[PortfolioItem]
) -> int:
    """Read these videos of one creator now (a person asked). Raises when TikTok does not
    answer; what was stored stays."""
    channels = await db.execute(
        sa.select(SocialChannel.id, SocialChannel.channel_id).where(
            SocialChannel.tenant_id == tenant_id, SocialChannel.platform == tiktok.PLATFORM
        )
    )
    accounts = dict(channels.tuples().all())
    refs = [_ref(r, accounts.get(r.channel_row_id) if r.channel_row_id else None) for r in rows]
    adapter = await tiktok.open_accounts(db, settings, tenant_id)
    try:
        readings = await adapter.read_stats(refs)
    finally:
        await adapter.aclose()
    return await store_readings(
        db, rows, readings, level=adapter.level, now=utc_now(), settings=settings
    )


@dataclass(frozen=True, slots=True)
class _Job:
    tenant_id: uuid.UUID
    connection_id: uuid.UUID
    account: str
    items: tuple[uuid.UUID, ...]


async def _due(now: datetime, limit: int) -> list[_Job]:
    async with system_session("tiktok: videos due for a reading") as db:
        rows = (
            await db.execute(
                sa.select(
                    PortfolioItem.id,
                    PortfolioItem.tenant_id,
                    SocialConnection.id,
                    SocialConnection.external_account_id,
                )
                .join(SocialChannel, SocialChannel.id == PortfolioItem.channel_row_id)
                .join(SocialConnection, SocialConnection.id == SocialChannel.connection_id)
                .where(
                    PortfolioItem.platform == tiktok.PLATFORM,
                    PortfolioItem.next_read_at <= now + _EARLY,
                    SocialConnection.status == ConnectionStatus.LIVE,
                )
                .order_by(PortfolioItem.next_read_at)
                .limit(limit)
            )
        ).tuples()
        groups: dict[tuple[uuid.UUID, uuid.UUID, str], list[uuid.UUID]] = defaultdict(list)
        for item_id, tenant_id, connection_id, account in rows.all():
            groups[(tenant_id, connection_id, account)].append(item_id)
    return [
        _Job(tenant_id, connection_id, account, tuple(ids[start : start + _BATCH]))
        for (tenant_id, connection_id, account), ids in groups.items()
        for start in range(0, len(ids), _BATCH)
    ]


async def _track(job: _Job, settings: Settings) -> tuple[int, str | None]:
    """One call to TikTok; the videos read and what went wrong."""
    rows_of = sa.select(PortfolioItem).where(
        PortfolioItem.tenant_id == job.tenant_id, PortfolioItem.id.in_(job.items)
    )
    readings: list[StatsReading] = []
    level = ""
    reason: str | None = None
    try:
        async with system_session("tiktok: open the account for readings") as db:
            rows = (await db.scalars(rows_of)).all()
            refs = [_ref(r, job.account) for r in rows]
            adapter = await tiktok.open_accounts(
                db, settings, job.tenant_id, connection_id=job.connection_id
            )
        try:
            level = adapter.level
            readings = await adapter.read_stats(refs)
        finally:
            await adapter.aclose()
    except SocialError as exc:
        reason = str(getattr(exc, "reason", None) or exc.code)
    async with system_session("tiktok: store readings") as db:
        rows = (await db.scalars(rows_of)).all()
        now = utc_now()
        if reason is not None:
            await store_failure(db, rows, reason, now, settings)
            return 0, reason
        count = await store_readings(db, rows, readings, level=level, now=now, settings=settings)
        connection = await db.get(SocialConnection, job.connection_id)
        if connection is not None:
            connection.last_synced_at = now
        return count, None


async def tiktok_track(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Job, every 5 minutes: read what is due. Safe to run twice at once."""
    settings = get_settings()
    counts: dict[str, Any] = {"calls": 0, "read": 0, "failed": 0, "busy": 0, "stopped": None}
    if settings.social_token_enc_key is None or not tiktok.is_configured(settings):
        return counts
    jobs = await _due(utc_now(), settings.tiktok_track_max_calls * _BATCH)
    for job in jobs[: settings.tiktok_track_max_calls]:
        async with RateLimiter().lock(
            f"social:tiktok:track:{job.connection_id}", ttl_seconds=120
        ) as mine:
            if not mine:
                counts["busy"] += 1
                continue
            counts["calls"] += 1
            read, reason = await _track(job, settings)
        counts["read"] += read
        if reason is not None:
            counts["failed"] += 1
        if reason == "RATE_LIMITED":
            # The limit is the app's, not the creator's: the rest waits for the next run.
            counts["stopped"] = reason
            break
    if counts["calls"] or counts["busy"]:
        log.info("tiktok track", extra=counts)
    return counts


async def thin_readings(db: AsyncSession, now: datetime | None = None, *, items: int = 500) -> int:
    """Readings older than 8 days: keep the last one of each day (UTC). Bounded per run."""
    cutoff = (now or utc_now()) - _DENSE
    per_item = (
        sa.select(VideoReading.item_id)
        .where(VideoReading.read_at < cutoff)
        .group_by(VideoReading.item_id)
        .order_by(sa.func.count().desc())
        .limit(items)
    )
    gone: list[uuid.UUID] = []
    for item_id in (await db.scalars(per_item)).all():
        last: dict[Any, uuid.UUID] = {}
        rows = await db.execute(
            sa.select(VideoReading.id, VideoReading.read_at)
            .where(VideoReading.item_id == item_id, VideoReading.read_at < cutoff)
            .order_by(VideoReading.read_at)
            .limit(5_000)
        )
        for reading_id, read_at in rows.tuples().all():
            day = _aware(read_at).date()
            if day in last:
                gone.append(last[day])
            last[day] = reading_id
    for start in range(0, len(gone), 500):
        await db.execute(
            sa.delete(VideoReading).where(VideoReading.id.in_(gone[start : start + 500]))
        )
    await db.flush()
    return len(gone)


# --------------------------------------------------------------- showing ---


@dataclass(frozen=True, slots=True)
class Point:
    read_at: datetime
    views: int | None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None


async def series(db: AsyncSession, row: PortfolioItem, *, limit: int = 400) -> list[Point]:
    """The stored readings of one video, oldest first."""
    rows = (
        await db.scalars(
            sa.select(VideoReading)
            .where(VideoReading.tenant_id == row.tenant_id, VideoReading.item_id == row.id)
            .order_by(VideoReading.read_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        Point(_aware(r.read_at), r.views, r.likes, r.comments, r.shares) for r in reversed(rows)
    ]


def _gained(
    points: Sequence[Point], views: int, read_at: datetime, published_at: datetime | None, days: int
) -> int | None:
    """Views gained in the last ``days`` days before the newest reading. ``None`` without a
    reading that old: a guess would look like a count."""
    start = read_at - timedelta(days=days)
    if published_at is not None and _aware(published_at) >= start:
        return views  # everything it has came inside the window
    older = [p for p in points if p.views is not None and p.read_at <= start]
    if not older or start - older[-1].read_at > timedelta(days=days):
        return None
    return views - int(older[-1].views or 0)


def engagement_bps(
    views: int | None, likes: int | None, comments: int | None, shares: int | None
) -> int | None:
    """(likes + comments + shares) ÷ views × 10,000. ``None`` when TikTok left one out."""
    if not views or likes is None or comments is None or shares is None:
        return None
    return (likes + comments + shares) * 10_000 // views


def derived(row: PortfolioItem, points: Sequence[Point]) -> dict[str, Any]:
    """What ecomsbd works out from TikTok's numbers. Never shown as TikTok's own."""
    out: dict[str, Any] = {
        "engagement_bps": engagement_bps(row.views, row.likes, row.comments, row.shares),
        "views_since_previous": None,
        "previous_read_at": None,
        "views_24h": None,
        "views_7d": None,
    }
    if row.views is None or row.stats_read_at is None:
        return out
    read_at = _aware(row.stats_read_at)
    before = [p for p in points if p.views is not None and p.read_at < read_at]
    # The newest stored point can be this very reading, written a moment later.
    if before and len(points) > 1 and before[-1] is points[-1]:
        before = before[:-1]
    if before:
        out["views_since_previous"] = row.views - int(before[-1].views or 0)
        out["previous_read_at"] = before[-1].read_at
    out["views_24h"] = _gained(points, row.views, read_at, row.published_at, 1)
    out["views_7d"] = _gained(points, row.views, read_at, row.published_at, 7)
    return out


def health(
    row: PortfolioItem, connection_live: bool, now: datetime, settings: Settings
) -> dict[str, Any]:
    """Whether the numbers can be trusted to be recent, in one word."""
    read_at = _aware(row.stats_read_at) if row.stats_read_at is not None else None
    every = (
        interval(row.published_at, now, settings, paid=row.hire_id is not None)
        if row.next_read_at is not None
        else None
    )
    if not connection_live:
        status = "DISCONNECTED"
    elif not row.available:
        status = "UNAVAILABLE"
    elif read_at is None:
        status = "WAITING"
    elif now - read_at > (every * _STALE_AFTER if every is not None else _NIGHTLY):
        status = "STALE"
    else:
        status = "FRESH"
    return {
        "status": status,
        "followed": row.next_read_at is not None,
        "every_minutes": int(every.total_seconds() // 60) if every is not None else None,
        "next_read_at": row.next_read_at if connection_live else None,
        "failures": row.read_failures,
        "error": row.read_error,
    }
