"""Pilot prep: a test shop's deals (``tenants.is_test``) stay out of what real people see.

Same rule as Explore (``api/v1/explore.py``): hidden from real creators and from
visitors of the public site, still shown to test workspaces so the walks work.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.tenancy import allow_cross_tenant
from app.market.models import MarketListing, SellerMarketSettings
from app.tenants.models import Tenant, test_tenant_ids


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
