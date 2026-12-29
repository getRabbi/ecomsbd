"""The V6 part of a creator's public projection (spec §3.1, M3, invariant 7).

Written only by ``market.projections.sync_creator`` into ``market_public_creators``, for
every approved creator; the public pages show it only while hiring is on (:func:`hires_on`):
whitelisted keys, each number with its source label. No tenant id, token,
ownership code, payout detail or customer data; unpublished choices stay out.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.creator_profiles.models import MediaKit, PortfolioItem, RateCard, RateCardPackage
from app.creator_profiles.stats import Reading, engagement_bps, median_views, price_from_paisa
from app.creators.models import CreatorChannel, CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hires.reviews import hire_record
from app.hires.terms import FlatTerms, parse_terms
from app.market.models import MarketPublicCreator
from app.social.models import ChannelStatus, SocialChannel
from app.social.port import SANDBOX_LEVEL

__all__ = [
    "PUBLIC_VIDEO_LIMIT",
    "channel_card",
    "channel_projection",
    "channel_view",
    "hires_on",
    "lowest_prices",
    "package_view",
]

PUBLIC_VIDEO_LIMIT = 24


def _declared_code(platform: str) -> str:
    return platform.lower()


async def _channel_stats(
    db: AsyncSession, tenant_id: uuid.UUID, items: list[PortfolioItem]
) -> list[dict[str, Any]]:
    channels = (
        await db.scalars(
            sa.select(SocialChannel)
            .where(
                SocialChannel.tenant_id == tenant_id,
                SocialChannel.status == ChannelStatus.VERIFIED,
                SocialChannel.verified_level != SANDBOX_LEVEL,
            )
            .order_by(SocialChannel.created_at)
        )
    ).all()
    out: list[dict[str, Any]] = []
    for channel in channels:
        readings = [
            Reading(i.views, i.likes, i.comments, i.source_level, i.published_at)
            for i in items
            if i.channel_row_id == channel.id and i.available
        ]
        out.append(
            {
                "platform": channel.platform,
                "title": channel.title,
                "handle": channel.handle,
                "url": channel.url,
                "followers": channel.followers,
                "source": channel.verified_level,
                "median_views": median_views(readings),
                "engagement_bps": engagement_bps(readings),
                "read_at": channel.stats_read_at.isoformat() if channel.stats_read_at else None,
            }
        )
    proven = {c["platform"] for c in out}
    declared = (
        await db.scalars(
            sa.select(CreatorChannel)
            .where(CreatorChannel.tenant_id == tenant_id)
            .order_by(CreatorChannel.created_at)
        )
    ).all()
    for row in declared:
        code = _declared_code(str(row.platform))
        if code in proven:
            continue
        out.append(
            {
                "platform": code,
                "title": None,
                "handle": None,
                "url": row.url,
                "followers": row.followers_verified or row.followers_declared,
                # Support verified the count by hand; still never an API reading.
                "source": "SUPPORT" if row.followers_verified else "L0",
                "median_views": None,
                "engagement_bps": None,
                "read_at": None,
            }
        )
    return out


def _video(item: PortfolioItem) -> dict[str, Any]:
    return {
        "platform": item.platform,
        "content_id": item.content_id,
        "kind": item.kind,
        "url": item.url,
        "title": item.title,
        "published_at": item.published_at.isoformat() if item.published_at else None,
        "views": item.views if item.source_level in ("L1", "L2") else None,
        "source": item.source_level,
        "featured": item.featured,
        "sponsored": item.sponsored,
    }


def package_view(row: RateCardPackage) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "format": row.format,
        "platform": row.platform,
        "title": row.title,
        "terms": row.terms,
        "delivery_days": row.delivery_days,
        "revisions": row.revisions,
        "extras": row.extras or {},
    }


def lowest_prices(packages: Iterable[dict[str, Any]]) -> dict[str, int]:
    """``{format: the cheapest flat price}`` of a published rate card's packages."""
    out: dict[str, int] = {}
    for package in packages:
        terms = parse_terms(package["terms"])
        if isinstance(terms, FlatTerms):
            fmt = str(package["format"])
            out[fmt] = min(terms.price_paisa, out.get(fmt, terms.price_paisa))
    return out


