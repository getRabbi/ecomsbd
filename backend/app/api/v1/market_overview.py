"""Network-first P4: "How creators are doing for you" on Seller Home, in one read.

``GET /v1/market/seller/overview?days=7|30``: orders that came with a creator, how
many were delivered, the delivery rate, commission still to pay, the same numbers for
the previous period (for the change), a series per day (7 days) or per week (30 days),
in Dhaka days with the Analytics A2 definitions (delivery rate = delivered / finished),
the best creator of the period and the top 4 of the team by commission. Read only;
real rows only (attributions and commissions the seller is a party to).

``GET /v1/market/seller/counts``: the numbers of Home's "Needs you today", its setup
checklist and "What creators did for you", in one statement.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Annotated

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.deps import DbSession, Principal
from app.api.v1.market import market_access
from app.attribution.models import MarketOrderAttribution
from app.chat_orders.models import NEEDS_INFO, READY_FOR_REVIEW, ChatOrderDraft
from app.commissions.models import CommissionState, MarketCommission
from app.consignments.models import Consignment, ConsignmentStatus
from app.core.errors import ValidationError
from app.couriers.models import CourierAccount
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hires.models import Hire
from app.market import analytics as an
from app.market.deal_models import (
    ApplicationState,
    ContractStatus,
    InviteState,
    MarketApplication,
    MarketContract,
    MarketInvite,
    MarketThread,
)
from app.market.models import MarketListing
from app.orders.models import Order, OrderStatus
from app.tenants.roles import Permission

seller_router = APIRouter(prefix="/market/seller", tags=["market-overview"])

Viewer = Annotated[Principal, Depends(market_access(Permission.MARKET_VIEW))]

#: Commission the shop still owes: earned and on its way to a statement, not yet settled.
TO_PAY = {
    CommissionState.EARNED,
    CommissionState.RELEASABLE,
    CommissionState.RELEASED,
    CommissionState.STATEMENTED,
}


class Period(BaseModel):
    orders: int
    delivered: int
    delivery_rate_bps: int | None
    commission_paisa: int


class Point(BaseModel):
    start: str
    orders: int
    delivered: int


class TeamMember(BaseModel):
    creator_tenant_id: uuid.UUID
    name: str
    handle: str | None
    orders: int
    delivered: int
    earned_paisa: int


class Overview(BaseModel):
    days: int
    current: Period
    previous: Period
    to_pay_paisa: int
    series: list[Point]
    best: TeamMember | None
    team: list[TeamMember]
    team_size: int


def _period(t: an.Totals) -> Period:
    return Period(
        orders=t.orders,
        delivered=t.delivered,
        delivery_rate_bps=t.rate,
        commission_paisa=t.commission_paisa,
    )


@seller_router.get("/overview", response_model=Overview, summary="How creators are doing for you")
async def seller_overview(
    principal: Viewer,
    db: DbSession,
    days: Annotated[int, Query(description="7 or 30")] = 7,
) -> Overview:
    """Counted with the Analytics A2 definitions (:mod:`app.market.analytics`): Dhaka days,
    delivery rate = delivered / finished, commission on delivered orders by order date."""
    if days not in (7, 30):
        raise ValidationError("days is 7 or 30", details={"field": "days"})
    tenant = principal.require_tenant()
    w = an.window(days, datetime.now(UTC))
    # Both periods by creator and Dhaka day in one round trip; the rest is sums of it.
    day = an.dhaka_day(MarketOrderAttribution.order_created_at, an.dialect_of(db))
    rows = await an.aggregate(
        db, tenant, w.prev_start, w.end, [day, MarketOrderAttribution.creator_tenant_id]
    )
    first = an.dhaka_day_number(w.start)
    current, previous = an.Totals(), an.Totals()
    by_creator: dict[uuid.UUID, an.Totals] = defaultdict(an.Totals)
    by_day: dict[int, an.Totals] = defaultdict(an.Totals)
    for (day_number, creator), t in rows:
        if int(day_number) < first:
            previous.add(t)
            continue
        current.add(t)
        by_creator[creator].add(t)
        by_day[int(day_number)].add(t)

    owed = MarketCommission.commission_paisa + MarketCommission.bonus_paisa
    to_pay = int(
        await db.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(owed), 0)).where(
                MarketCommission.seller_tenant_id == tenant,
                MarketCommission.state.in_([str(s) for s in TO_PAY]),
            )
        )
        or 0
    )

    # A day per point for 7 days, a week per point for 30 (5 points, the last one short).
    last = an.dhaka_day_number(w.end - timedelta(seconds=1))
    step = 1 if days == 7 else 7
    series: list[Point] = []
    for edge in range(first, last + 1, step):
        t = an.Totals()
        for d in range(edge, min(edge + step, last + 1)):
            if d in by_day:
                t.add(by_day[d])
        series.append(
            Point(
                start=an.day_from_number(edge).isoformat(), orders=t.orders, delivered=t.delivered
            )
        )

    ranked = sorted(
        by_creator.items(),
        key=lambda kv: (kv[1].commission_paisa, kv[1].delivered, kv[1].orders),
        reverse=True,
    )
    names: dict[uuid.UUID, tuple[str, str | None]] = {}
    if ranked:
        with allow_cross_tenant("seller overview: creator names"):
            for tid, name, handle in (
                await db.execute(
                    sa.select(
                        CreatorProfile.tenant_id, CreatorProfile.display_name, CreatorProfile.handle
                    ).where(CreatorProfile.tenant_id.in_([tid for tid, _ in ranked]))
                )
            ).all():
                names[tid] = (name or handle or "", handle)
    team = [
        TeamMember(
            creator_tenant_id=tid,
            name=names.get(tid, ("", None))[0],
            handle=names.get(tid, ("", None))[1],
            orders=t.orders,
            delivered=t.delivered,
            earned_paisa=t.commission_paisa,
        )
        for tid, t in ranked
    ]
    return Overview(
        days=days,
        current=_period(current),
        previous=_period(previous),
        to_pay_paisa=to_pay,
        series=series,
        best=team[0] if team and (team[0].orders or team[0].earned_paisa) else None,
        team=team[:4],
        team_size=len(team),
    )


class Counts(BaseModel):
    """0 where the caller's role may not open the list itself."""

    to_ship: int
    to_check: int
    requests: int
    unread: int
    couriers: int
    contracts: int
    #: Different creators with a contract that has not ended.
    creators: int
    hires: int
    #: Listings in any state: a shop with none, and no contract or hire, is new here.
    listings: int
    #: Invites that wait for the creator's answer.
    invites: int


