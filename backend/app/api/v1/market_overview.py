"""Network-first P4: "How creators are doing for you" on Seller Home, in one read.

``GET /v1/market/seller/overview?days=7|30``: orders that came with a creator, how
many were delivered, the delivery rate, commission still to pay, the same numbers for
the previous period (for the change), a series per day (7 days) or per week (30 days),
the best creator of the period and the top 4 of the team by commission. Read only;
real rows only (attributions and commissions the seller is a party to).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.deps import DbSession, Principal
from app.api.v1.market import market_access
from app.attribution.models import AttributionStatus, MarketOrderAttribution
from app.commissions.models import CommissionState, MarketCommission
from app.core.errors import ValidationError
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.tenants.roles import Permission

seller_router = APIRouter(prefix="/market/seller", tags=["market-overview"])

Viewer = Annotated[Principal, Depends(market_access(Permission.MARKET_VIEW))]

DELIVERED = {"DELIVERED", "PARTIAL_DELIVERED"}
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


def _rate(delivered: int, orders: int) -> int | None:
    return round(delivered * 10_000 / orders) if orders else None


def _period(rows: list[Any], commission: int) -> Period:
    delivered = sum(1 for r in rows if r.last_consignment_status in DELIVERED)
    return Period(
        orders=len(rows),
        delivered=delivered,
        delivery_rate_bps=_rate(delivered, len(rows)),
        commission_paisa=commission,
    )


@seller_router.get("/overview", response_model=Overview, summary="How creators are doing for you")
async def seller_overview(
    principal: Viewer,
    db: DbSession,
    days: Annotated[int, Query(description="7 or 30")] = 7,
) -> Overview:
    if days not in (7, 30):
        raise ValidationError("days is 7 or 30", details={"field": "days"})
    tenant = principal.tenant_id
    now = datetime.now(UTC)
    start = now - timedelta(days=days)
    before = start - timedelta(days=days)

    attributions = (
        await db.execute(
            sa.select(
                MarketOrderAttribution.order_id,
                MarketOrderAttribution.creator_tenant_id,
                MarketOrderAttribution.order_created_at,
                MarketOrderAttribution.last_consignment_status,
            ).where(
                MarketOrderAttribution.seller_tenant_id == tenant,
                MarketOrderAttribution.status == str(AttributionStatus.ACTIVE),
                MarketOrderAttribution.order_created_at >= before,
            )
        )
    ).all()
    current = [a for a in attributions if a.order_created_at >= start]
    previous = [a for a in attributions if a.order_created_at < start]

    owed = MarketCommission.commission_paisa + MarketCommission.bonus_paisa
    commissions = (
        await db.execute(
            sa.select(
                MarketCommission.creator_tenant_id,
                MarketCommission.state,
                MarketCommission.created_at,
                owed.label("amount"),
            ).where(
                MarketCommission.seller_tenant_id == tenant,
                MarketCommission.state != str(CommissionState.VOID),
            )
        )
    ).all()
    to_pay = sum(c.amount for c in commissions if c.state in TO_PAY)
    counted = [
        c for c in commissions if c.state not in (CommissionState.TRACKED, CommissionState.PENDING)
    ]
    in_current = sum(c.amount for c in counted if c.created_at >= start)
    in_previous = sum(c.amount for c in counted if before <= c.created_at < start)

    # A day per point for 7 days, a week per point for 30 (5 points, the last one short).
    step = timedelta(days=1 if days == 7 else 7)
    series: list[Point] = []
    edge = start
    while edge < now:
        nxt = min(edge + step, now)
        rows = [a for a in current if edge <= a.order_created_at < nxt]
        series.append(
            Point(
                start=edge.date().isoformat(),
                orders=len(rows),
                delivered=sum(1 for r in rows if r.last_consignment_status in DELIVERED),
            )
        )
        edge = nxt

    by_creator: dict[uuid.UUID, dict[str, int]] = defaultdict(
        lambda: {"orders": 0, "delivered": 0, "earned": 0}
    )
    for a in current:
        by_creator[a.creator_tenant_id]["orders"] += 1
        if a.last_consignment_status in DELIVERED:
            by_creator[a.creator_tenant_id]["delivered"] += 1
    for c in counted:
        if c.created_at >= start:
            by_creator[c.creator_tenant_id]["earned"] += c.amount
    ranked = sorted(
        by_creator.items(),
        key=lambda kv: (kv[1]["earned"], kv[1]["delivered"], kv[1]["orders"]),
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
            orders=v["orders"],
            delivered=v["delivered"],
            earned_paisa=v["earned"],
        )
        for tid, v in ranked
    ]
    return Overview(
        days=days,
        current=_period(current, in_current),
        previous=_period(previous, in_previous),
        to_pay_paisa=to_pay,
        series=series,
        best=team[0] if team and (team[0].orders or team[0].earned_paisa) else None,
        team=team[:4],
        team_size=len(team),
    )
