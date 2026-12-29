"""``portfolio_sync`` (V6 spec §6.5, nightly 01:30 Dhaka): recent items and stats of
every proven channel, oldest reading first.

Three API calls a channel (counts, recent items, their stats), all from the
``portfolio`` quota bucket. The run stops ``PORTFOLIO_RESERVE_UNITS`` short of the share,
so creators adding or proving a channel during the day still have units (WP-H6.5 bench:
a night of 1,000 channels otherwise used the whole share); the next night goes on from
the channels left (they have the oldest readings). No database session is
open during an API call. One failing channel is skipped, an expired token marks
its connection EXPIRED. Idempotent: rows are upserted by content id.

TikTok is different: the account's profile is read, and only the videos the creator chose
(or handed in for a paid job). A video nobody chose is never stored.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa

from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import utc_now
from app.core.config import get_settings
from app.core.logging import get_logger
from app.creator_profiles.models import PortfolioItem
from app.creator_profiles.service import apply_reading
from app.db.session import system_session
from app.discovery.budget import JobBudget
from app.social.connected import ScopeMissingError, TokenExpiredError
from app.social.connections import ConnectionService
from app.social.models import ChannelStatus, SocialChannel, SocialConnection
from app.social.port import (
    ChannelStats,
    PlatformUnavailableError,
    QuotaExhaustedError,
    SocialError,
    SocialPlatform,
    StatsReading,
    get_manifest,
)
from app.social.quota import PORTFOLIO_RESERVE_UNITS, QuotaBucket
from app.social.registry import platform_for

__all__ = ["portfolio_sync", "sync_channel"]

log = get_logger(__name__)
ITEMS_PER_CHANNEL = 30
#: Counts, recent items, their stats (one ``videos.list`` for up to 50 items).
UNITS_PER_CHANNEL = 3
MAX_CHANNELS = 1000


async def _open(channel_row_id: uuid.UUID) -> tuple[SocialPlatform, str, str] | None:
    """The adapter, platform and external id; ``None`` when the channel is gone."""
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
        adapter = await platform_for(channel.platform, db, settings, connection=connection)
        return adapter, channel.platform, channel.channel_id


async def _store(
    channel_row_id: uuid.UUID, stats: ChannelStats, readings: list[StatsReading]
) -> int:
    async with system_session("social: portfolio sync, store readings") as db:
        channel = await db.get(SocialChannel, channel_row_id)
        if channel is None or channel.status != ChannelStatus.VERIFIED:
            return 0
        channel.followers = stats.followers
        channel.video_count = stats.video_count
        channel.view_count = stats.view_count
        channel.title = (stats.title or "")[:200] or channel.title
        channel.stats_read_at = utc_now()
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
            row.channel_row_id = channel.id
            apply_reading(row, reading, level)
        await enqueue(
            db,
            OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED,
            {"kind": "CREATOR", "tenant_id": str(channel.tenant_id)},
            tenant_id=channel.tenant_id,
        )
        return len(readings)


async def _sync_tiktok(channel_row_id: uuid.UUID) -> int:
    """The profile and the chosen videos of one TikTok account."""
    from app.metrics.tracking import store_readings
    from app.social import tiktok
    from app.social.port import ContentRef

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
        refs = [
            ContentRef(i.platform, i.content_id, i.kind, i.url, account)
            for i in (await db.scalars(chosen)).all()
        ]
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
        await enqueue(
            db,
            OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED,
            {"kind": "CREATOR", "tenant_id": str(tenant_id)},
            tenant_id=tenant_id,
        )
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


async def sync_channel(channel_row_id: uuid.UUID) -> int:
    """One channel; returns the items read."""
    if await _is_tiktok(channel_row_id):
        return await _sync_tiktok(channel_row_id)
    opened = await _open(channel_row_id)
    if opened is None:
        return 0
    adapter, _platform, external_id = opened
    stats = await adapter.channel_profile(None, external_id)
    refs = await adapter.recent_items(None, external_id, ITEMS_PER_CHANNEL)
    readings = await adapter.read_stats(refs, purpose="portfolio") if refs else []
    return await _store(channel_row_id, stats, readings)


async def _expired(channel_row_id: uuid.UUID) -> None:
    async with system_session("social: portfolio sync, token expired") as db:
        channel = await db.get(SocialChannel, channel_row_id)
        if channel is not None and channel.connection_id is not None:
            row = await db.get(SocialConnection, channel.connection_id)
            # TikTok's own refresh decides that a grant is over (``tiktok.refresh_row``): a
            # new token refused for a moment is an outage.
            if row is not None and row.platform != "tiktok":
                await ConnectionService(db, get_settings()).mark_expired(row, "TOKEN_EXPIRED")


async def portfolio_sync(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    budget = JobBudget.for_job("portfolio_sync")
    counts: dict[str, Any] = {"channels": 0, "items": 0, "failed": 0, "stopped": None}
    async with system_session("social: portfolio sync, channels due") as db:
        ids = (
            await db.scalars(
                sa.select(SocialChannel.id)
                .where(SocialChannel.status == ChannelStatus.VERIFIED)
                .order_by(SocialChannel.stats_read_at.asc())
                .limit(MAX_CHANNELS)
            )
        ).all()
    settings = get_settings()
    bucket = QuotaBucket("youtube", settings)
    for channel_row_id in ids:
        if budget.exhausted():
            counts["stopped"] = "BUDGET"
            break
        left = bucket.budget("portfolio") - await bucket.used("portfolio")
        if left < PORTFOLIO_RESERVE_UNITS + UNITS_PER_CHANNEL:
            counts["stopped"] = "QUOTA_RESERVE"
            break
        try:
            counts["items"] += await sync_channel(channel_row_id)
            counts["channels"] += 1
        except QuotaExhaustedError:
            counts["stopped"] = "QUOTA"
            break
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
    log.info("portfolio sync", extra={**counts, **budget.report()})
    return counts
