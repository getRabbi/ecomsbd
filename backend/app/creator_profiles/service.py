"""Portfolio, rate card, media kit and hire settings (V6 WP-H1.3, spec §3.1, §2.10.3–4).

Every write that changes what a visitor sees queues the creator's public
projection (``market.public_profile.changed``, V5's handler). A package is
checked against its format, and CPM needs the flag, a platform whose manifest
declares verified views and the creator's own proven channel there (spec H3).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from pydantic import ValidationError as PydanticError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode, NotFoundError, ValidationError
from app.creator_profiles.models import MediaKit, PortfolioItem, RateCard, RateCardPackage
from app.creators.models import CreatorProfile
from app.hires.formats import CPM_MODELS, get_formats
from app.hires.terms import AnyTerms, check_format, parse_terms, pricing_models
from app.social.models import ChannelStatus, ConnectionStatus, SocialChannel, SocialConnection
from app.social.port import PLATFORM_CODES, NotOwnVideoError, StatsReading, get_manifest
from app.social.registry import cpm_supported, platform_for

__all__ = ["MAX_PACKAGES", "ProfileService", "cpm_allowed", "validated_terms"]

MAX_PACKAGES = 20
MAX_MANUAL_ITEMS = 50
AVAILABILITY = ("OPEN", "BUSY", "CLOSED")


def validated_terms(fmt_code: str, platform: str | None, raw: dict[str, Any]) -> AnyTerms:
    """Parse terms and check them against the format; 422 with the field's reason."""
    fmt = get_formats().get(fmt_code)
    if fmt is None:
        raise ValidationError("Unknown format", details={"field": "format", "reason": "unknown"})
    try:
        terms = parse_terms(raw)
    except PydanticError as exc:
        first = exc.errors()[0]
        raise ValidationError(
            "These terms are not valid",
            details={"field": ".".join(str(p) for p in first["loc"]), "reason": first["type"]},
        ) from exc
    problems = check_format(fmt, platform, terms)
    if "CPM_NOT_ALLOWED" in problems:
        raise AppError(code=ErrorCode.HIRE_CPM_NOT_ALLOWED, details={"platform": platform})
    if problems:
        raise ValidationError(
            "This price model is not allowed for the format",
            details={"field": "terms", "reason": problems[0]},
        )
    return terms


async def cpm_allowed(db: AsyncSession, creator_tenant_id: uuid.UUID, platform: str | None) -> bool:
    """Spec H3: the flag, declared verified views, and the creator's proven channel."""
    if platform not in PLATFORM_CODES:
        return False
    if not await FeatureFlagService(db).is_enabled(FlagKey.HIRE_CPM_ENABLED):
        return False
    channel = await db.scalar(
        sa.select(SocialChannel)
        .where(
            SocialChannel.tenant_id == creator_tenant_id,
            SocialChannel.platform == platform,
            SocialChannel.status == ChannelStatus.VERIFIED,
        )
        .limit(1)
    )
    if channel is None:
        return False
    live = False
    if channel.connection_id is not None:
        connection = await db.get(SocialConnection, channel.connection_id)
        live = connection is not None and connection.status == ConnectionStatus.LIVE
    return cpm_supported(get_manifest(platform), connection_live=live)


