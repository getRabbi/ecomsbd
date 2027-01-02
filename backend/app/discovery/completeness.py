"""Analytics M8: "Matches get better when…" — profile completeness, real fields only.

* A shop's meter is its shop profile (a70001): logo, cover, about, category, links, city.
* A creator's meter is the profile (photo, bio, niches, audience districts, a channel
  link) plus at least 2 posts added to deals.

It counts what is there; it is not a game (no points, no streaks).
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.tenancy import allow_cross_tenant

__all__ = [
    "CREATOR_FIELDS",
    "SHOP_FIELDS",
    "creator_completeness",
    "creator_meter",
    "shop_completeness",
]

SHOP_FIELDS = ("logo", "cover", "about", "category", "links", "city")
CREATOR_FIELDS = ("photo", "bio", "niches", "districts", "channel", "posts")
MIN_POSTS = 2


def _meter(done: dict[str, bool], order: tuple[str, ...]) -> dict[str, Any]:
    return {
        "done": sum(1 for k in order if done[k]),
        "total": len(order),
        "missing": [k for k in order if not done[k]],
    }


async def shop_completeness(
    db: AsyncSession, tenant_id: uuid.UUID
) -> tuple[dict[str, Any], int, bool]:
    """The shop's meter, how many follow it and whether it has a live listing, in one
    round trip."""
    from app.creators.models import MarketFollow
    from app.market.models import ListingStatus, MarketListing, SellerMarketSettings
    from app.tenants.models import Tenant

    with allow_cross_tenant("follows: how many follow you"):
        found = (
            await db.execute(
                sa.select(
                    SellerMarketSettings,
                    sa.select(sa.func.count())
                    .select_from(MarketFollow)
                    .where(MarketFollow.followee_tenant_id == tenant_id)
                    .scalar_subquery(),
                    sa.exists().where(
                        MarketListing.tenant_id == tenant_id,
                        MarketListing.status == ListingStatus.ACTIVE.value,
                    ),
                )
                .select_from(Tenant)
                .outerjoin(SellerMarketSettings, SellerMarketSettings.tenant_id == Tenant.id)
                .where(Tenant.id == tenant_id)
            )
        ).first()
    row, followers, live = found if found else (None, 0, False)
    done = {
        "logo": bool(row and row.logo_key),
        "cover": bool(row and row.cover_key),
        "about": bool(row and (row.about_en or row.about_bn)),
        "category": bool(row and row.shop_category),
        "links": bool(row and (row.facebook_page or row.website)),
        "city": bool(row and row.city),
    }
    return _meter(done, SHOP_FIELDS), int(followers), bool(live)


def creator_meter(profile: Any, channels: int, posts: int) -> dict[str, Any]:
    """What makes better matches of a creator, filled in or not. ``channels``: typed in by
    hand, or connected by signing in."""
    done = {
        "photo": bool(profile and profile.avatar_key),
        "bio": bool(profile and (profile.bio_en or profile.bio_bn)),
        "niches": bool(profile and profile.niches),
        "districts": bool(profile and profile.audience_districts),
        "channel": channels > 0,
        "posts": posts >= MIN_POSTS,
    }
    return _meter(done, CREATOR_FIELDS)


async def creator_completeness(
    db: AsyncSession, tenant_id: uuid.UUID
) -> tuple[dict[str, Any], int]:
    """The creator's meter and how many follow them, in one round trip."""
    from app.creators.models import CreatorChannel, CreatorProfile, MarketFollow
    from app.market.deal_models import MarketContractPost
    from app.social.models import ChannelStatus, SocialChannel
    from app.tenants.models import Tenant

    def counted(model: Any, where: Any) -> Any:
        return sa.select(sa.func.count()).select_from(model).where(where).scalar_subquery()

    with allow_cross_tenant("follows: how many follow you"):
        row = (
            await db.execute(
                sa.select(
                    CreatorProfile,
                    # Typed in by hand, or connected by signing in.
                    counted(CreatorChannel, CreatorChannel.tenant_id == tenant_id)
                    + counted(
                        SocialChannel,
                        sa.and_(
                            SocialChannel.tenant_id == tenant_id,
                            SocialChannel.status == ChannelStatus.VERIFIED,
                        ),
                    ),
                    counted(MarketContractPost, MarketContractPost.creator_tenant_id == tenant_id),
                    counted(MarketFollow, MarketFollow.followee_tenant_id == tenant_id),
                )
                .select_from(Tenant)
                .outerjoin(CreatorProfile, CreatorProfile.tenant_id == Tenant.id)
                .where(Tenant.id == tenant_id)
            )
        ).first()
    profile, channels, posts, followers = row if row else (None, 0, 0, 0)
    return creator_meter(profile, channels, posts), int(followers)
