"""A hire's own link, code and orders (V6 spec §2.10.2).

Every hire gets a V5 tracking link and promo code when it starts, so clicks and
orders show whatever its pricing model. A hire with a CPA part shares the code of
its V5 contract: V5 attribution and commission count those orders. Without one the
code and the link earn no commission; the order is written to ``hire_orders``. An
order counts for one creator only: V5 attribution is asked first.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.hires.models import STARTED, Hire, HireOrder
from app.market.deal_models import MarketPromoCode, MarketTrackingLink
from app.market.links import issue_link, issue_promo
from app.orders.models import Order, OrderItem, OrderStatus

__all__ = ["disable", "hire_codes", "open_tracking", "record_order"]


async def open_tracking(db: AsyncSession, hire: Hire, handle: str | None) -> None:
    """The link and the code, once. ``hire.v5_contract_id`` is set before (CPA)."""
    if hire.link_id is None:
        link = await issue_link(
            db,
            seller_tenant_id=hire.seller_tenant_id,
            creator_tenant_id=hire.creator_tenant_id,
            contract_id=hire.v5_contract_id,
            hire_id=hire.id,
        )
        hire.link_id = link.id
    if hire.promo_id is None and hire.v5_contract_id is not None:
        # One code per V5 contract: the hire shows it, V5 counts it.
        hire.promo_id = await db.scalar(
            sa.select(MarketPromoCode.id).where(MarketPromoCode.contract_id == hire.v5_contract_id)
        )
    if hire.promo_id is None:
        promo = await issue_promo(
            db,
            seller_tenant_id=hire.seller_tenant_id,
            creator_tenant_id=hire.creator_tenant_id,
            handle=handle,
            contract_id=hire.v5_contract_id,
            hire_id=hire.id,
        )
        hire.promo_id = promo.id
    await db.flush()


async def disable(db: AsyncSession, hire: Hire) -> None:
    """The hire ended early: its link stops, and its code unless a contract uses it."""
    now = utc_now()
    link = await db.get(MarketTrackingLink, hire.link_id) if hire.link_id else None
    if link is not None:
        link.disabled_at = link.disabled_at or now
    promo = await db.get(MarketPromoCode, hire.promo_id) if hire.promo_id else None
    if promo is not None and promo.contract_id is None:
        promo.disabled_at = promo.disabled_at or now
    await db.flush()


async def hire_codes(db: AsyncSession, seller_tenant_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """This shop's live hire codes without a V5 contract → hire id."""
    rows = await db.execute(
        sa.select(MarketPromoCode.code, Hire.id)
        .join(Hire, Hire.id == MarketPromoCode.hire_id)
        .where(
            MarketPromoCode.seller_tenant_id == seller_tenant_id,
            MarketPromoCode.contract_id.is_(None),
            MarketPromoCode.disabled_at.is_(None),
            Hire.state.in_(STARTED),
        )
    )
    return dict(rows.tuples().all())


async def _hire_of_link(
    db: AsyncSession, seller_tenant_id: uuid.UUID, code: str, clicked_at: datetime, window: int
) -> uuid.UUID | None:
    if clicked_at < utc_now() - timedelta(days=window):
        return None
    found: uuid.UUID | None = await db.scalar(
        sa.select(Hire.id)
        .join(MarketTrackingLink, MarketTrackingLink.hire_id == Hire.id)
        .where(
            MarketTrackingLink.code == code.upper(),
            MarketTrackingLink.seller_tenant_id == seller_tenant_id,
            MarketTrackingLink.contract_id.is_(None),
            MarketTrackingLink.disabled_at.is_(None),
            Hire.state.in_(STARTED),
        )
    )
    return found


async def record_order(
    db: AsyncSession,
    settings: Settings,
    order: Order,
    *,
    codes: list[str],
    link: tuple[str, datetime] | None = None,
) -> HireOrder | None:
    """The hire this order came through: a typed or written code first, then the link
    it was clicked on within the V5 window. Called only when V5 attributed nothing."""
    if order.channel == "SEEDING" or order.status == OrderStatus.CANCELLED:
        return None
    hire_id: uuid.UUID | None = None
    method = "CODE"
    if codes:
        known = await hire_codes(db, order.tenant_id)
        hire_id = next((known[c] for c in codes if c in known), None)
    if hire_id is None and link is not None:
        method = "LINK"
        hire_id = await _hire_of_link(
            db, order.tenant_id, link[0], link[1], settings.market_attribution_window_days
        )
    if hire_id is None:
        return None
    existing: HireOrder | None = await db.scalar(
        sa.select(HireOrder).where(HireOrder.order_id == order.id)
    )
    if existing is not None:
        return existing
    hire = await db.get(Hire, hire_id)
    if hire is None:  # pragma: no cover - just read
        return None
    items = (await db.scalars(sa.select(OrderItem).where(OrderItem.order_id == order.id))).all()
    row = HireOrder(
        seller_tenant_id=hire.seller_tenant_id,
        creator_tenant_id=hire.creator_tenant_id,
        hire_id=hire.id,
        order_id=order.id,
        method=method,
        order_number=order.order_number,
        order_created_at=order.created_at or utc_now(),
        item_revenue_paisa=sum(
            max(0, i.unit_price_paisa * i.quantity - i.discount_paisa) for i in items
        ),
    )
    db.add(row)
    await db.flush()
    return row