class ProfileService:
    def __init__(self, db: AsyncSession, settings: Settings, tenant_id: uuid.UUID) -> None:
        self.db = db
        self.settings = settings
        self.tenant_id = tenant_id

    async def changed(self) -> None:
        await self.db.flush()
        await enqueue(
            self.db,
            OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED,
            {"kind": "CREATOR", "tenant_id": str(self.tenant_id)},
            tenant_id=self.tenant_id,
        )
        await self.db.flush()

    async def profile(self) -> CreatorProfile:
        row = await self.db.scalar(
            sa.select(CreatorProfile).where(CreatorProfile.tenant_id == self.tenant_id)
        )
        if row is None:
            raise NotFoundError()
        return row

    # -------------------------------------------------- hire settings ---

    async def update_settings(
        self,
        *,
        max_active_hires: int | None = None,
        availability_status: str | None = None,
        available_from: datetime | None = None,
        adult_attested: bool | None = None,
    ) -> CreatorProfile:
        row = await self.profile()
        if max_active_hires is not None:
            row.max_active_hires = max_active_hires
        if availability_status is not None:
            if availability_status == "BUSY" and available_from is None:
                raise ValidationError(
                    "Say until when you are busy",
                    details={"field": "available_from", "reason": "required"},
                )
            if availability_status == "OPEN" and row.availability_status != "OPEN":
                row.open_since = utc_now()
            row.availability_status = availability_status
            row.available_from = available_from if availability_status == "BUSY" else None
        if adult_attested and row.adult_attested_at is None:
            # A timestamp, never a date of birth (§2.10.4). Not undone here.
            row.adult_attested_at = utc_now()
        await self.changed()
        return row

    # ------------------------------------------------------- rate card ---

    async def rate_card(self) -> tuple[RateCard, list[RateCardPackage]]:
        card = await self.db.scalar(sa.select(RateCard).where(RateCard.tenant_id == self.tenant_id))
        if card is None:
            card = RateCard(tenant_id=self.tenant_id, published=False)
            self.db.add(card)
            await self.db.flush()
        packages = (
            await self.db.scalars(
                sa.select(RateCardPackage)
                .where(RateCardPackage.rate_card_id == card.id, RateCardPackage.active)
                .order_by(RateCardPackage.position)
            )
        ).all()
        return card, list(packages)

    async def put_rate_card(
        self,
        *,
        published: bool,
        note_en: str | None,
        note_bn: str | None,
        packages: Sequence[dict[str, Any]],
    ) -> tuple[RateCard, list[RateCardPackage]]:
        """Replace the card. A package keeps its id when it is sent back, so a
        hire's source package stays traceable; dropped ones are deactivated."""
        if published and not packages:
            raise ValidationError(
                "Add a package before publishing",
                details={"field": "packages", "reason": "required"},
            )
        card, current = await self.rate_card()
        by_id = {p.id: p for p in current}
        kept: set[uuid.UUID] = set()
        for position, raw in enumerate(packages):
            terms = validated_terms(raw["format"], raw.get("platform"), raw["terms"])
            if CPM_MODELS & set(pricing_models(terms)) and not await cpm_allowed(
                self.db, self.tenant_id, raw.get("platform")
            ):
                raise AppError(
                    code=ErrorCode.HIRE_CPM_NOT_ALLOWED,
                    details={"platform": raw.get("platform"), "reason": "channel_not_verified"},
                )
            row = by_id.get(raw["id"]) if raw.get("id") else None
            if row is None:
                row = RateCardPackage(tenant_id=self.tenant_id, rate_card_id=card.id)
                self.db.add(row)
            else:
                kept.add(row.id)
            row.position = position
            row.format = raw["format"]
            row.platform = raw.get("platform")
            row.title = raw.get("title")
            row.terms = terms.dump()
            row.delivery_days = raw["delivery_days"]
            row.revisions = raw["revisions"]
            row.extras = dict(raw.get("extras") or {})
            row.active = True
        for row in current:
            if row.id not in kept:
                row.active = False
        card.published = published
        card.note_en, card.note_bn = note_en, note_bn
        card.version = (card.version or 1) + 1
        await self.changed()
        return await self.rate_card()

    # ------------------------------------------------------- media kit ---

    async def media_kit(self) -> MediaKit:
        row = await self.db.scalar(sa.select(MediaKit).where(MediaKit.tenant_id == self.tenant_id))
        if row is None:
            row = MediaKit(tenant_id=self.tenant_id, published=False, brands=[], style_tags=[])
            self.db.add(row)
            await self.db.flush()
        return row

    async def put_media_kit(self, values: dict[str, Any]) -> MediaKit:
        row = await self.media_kit()
        for key, value in values.items():
            setattr(row, key, value)
        await self.changed()
        return row

    # ------------------------------------------------------- portfolio ---

    async def portfolio(self) -> list[PortfolioItem]:
        rows = await self.db.scalars(
            sa.select(PortfolioItem)
            # A paid post is followed for its hire; the creator has not put it here.
            .where(PortfolioItem.tenant_id == self.tenant_id, PortfolioItem.source != "HIRE")
            .order_by(
                PortfolioItem.featured.desc(),
                sa.func.coalesce(PortfolioItem.published_at, PortfolioItem.created_at).desc(),
            )
            .limit(200)
        )
        return list(rows.all())

    async def add_link(self, platform: str, url: str) -> PortfolioItem:
        """A pasted link. YouTube resolves through the public API; the video must
        belong to one of the creator's proven channels, so nobody shows others' work."""
        count = await self.db.scalar(
            sa.select(sa.func.count())
            .select_from(PortfolioItem)
            .where(PortfolioItem.tenant_id == self.tenant_id, PortfolioItem.source == "MANUAL")
        )
        if int(count or 0) >= MAX_MANUAL_ITEMS:
            raise ValidationError(
                "Remove a link first", details={"field": "url", "reason": "limit"}
            )
        connection = await self._connection(platform)
        adapter = await platform_for(
            platform, self.db, self.settings, connection=connection, tenant_id=self.tenant_id
        )
        ref = await adapter.resolve(url)
        channel = await self.db.scalar(
            sa.select(SocialChannel).where(
                SocialChannel.tenant_id == self.tenant_id,
                SocialChannel.platform == platform,
                SocialChannel.channel_id == (ref.channel_id or ""),
                SocialChannel.status == ChannelStatus.VERIFIED,
            )
        )
        if ref.kind == "channel" or channel is None:
            if platform == "tiktok":
                raise NotOwnVideoError("not a video of a connected TikTok account")
            raise AppError(
                code=ErrorCode.SOCIAL_OWNERSHIP_UNPROVEN, details={"reason": "not_your_channel"}
            )
        row = await self.db.scalar(
            sa.select(PortfolioItem).where(
                PortfolioItem.tenant_id == self.tenant_id,
                PortfolioItem.platform == platform,
                PortfolioItem.content_id == ref.content_id,
            )
        )
        if row is None:
            row = PortfolioItem(
                tenant_id=self.tenant_id,
                platform=platform,
                content_id=ref.content_id,
                kind=ref.kind,
                url=ref.url[:300],
                source="MANUAL",
            )
            self.db.add(row)
        row.channel_row_id = channel.id
        row.hidden = False
        readings = await adapter.read_stats([ref], purpose="portfolio")
        if platform == "tiktok":
            from app.metrics.snapshots import level_of
            from app.metrics.tracking import follow, store_readings

            now = utc_now()
            row.source = "MANUAL"
            await self.db.flush()
            await store_readings(
                self.db, [row], readings, level=level_of(adapter), now=now, settings=self.settings
            )
            await follow(self.db, [row], now, self.settings)
        elif readings:
            apply_reading(row, readings[0], get_manifest(platform).level)
            apply_media(row, readings[0])
        await self.changed()
        return row

    async def remove_item(self, item_id: uuid.UUID) -> None:
        """Take a TikTok video out of the portfolio, with its readings. A paid post stays
        followed for its hire, out of sight. Other platforms' items are synced every night,
        so they are hidden instead (:meth:`update_item`)."""
        row = await self.item(item_id)
        if row.platform != "tiktok":
            raise ValidationError(
                "Hide this video instead: it is read from your channel every night",
                details={"field": "item_id", "reason": "synced"},
                message_bn="ভিডিওটি লুকিয়ে রাখুন: এটি প্রতি রাতে আপনার চ্যানেল থেকে আসে",
            )
        if row.hire_id is not None:
            row.source, row.hidden, row.featured = "HIRE", True, False
        else:
            from app.metrics.models import VideoReading

            await self.db.execute(
                sa.delete(VideoReading)
                .where(VideoReading.tenant_id == self.tenant_id, VideoReading.item_id == row.id)
                .execution_options(synchronize_session=False)
            )
            await self.db.delete(row)
        await self.changed()

    async def _connection(self, platform: str) -> Any:
        # TikTok opens every account of the creator by itself (:mod:`app.social.tiktok`).
        if not get_manifest(platform).needs_connection or platform == "tiktok":
            return None
        from app.social.connections import ConnectionService

        row = await self.db.scalar(
            sa.select(SocialConnection)
            .where(
                SocialConnection.tenant_id == self.tenant_id,
                SocialConnection.platform == platform,
                SocialConnection.status == ConnectionStatus.LIVE,
            )
            .limit(1)
        )
        return ConnectionService(self.db, self.settings).connection(row) if row else None

    async def item(self, item_id: uuid.UUID) -> PortfolioItem:
        row = await self.db.scalar(
            sa.select(PortfolioItem).where(
                PortfolioItem.id == item_id, PortfolioItem.tenant_id == self.tenant_id
            )
        )
        if row is None:
            raise NotFoundError()
        return row

    async def update_item(
        self, item_id: uuid.UUID, *, hidden: bool | None, featured: bool | None
    ) -> PortfolioItem:
        row = await self.item(item_id)
        if hidden is not None:
            row.hidden = hidden
        if featured is not None:
            row.featured = featured
        await self.changed()
        return row


