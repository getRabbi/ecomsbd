"""The Workstation's day (seller final, D21): where the shop's open orders stand.

One rule per step, as a filter on ``Order``: the counts of the first screen and the list
behind each count (``GET /orders?desk=``) use the same one, so they never disagree."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any, Literal, get_args

import sqlalchemy as sa

from app.consignments.models import Consignment, ConsignmentStatus
from app.core.clock import tenant_now
from app.orders.models import Order, OrderItem, OrderStatus
from app.products.models import Product

__all__ = ["CALL_DAYS", "DESK", "WAITING", "Desk", "counts_query", "desk_clause"]

#: To call, to pack, to hand over, with the courier, with the courier for too long, delivered today.
Desk = Literal["new", "pack", "hand", "way", "stuck", "today"]
DESK: tuple[str, ...] = get_args(Desk)

#: A new order nobody confirmed in this time is "waiting".
WAITING = timedelta(hours=2)
#: No news from the courier for this long: stuck.
STUCK = timedelta(days=4)
#: Who to call first looks this far back: an older draft is not a buyer who waits.
CALL_DAYS = 7

_WAY = [
    str(s)
    for s in (
        ConsignmentStatus.BOOKING,
        ConsignmentStatus.BOOKING_UNKNOWN,
        ConsignmentStatus.BOOKED,
        ConsignmentStatus.PICKED_UP,
        ConsignmentStatus.IN_TRANSIT,
        ConsignmentStatus.OUT_FOR_DELIVERY,
    )
]
_DELIVERED = [str(ConsignmentStatus.DELIVERED), str(ConsignmentStatus.PARTIAL_DELIVERED)]


def _parcel(tenant: uuid.UUID, *where: Any) -> Any:
    return (
        sa.exists()
        .where(Consignment.order_id == Order.id, Consignment.tenant_id == tenant, *where)
        .correlate(Order)
    )


def _midnight(now: datetime) -> datetime:
    return tenant_now(at=now).replace(hour=0, minute=0, second=0, microsecond=0)


def desk_clause(step: str, tenant: uuid.UUID, now: datetime) -> Any:
    """The orders of one step. An order may go to the courier without being confirmed first and
    keep its status then, so its parcel says where it is; a cancelled one has to go out again."""
    here = ~_parcel(tenant, Consignment.status != str(ConsignmentStatus.CANCELLED))
    match step:
        case "new":
            return sa.and_(Order.status == str(OrderStatus.DRAFT), here)
        case "pack":
            return sa.and_(Order.status == str(OrderStatus.CONFIRMED), here)
        case "hand":
            packed = [str(OrderStatus.PACKED), str(OrderStatus.FULFILLMENT_STARTED)]
            return sa.and_(Order.status.in_(packed), here)
        case "way":
            return _parcel(tenant, Consignment.status.in_(_WAY))
        case "stuck":
            moved = sa.func.coalesce(
                Consignment.last_status_at, Consignment.booked_at, Consignment.created_at
            )
            return _parcel(tenant, Consignment.status.in_(_WAY), moved < now - STUCK)
        case "today":
            return _parcel(
                tenant,
                Consignment.status.in_(_DELIVERED),
                Consignment.delivered_at >= _midnight(now),
            )
    raise ValueError(step)


def counts_query(tenant: uuid.UUID, now: datetime) -> Any:
    """Every count of the first screen in one read."""

    def orders(*where: Any) -> Any:
        return (
            sa.select(sa.func.count())
            .select_from(Order)
            .where(Order.tenant_id == tenant, Order.deleted_at.is_(None), *where)
            .scalar_subquery()
        )

    short = (
        sa.exists()
        .where(
            OrderItem.order_id == Order.id,
            Product.id == OrderItem.product_id,
            Product.tenant_id == tenant,
            Product.stock_tracking_enabled.is_(True),
            Product.stock_on_hand < OrderItem.quantity,
        )
        .correlate(Order)
    )
    delivered = sa.select(sa.func.coalesce(sa.func.sum(Consignment.cod_amount_paisa), 0)).where(
        Consignment.tenant_id == tenant,
        Consignment.status.in_(_DELIVERED),
        Consignment.delivered_at >= _midnight(now),
    )
    return sa.select(
        *(orders(desk_clause(step, tenant, now)).label(step) for step in DESK),
        orders(desk_clause("new", tenant, now), Order.created_at < now - WAITING).label("waiting"),
        orders(desk_clause("pack", tenant, now), short).label("short"),
        delivered.scalar_subquery().label("delivered_paisa"),
    )