async def channel_projection(db: AsyncSession, profile: CreatorProfile) -> dict[str, Any]:
    """The V6 columns of ``market_public_creators`` for one creator."""
    tenant_id = profile.tenant_id
    # A platform's Sandbox is for testing: its account and videos are never published.
    testing = sa.select(SocialChannel.id).where(
        SocialChannel.tenant_id == tenant_id, SocialChannel.verified_level == SANDBOX_LEVEL
    )
    items = list(
        (
            await db.scalars(
                sa.select(PortfolioItem)
                .where(
                    PortfolioItem.tenant_id == tenant_id,
                    PortfolioItem.hidden.is_(False),
                    PortfolioItem.available,
                    PortfolioItem.source_level != SANDBOX_LEVEL,
                    sa.or_(
                        PortfolioItem.channel_row_id.is_(None),
                        PortfolioItem.channel_row_id.not_in(testing),
                    ),
                )
                .order_by(
                    PortfolioItem.featured.desc(),
                    sa.func.coalesce(PortfolioItem.published_at, PortfolioItem.created_at).desc(),
                )
                .limit(100)
            )
        ).all()
    )
    card = await db.scalar(
        sa.select(RateCard).where(RateCard.tenant_id == tenant_id, RateCard.published)
    )
    packages: list[RateCardPackage] = []
    if card is not None:
        packages = list(
            (
                await db.scalars(
                    sa.select(RateCardPackage)
                    .where(RateCardPackage.rate_card_id == card.id, RateCardPackage.active)
                    .order_by(RateCardPackage.position)
                )
            ).all()
        )
    prices = [t.price_paisa for p in packages if isinstance(t := parse_terms(p.terms), FlatTerms)]
    kit = await db.scalar(
        sa.select(MediaKit).where(MediaKit.tenant_id == tenant_id, MediaKit.published)
    )
    return {
        "channel_stats": await _channel_stats(db, tenant_id, items),
        "videos": [_video(i) for i in items[:PUBLIC_VIDEO_LIMIT]],
        "rate_card": (
            {
                "note_en": card.note_en,
                "note_bn": card.note_bn,
                "packages": [package_view(p) for p in packages],
            }
            if card is not None and packages
            else None
        ),
        "rate_from_paisa": price_from_paisa(prices),
        "availability": {
            "status": profile.availability_status,
            "until": profile.available_from.isoformat() if profile.available_from else None,
        },
        "about": (
            {
                "headline_en": kit.headline_en,
                "headline_bn": kit.headline_bn,
                "brands": list(kit.brands or []) if kit.show_brands else [],
                "style_tags": list(kit.style_tags or []),
                "districts": list(profile.audience_districts or []),
                "languages": list(profile.languages or []),
            }
            if kit is not None
            else None
        ),
        "hire_record": await hire_record(db, tenant_id),
    }


async def hires_on(db: AsyncSession, profile_id: uuid.UUID) -> bool:
    """The kill switch acts at once: the projection may predate the flag change."""
    with allow_cross_tenant("public channel profile: is hiring on for this creator"):
        tenant_id = await db.scalar(
            sa.select(CreatorProfile.tenant_id).where(CreatorProfile.id == profile_id)
        )
    return tenant_id is not None and await FeatureFlagService(db).is_enabled(
        FlagKey.HIRE_ENABLED, tenant_id=tenant_id
    )


def channel_card(row: MarketPublicCreator) -> dict[str, Any]:
    return {
        "stats": list(row.channel_stats or []),
        "videos": [v for v in row.videos or [] if v.get("featured")][:6],
        "video_count": len(row.videos or []),
        "rate_card": row.rate_card,
        "rate_from_paisa": row.rate_from_paisa,
        "availability": row.availability,
        "about": row.about,
        "media_kit": row.about is not None,
        "hire_record": row.hire_record,
        "badges": list(row.badges or []),
    }


async def channel_view(db: AsyncSession, row: MarketPublicCreator) -> dict[str, Any] | None:
    return channel_card(row) if await hires_on(db, row.id) else None


#: Channel numbers a creator may keep off public pages (WP "Two personas", B4).
PUBLIC_STATS: tuple[str, ...] = ("followers", "median_views")


async def hidden_stats(db: AsyncSession, profile_ids: list[uuid.UUID]) -> dict[uuid.UUID, set[str]]:
    """Per creator profile, the numbers its creator chose to keep off public pages
    (``Tenant.settings["public_stats"]``; everything is shown until they choose)."""
    from app.tenants.models import Tenant

    if not profile_ids:
        return {}
    with allow_cross_tenant("public stats: each creator's own choice"):
        rows = (
            await db.execute(
                sa.select(CreatorProfile.id, Tenant.settings)
                .join(Tenant, Tenant.id == CreatorProfile.tenant_id)
                .where(CreatorProfile.id.in_(profile_ids))
            )
        ).all()
    out: dict[uuid.UUID, set[str]] = {}
    for profile_id, prefs in rows:
        chosen = dict((prefs or {}).get("public_stats") or {})
        out[profile_id] = {key for key in PUBLIC_STATS if chosen.get(key) is False}
    return out


def strip_stats(stats: list[dict[str, Any]], hidden: set[str]) -> list[dict[str, Any]]:
    if not hidden:
        return list(stats)
    return [{k: v for k, v in s.items() if k not in hidden} for s in stats]


async def public_channel_view(db: AsyncSession, row: MarketPublicCreator) -> dict[str, Any] | None:
    """The channel card for anyone (no session): the rate card's packages and the
    availability are for signed-in shops only, the "from" price stays; numbers the
    creator hid are left out."""
    card = await channel_view(db, row)
    if card is None:
        return None
    hidden = (await hidden_stats(db, [row.id])).get(row.id, set())
    card["stats"] = strip_stats(card["stats"], hidden)
    card["rate_card"] = None
    card["availability"] = None
    card["signed_in_only"] = ["rate_card", "availability"]
    return card
