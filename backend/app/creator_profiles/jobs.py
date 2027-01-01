"""Keeping connected accounts up to date without the creator doing anything.

``portfolio_sync`` (V6 spec §6.5, nightly 01:30 Dhaka): recent items and stats of
every proven channel, oldest reading first.

``social_sync`` (hourly): the same for the accounts whose numbers are older than about an
hour. YouTube's units are shared out over the day, so with many channels each one is read
less often, never beyond the budget. The public page is rebuilt only when something on it
changed.

Three API calls a channel (counts, recent items, their stats), all from the
``portfolio`` quota bucket. The run stops ``PORTFOLIO_RESERVE_UNITS`` short of the share,
so creators adding or proving a channel during the day still have units (WP-H6.5 bench:
a night of 1,000 channels otherwise used the whole share); the next night goes on from
the channels left (they have the oldest readings). No database session is
open during an API call. One failing channel is skipped, an expired token marks
its connection EXPIRED. Idempotent: rows are upserted by content id.

TikTok is different: the account's profile is read, and only the videos the creator chose
(or handed in for a paid job; ``tiktok_track`` reads new ones much more often). A video nobody
chose is never stored.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import timedelta
from typing import Any

import httpx
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import utc_now
from app.core.config import get_settings
from app.core.logging import get_logger
from app.creator_profiles.models import PortfolioItem
from app.creator_profiles.service import apply_media, apply_reading
from app.db.session import system_session
from app.discovery.budget import JobBudget
from app.social import connections, tiktok
from app.social.channels import apply_stats
from app.social.connected import (
    InstagramAdapter,
    MetaPageAdapter,
    ScopeMissingError,
    TokenExpiredError,
)
from app.social.connections import ConnectionService
from app.social.models import ChannelStatus, ConnectionStatus, SocialChannel, SocialConnection
from app.social.port import (
    ChannelStats,
    ContentNotFoundError,
    ContentRef,
    PlatformUnavailableError,
    QuotaExhaustedError,
    SocialError,
    SocialPlatform,
    StatsReading,
    get_manifest,
)
from app.social.quota import PORTFOLIO_RESERVE_UNITS, QuotaBucket
from app.social.registry import platform_for

__all__ = ["portfolio_sync", "social_sync", "sync_channel"]

log = get_logger(__name__)
ITEMS_PER_CHANNEL = 30
#: Counts, recent items, their stats (one ``videos.list`` for up to 50 items).
UNITS_PER_CHANNEL = 3
MAX_CHANNELS = 1000
#: The hourly run reads what is older than this, so a run a little early misses nothing.
HOURLY_AFTER = timedelta(minutes=55)
#: Not readable for this long (deleted, private): only the nightly run still tries it, so it
#: does not stand in front of the others every hour.
HOURLY_UNTIL = timedelta(days=3)
#: Enough for the newest posts; the nightly run reads further back.
HOURLY_ITEMS = 12


async def _open(
    channel_row_id: uuid.UUID, http: httpx.AsyncClient
) -> tuple[SocialPlatform, str] | None:
    """The adapter and external id; ``None`` when the channel is gone."""
    settings = get_settings()
    async with system_session("social: portfolio sync, open channel") as db:
        channel = await db.get(SocialChannel, channel_row_id)
        if channel is None or channel.status != ChannelStatus.VERIFIED:
            return None
        connection = None
        if get_manifest(channel.platform).needs_connection:
            row = (
                await db.get(SocialConnection, channel.connection_id)
                if channel.connection_id
                else None
            )
            if row is None:
                return None
            connection = ConnectionService(db, settings).connection(row)
        adapter = await platform_for(
            channel.platform,
            db,
            settings,
            connection=connection,
            http=http,
            tenant_id=channel.tenant_id,
        )
        return adapter, channel.channel_id


def _shown(channel: SocialChannel) -> tuple[Any, ...]:
    """What the public page shows of an account."""
    return (channel.title, channel.handle, channel.url, channel.followers, channel.video_count)


async def _publish(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    await enqueue(
        db,
        OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED,
        {"kind": "CREATOR", "tenant_id": str(tenant_id)},
        tenant_id=tenant_id,
    )


async def _store(
    channel_row_id: uuid.UUID, stats: ChannelStats, readings: list[StatsReading], publish: bool
) -> int:
    async with system_session("social: portfolio sync, store readings") as db:
        channel = await db.get(SocialChannel, channel_row_id)
        if channel is None or channel.status != ChannelStatus.VERIFIED:
            return 0
        before = _shown(channel)
        connection = (
            await db.get(SocialConnection, channel.connection_id) if channel.connection_id else None
        )
        if connection is None:
            apply_stats(channel, stats)
        else:
            tiktok.apply_profile(channel, stats, utc_now())
            connection.last_synced_at = utc_now()
        ids = [r.ref.content_id for r in readings]
        known = {
            row.content_id: row
            for row in (
                await db.scalars(
                    sa.select(PortfolioItem).where(
                        PortfolioItem.tenant_id == channel.tenant_id,
                        PortfolioItem.platform == channel.platform,
                        PortfolioItem.content_id.in_(ids),
                    )
                )
            ).all()
        }
        level = get_manifest(channel.platform).level
        for reading in readings:
            row = known.get(reading.ref.content_id)
            if row is None:
                if not reading.available:
                    continue
                row = PortfolioItem(
                    tenant_id=channel.tenant_id,
                    platform=channel.platform,
                    content_id=reading.ref.content_id,
                    kind=reading.ref.kind,
                    url=reading.ref.url[:300],
                    source="SYNC",
                )
                db.add(row)
                publish = True
            row.channel_row_id = channel.id
            apply_reading(row, reading, level)
            apply_media(row, reading)
        if publish or _shown(channel) != before:
            await _publish(db, channel.tenant_id)
        return len(readings)


async def _sync_tiktok(channel_row_id: uuid.UUID, publish: bool, videos: bool) -> int:
    """The profile and (``videos``) the chosen videos of one TikTok account."""
    from app.metrics.tracking import store_readings

    settings = get_settings()
    async with system_session("social: portfolio sync, open tiktok") as db:
        channel = await db.get(SocialChannel, channel_row_id)
        if channel is None or channel.connection_id is None:
            return 0
        account, tenant_id = channel.channel_id, channel.tenant_id
        connection_id = channel.connection_id
        chosen = (
            sa.select(PortfolioItem)
            .where(PortfolioItem.tenant_id == tenant_id, PortfolioItem.channel_row_id == channel.id)
            .order_by(PortfolioItem.stats_read_at.asc())
            .limit(ITEMS_PER_CHANNEL * 4)
        )
        found = (await db.scalars(chosen)).all() if videos else []
        refs = [ContentRef(i.platform, i.content_id, i.kind, i.url, account) for i in found]
        adapter = await tiktok.open_accounts(db, settings, tenant_id, connection_id=connection_id)
    try:
        stats = await adapter.channel_profile(None, account)
        # Without the video permission the profile is still worth keeping up to date.
        try:
            readings = await adapter.read_stats(refs) if refs else []
        except ScopeMissingError:
            readings = []
    finally:
        await adapter.aclose()
    async with system_session("social: portfolio sync, store tiktok") as db:
        channel = await db.get(SocialChannel, channel_row_id)
        connection = await db.get(SocialConnection, connection_id)
        if channel is None or connection is None:
            return 0
        now = utc_now()
        before = _shown(channel)
        tiktok.apply_profile(channel, stats, now)
        connection.last_synced_at = now
        rows = (
            await db.scalars(
                sa.select(PortfolioItem).where(
                    PortfolioItem.tenant_id == tenant_id,
                    PortfolioItem.channel_row_id == channel_row_id,
                )
            )
        ).all()
        count = await store_readings(
            db, rows, readings, level=adapter.level, now=now, settings=settings
        )
        if publish or _shown(channel) != before:
            await _publish(db, tenant_id)
        return count


async def _is_tiktok(channel_row_id: uuid.UUID) -> bool:
    from app.social.registry import overridden

    async with system_session("social: portfolio sync, which platform") as db:
        code = await db.scalar(
            sa.select(SocialChannel.platform).where(
                SocialChannel.id == channel_row_id, SocialChannel.status == ChannelStatus.VERIFIED
            )
        )
    return code == "tiktok" and not overridden(code)


async def sync_channel(
    channel_row_id: uuid.UUID,
    *,
    limit: int = ITEMS_PER_CHANNEL,
    publish: bool = True,
    videos: bool = True,
) -> int:
    """One channel; returns the items read. ``publish=False``: rebuild the public page only
    when something on it changed. ``videos=False``: leave out TikTok's chosen videos.

    When only its posts cannot be read, the channel's own numbers are kept and the error
    still goes to the caller."""
    if await _is_tiktok(channel_row_id):
        return await _sync_tiktok(channel_row_id, publish, videos)
    http = connections._http_client()
    try:
        opened = await _open(channel_row_id, http)
        if opened is None:
            return 0
        adapter, external_id = opened
        stats = await adapter.channel_profile(None, external_id)
        readings: list[StatsReading] = []
        failure: SocialError | None = None
        try:
            if isinstance(adapter, MetaPageAdapter | InstagramAdapter):
                readings = await adapter.recent_readings(external_id, limit)
            else:
                refs = await adapter.recent_items(None, external_id, limit)
                readings = await adapter.read_stats(refs, purpose="portfolio") if refs else []
        except (ScopeMissingError, ContentNotFoundError):
            # No permission for posts, or a channel without uploads: its numbers still count.
            pass
        except SocialError as exc:
            failure = exc
    finally:
        await http.aclose()
    count = await _store(channel_row_id, stats, readings, publish)
    if failure is not None:
        raise failure
    return count


async def _expired(channel_row_id: uuid.UUID) -> None:
    async with system_session("social: portfolio sync, token expired") as db:
        channel = await db.get(SocialChannel, channel_row_id)
        if channel is not None and channel.connection_id is not None:
            row = await db.get(SocialConnection, channel.connection_id)
            # TikTok's own refresh decides that a grant is over (``tiktok.refresh_row``): a
            # new token refused for a moment is an outage.
            if row is not None and row.platform != "tiktok":
                await ConnectionService(db, get_settings()).mark_expired(row, "TOKEN_EXPIRED")


async def _due(*where: Any) -> Sequence[tuple[uuid.UUID, str]]:
    """Proven channels that can be read, oldest reading first. An account whose login ended
    waits for the creator."""
    async with system_session("social: portfolio sync, channels due") as db:
        rows = await db.execute(
            sa.select(SocialChannel.id, SocialChannel.platform)
            .outerjoin(SocialConnection, SocialConnection.id == SocialChannel.connection_id)
            .where(
                SocialChannel.status == ChannelStatus.VERIFIED,
                sa.or_(
                    SocialConnection.id.is_(None),
                    SocialConnection.status == ConnectionStatus.LIVE,
                ),
                *where,
            )
            .order_by(SocialChannel.stats_read_at.asc().nulls_first())
            .limit(MAX_CHANNELS)
        )
        return rows.tuples().all()


async def portfolio_sync(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    return await _run("portfolio_sync", await _due())


async def social_sync(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Every hour: followers, likes and the newest posts of the connected accounts."""
    now = utc_now()
    due = await _due(
        sa.or_(
            SocialChannel.stats_read_at.is_(None),
            SocialChannel.stats_read_at.between(now - HOURLY_UNTIL, now - HOURLY_AFTER),
        )
    )
    share = QuotaBucket("youtube", get_settings()).budget("portfolio") - PORTFOLIO_RESERVE_UNITS
    return await _run(
        "social_sync",
        due,
        youtube_channels=max(1, share // 24 // UNITS_PER_CHANNEL),
        limit=HOURLY_ITEMS,
        publish=False,
        videos=False,
    )


async def _run(
    name: str,
    due: Sequence[tuple[uuid.UUID, str]],
    *,
    youtube_channels: int = MAX_CHANNELS,
    **options: Any,
) -> dict[str, Any]:
    budget = JobBudget.for_job(name)
    counts: dict[str, Any] = {"channels": 0, "items": 0, "failed": 0, "stopped": None}
    bucket = QuotaBucket("youtube", get_settings())
    youtube_open = True
    for channel_row_id, platform in due:
        if budget.exhausted():
            counts["stopped"] = "BUDGET"
            break
        if platform == "youtube":
            # YouTube's units are used up: the other platforms do not need them.
            left = bucket.budget("portfolio") - await bucket.used("portfolio")
            if left < PORTFOLIO_RESERVE_UNITS + UNITS_PER_CHANNEL:
                counts["stopped"], youtube_open = "QUOTA_RESERVE", False
            if not youtube_open or youtube_channels <= 0:
                continue
            youtube_channels -= 1
        try:
            counts["items"] += await sync_channel(channel_row_id, **options)
            counts["channels"] += 1
        except QuotaExhaustedError:
            counts["stopped"], youtube_open = "QUOTA", False
        except TokenExpiredError:
            await _expired(channel_row_id)
            counts["failed"] += 1
        except PlatformUnavailableError as exc:
            # Flag off, no key or the API down: every channel there would fail alike.
            counts["failed"] += 1
            log.warning("portfolio sync: platform unavailable", extra={"reason": exc.reason})
        except SocialError as exc:
            counts["failed"] += 1
            log.warning("portfolio sync: channel skipped", extra={"code": exc.code})
    log.info(name.replace("_", " "), extra={**counts, **budget.report()})
    return counts
