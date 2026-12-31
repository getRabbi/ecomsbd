"""The Workstation's first screen (seller final, D21).

* ``GET /v1/workstation/today``: the order flow of today, who to call first and the cash every
  courier holds, in one call.
* ``GET /v1/workstation/counts``: the two numbers beside the Workstation's menu.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends

from app.api.deps import DbSession, Principal, SettingsDep, require_permission
from app.api.v1.seller_orders import first_products
from app.attribution.models import MarketOrderAttribution
from app.chat_orders.models import NEEDS_INFO, READY_FOR_REVIEW, ChatOrderDraft
from app.core.clock import utc_now
from app.core.config import Settings
from app.creators.models import CreatorProfile
from app.customers.models import Customer
from app.db.tenancy import allow_cross_tenant
from app.market.images import image_urls
from app.money.service import ReceivableService
from app.orders.desk import CALL_DAYS, WAITING, counts_query, desk_clause
from app.orders.models import Order
from app.tenants.roles import Permission

router = APIRouter(prefix="/workstation", tags=["workstation"])

Orders = Annotated[Principal, Depends(require_permission(Permission.ORDER_VIEW))]

#: "Call these buyers first": the rest is one click away, in the list.
CALLS = 5
#: Cash a courier holds this many days or longer is late (as on ``/analytics/home``).
LATE_DAYS = 8


@router.get("/counts", summary="What waits in the Workstation: new orders, orders read from chats")
async def counts(principal: Orders, db: DbSession) -> dict[str, int]:
    tenant = principal.require_tenant()
    orders = (
        sa.select(sa.func.count())
        .select_from(Order)
        .where(
            Order.tenant_id == tenant,
            Order.deleted_at.is_(None),
            desk_clause("new", tenant, utc_now()),
        )
    )
    chats = (
        sa.select(sa.func.count())
        .select_from(ChatOrderDraft)
        .where(
            ChatOrderDraft.tenant_id == tenant,
            ChatOrderDraft.status.in_([READY_FOR_REVIEW, NEEDS_INFO]),
        )
    )
    row = (await db.execute(sa.select(orders.scalar_subquery(), chats.scalar_subquery()))).one()
    return {"orders": int(row[0]), "chats": int(row[1])}


@router.get("/today", summary="The Workstation's first screen")
async def today(principal: Orders, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    tenant, now = principal.require_tenant(), utc_now()
    row = (await db.execute(counts_query(tenant, now))).one()
    return {
        "steps": {
            "new": {"count": row.new, "waiting": row.waiting},
            "pack": {"count": row.pack, "short": row.short},
            "hand": {"count": row.hand},
            "way": {"count": row.way, "stuck": row.stuck},
            "today": {"count": row.today, "cod_paisa": int(row.delivered_paisa)},
        },
        "waiting_hours": int(WAITING.total_seconds() // 3600),
        "call_first": await _call_first(db, settings, tenant, now) if row.new else [],
        # Money is for those who may see it; null says so, an empty list says "nothing".
        "cash": await _cash(db, now) if principal.can(Permission.MONEY_VIEW) else None,
    }


async def _call_first(
    db: DbSession, settings: Settings, tenant: uuid.UUID, now: datetime
) -> list[dict[str, Any]]:
    """New orders of the last days, the one that waits longest first, with what the shop
    knows of the buyer and the creator the order came from."""
    a = MarketOrderAttribution
    with allow_cross_tenant("workstation today: this shop's orders and their creators' names"):
        rows = (
            await db.execute(
                sa.select(
                    Order.id,
                    Order.order_number,
                    Order.created_at,
                    Order.status,
                    Order.channel,
                    Order.customer_id,
                    Order.customer_name,
                    Order.customer_phone_masked,
                    Order.delivery_area,
                    Order.delivery_district,
                    Order.subtotal_paisa,
                    Order.discount_paisa,
                    Order.cod_amount_paisa,
                    Customer.delivered_count,
                    Customer.returned_count,
                    CreatorProfile.display_name,
                    CreatorProfile.handle,
                    CreatorProfile.avatar_key,
                )
                .select_from(Order)
                .outerjoin(
                    Customer,
                    sa.and_(Customer.id == Order.customer_id, Customer.tenant_id == tenant),
                )
                .outerjoin(a, a.active_order_id == Order.id)
                .outerjoin(CreatorProfile, CreatorProfile.tenant_id == a.creator_tenant_id)
                .where(
                    Order.tenant_id == tenant,
                    Order.deleted_at.is_(None),
                    desk_clause("new", tenant, now),
                    Order.created_at >= now - timedelta(days=CALL_DAYS),
                )
                .order_by(Order.created_at, Order.id)
                .limit(CALLS)
            )
        ).all()
    products = await first_products(db, settings, [r.id for r in rows])
    out = []
    for r in rows:
        photo = await image_urls(settings, [r.avatar_key], limit=1) if r.avatar_key else []
        out.append(
            {
                "id": r.id,
                "order_number": r.order_number,
                "created_at": r.created_at,
                "step": "confirm",
                "status": r.status,
                "channel": r.channel,
                "customer_id": r.customer_id,
                "buyer": r.customer_name,
                "phone_masked": r.customer_phone_masked,
                "area": r.delivery_area,
                "district": r.delivery_district,
                **products[r.id],
                "price_paisa": int(r.subtotal_paisa - r.discount_paisa),
                "cod_paisa": int(r.cod_amount_paisa),
                "creator": {
                    "name": r.display_name,
                    "handle": r.handle,
                    "avatar_url": photo[0] if photo else None,
                }
                if r.handle
                else None,
                # The buyer with this shop only: parcels taken and parcels that came back.
                "taken": int(r.delivered_count or 0),
                "came_back": int(r.returned_count or 0),
            }
        )
    return out


async def _cash(db: DbSession, now: datetime) -> list[dict[str, Any]]:
    """What each courier still owes the shop, the biggest sum first."""
    held: dict[str, dict[str, Any]] = {}
    for one in await ReceivableService(db).open_rows():
        owed, days = one.outstanding_paisa, one.age_in_days(as_of=now)
        if owed <= 0 or days is None:
            continue
        line = held.setdefault(
            one.provider,
            {"courier": one.provider, "paisa": 0, "parcels": 0, "late_paisa": 0, "days": 0},
        )
        line["paisa"] += owed
        line["parcels"] += 1
        line["days"] = max(line["days"], days)
        if days >= LATE_DAYS:
            line["late_paisa"] += owed
    return sorted(held.values(), key=lambda line: -int(line["paisa"]))
