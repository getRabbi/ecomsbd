"""``GET /v1/market/seller-orders`` (seller final, S2): the shop's orders from creators, one
page at a time, with how many stand at each step. Same permission as the order list."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession, Principal, SettingsDep, require_permission
from app.api.v1.orders import OrderServiceDep, _courier_for_orders, _fulfillment_state
from app.attribution.models import MarketOrderAttribution
from app.common.pagination import Cursor, apply_cursor, decode_cursor, encode_cursor
from app.core.config import Settings
from app.creators.handles import normalize_handle
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.market.analytics import ALL_TIME, commission_per_attribution, window
from app.market.images import image_urls
from app.market.seller_orders import STEPS, creator_orders, step_of
from app.orders.models import Order, OrderItem
from app.products.models import Product
from app.tenants.roles import Permission

router = APIRouter(prefix="/market", tags=["seller-orders"])

Step = Literal["confirm", "ship", "way", "delivered", "returned", "cancelled"]


async def first_products(
    db: DbSession, settings: Settings, ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The first product of each order, its picture, and how many more there are."""
    out: dict[uuid.UUID, dict[str, Any]] = {}
    if ids:
        for order_id, name, quantity, picture in (
            await db.execute(
                sa.select(
                    OrderItem.order_id,
                    OrderItem.product_name,
                    OrderItem.quantity,
                    Product.image_storage_key,
                )
                .outerjoin(Product, Product.id == OrderItem.product_id)
                .where(OrderItem.order_id.in_(ids))
                .order_by(OrderItem.position)
            )
        ).all():
            if order_id in out:
                out[order_id]["more"] += 1
                continue
            photo = await image_urls(settings, [picture], limit=1) if picture else []
            out[order_id] = {
                "product": name,
                "quantity": quantity,
                "more": 0,
                "image_url": photo[0] if photo else None,
            }
    # An order whose lines are gone still has a row.
    nothing = {"product": None, "quantity": 0, "more": 0, "image_url": None}
    return {one: out.get(one, nothing) for one in ids}


@router.get("/seller-orders", summary="Orders from creators, with a count for every step")
async def seller_orders(
    principal: Annotated[Principal, Depends(require_permission(Permission.ORDER_VIEW))],
    db: DbSession,
    settings: SettingsDep,
    orders: OrderServiceDep,
    status: Annotated[Step | None, Query(description="Where the order stands")] = None,
    creator: Annotated[str | None, Query(max_length=40, description="A creator's handle")] = None,
    days: Annotated[
        Literal["7", "30", "90", "all"], Query(alias="range", description="Dhaka days")
    ] = "30",
    q: Annotated[str | None, Query(max_length=80)] = None,
    order: Annotated[uuid.UUID | None, Query(description="Only this one, for a link")] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> dict[str, Any]:
    """``counts`` follow every filter but ``status``, so each tab says what it would show."""
    tenant = principal.require_tenant()
    since = None if days == "all" else window(int(days), datetime.now(UTC)).start
    a, step = MarketOrderAttribution, step_of(tenant)

    def filtered(*columns: Any) -> Any:
        stmt = creator_orders(tenant, *columns, since=since)
        if creator:
            stmt = stmt.where(
                a.creator_tenant_id.in_(
                    sa.select(CreatorProfile.tenant_id).where(
                        CreatorProfile.handle == normalize_handle(creator)
                    )
                )
            )
        if order:
            stmt = stmt.where(Order.id == order)
        if q and q.strip():
            stmt = stmt.where(orders.search_clause(q))
        return stmt

    comm = commission_per_attribution(tenant, since or ALL_TIME, expected=True)
    page = (
        filtered(
            Order.id,
            Order.order_number,
            Order.created_at,
            Order.status,
            Order.customer_id,
            Order.customer_name,
            Order.customer_phone_masked,
            Order.delivery_area,
            Order.delivery_district,
            Order.cod_amount_paisa,
            a.item_revenue_paisa,
            a.creator_tenant_id,
            CreatorProfile.display_name,
            CreatorProfile.handle,
            CreatorProfile.avatar_key,
            comm.c.amount.label("commission"),
            step.label("step"),
        )
        .outerjoin(CreatorProfile, CreatorProfile.tenant_id == a.creator_tenant_id)
        .outerjoin(comm, comm.c.attribution_id == a.id)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(limit + 1)
    )
    if status:
        page = page.where(step == status)
    page = apply_cursor(page, Order, decode_cursor(cursor) if cursor else None)
    base = filtered(step.label("step"), a.item_revenue_paisa.label("sales")).subquery()

    with allow_cross_tenant("seller orders: this shop's orders and their creators' names"):
        rows = (await db.execute(page)).all()
        found = (
            await db.execute(
                sa.select(base.c.step, sa.func.count(), sa.func.sum(base.c.sales)).group_by(
                    base.c.step
                )
            )
        ).all()
        # Everyone who ever brought an order: the filter's choices, once per visit.
        sellers = (
            []
            if cursor
            else (
                await db.execute(
                    creator_orders(tenant, CreatorProfile.handle, CreatorProfile.display_name)
                    .join(CreatorProfile, CreatorProfile.tenant_id == a.creator_tenant_id)
                    .distinct()
                    .order_by(CreatorProfile.display_name)
                    .limit(200)
                )
            ).all()
        )
    counts = {name: {"count": 0, "sales_paisa": 0} for name in STEPS}
    for name, count, sales in found:
        counts[name] = {"count": int(count), "sales_paisa": int(sales or 0)}
    more, rows = len(rows) > limit, rows[:limit]
    ids = [r.id for r in rows]
    products, couriers = await first_products(db, settings, ids), await _courier_for_orders(db, ids)
    # A creator brings many orders: each picture is signed once.
    photos = {
        key: next(iter(await image_urls(settings, [key], limit=1)), None)
        for key in {r.avatar_key for r in rows if r.avatar_key}
    }
    items = []
    for r in rows:
        courier = couriers.get(r.id)
        items.append(
            {
                "id": r.id,
                "order_number": r.order_number,
                "created_at": r.created_at,
                "step": r.step,
                "status": r.status,
                "customer_id": r.customer_id,
                "buyer": r.customer_name,
                "phone_masked": r.customer_phone_masked,
                "area": r.delivery_area,
                "district": r.delivery_district,
                **products[r.id],
                "price_paisa": int(r.item_revenue_paisa),
                "cod_paisa": int(r.cod_amount_paisa),
                "creator": {
                    "name": r.display_name,
                    "handle": r.handle,
                    "avatar_url": photos.get(r.avatar_key),
                },
                # What it will bring while it is on its way; 0 once it came back or was
                # cancelled; null before there is one.
                "commission_paisa": None if r.commission is None else int(r.commission),
                "courier": courier[0] if courier else None,
                "tracking_code": courier[1] if courier else None,
                "parcel": _fulfillment_state(courier[2]) if courier else "NOT_BOOKED",
            }
        )
    return {
        "items": items,
        "next_cursor": (
            encode_cursor(Cursor(created_at=rows[-1].created_at, id=rows[-1].id)) if more else None
        ),
        "counts": counts,
        "total": sum(c["count"] for c in counts.values()),
        "creators": [{"handle": handle, "name": name} for handle, name in sellers],
    }
