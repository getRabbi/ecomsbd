"""Creators' channels and ownership proof (V6 WP-H1.1, spec §6.2, ADR 0010).

Add: the creator pastes a channel link or any of their public video links; the
adapter resolves the channel and its public counts; the row starts ``PENDING``
at level L0 with a one-time code. Verify: the code must be in the channel
description, or in the description of a video that belongs to the channel.
Then the row is ``VERIFIED`` at the adapter's level (YouTube public: L1). A
channel proven by another creator workspace is refused.
"""

from __future__ import annotations

import secrets
import uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ErrorCode, NotFoundError
from app.db.tenancy import allow_cross_tenant
from app.social.models import ChannelStatus, SocialChannel
from app.social.port import ChannelStats, get_manifest
from app.social.registry import platform_for

__all__ = ["ChannelService", "new_ownership_code"]

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_ownership_code() -> str:
    return "ECOMSBD-" + "".join(secrets.choice(_ALPHABET) for _ in range(6))


def _apply_stats(row: SocialChannel, stats: ChannelStats) -> None:
    row.title = (stats.title or "")[:200] or row.title
    row.handle = (stats.handle or "")[:100] or row.handle
    row.thumbnail_url = (stats.thumbnail_url or "")[:500] or row.thumbnail_url
    row.followers = stats.followers
    row.video_count = stats.video_count
    row.view_count = stats.view_count
    row.stats_read_at = utc_now()


class ChannelService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def list(self) -> list[SocialChannel]:
        rows = await self.db.scalars(
            sa.select(SocialChannel)
            .where(SocialChannel.status != ChannelStatus.REMOVED)
            .order_by(SocialChannel.created_at)
        )
        return list(rows.all())

    async def get(self, channel_row_id: uuid.UUID) -> SocialChannel:
        row = await self.db.get(SocialChannel, channel_row_id)
        if row is None or row.status == ChannelStatus.REMOVED:
            raise NotFoundError()
        return row

    async def add(self, platform: str, url: str) -> SocialChannel:
        adapter = await platform_for(platform, self.db, self.settings)
        ref = await adapter.resolve(url)
        channel_id = ref.channel_id or ref.content_id
        stats = await adapter.channel_profile(None, channel_id)
        existing = await self.db.scalar(
            sa.select(SocialChannel).where(
                SocialChannel.platform == platform, SocialChannel.channel_id == stats.channel_id
            )
        )
        if existing is not None:
            if existing.status == ChannelStatus.REMOVED:
                existing.status = ChannelStatus.PENDING
                existing.verified_level = "L0"
                existing.ownership_verified_at = None
                existing.ownership_method = None
                existing.ownership_code = new_ownership_code()
            _apply_stats(existing, stats)
            await self.db.flush()
            return existing
        row = SocialChannel(
            platform=platform,
            channel_id=stats.channel_id,
            url=(ref.url if ref.kind == "channel" else url)[:300],
            verified_level="L0",
            status=ChannelStatus.PENDING,
            ownership_code=new_ownership_code(),
        )
        _apply_stats(row, stats)
        self.db.add(row)
        await self.db.flush()
        return row

    async def verify(self, row: SocialChannel, *, video_url: str | None = None) -> SocialChannel:
        if row.status == ChannelStatus.VERIFIED:
            return row
        adapter = await platform_for(row.platform, self.db, self.settings)
        stats = await adapter.channel_profile(None, row.channel_id)
        method: str | None = None
        if row.ownership_code in (stats.description or ""):
            method = "CHANNEL_DESCRIPTION"
        elif video_url:
            ref = await adapter.resolve(video_url)
            readings = await adapter.read_stats([ref], purpose="portfolio")
            reading = readings[0] if readings else None
            if (
                reading is not None
                and reading.available
                and reading.channel_id == row.channel_id
                and row.ownership_code in (reading.description or "")
            ):
                method = "VIDEO_DESCRIPTION"
        if method is None:
            raise ConflictError(code=ErrorCode.SOCIAL_OWNERSHIP_UNPROVEN)
        with allow_cross_tenant("social: is this channel proven by another creator"):
            claimed = await self.db.scalar(
                sa.select(sa.func.count())
                .select_from(SocialChannel)
                .where(
                    SocialChannel.platform == row.platform,
                    SocialChannel.channel_id == row.channel_id,
                    SocialChannel.status == ChannelStatus.VERIFIED,
                    SocialChannel.tenant_id != row.tenant_id,
                )
            )
        if claimed:
            raise ConflictError(code=ErrorCode.SOCIAL_CHANNEL_CLAIMED)
        row.status = ChannelStatus.VERIFIED
        row.verified_level = get_manifest(row.platform).level
        row.ownership_method = method
        row.ownership_verified_at = utc_now()
        _apply_stats(row, stats)
        await self.db.flush()
        return row

    async def remove(self, row: SocialChannel) -> None:
        if row.platform == "tiktok" and row.connection_id is not None:
            # A TikTok channel exists only through its connection: leave both.
            from app.social.models import SocialConnection
            from app.social.tiktok import disconnect

            connection = await self.db.get(SocialConnection, row.connection_id)
            if connection is not None:
                await disconnect(self.db, self.settings, connection)
                return
        row.status = ChannelStatus.REMOVED
        row.verified_level = "L0"
        await self.db.flush()