def _count(*where: sa.ColumnElement[bool]) -> sa.Select[tuple[int]]:
    return sa.select(sa.func.count()).where(*where)


@seller_router.get("/counts", response_model=Counts, summary="Seller Home's numbers, in one read")
async def seller_counts(principal: Viewer, db: DbSession) -> Counts:
    """Home used to fetch the orders, chats, requests, contracts and hires themselves and
    count them: over 20 statements, each a long round trip to the database."""
    tenant = principal.require_tenant()
    # The newest parcel decides, as in the orders list; a cancelled one is history.
    parcel = (
        sa.select(Consignment.status)
        .where(Consignment.order_id == Order.id, Consignment.tenant_id == tenant)
        .order_by(Consignment.created_at.desc())
        .limit(1)
        .correlate(Order)
        .scalar_subquery()
    )
    unbooked = [str(ConsignmentStatus.NOT_BOOKED), str(ConsignmentStatus.CANCELLED)]
    numbers: dict[str, sa.Select[tuple[int]]] = {
        "requests": _count(
            MarketApplication.seller_tenant_id == tenant,
            MarketApplication.state == str(ApplicationState.PENDING),
        ),
        "unread": sa.select(sa.func.coalesce(sa.func.sum(MarketThread.seller_unread), 0)).where(
            MarketThread.seller_tenant_id == tenant
        ),
        "contracts": _count(MarketContract.seller_tenant_id == tenant),
        "creators": sa.select(sa.func.count(sa.distinct(MarketContract.creator_tenant_id))).where(
            MarketContract.seller_tenant_id == tenant,
            MarketContract.status != str(ContractStatus.ENDED),
        ),
        "listings": _count(MarketListing.tenant_id == tenant),
        "invites": _count(
            MarketInvite.seller_tenant_id == tenant,
            MarketInvite.state == str(InviteState.PENDING),
        ),
    }
    if principal.can(Permission.ORDER_VIEW):
        numbers["to_ship"] = _count(
            Order.tenant_id == tenant,
            Order.deleted_at.is_(None),
            Order.status == str(OrderStatus.CONFIRMED),
            sa.exists().where(MarketOrderAttribution.active_order_id == Order.id),
            sa.func.coalesce(parcel, unbooked[0]).in_(unbooked),
        )
    if principal.can(Permission.ORDER_WRITE):
        numbers["to_check"] = _count(
            ChatOrderDraft.tenant_id == tenant,
            ChatOrderDraft.status.in_([READY_FOR_REVIEW, NEEDS_INFO]),
        )
    if principal.can(Permission.COURIER_CREDENTIAL_MANAGE):
        numbers["couriers"] = _count(CourierAccount.tenant_id == tenant)
    if principal.can(Permission.HIRE_MANAGE) or principal.can(Permission.HIRE_MONEY):
        numbers["hires"] = _count(Hire.seller_tenant_id == tenant)

    row = (
        await db.execute(sa.select(*(q.scalar_subquery().label(key) for key, q in numbers.items())))
    ).one()
    return Counts(**{key: int(row._mapping.get(key) or 0) for key in Counts.model_fields})