def apply_reading(row: PortfolioItem, reading: Any, level: str) -> None:
    row.available = reading.available
    row.stats_read_at = reading.read_at
    if not reading.available:
        return
    row.views, row.likes, row.comments = reading.views, reading.likes, reading.comments
    row.source_level = level if reading.views is not None else "L0"
    row.title = (reading.title or row.title or "")[:200] or None
    row.published_at = reading.published_at or row.published_at
    _day7(row, reading.read_at)


def apply_media(row: PortfolioItem, reading: StatsReading) -> None:
    """The post's picture and length. The picture is the platform's own link: it is renewed
    with each reading and never copied."""
    if reading.cover_url is not None:
        row.cover_url, row.cover_read_at = reading.cover_url, reading.read_at
    if reading.duration_seconds is not None:
        row.duration_seconds = reading.duration_seconds


#: A reading this long after publishing stands for "views at day 7" (spec §4.1).
DAY7_FROM = timedelta(days=7)
DAY7_UNTIL = timedelta(days=14)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _day7(row: PortfolioItem, read_at: datetime | None) -> None:
    """Keep the first verified reading taken 7–14 days after publishing (H5)."""
    if row.views_d7 is not None or row.views is None or read_at is None:
        return
    if row.source_level not in ("L1", "L2") or row.published_at is None:
        return
    age = _aware(read_at) - _aware(row.published_at)
    if DAY7_FROM <= age <= DAY7_UNTIL:
        row.views_d7, row.views_d7_at = row.views, read_at
