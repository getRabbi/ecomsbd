"""Pilot prep: a test shop's deals (``tenants.is_test``) stay out of what real people see.

Same rule as Explore (``api/v1/explore.py``): hidden from real creators and from
visitors of the public site, still shown to test workspaces so the walks work.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.tenancy import allow_cross_tenant
from app.market.models import MarketListing, MarketPublicCreator, SellerMarketSettings
from app.tenants.models import Tenant, test_tenant_ids


def shown_to_shops() -> sa.ColumnElement[bool]:
    """Seller final, D7: whom a shop meets in a list or a search. A creator without a photo
    or a channel is not there yet; one without the blue tick has no public row at all.
    A page opened by its link and a creator the shop already works with stay as they are."""
    row = MarketPublicCreator

    def filled(column: Any) -> sa.ColumnElement[bool]:
        # JSON as text: the same words on PostgreSQL and SQLite.
        return sa.func.coalesce(sa.cast(column, sa.Text), "[]").not_in(["[]", "null", ""])

    return sa.and_(
        row.avatar_key.is_not(None), sa.or_(filled(row.links), filled(row.channel_stats))
    )


def profile_shown() -> sa.ColumnElement[bool]:
    """:func:`shown_to_shops` for a read of ``CreatorProfile`` itself. The blue tick is the
    workspace's (``Tenant.network_status``): the caller asks for it."""
    from app.creators.models import CreatorChannel, CreatorProfile
    from app.social.models import SocialChannel

    return sa.and_(
        CreatorProfile.avatar_key.is_not(None),
        sa.or_(
            sa.exists().where(CreatorChannel.tenant_id == CreatorProfile.tenant_id),
            sa.exists().where(SocialChannel.tenant_id == CreatorProfile.tenant_id),
        ),
    )


async def hidden_listing_ids(db: AsyncSession, viewer: uuid.UUID | None) -> set[uuid.UUID]:
    """Listing ids ``viewer`` must not see: test shops' deals, unless ``viewer`` is a
    test workspace. ``None`` is a visitor (the public site), who never sees them."""
    if viewer is not None and await db.scalar(sa.select(Tenant.is_test).where(Tenant.id == viewer)):
        return set()
    with allow_cross_tenant("market: test shops' deals stay out of real users' lists"):
        return set(
            await db.scalars(
                sa.select(MarketListing.id).where(MarketListing.tenant_id.in_(test_tenant_ids()))
            )
        )


async def test_creator_ids(db: AsyncSession) -> set[uuid.UUID]:
    """Profile ids of test creators. No public page or public API answers for them (E5)."""
    from app.creators.models import CreatorProfile

    with allow_cross_tenant("market: test creators stay out of real users' lists"):
        return set(
            await db.scalars(
                sa.select(CreatorProfile.id).where(CreatorProfile.tenant_id.in_(test_tenant_ids()))
            )
        )


async def test_seller_ids(db: AsyncSession) -> set[uuid.UUID]:
    """Ids of test shops' public pages (a page's id is its market settings row's)."""
    with allow_cross_tenant("market: test shops' public pages stay closed"):
        return set(
            await db.scalars(
                sa.select(SellerMarketSettings.id).where(
                    SellerMarketSettings.tenant_id.in_(test_tenant_ids())
                )
            )
        )
