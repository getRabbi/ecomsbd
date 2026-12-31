"""The creator's earnings dashboard: the chart, the links table and one list of what happened.

**Earned** is commission that reached EARNED plus campaign money, in Asia/Dhaka days:

* a commission counts on the day it was earned (``earned_at``), at what the creator keeps of
  it: the net, less what was taken back later (a clawback) and plus what a dispute gave. A
  VOID one counts nothing. An estimate is never in here;
* campaign money counts on the day it was approved: the creator's side of the ledger entry
  when ecomsbd held the money (hires and sponsored posts), or the payment they confirmed
  when the shop paid them directly. A hire is in one of the two, never both.

**A link's figures** are one group of orders followed to the end, by the order's date, as in
the shop's own numbers (:mod:`app.market.analytics`): clicks, orders, delivered, returned, on
the way, and what the delivered ones earned.

Every query names the creator itself, on top of the tenant filter, and no answer has anything
about a customer (§3.13).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.attribution.models import AttributionStatus, MarketOrderAttribution
from app.commissions.models import (
    AdjustmentDirection,
    CommissionState,
    MarketCommission,
    MarketCommissionAdjustment,
)
from app.core.clock import business_date, business_day_bounds, utc_now
from app.core.config import Settings
from app.core.errors import ValidationError
from app.db.tenancy import allow_cross_tenant
from app.db.types import GUID, TZDateTime
from app.hires.models import Hire, HireMilestone, MilestoneKind, MilestoneState
from app.market.analytics import (
    CANCELLED,
    DELIVERED,
    LOST,
    RETURNED,
    day_from_number,
    dhaka_day,
    dialect_of,
)
from app.market.deal_models import (
    ContractStatus,
    MarketContract,
    MarketLinkClick,
    MarketTrackingLink,
)
from app.market.sponsor_models import MarketSponsorship
from app.market_ledger.models import (
    AccountKind,
    Direction,
    EntryKind,
    MarketAccount,
    MarketJournalEntry,
    MarketJournalLine,
    MarketRailOperation,
    RailOperationKind,
)

__all__ = ["ActivityKind", "Range", "activity", "links", "series"]

#: The ledger entries that pay a creator for campaign work; RELEASE only for a sponsored post
#: (a commission's release is the same kind).
_HIRE_ENTRIES = (EntryKind.HIRE_RELEASE, EntryKind.HIRE_HOLDBACK, EntryKind.HIRE_KILL_FEE)
_SPONSOR_REF = "market_sponsorship"
#: A parcel that came back, before or after the commission was earned.
_RETURN_REASONS = ("CONSIGNMENT_RETURNED", "POST_DELIVERY_RETURN")
TOP_LINKS = 4
MAX_LINKS = 100
PAGE = 20


class Range(StrEnum):
    WEEK = "7"
    MONTH = "30"
    QUARTER = "90"
    ALL = "all"


class ActivityKind(StrEnum):
    COMMISSION = "COMMISSION"
    RETURNED = "RETURNED"
    ADJUSTMENT = "ADJUSTMENT"
    CAMPAIGN = "CAMPAIGN"
    WITHDRAWAL = "WITHDRAWAL"


# ------------------------------------------------------------------- shared SQL ---


def _creator_part() -> Any:
    """An adjustment's part of the creator, signed: ``modes.adjustment_parts`` in SQL."""
    amount = MarketCommissionAdjustment.amount_paisa
    gross = MarketCommission.commission_paisa + MarketCommission.bonus_paisa
    tds = MarketCommission.tds_paisa
    tds_part = sa.case(
        (sa.and_(MarketCommissionAdjustment.kind != "DISPUTE", amount == gross), tds),
        (gross > 0, (tds * amount) // gross),
        else_=0,
    )
    part = amount - tds_part
    debit = MarketCommissionAdjustment.direction == AdjustmentDirection.DEBIT_CREATOR.value
    return sa.case((debit, -part), else_=part)


def _adjusted(creator: uuid.UUID) -> Any:
    """Per commission: what was taken back or given after it was earned."""
    return (
        sa.select(
            MarketCommissionAdjustment.commission_id.label("commission_id"),
            sa.func.sum(_creator_part()).label("delta"),
        )
        .join(MarketCommission, MarketCommission.id == MarketCommissionAdjustment.commission_id)
        .where(MarketCommissionAdjustment.creator_tenant_id == creator)
        .group_by(MarketCommissionAdjustment.commission_id)
        .subquery("adjusted")
    )


def _kept(adjusted: Any) -> Any:
    return MarketCommission.net_to_creator_paisa + sa.func.coalesce(adjusted.c.delta, 0)


def _earned(creator: uuid.UUID) -> list[Any]:
    return [
        MarketCommission.creator_tenant_id == creator,
        MarketCommission.earned_at.is_not(None),
        MarketCommission.state != CommissionState.VOID.value,
    ]


def _campaign_entries(creator: uuid.UUID) -> list[Any]:
    entry = MarketJournalEntry
    return [
        MarketJournalLine.tenant_id == creator,
        MarketAccount.kind.in_(
            [AccountKind.CREATOR_AVAILABLE.value, AccountKind.CREATOR_RECEIVABLE.value]
        ),
        sa.or_(
            entry.kind.in_([kind.value for kind in _HIRE_ENTRIES]),
            sa.and_(entry.kind == EntryKind.RELEASE.value, entry.ref_type == _SPONSOR_REF),
        ),
    ]


def _from_ledger(stmt: Any) -> Any:
    return (
        stmt.select_from(MarketJournalLine)
        .join(MarketAccount, MarketAccount.id == MarketJournalLine.account_id)
        .join(MarketJournalEntry, MarketJournalEntry.id == MarketJournalLine.entry_id)
    )


_SIGNED_LINE = sa.case(
    (MarketJournalLine.direction == Direction.CREDIT.value, MarketJournalLine.amount_paisa),
    else_=-MarketJournalLine.amount_paisa,
)
_SIGNED_MILESTONE = sa.case(
    (HireMilestone.kind == MilestoneKind.RETURN.value, -HireMilestone.amount_paisa),
    else_=HireMilestone.amount_paisa,
)


def _direct(creator: uuid.UUID) -> list[Any]:
    return [
        HireMilestone.creator_tenant_id == creator,
        HireMilestone.state == MilestoneState.CONFIRMED.value,
        HireMilestone.confirmed_at.is_not(None),
    ]


def _between(column: Any, start: datetime | None, end: datetime) -> list[Any]:
    return [column < end, *([column >= start] if start is not None else [])]


# ----------------------------------------------------------------------- series ---


@dataclass(slots=True)
class _Day:
    campaign: int = 0
    commission: int = 0
    orders: int = 0


@dataclass(frozen=True, slots=True)
class _Span:
    """Dhaka days, both ends in."""

    first: date
    last: date

    def back(self) -> _Span:
        days = (self.last - self.first).days + 1
        return _Span(self.first - timedelta(days=days), self.last - timedelta(days=days))


def _start(day: date) -> datetime:
    return business_day_bounds(day)[0]


def _span(period: Range, today: date) -> _Span | None:
    """``None`` = since the first money."""
    if period is Range.ALL:
        return None
    return _Span(today - timedelta(days=int(period) - 1), today)


def _buckets(period: Range, span: _Span) -> list[_Span]:
    """Days, weeks that end on the last day (the first one may be short), or months."""
    if period in (Range.WEEK, Range.MONTH):
        days = (span.last - span.first).days + 1
        return [_Span(d, d) for d in (span.first + timedelta(days=i) for i in range(days))]
    out: list[_Span] = []
    if period is Range.QUARTER:
        last = span.last
        while last >= span.first:
            out.append(_Span(max(span.first, last - timedelta(days=6)), last))
            last -= timedelta(days=7)
        return out[::-1]
    first = span.first.replace(day=1)
    while first <= span.last:
        after = (first + timedelta(days=32)).replace(day=1)
        out.append(_Span(first, min(span.last, after - timedelta(days=1))))
        first = after
    return out


async def _days(
    db: AsyncSession, creator: uuid.UUID, start: datetime | None, end: datetime
) -> tuple[dict[date, _Day], bool]:
    """Money per Dhaka day in ``[start, end)``, and whether there was any before it."""
    dialect = dialect_of(db)
    adjusted = _adjusted(creator)
    sources: list[tuple[str, Any, Any, Any, Any, list[Any]]] = [
        (
            "commission",
            MarketCommission.earned_at,
            _kept(adjusted),
            MarketCommission.order_id,
            lambda stmt: stmt.select_from(MarketCommission).outerjoin(
                adjusted, adjusted.c.commission_id == MarketCommission.id
            ),
            _earned(creator),
        ),
        (
            "campaign",
            MarketJournalEntry.occurred_at,
            _SIGNED_LINE,
            sa.null(),
            _from_ledger,
            _campaign_entries(creator),
        ),
        (
            "campaign",
            HireMilestone.confirmed_at,
            _SIGNED_MILESTONE,
            sa.null(),
            lambda stmt: stmt.select_from(HireMilestone),
            _direct(creator),
        ),
    ]
    moves = []
    for part, at, amount, order_id, joined, where in sources:
        moves.append(
            joined(
                sa.select(
                    sa.literal(part).label("part"),
                    dhaka_day(at, dialect).label("day"),
                    sa.cast(amount, sa.BigInteger).label("amount"),
                    sa.cast(order_id, GUID).label("order_id"),
                )
            ).where(*where, *_between(at, start, end))
        )
        if start is not None:
            # One older row is enough to know that the period before has data.
            older = (
                joined(sa.select(sa.literal(1).label("one")))
                .where(*where, at < start)
                .limit(1)
                .subquery()
            )
            moves.append(
                sa.select(
                    sa.literal("older"),
                    sa.literal(0),
                    sa.cast(older.c.one, sa.BigInteger),
                    sa.cast(sa.null(), GUID),
                )
            )
    row = sa.union_all(*moves).subquery("moves")
    rows = await db.execute(
        sa.select(
            row.c.part,
            row.c.day,
            sa.func.sum(row.c.amount),
            sa.func.count(sa.distinct(sa.case((row.c.amount > 0, row.c.order_id)))),
        ).group_by(row.c.part, row.c.day)
    )
    out: dict[date, _Day] = {}
    before = False
    for part, number, amount, orders in rows.tuples():
        if part == "older":
            before = True
            continue
        day = out.setdefault(day_from_number(int(number)), _Day())
        if part == "commission":
            day.commission += int(amount or 0)
            day.orders += int(orders or 0)
        else:
            day.campaign += int(amount or 0)
    return out, before


def _sum(days: dict[date, _Day], span: _Span) -> dict[str, int]:
    inside = [value for day, value in days.items() if span.first <= day <= span.last]
    campaign = sum(value.campaign for value in inside)
    commission = sum(value.commission for value in inside)
    return {
        "campaign_paisa": campaign,
        "commission_paisa": commission,
        "total_paisa": campaign + commission,
        "orders": sum(value.orders for value in inside),
    }


def _points(days: dict[date, _Day], buckets: Iterable[_Span]) -> list[dict[str, Any]]:
    out = []
    for bucket in buckets:
        figures = _sum(days, bucket)
        del figures["total_paisa"]
        out.append({"date": bucket.first, "until": bucket.last, **figures})
    return out


async def series(
    db: AsyncSession, creator: uuid.UUID, period: Range, now: datetime | None = None
) -> dict[str, Any]:
    """The chart of one period, the same length before it, and the links that earned most."""
    today = business_date(at=now or utc_now())
    end = _start(today + timedelta(days=1))
    span = _span(period, today)
    before = span.back() if span is not None else None
    days, older = await _days(db, creator, _start(before.first) if before else None, end)
    if span is None:
        span = _Span(min(days, default=today), today)
    previous = None
    # Compared only when all of the period before has data: money on its first day or earlier.
    if before is not None and (older or before.first in days):
        previous = {
            "from": before.first,
            "to": before.last,
            "points": _points(days, _buckets(period, before)),
            "totals": _sum(days, before),
        }
    return {
        "range": period,
        "bucket": {Range.QUARTER: "week", Range.ALL: "month"}.get(period, "day"),
        "from": span.first,
        "to": span.last,
        "points": _points(days, _buckets(period, span)),
        "totals": _sum(days, span),
        "previous": previous,
        "top_links": await _top_links(
            db, creator, None if period is Range.ALL else _start(span.first), end
        ),
    }


async def _top_links(
    db: AsyncSession, creator: uuid.UUID, start: datetime | None, end: datetime
) -> list[dict[str, Any]]:
    adjusted = _adjusted(creator)
    kept = _kept(adjusted)
    total = sa.func.sum(kept)
    rows = await db.execute(
        sa.select(
            MarketCommission.contract_id,
            MarketContract.listing_id,
            sa.func.count(sa.distinct(sa.case((kept > 0, MarketCommission.order_id)))),
            total,
        )
        .select_from(MarketCommission)
        .outerjoin(adjusted, adjusted.c.commission_id == MarketCommission.id)
        .join(MarketContract, MarketContract.id == MarketCommission.contract_id)
        .where(*_earned(creator), *_between(MarketCommission.earned_at, start, end))
        .group_by(MarketCommission.contract_id, MarketContract.listing_id)
        .having(total > 0)
        .order_by(total.desc(), MarketCommission.contract_id)
        .limit(TOP_LINKS)
    )
    return [
        {
            "contract_id": contract_id,
            "listing_id": listing_id,
            "delivered": int(delivered),
            "earned_paisa": int(earned),
        }
        for contract_id, listing_id, delivered, earned in rows.tuples()
    ]


# ------------------------------------------------------------------------ links ---


async def links(
    db: AsyncSession,
    settings: Settings,
    creator: uuid.UUID,
    period: Range,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Every deal's link with its orders of the period, and the sum of each column."""
    from app.orders.models import Order

    today = business_date(at=now or utc_now())
    end = _start(today + timedelta(days=1))
    span = _span(period, today)
    start = _start(span.first) if span is not None else None

    order = MarketOrderAttribution
    status = order.last_consignment_status
    adjusted = _adjusted(creator)
    earned = (
        sa.select(
            MarketCommission.attribution_id.label("attribution_id"),
            sa.func.sum(_kept(adjusted)).label("amount"),
        )
        .outerjoin(adjusted, adjusted.c.commission_id == MarketCommission.id)
        .where(*_earned(creator))
        .group_by(MarketCommission.attribution_id)
        .subquery("earned")
    )

    def count(condition: Any) -> Any:
        return sa.func.sum(sa.case((condition, 1), else_=0))

    ended = status.in_(DELIVERED + RETURNED + LOST)
    cancelled = sa.and_(
        sa.or_(status.is_(None), sa.not_(ended)),
        sa.or_(status.in_(CANCELLED), Order.status == "CANCELLED"),
    )
    with allow_cross_tenant("creator earnings: were the creator's own orders cancelled"):
        rows = (
            await db.execute(
                sa.select(
                    order.contract_id,
                    sa.func.count(),
                    count(status.in_(DELIVERED)),
                    count(status.in_(RETURNED)),
                    count(sa.or_(status.in_(LOST), cancelled)),
                    sa.func.sum(sa.func.coalesce(earned.c.amount, 0)),
                )
                .select_from(order)
                .outerjoin(earned, earned.c.attribution_id == order.id)
                .outerjoin(Order, Order.id == order.order_id)
                .where(
                    order.creator_tenant_id == creator,
                    order.status == AttributionStatus.ACTIVE.value,
                    *_between(order.order_created_at, start, end),
                )
                .group_by(order.contract_id)
            )
        ).all()
    brought = {row[0]: [int(value or 0) for value in row[1:]] for row in rows}
    clicks = await _clicks(db, settings, creator, period, start, end)

    contracts = (
        await db.scalars(
            sa.select(MarketContract).where(
                MarketContract.creator_tenant_id == creator,
                sa.or_(
                    MarketContract.status != ContractStatus.ENDED.value,
                    MarketContract.id.in_(
                        [*brought, *(key for key, value in clicks.items() if value)]
                    ),
                ),
            )
        )
    ).all()
    items: list[dict[str, Any]] = []
    for contract in contracts:
        orders, delivered, returned, other, amount = brought.get(contract.id, [0] * 5)
        items.append(
            {
                "contract_id": contract.id,
                "listing_id": contract.listing_id,
                "seller_tenant_id": contract.seller_tenant_id,
                "status": contract.status,
                "started_at": contract.started_at,
                "clicks": clicks.get(contract.id, 0),
                "orders": orders,
                "delivered": delivered,
                "returned": returned,
                "on_the_way": orders - delivered - returned - other,
                "earned_paisa": amount,
            }
        )
    items.sort(key=lambda row: (-row["earned_paisa"], -row["orders"], str(row["contract_id"])))
    known = [row["clicks"] for row in items]
    keys = ("orders", "delivered", "returned", "on_the_way", "earned_paisa")
    return {
        "range": period,
        "from": span.first if span is not None else None,
        "to": today,
        "items": items[:MAX_LINKS],
        "more": len(items) > MAX_LINKS,
        "totals": {
            "links": len(items),
            # One link without a known number makes the sum unknown too.
            "clicks": None if None in known else sum(value or 0 for value in known),
            **{key: sum(row[key] for row in items) for key in keys},
        },
    }


async def _clicks(
    db: AsyncSession,
    settings: Settings,
    creator: uuid.UUID,
    period: Range,
    start: datetime | None,
    end: datetime,
) -> dict[uuid.UUID, int | None]:
    """People's clicks per deal. ``None``: not known.

    Single clicks are deleted after ``MARKET_RETENTION_CLICK_DAYS`` while a link's own counter
    stays. So a period inside those days counts the clicks, a link made inside the period
    takes its counter, and an older link over a longer period has no honest number.
    """
    link = MarketTrackingLink
    mine = (link.creator_tenant_id == creator, link.contract_id.is_not(None))
    counted = start is not None and int(period) <= settings.market_retention_click_days
    if counted:
        click = MarketLinkClick
        rows = await db.execute(
            sa.select(link.contract_id, sa.func.count())
            .join(click, click.link_id == link.id)
            .where(*mine, click.is_bot.is_(False), *_between(click.clicked_at, start, end))
            .group_by(link.contract_id)
        )
        return {contract: int(n) for contract, n in rows.tuples() if contract is not None}
    old = sa.literal(False) if start is None else link.created_at < start
    totals = await db.execute(
        sa.select(
            link.contract_id,
            sa.func.sum(link.clicks_human),
            sa.func.sum(sa.case((sa.and_(old, link.clicks_human > 0), 1), else_=0)),
        )
        .where(*mine)
        .group_by(link.contract_id)
    )
    return {
        contract: None if unknown else int(n or 0)
        for contract, n, unknown in totals.tuples()
        if contract is not None
    }


# --------------------------------------------------------------------- activity ---


def _read_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        micros, _, row_id = cursor.partition(".")
        at = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(microseconds=int(micros))
        return at, uuid.UUID(hex=row_id)
    except (ValueError, OverflowError) as exc:
        raise ValidationError("Unknown page", details={"field": "cursor"}) from exc


def _write_cursor(at: datetime, row_id: uuid.UUID) -> str:
    micros = (at - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(microseconds=1)
    return f"{micros}.{row_id.hex}"


async def activity(
    db: AsyncSession, creator: uuid.UUID, cursor: str | None = None, limit: int = PAGE
) -> dict[str, Any]:
    """Commissions, campaign money, returns, corrections and withdrawals, newest first."""
    after = _read_cursor(cursor) if cursor else None
    adj, op = MarketCommissionAdjustment, MarketRailOperation
    returned = (
        MarketCommission.creator_tenant_id == creator,
        MarketCommission.state == CommissionState.VOID.value,
        MarketCommission.void_reason.in_(_RETURN_REASONS),
        MarketCommission.voided_at.is_not(None),
    )
    sources: list[tuple[ActivityKind, Any, Any, Any, Sequence[Any]]] = [
        (
            ActivityKind.COMMISSION,
            MarketCommission.earned_at,
            MarketCommission.id,
            lambda stmt: stmt,
            _earned(creator),
        ),
        (
            ActivityKind.RETURNED,
            MarketCommission.voided_at,
            MarketCommission.id,
            lambda stmt: stmt,
            returned,
        ),
        (
            ActivityKind.ADJUSTMENT,
            adj.created_at,
            adj.id,
            lambda stmt: stmt,
            [adj.creator_tenant_id == creator],
        ),
        (
            ActivityKind.CAMPAIGN,
            MarketJournalEntry.occurred_at,
            MarketJournalEntry.id,
            lambda stmt: _from_ledger(stmt).distinct(),
            _campaign_entries(creator),
        ),
        (
            ActivityKind.CAMPAIGN,
            HireMilestone.confirmed_at,
            HireMilestone.id,
            lambda stmt: stmt,
            _direct(creator),
        ),
        (
            ActivityKind.WITHDRAWAL,
            op.created_at,
            op.id,
            lambda stmt: stmt,
            [op.tenant_id == creator, op.kind == RailOperationKind.PAYOUT.value],
        ),
    ]
    pages = []
    for kind, at, row_id, joined, where in sources:
        page = (
            joined(sa.select(at.label("at"), row_id.label("id")))
            .where(*where)
            .order_by(sa.desc("at"), sa.desc("id"))
            .limit(limit + 1)
        )
        if after is not None:
            page = page.where(sa.or_(at < after[0], sa.and_(at == after[0], row_id < after[1])))
        found = page.subquery()
        pages.append(
            sa.select(
                sa.literal(kind.value).label("kind"),
                sa.type_coerce(found.c.at, TZDateTime).label("at"),
                sa.type_coerce(found.c.id, GUID).label("id"),
            )
        )
    every = sa.union_all(*pages).subquery("activity")
    rows = (
        (
            await db.execute(
                sa.select(every.c.kind, every.c.at, every.c.id)
                .order_by(every.c.at.desc(), every.c.id.desc())
                .limit(limit + 1)
            )
        )
        .tuples()
        .all()
    )
    shown = rows[:limit]
    details = await _details(
        db, creator, [(ActivityKind(kind), row_id) for kind, _at, row_id in shown]
    )
    return {
        "items": [
            {"id": row_id, "kind": kind, "at": at, **details[row_id]} for kind, at, row_id in shown
        ],
        "next_cursor": _write_cursor(shown[-1][1], shown[-1][2]) if len(rows) > limit else None,
    }


async def _details(
    db: AsyncSession, creator: uuid.UUID, rows: Sequence[tuple[ActivityKind, uuid.UUID]]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The money and the name of each line; a query only for the kinds on this page."""
    out: dict[uuid.UUID, dict[str, Any]] = {}

    def ids(*kinds: ActivityKind) -> list[uuid.UUID]:
        return [row_id for kind, row_id in rows if kind in kinds]

    order = MarketOrderAttribution
    if wanted := ids(ActivityKind.COMMISSION, ActivityKind.RETURNED):
        found = await db.execute(
            sa.select(MarketCommission, order.listing_id, order.order_number)
            .join(order, order.id == MarketCommission.attribution_id)
            .where(MarketCommission.id.in_(wanted), MarketCommission.creator_tenant_id == creator)
        )
        for row, listing_id, number in found.tuples():
            void = row.state == CommissionState.VOID
            out[row.id] = {
                "amount_paisa": 0 if void else row.net_to_creator_paisa,
                "state": row.state,
                "hold_until": row.hold_until if row.state == CommissionState.EARNED else None,
                "listing_id": listing_id,
                "order_number": number,
            }
    if wanted := ids(ActivityKind.ADJUSTMENT):
        adj = MarketCommissionAdjustment
        changed = await db.execute(
            sa.select(adj.id, adj.kind, _creator_part(), order.listing_id, order.order_number)
            .join(MarketCommission, MarketCommission.id == adj.commission_id)
            .join(order, order.id == MarketCommission.attribution_id)
            .where(adj.id.in_(wanted), adj.creator_tenant_id == creator)
        )
        for row_id, kind, amount, listing_id, number in changed.tuples():
            out[row_id] = {
                "amount_paisa": int(amount),
                "state": kind,
                "listing_id": listing_id,
                "order_number": number,
            }
    if wanted := ids(ActivityKind.CAMPAIGN):
        paid = await db.execute(
            sa.select(
                HireMilestone.id,
                _SIGNED_MILESTONE,
                HireMilestone.kind,
                Hire.id,
                Hire.title,
                Hire.seller_tenant_id,
            )
            .join(Hire, Hire.id == HireMilestone.hire_id)
            .where(HireMilestone.id.in_(wanted), HireMilestone.creator_tenant_id == creator)
        )
        for row_id, amount, kind, hire_id, title, seller in paid.tuples():
            out[row_id] = {
                "amount_paisa": int(amount),
                "state": kind,
                "hire_id": hire_id,
                "title": title,
                "seller_tenant_id": seller,
            }
        entry, deal = MarketJournalEntry, MarketSponsorship
        if held := [row_id for row_id in wanted if row_id not in out]:
            posted = await db.execute(
                _from_ledger(
                    sa.select(
                        entry.id,
                        entry.kind,
                        sa.func.sum(_SIGNED_LINE),
                        Hire.id,
                        Hire.title,
                        sa.func.coalesce(Hire.seller_tenant_id, deal.seller_tenant_id),
                        deal.listing_id,
                    )
                )
                .outerjoin(Hire, sa.and_(Hire.id == entry.ref_id, entry.ref_type != _SPONSOR_REF))
                .outerjoin(deal, sa.and_(deal.id == entry.ref_id, entry.ref_type == _SPONSOR_REF))
                .where(entry.id.in_(held), *_campaign_entries(creator))
                .group_by(
                    entry.id,
                    entry.kind,
                    Hire.id,
                    Hire.title,
                    Hire.seller_tenant_id,
                    deal.seller_tenant_id,
                    deal.listing_id,
                )
            )
            for row_id, kind, amount, hire_id, title, seller, listing_id in posted.tuples():
                out[row_id] = {
                    "amount_paisa": int(amount),
                    "state": kind,
                    "hire_id": hire_id,
                    "title": title,
                    "seller_tenant_id": seller,
                    "listing_id": listing_id,
                }
    if wanted := ids(ActivityKind.WITHDRAWAL):
        op = MarketRailOperation
        for sent in (
            await db.scalars(sa.select(op).where(op.id.in_(wanted), op.tenant_id == creator))
        ).all():
            out[sent.id] = {
                "amount_paisa": -sent.amount_paisa,
                "state": sent.status,
                "fee_paisa": sent.fee_paisa,
                "destination": sent.destination_masked,
            }
    return out
