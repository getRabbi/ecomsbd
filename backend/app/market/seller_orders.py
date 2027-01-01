"""Orders that came with a creator, for the shop (seller final, D20).

One rule for where an order stands (:func:`step_of`), in SQL: the page, its counts and
"Send 4 parcels" on Home can never disagree. The same steps as the web's ``orderStep``."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa

from app.attribution.models import MarketOrderAttribution
from app.consignments.models import Consignment, ConsignmentStatus
from app.market.analytics import DELIVERED, LOST, RETURNED
from app.orders.models import Order, OrderStatus

__all__ = ["STEPS", "creator_orders", "step_of"]

#: Call the buyer, send the parcel, with the courier, delivered, came back, cancelled.
STEPS = ("confirm", "ship", "way", "delivered", "returned", "cancelled")
_ON_THE_WAY = (
    ConsignmentStatus.BOOKING,
    ConsignmentStatus.BOOKING_UNKNOWN,
    ConsignmentStatus.BOOKED,
    ConsignmentStatus.PICKED_UP,
    ConsignmentStatus.IN_TRANSIT,
    ConsignmentStatus.OUT_FOR_DELIVERY,
)


def step_of(seller: uuid.UUID) -> Any:
    """Where one ``Order`` stands. The newest parcel decides, as in the order list; a
    cancelled parcel is history: the order can go out again."""
    parcel = (
        sa.select(Consignment.status)
        .where(Consignment.order_id == Order.id, Consignment.tenant_id == seller)
        .order_by(Consignment.created_at.desc())
        .limit(1)
        .correlate(Order)
        .scalar_subquery()
    )
    return sa.case(
        (parcel.in_(DELIVERED), "delivered"),
        (parcel.in_(RETURNED + LOST), "returned"),
        (parcel.in_([str(s) for s in _ON_THE_WAY]), "way"),
        (Order.status == str(OrderStatus.CANCELLED), "cancelled"),
        (Order.status == str(OrderStatus.DRAFT), "confirm"),
        else_="ship",
    )


def creator_orders(seller: uuid.UUID, *columns: Any, since: datetime | None = None) -> Any:
    """``SELECT columns`` over the shop's live orders that count for a creator."""
    stmt = (
        sa.select(*columns)
        .select_from(Order)
        .join(MarketOrderAttribution, MarketOrderAttribution.active_order_id == Order.id)
        .where(Order.tenant_id == seller, Order.deleted_at.is_(None))
    )
    return stmt.where(Order.created_at >= since) if since is not None else stmt
