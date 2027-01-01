"""Creators' channels and ownership proof (V6 WP-H1.1, spec §6.2, ADR 0010).

Add: the creator pastes a channel link or any of their public video links; the
adapter resolves the channel and its public counts; the row starts ``PENDING``
at level L0 with a one-time code. Verify: the code must be in the channel
description, or in the description of a video that belongs to the channel.
Then the row is ``VERIFIED`` at the adapter's level (YouTube public: L1). Signing in with
Google proves the same without a code (:meth:`ChannelService.prove_by_login`). A channel
proven by another creator workspace is refused.
"""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ErrorCode, NotFoundError
from app.db.tenancy import allow_cross_tenant
from app.social.models import ChannelStatus, SocialChannel
from app.social.port import ChannelStats, get_manifest
from app.social.registry import platform_for

__all__ = ["ChannelService", "apply_stats", "new_ownership_code"]

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_ownership_code() -> str:
    return "ECOMSBD-" + "".join(secrets.choice(_ALPHABET) for _ in range(6))


def apply_stats(row: SocialChannel, stats: ChannelStats) -> None:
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

    async def add(self, platform: str, url: str, tenant_id: uuid.UUID) -> SocialChannel:
        adapter = await platform_for(platform, self.db, self.settings, tenant_id=tenant_id)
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
            apply_stats(existing, stats)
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
        apply_stats(row, stats)
        self.db.add(row)
        await self.db.flush()
        return row

    async def verify(self, row: SocialChannel, *, video_url: str | None = None) -> SocialChannel:
        if row.status == ChannelStatus.VERIFIED:
            return row
        adapter = await platform_for(row.platform, self.db, self.settings, tenant_id=row.tenant_id)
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
        if await self._claimed(row.tenant_id, row.platform, row.channel_id):
            raise ConflictError(code=ErrorCode.SOCIAL_CHANNEL_CLAIMED)
        return await self._proven(row, method, stats)

    async def _claimed(self, tenant_id: uuid.UUID, platform: str, channel_id: str) -> bool:
        with allow_cross_tenant("social: is this channel proven by another creator"):
            return bool(
                await self.db.scalar(
                    sa.select(sa.func.count())
                    .select_from(SocialChannel)
                    .where(
                        SocialChannel.platform == platform,
                        SocialChannel.channel_id == channel_id,
                        SocialChannel.status == ChannelStatus.VERIFIED,
                        SocialChannel.tenant_id != tenant_id,
                    )
                )
            )

    async def prove_by_login(
        self, tenant_id: uuid.UUID, platform: str, channel_ids: Sequence[str]
    ) -> Sequence[SocialChannel]:
        """Channels the platform's own login said belong to this person. One that another
        creator has already proven is left out; an error when nothing is left."""
        adapter = await platform_for(platform, self.db, self.settings, tenant_id=tenant_id)
        rows: list[SocialChannel] = []
        for channel_id in channel_ids:
            if await self._claimed(tenant_id, platform, channel_id):
                continue
            stats = await adapter.channel_profile(None, channel_id)
            row = await self.db.scalar(
                sa.select(SocialChannel).where(
                    SocialChannel.tenant_id == tenant_id,
                    SocialChannel.platform == platform,
                    SocialChannel.channel_id == channel_id,
                )
            )
            if row is None:
                row = SocialChannel(
                    tenant_id=tenant_id,
                    platform=platform,
                    channel_id=channel_id,
                    url=f"https://www.youtube.com/channel/{channel_id}",
                    ownership_code=new_ownership_code(),
                )
                self.db.add(row)
            rows.append(await self._proven(row, "OAUTH", stats))
        if channel_ids and not rows:
            raise ConflictError(code=ErrorCode.SOCIAL_CHANNEL_CLAIMED)
        return rows

    async def _proven(self, row: SocialChannel, method: str, stats: ChannelStats) -> SocialChannel:
        row.status = ChannelStatus.VERIFIED
        row.verified_level = get_manifest(row.platform).level
        row.ownership_method = method
        row.ownership_verified_at = utc_now()
        apply_stats(row, stats)
        await self.db.flush()
        return row

    async def remove(self, row: SocialChannel) -> None:
        """The channel, its connection when it has one, and everything read from it."""
        from app.social.connections import ConnectionService
        from app.social.leaving import forget_account
        from app.social.models import SocialConnection

        if row.connection_id is not None:
            connection = await self.db.get(SocialConnection, row.connection_id)
            if connection is not None:
                await ConnectionService(self.db, self.settings).revoke(connection)
                return
        await forget_account(
            self.db, tenant_id=row.tenant_id, platform=row.platform, account_id=row.channel_id
        )
