"""Network-first P4: "How creators are doing for you" on Seller Home, in one read.

``GET /v1/market/seller/overview?days=7|30``: orders that came with a creator, how
many were delivered, the delivery rate, commission still to pay, the same numbers for
the previous period (for the change), a series per day (7 days) or per week (30 days),
in Dhaka days with the Analytics A2 definitions (delivery rate = delivered / finished),
the best creator of the period and the top 4 of the team by commission. Read only;
real rows only (attributions and commissions the seller is a party to).

``GET /v1/market/seller/counts``: the numbers of Home's "Needs you today", its setup
checklist and "What creators did for you", in one statement.

``GET /v1/market/creator/counts``: the same for Creator Home (Marketplace V2): what the
creator's links brought this week and what waits for them.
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
from app.attribution.models import (
    AttributionStatus,
    ClaimState,
    MarketAttributionClaim,
    MarketOrderAttribution,
)
from app.chat_orders.models import NEEDS_INFO, READY_FOR_REVIEW, ChatOrderDraft
from app.commissions.models import CommissionState, MarketCommission
from app.consignments.models import Consignment, ConsignmentStatus
from app.core.errors import ValidationError
from app.couriers.models import CourierAccount
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hire_campaigns.models import BidState, HireCampaignBid
from app.hires.models import (
    DeliverableState,
    Hire,
    HireDeliverable,
    HireMilestone,
    HireState,
    MilestoneKind,
    MilestoneState,
)
from app.market import analytics as an
from app.market.deal_models import (
    ApplicationState,
    ContractStatus,
    InviteState,
    MarketApplication,
    MarketContract,
    MarketInvite,
    MarketSampleRequest,
    MarketThread,
    SampleState,
)
from app.market.models import ListingStatus, MarketListing, SellerMarketSettings
from app.market_ledger.models import MarketStatement, StatementState
from app.market_ledger.owed import unpaid_jobs, unpaid_weeks
from app.orders.models import Order, OrderStatus
from app.tenants.models import Tenant
from app.tenants.roles import Permission

seller_router = APIRouter(prefix="/market/seller", tags=["market-overview"])
creator_router = APIRouter(prefix="/market/creator", tags=["market-overview"])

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
    #: The two numbers of the menu (seller final, D3): what waits on Work (requests, samples,
    #: bids, drafts to watch, posts to check) and payments to creators not marked as sent.
    work: int
    payments: int
    #: The numbers on Work's tabs (seller final): jobs that run or still wait for money,
    #: products on the market now, and what creators asked for (to sell, samples, orders).
    jobs: int
    live: int
    asked: int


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
        "live": _count(
            MarketListing.tenant_id == tenant, MarketListing.status == str(ListingStatus.ACTIVE)
        ),
        "claims": _count(
            MarketAttributionClaim.seller_tenant_id == tenant,
            MarketAttributionClaim.state == str(ClaimState.PENDING),
        ),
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
        numbers["jobs"] = _count(Hire.seller_tenant_id == tenant, _still_on())
    work = work_counts(tenant)
    numbers |= work
    if principal.can(Permission.MARKET_MONEY):
        numbers["weeks_due"] = _count(*unpaid_weeks(tenant))
        numbers["jobs_due"] = _count(*unpaid_jobs(tenant))

    found = await read_numbers(db, numbers)
    found["work"] = found["requests"] + sum(found[key] for key in work)
    found["asked"] = found["requests"] + found["samples"] + found["claims"]
    found["payments"] = found.get("weeks_due", 0) + found.get("jobs_due", 0)
    return Counts(**{key: found.get(key, 0) for key in Counts.model_fields})


def _still_on() -> sa.ColumnElement[bool]:
    """A job that is not over, or that is and still waits for its money."""
    over = (
        HireState.SETTLED,
        HireState.RESOLVED,
        HireState.DECLINED,
        HireState.EXPIRED,
        HireState.CANCELLED,
    )
    m = HireMilestone
    return sa.or_(
        Hire.state.not_in([str(s) for s in over]),
        sa.exists().where(
            m.hire_id == Hire.id,
            m.kind != str(MilestoneKind.RETURN),
            m.state.in_([str(MilestoneState.DUE), str(MilestoneState.MARKED)]),
        ),
    )


async def read_numbers(db: DbSession, numbers: dict[str, sa.Select[tuple[int]]]) -> dict[str, int]:
    """All of them in one statement."""
    row = (
        await db.execute(sa.select(*(q.scalar_subquery().label(key) for key, q in numbers.items())))
    ).one()
    return {key: int(row._mapping[key] or 0) for key in numbers}


def draft_waits(tenant: uuid.UUID) -> list[sa.ColumnElement[bool]]:
    """A draft the shop has to answer, or a post it has to look at."""
    d = HireDeliverable

    def job(state: HireState) -> sa.ColumnElement[bool]:
        # A job that ended or is in dispute asks nothing any more.
        # ``correlate``: Home's list of these drafts reads ``hires`` itself as well.
        return sa.exists().where(Hire.id == d.hire_id, Hire.state == str(state)).correlate(d)

    return [
        d.seller_tenant_id == tenant,
        sa.or_(
            sa.and_(
                d.state == str(DeliverableState.IN_REVIEW),
                job(HireState.DRAFT_SUBMITTED),
            ),
            sa.and_(
                d.state == str(DeliverableState.PUBLISHED),
                d.seller_confirm_due_at.is_not(None),
                d.seller_confirmed_at.is_(None),
                job(HireState.PUBLISHED),
            ),
        ),
    ]


def work_counts(tenant: uuid.UUID) -> dict[str, sa.Select[tuple[int]]]:
    """What waits for the shop on Work next to the requests to sell."""
    return {
        "samples": _count(
            MarketSampleRequest.seller_tenant_id == tenant,
            MarketSampleRequest.state == str(SampleState.PENDING),
        ),
        "bids": _count(
            HireCampaignBid.seller_tenant_id == tenant,
            HireCampaignBid.state.in_([str(BidState.SUBMITTED), str(BidState.SHORTLISTED)]),
        ),
        "drafts": _count(*draft_waits(tenant)),
    }


#: The creator can hand in a draft now (or a changed one).
DRAFT_FROM = (
    HireState.FUNDED,
    HireState.CONFIRMED,
    HireState.IN_PROGRESS,
    HireState.REVISION_REQUESTED,
)


class CreatorCounts(BaseModel):
    """What waits for the creator, and what their work brought. Their own exact numbers."""

    #: Orders through their links and codes in the last seven Dhaka days, today included.
    orders_week: int
    unread: int
    #: The shop that wrote last and has no answer yet.
    unread_from: str | None
    #: Deals a shop offered them, still open.
    invites: int
    contracts: int
    hires: int
    #: Paid jobs that wait for a yes or a no.
    offers: int
    drafts: int
    #: The draft that is due first.
    draft_title: str | None
    draft_due_at: datetime | None
    #: Weekly commission payments a shop says it sent, and the creator has not confirmed.
    statements: int
    #: The same for payments of paid jobs.
    milestones: int


@creator_router.get(
    "/counts", response_model=CreatorCounts, summary="Creator Home's numbers, in one read"
)
async def creator_counts(principal: Viewer, db: DbSession) -> CreatorCounts:
    me, now = principal.require_tenant(), datetime.now(UTC)
    unread = (MarketThread.creator_tenant_id == me, MarketThread.creator_unread > 0)
    drafts = (Hire.creator_tenant_id == me, Hire.state.in_([str(s) for s in DRAFT_FROM]))
    first = sa.select(Hire).where(*drafts).order_by(Hire.draft_due_at, Hire.id).limit(1)
    numbers: dict[str, sa.Select[Any]] = {
        "orders_week": _count(
            MarketOrderAttribution.creator_tenant_id == me,
            MarketOrderAttribution.status == AttributionStatus.ACTIVE.value,
            MarketOrderAttribution.order_created_at >= an.window(7, now).start,
        ),
        "unread": sa.select(sa.func.coalesce(sa.func.sum(MarketThread.creator_unread), 0)).where(
            *unread
        ),
        "unread_from": sa.select(sa.func.coalesce(SellerMarketSettings.public_name, Tenant.name))
        .select_from(MarketThread)
        .join(Tenant, Tenant.id == MarketThread.seller_tenant_id)
        .outerjoin(
            SellerMarketSettings, SellerMarketSettings.tenant_id == MarketThread.seller_tenant_id
        )
        .where(*unread)
        .order_by(MarketThread.last_message_at.desc(), MarketThread.id)
        .limit(1),
        "invites": _count(
            MarketInvite.creator_tenant_id == me,
            MarketInvite.state == str(InviteState.PENDING),
            MarketInvite.expires_at > now,
        ),
        "contracts": _count(MarketContract.creator_tenant_id == me),
        "hires": _count(Hire.creator_tenant_id == me),
        "offers": _count(
            Hire.creator_tenant_id == me,
            Hire.state == str(HireState.OFFERED),
            Hire.respond_by > now,
        ),
        "drafts": _count(*drafts),
        "draft_title": first.with_only_columns(Hire.title),
        "draft_due_at": first.with_only_columns(Hire.draft_due_at),
        "statements": _count(
            MarketStatement.creator_tenant_id == me,
            MarketStatement.state == str(StatementState.PAID_MARKED),
        ),
        "milestones": _count(
            HireMilestone.creator_tenant_id == me,
            HireMilestone.state == str(MilestoneState.MARKED),
            # A RETURN is the creator's own payment, back to the shop.
            HireMilestone.kind != str(MilestoneKind.RETURN),
        ),
    }
    with allow_cross_tenant("creator counts: the name of the shop that wrote last"):
        found = (
            await db.execute(
                sa.select(*(q.scalar_subquery().label(key) for key, q in numbers.items()))
            )
        ).one()
    return CreatorCounts(**found._mapping)
