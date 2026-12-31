"""What a shop and its creators did together (seller final): the orders of the last 30 days
and the job that is open now. "Working with you" is a running contract, or a job the creator
said yes to that was not cancelled."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.attribution.models import MarketOrderAttribution
from app.core.config import Settings
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hires.models import Hire, HireState
from app.market import analytics as an
from app.market.deal_models import ContractStatus, MarketContract
from app.market.images import image_urls
from app.market.models import MarketListing
from app.products.models import Product

__all__ = [
    "DAYS",
    "OVER",
    "MarketContract",
    "contracts_with",
    "jobs_with",
    "open_job",
    "product_results",
    "results",
]

DAYS = 30
#: The small pictures in a row; the rest is a number.
FACES = 4
#: Nothing more happens on these.
OVER = (
    HireState.SETTLED,
    HireState.DECLINED,
    HireState.EXPIRED,
    HireState.CANCELLED,
    HireState.RESOLVED,
)


def contracts_with(seller: uuid.UUID) -> sa.Select[Any]:
    """The creators with a running contract of this shop."""
    return sa.select(MarketContract.creator_tenant_id).where(
        MarketContract.seller_tenant_id == seller,
        MarketContract.status.in_((ContractStatus.ACTIVE, ContractStatus.PAUSED)),
    )


def jobs_with(seller: uuid.UUID) -> sa.Select[Any]:
    """The creators who took a job of this shop."""
    return sa.select(Hire.creator_tenant_id).where(
        Hire.seller_tenant_id == seller,
        Hire.accepted_at.is_not(None),
        Hire.state != HireState.CANCELLED,
    )


async def results(
    db: AsyncSession, seller: uuid.UUID, creators: Collection[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The orders each of them brought in the last :data:`DAYS` days, as Analytics counts
    them. A creator without one is not in the answer."""
    if not creators:
        return {}
    w = an.window(DAYS)
    who = MarketOrderAttribution.creator_tenant_id
    rows = await an.aggregate(db, seller, w.start, w.end, [who])
    return {
        key[0]: {
            "days": DAYS,
            "orders": t.orders,
            "delivered": t.delivered,
            "returned": t.returned,
            "finished": t.finished,
            "sales_paisa": t.sales_paisa,
            "commission_paisa": t.commission_paisa,
        }
        for key, t in rows
        if key[0] in creators
    }


async def product_results(
    db: AsyncSession, settings: Settings, seller: uuid.UUID, listings: Sequence[MarketListing]
) -> dict[uuid.UUID, dict[str, Any]]:
    """For each product on the market: the orders of the last :data:`DAYS` days as Analytics
    counts them, who sells it now (the faces of the first few), and what is left of it."""
    w = an.window(DAYS)
    key = MarketOrderAttribution.listing_id
    sums = {k[0]: t for k, t in await an.aggregate(db, seller, w.start, w.end, [key])}
    counted = await db.execute(
        sa.select(Product.id, Product.stock_on_hand).where(
            Product.id.in_({row.product_id for row in listings}),
            Product.stock_tracking_enabled.is_(True),
        )
    )
    stock = dict(counted.tuples().all())
    sellers: dict[uuid.UUID, list[Any]] = {}
    with allow_cross_tenant("seller products: the public name and photo of who sells them"):
        for row in await db.execute(
            sa.select(
                MarketContract.listing_id,
                CreatorProfile.display_name,
                CreatorProfile.handle,
                CreatorProfile.avatar_key,
            )
            .join(CreatorProfile, CreatorProfile.tenant_id == MarketContract.creator_tenant_id)
            .where(
                MarketContract.seller_tenant_id == seller,
                MarketContract.status == ContractStatus.ACTIVE,
            )
            .order_by(MarketContract.started_at)
        ):
            sellers.setdefault(row.listing_id, []).append(row)
    out = {}
    for listing in listings:
        total, who = sums.get(listing.id), sellers.get(listing.id, [])
        faces = []
        for one in who[:FACES]:
            photo = await image_urls(settings, [one.avatar_key] if one.avatar_key else [])
            faces.append(
                {
                    "name": one.display_name,
                    "handle": one.handle,
                    "avatar_url": photo[0] if photo else None,
                }
            )
        out[listing.id] = {
            "days": DAYS,
            "orders": total.orders if total else 0,
            "delivered": total.delivered if total else 0,
            "sales_paisa": total.sales_paisa if total else 0,
            "creators": faces,
            "creators_count": len(who),
            "stock": stock.get(listing.product_id),
        }
    return out


async def open_job(
    db: AsyncSession, seller: uuid.UUID, creator: uuid.UUID
) -> dict[str, Any] | None:
    """The newest offer or job between them that is not over."""
    row = (
        await db.execute(
            sa.select(Hire.id, Hire.title, Hire.state, Hire.respond_by)
            .where(
                Hire.seller_tenant_id == seller,
                Hire.creator_tenant_id == creator,
                Hire.state.not_in(OVER),
            )
            .order_by(Hire.created_at.desc())
            .limit(1)
        )
    ).first()
    return dict(row._mapping) if row else None
