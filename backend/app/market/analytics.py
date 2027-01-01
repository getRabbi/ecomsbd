"""Seller analytics: one set of definitions (Analytics A2), used everywhere.

Home's overview, the listing page (creators / performance), ``/market/seller/analytics``
and its CSV all count orders the same way:

* Which orders: ACTIVE attributions of this seller, by ``order_created_at`` in
  Asia/Dhaka days (a 7-day period is today and the 6 Dhaka days before it).
* Delivered = DELIVERED or PARTIAL_DELIVERED; returned = RETURN_REQUESTED, RETURNING
  or RETURNED; lost = a parcel LOST, DAMAGED or FAILED (finished, never delivered);
  finished = delivered + returned + lost. An order cancelled before dispatch
  (the order or its parcel CANCELLED) is its own count. Every other order is on the way.
* Delivery rate = delivered / finished, so new orders do not pull it down.
* Sales = ``item_revenue_paisa`` of delivered orders. Commission = commission + bonus
  (not VOID) on those delivered orders, tied to the order's date.
* Clicks: human clicks only; "people" = distinct (``vid_hash``, else ``ip_hash``) per
  Dhaka day.

Everything is aggregated in SQL (GROUP BY). Dhaka has no daylight saving (UTC+6), so a
Dhaka day number is ``(epoch + 6 h) // 1 day`` on both PostgreSQL and SQLite.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.attribution.models import AttributionStatus, MarketOrderAttribution
from app.commissions.models import OPEN_STATES, CommissionState, MarketCommission
from app.core.clock import DHAKA

__all__ = [
    "ALL_TIME",
    "CANCELLED",
    "DELIVERED",
    "LOST",
    "RETURNED",
    "Totals",
    "Window",
    "aggregate",
    "back_per_taka_x100",
    "change",
    "chip",
    "insights",
    "median",
    "rate_bps",
    "window",
]

DELIVERED = ("DELIVERED", "PARTIAL_DELIVERED")
RETURNED = ("RETURN_REQUESTED", "RETURNING", "RETURNED")
#: U12 (A2): the parcel's journey ended without a delivery; finished, not delivered.
LOST = ("LOST", "DAMAGED", "FAILED")
CANCELLED = ("CANCELLED",)
PAID = (CommissionState.SETTLED.value, CommissionState.PAID_OUT.value)
LINK_METHODS = ("REF_LINK", "LANDING")

#: "Since the start" for all-time figures (the listing page).
ALL_TIME = datetime(2000, 1, 1, tzinfo=UTC)
DHAKA_OFFSET_S = 6 * 3600
DAY_S = 86400
#: Heatmap slots in Dhaka hours: 6–12, 12–16, 16–20, 20–24, 0–6.
SLOTS = ((6, 12), (12, 16), (16, 20), (20, 24), (0, 6))


# --------------------------------------------------------------------------- periods


@dataclass(frozen=True)
class Window:
    days: int
    start: datetime
    end: datetime
    prev_start: datetime

    @property
    def first_day(self) -> date:
        return self.start.astimezone(DHAKA).date()

    @property
    def last_day(self) -> date:
        return (self.end - timedelta(seconds=1)).astimezone(DHAKA).date()


def window(days: int, now: datetime | None = None) -> Window:
    """The last ``days`` Dhaka days up to and including today, and the same length before."""
    now = now or datetime.now(UTC)
    today = now.astimezone(DHAKA).date()
    end = datetime.combine(today + timedelta(days=1), time(), DHAKA).astimezone(UTC)
    start = end - timedelta(days=days)
    return Window(days=days, start=start, end=end, prev_start=start - timedelta(days=days))


def dhaka_day_number(moment: datetime) -> int:
    return (int(moment.timestamp()) + DHAKA_OFFSET_S) // DAY_S


def day_from_number(number: int) -> date:
    return date(1970, 1, 1) + timedelta(days=number)


# --------------------------------------------------------------------------- figures


def rate_bps(delivered: int, finished: int) -> int | None:
    """Delivered ÷ finished in basis points; ``None`` with nothing finished."""
    return round(delivered * 10_000 / finished) if finished else None


def back_per_taka_x100(sales: int, commission: int) -> int | None:
    """ "৳ back per ৳1" × 100 (delivered sales ÷ commission)."""
    return round(sales * 100 / commission) if commission else None


def change(
    current: int | None,
    previous: int | None,
    *,
    lower_is_better: bool = False,
    points: bool = False,
) -> dict[str, Any]:
    """Change vs the previous period. ``new`` when the previous value is 0 (never a
    percentage); ``good`` is green for the seller (lower cost is good). ``points``
    gives a rate's change in percentage points instead of a percentage."""
    if current is None or previous is None:
        return {"pct": None, "points": None, "new": False, "good": None}
    if points:
        diff = round((current - previous) / 100)
        good = None if diff == 0 else (diff < 0) == lower_is_better
        return {"pct": None, "points": diff, "new": False, "good": good}
    if previous == 0:
        return {"pct": None, "points": None, "new": current > 0, "good": None}
    pct = round((current - previous) * 100 / previous)
    good = None if pct == 0 else (pct < 0) == lower_is_better
    return {"pct": pct, "points": None, "new": False, "good": good}


def median(values: Sequence[int]) -> float | None:
    ordered = sorted(values)
    if not ordered:
        return None
    mid = len(ordered) // 2
    return float(ordered[mid]) if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def chip(orders: int, finished: int, delivered: int, median_orders: float | None) -> str:
    """Quality chip (A8), checked in this order."""
    if orders < 5:
        return "TOO_EARLY"
    rate = rate_bps(delivered, finished)
    if rate is not None and rate < 7_500:
        return "CHECK_RETURNS"
    if rate is not None and rate >= 8_500:
        if median_orders is not None and orders >= median_orders:
            return "STAR"
        return "PROMISING"
    return "STEADY"


@dataclass
class Totals:
    orders: int = 0
    delivered: int = 0
    returned: int = 0
    cancelled: int = 0
    lost: int = 0
    sales_paisa: int = 0
    commission_paisa: int = 0
    commission_paid_paisa: int = 0

    @property
    def finished(self) -> int:
        return self.delivered + self.returned + self.lost

    @property
    def on_way(self) -> int:
        return max(self.orders - self.finished - self.cancelled, 0)

    @property
    def rate(self) -> int | None:
        return rate_bps(self.delivered, self.finished)

    def add(self, other: Totals) -> None:
        self.orders += other.orders
        self.delivered += other.delivered
        self.returned += other.returned
        self.cancelled += other.cancelled
        self.lost += other.lost
        self.sales_paisa += other.sales_paisa
        self.commission_paisa += other.commission_paisa
        self.commission_paid_paisa += other.commission_paid_paisa

    def view(self) -> dict[str, Any]:
        return {
            "orders": self.orders,
            "delivered": self.delivered,
            "returned": self.returned,
            "cancelled": self.cancelled,
            "lost": self.lost,
            "on_way": self.on_way,
            "finished": self.finished,
            "delivery_rate_bps": self.rate,
            "sales_paisa": self.sales_paisa,
            "commission_paisa": self.commission_paisa,
            "commission_paid_paisa": self.commission_paid_paisa,
            "commission_due_paisa": self.commission_paisa - self.commission_paid_paisa,
            "back_per_taka_x100": back_per_taka_x100(self.sales_paisa, self.commission_paisa),
            "cost_per_delivered_paisa": (
                round(self.commission_paisa / self.delivered) if self.delivered else None
            ),
        }


# --------------------------------------------------------------------------- SQL


def epoch_seconds(column: Any, dialect: str) -> Any:
    if dialect == "postgresql":
        # Floor first: a cast rounds, and 23:59:59.6 would become the next day.
        return sa.cast(sa.func.floor(sa.extract("epoch", column)), sa.BigInteger)
    return sa.cast(sa.func.strftime("%s", column), sa.Integer)


def dhaka_day(column: Any, dialect: str) -> Any:
    return (epoch_seconds(column, dialect) + DHAKA_OFFSET_S) // DAY_S


def dhaka_hour(column: Any, dialect: str) -> Any:
    return ((epoch_seconds(column, dialect) + DHAKA_OFFSET_S) % DAY_S) // 3600


def dialect_of(db: AsyncSession) -> str:
    return db.bind.dialect.name if db.bind is not None else ""


def commission_per_attribution(
    seller: uuid.UUID, since: datetime, *, expected: bool = False
) -> Any:
    """Commission + bonus (not VOID) and the paid part, per attribution. A commission is
    made after its order, so ``created_at >= since`` keeps every one of the period.
    ``expected``: an order still on its way counts what it will bring, as its page says."""
    amount: Any = MarketCommission.commission_paisa + MarketCommission.bonus_paisa
    if expected:
        quote = MarketCommission.expected_quote
        amount = sa.case(
            (
                MarketCommission.state.in_([state.value for state in OPEN_STATES]),
                sa.func.coalesce(quote["commission_paisa"].as_integer(), 0)
                + sa.func.coalesce(quote["bonus_paisa"].as_integer(), 0),
            ),
            else_=amount,
        )
    live = MarketCommission.state != CommissionState.VOID.value
    return (
        sa.select(
            MarketCommission.attribution_id.label("attribution_id"),
            sa.func.sum(sa.case((live, amount), else_=0)).label("amount"),
            sa.func.sum(sa.case((MarketCommission.state.in_(PAID), amount), else_=0)).label("paid"),
        )
        .where(
            MarketCommission.seller_tenant_id == seller,
            MarketCommission.created_at >= since,
        )
        .group_by(MarketCommission.attribution_id)
        .subquery("comm")
    )


OUTCOMES = ("delivered", "returned", "cancelled", "lost", "sales", "commission", "paid")


def order_outcome(attribution: Any, order: Any, comm: Any) -> list[Any]:
    """One order's :data:`OUTCOMES`: 0/1 flags and its money (the A2 definitions)."""
    status = attribution.last_consignment_status
    is_delivered = status.in_(DELIVERED)
    is_cancelled = sa.and_(
        sa.or_(status.is_(None), ~status.in_(DELIVERED + RETURNED + LOST)),
        sa.or_(status.in_(CANCELLED), order.status == "CANCELLED"),
    )
    amount = sa.func.coalesce(comm.c.amount, 0)
    paid = sa.func.coalesce(comm.c.paid, 0)
    values = (
        sa.case((is_delivered, 1), else_=0),
        sa.case((status.in_(RETURNED), 1), else_=0),
        sa.case((is_cancelled, 1), else_=0),
        sa.case((status.in_(LOST), 1), else_=0),
        sa.case((is_delivered, attribution.item_revenue_paisa), else_=0),
        sa.case((is_delivered, amount), else_=0),
        sa.case((is_delivered, paid), else_=0),
    )
    return [value.label(name) for name, value in zip(OUTCOMES, values, strict=True)]


def outcome_columns(comm: Any) -> list[Any]:
    """orders, then every one of :data:`OUTCOMES` (SQL sums)."""
    from app.orders.models import Order

    return [
        sa.func.count().label("orders"),
        *(
            sa.func.sum(column.element).label(column.name)
            for column in order_outcome(MarketOrderAttribution, Order, comm)
        ),
    ]


def base_from(stmt: Any, comm: Any) -> Any:
    from app.orders.models import Order

    return (
        stmt.select_from(MarketOrderAttribution)
        .outerjoin(comm, comm.c.attribution_id == MarketOrderAttribution.id)
        .outerjoin(Order, Order.id == MarketOrderAttribution.order_id)
    )


def scope(
    stmt: Any,
    seller: uuid.UUID,
    since: datetime,
    until: datetime,
    *,
    listing_id: uuid.UUID | None = None,
    creator_id: uuid.UUID | None = None,
    contract_ids: Iterable[uuid.UUID] | None = None,
) -> Any:
    stmt = stmt.where(
        MarketOrderAttribution.seller_tenant_id == seller,
        MarketOrderAttribution.status == AttributionStatus.ACTIVE.value,
        MarketOrderAttribution.order_created_at >= since,
        MarketOrderAttribution.order_created_at < until,
    )
    if listing_id is not None:
        stmt = stmt.where(MarketOrderAttribution.listing_id == listing_id)
    if creator_id is not None:
        stmt = stmt.where(MarketOrderAttribution.creator_tenant_id == creator_id)
    if contract_ids is not None:
        stmt = stmt.where(MarketOrderAttribution.contract_id.in_(list(contract_ids)))
    return stmt


def totals_of(row: Any) -> Totals:
    return Totals(
        orders=int(row.orders or 0),
        delivered=int(row.delivered or 0),
        returned=int(row.returned or 0),
        cancelled=int(row.cancelled or 0),
        lost=int(getattr(row, "lost", 0) or 0),
        sales_paisa=int(row.sales or 0),
        commission_paisa=int(row.commission or 0),
        commission_paid_paisa=int(row.paid or 0),
    )


async def aggregate(
    db: AsyncSession,
    seller: uuid.UUID,
    since: datetime,
    until: datetime,
    group_by: Sequence[Any] = (),
    *,
    listing_id: uuid.UUID | None = None,
    creator_id: uuid.UUID | None = None,
    contract_ids: Iterable[uuid.UUID] | None = None,
) -> list[tuple[tuple[Any, ...], Totals]]:
    """One GROUP BY over the seller's creator orders: ``[(group key, Totals)]``."""
    comm = commission_per_attribution(seller, since)
    stmt = sa.select(*group_by, *outcome_columns(comm))
    stmt = base_from(stmt, comm)
    stmt = scope(
        stmt,
        seller,
        since,
        until,
        listing_id=listing_id,
        creator_id=creator_id,
        contract_ids=contract_ids,
    )
    if group_by:
        stmt = stmt.group_by(*group_by)
    rows = (await db.execute(stmt)).all()
    n = len(group_by)
    return [(tuple(row[:n]), totals_of(row)) for row in rows]


#: The breakdowns of :func:`breakdowns`: name -> (its key columns, this period only).
_BREAKDOWNS: dict[str, tuple[tuple[str, ...], bool]] = {
    "creator": (("is_current", "creator", "listing"), False),
    "time": (("is_current", "day", "hour"), False),
    "method": (("method",), True),
    "district": (("district",), True),
    "contract": (("contract", "creator", "is_link"), True),
}


async def breakdowns(
    db: AsyncSession,
    seller: uuid.UUID,
    w: Window,
    *,
    listing_id: uuid.UUID | None = None,
) -> dict[str, list[tuple[tuple[str | None, ...], Totals]]]:
    """Every breakdown the Analytics page needs, in one round trip.

    The database is ~180 ms away, so one :func:`aggregate` per split made the page take
    seconds. Here the period's orders (and the one before) are read once in a CTE and
    each split is a GROUP BY over it, joined with UNION ALL. Keys come back as text.
    """
    from app.orders.models import Order

    comm = commission_per_attribution(seller, w.prev_start)
    dialect = dialect_of(db)
    a = MarketOrderAttribution
    base = scope(
        base_from(
            sa.select(
                sa.case((a.order_created_at >= w.start, 1), else_=0).label("is_current"),
                a.creator_tenant_id.label("creator"),
                a.listing_id.label("listing"),
                a.contract_id.label("contract"),
                a.method.label("method"),
                a.district.label("district"),
                sa.case((a.method.in_(LINK_METHODS), 1), else_=0).label("is_link"),
                sa.cast(dhaka_day(a.order_created_at, dialect), sa.Integer).label("day"),
                sa.cast(dhaka_hour(a.order_created_at, dialect), sa.Integer).label("hour"),
                *order_outcome(a, Order, comm),
            ),
            comm,
        ),
        seller,
        w.prev_start,
        w.end,
        listing_id=listing_id,
    ).cte("base")
    sums = [
        sa.func.count().label("orders"),
        *(sa.func.sum(base.c[name]).label(name) for name in OUTCOMES),
    ]
    parts = []
    for name, (keys, current_only) in _BREAKDOWNS.items():
        columns = [sa.cast(base.c[k], sa.String) for k in keys]
        columns += [sa.cast(sa.null(), sa.String)] * (3 - len(keys))
        part = sa.select(
            sa.literal(name).label("name"),
            *(c.label(f"k{i}") for i, c in enumerate(columns)),
            *sums,
        ).group_by(*(base.c[k] for k in keys))
        parts.append(part.where(base.c.is_current == 1) if current_only else part)
    out: dict[str, list[tuple[tuple[str | None, ...], Totals]]] = {n: [] for n in _BREAKDOWNS}
    for row in (await db.execute(sa.union_all(*parts))).all():
        n = len(_BREAKDOWNS[row.name][0])
        out[row.name].append(((row.k0, row.k1, row.k2)[:n], totals_of(row)))
    return out


async def totals(
    db: AsyncSession,
    seller: uuid.UUID,
    since: datetime,
    until: datetime,
    **filters: Any,
) -> Totals:
    rows = await aggregate(db, seller, since, until, **filters)
    return rows[0][1] if rows else Totals()


# --------------------------------------------------------------------------- insights

#: A4 thresholds (also read by the tests, just under and just over).
MIN_ORDERS = 10
TOP_SHARE_MIN_ORDERS = 10
TOP_SHARE_BPS = 3_000
METHOD_MIN_FINISHED = 10
METHOD_GAP_POINTS = 8
BEST_TIME_MIN_ORDERS = 20
DISTRICT_MIN_FINISHED = 8
DISTRICT_GAP_POINTS = 10
CHECK_MIN_FINISHED = 5
CHECK_RATE_BPS = 7_500
QUIET_DAYS = 14
RISING_MIN_ORDERS = 5
RISING_PCT = 50
MAX_INSIGHTS = 3


@dataclass
class CreatorFacts:
    creator_tenant_id: uuid.UUID
    name: str
    current: Totals
    previous: Totals


@dataclass
class InsightFacts:
    days: int
    total: Totals
    creators: list[CreatorFacts]
    code: Totals
    link: Totals
    best_slot: tuple[int, int] | None  # (weekday 0 = Saturday, slot index)
    districts: list[tuple[str, Totals]]
    quiet: list[tuple[uuid.UUID, str, int]]  # (creator, name, days since last order)


def _points(a: int | None, b: int | None) -> float:
    return ((a or 0) - (b or 0)) / 100


def insights(facts: InsightFacts) -> list[dict[str, Any]]:
    """Up to 3 ``{code, params, action}`` from the A4 rules, in order. The client words
    them in EN/BN; nothing here is invented."""
    total = facts.total
    if total.orders < MIN_ORDERS:
        return [
            {
                "code": "TOO_FEW",
                "params": {"orders": total.orders},
                "action": {"kind": "PERIOD", "days": 90 if facts.days >= 30 else 30},
            }
        ]
    out: list[dict[str, Any]] = []

    def creator_ref(c: CreatorFacts) -> dict[str, Any]:
        return {"creator_tenant_id": str(c.creator_tenant_id), "creator": c.name}

    # 1. Top creator's share of sales.
    if total.orders >= TOP_SHARE_MIN_ORDERS and total.sales_paisa > 0 and facts.creators:
        top = max(facts.creators, key=lambda c: c.current.sales_paisa)
        share = round(top.current.sales_paisa * 10_000 / total.sales_paisa)
        if share >= TOP_SHARE_BPS:
            out.append(
                {
                    "code": "TOP_SHARE",
                    "params": {**creator_ref(top), "share_pct": round(share / 100)},
                    "action": {
                        "kind": "INVITE_SIMILAR",
                        "creator_tenant_id": str(top.creator_tenant_id),
                    },
                }
            )
    # 2. Code vs link delivery gap.
    if facts.code.finished >= METHOD_MIN_FINISHED and facts.link.finished >= METHOD_MIN_FINISHED:
        gap = _points(facts.code.rate, facts.link.rate)
        if abs(gap) >= METHOD_GAP_POINTS:
            out.append(
                {
                    "code": "CODE_VS_LINK",
                    "params": {
                        "better": "CODE" if gap > 0 else "LINK",
                        "code_rate_pct": round((facts.code.rate or 0) / 100),
                        "link_rate_pct": round((facts.link.rate or 0) / 100),
                    },
                    "action": {"kind": "BRIEF_TIP"},
                }
            )
    # 3. Best day and time.
    if total.orders >= BEST_TIME_MIN_ORDERS and facts.best_slot is not None:
        day, slot = facts.best_slot
        out.append(
            {
                "code": "BEST_TIME",
                "params": {"weekday": day, "slot": slot},
                "action": {"kind": "MESSAGE_CREATORS"},
            }
        )
    # 4. A district with high returns.
    if total.rate is not None:
        worst: tuple[str, Totals] | None = None
        for name, t in facts.districts:
            if (
                t.finished >= DISTRICT_MIN_FINISHED
                and t.rate is not None
                and _points(total.rate, t.rate) >= DISTRICT_GAP_POINTS
                and (worst is None or t.rate < (worst[1].rate or 0))
            ):
                worst = (name, t)
        if worst is not None:
            out.append(
                {
                    "code": "DISTRICT_RETURNS",
                    "params": {
                        "district": worst[0],
                        "rate_pct": round((worst[1].rate or 0) / 100),
                        "average_pct": round(total.rate / 100),
                    },
                    "action": {"kind": "COURIER_TIP"},
                }
            )
    # 5. A creator to check.
    checks = [
        c
        for c in facts.creators
        if c.current.finished >= CHECK_MIN_FINISHED
        and c.current.rate is not None
        and c.current.rate < CHECK_RATE_BPS
    ]
    if checks:
        c = min(checks, key=lambda c: c.current.rate or 0)
        out.append(
            {
                "code": "CREATOR_CHECK",
                "params": {**creator_ref(c), "rate_pct": round((c.current.rate or 0) / 100)},
                "action": {"kind": "OPEN_CREATOR", "creator_tenant_id": str(c.creator_tenant_id)},
            }
        )
    # 6. A creator gone quiet.
    if facts.quiet:
        tid, name, days_quiet = max(facts.quiet, key=lambda q: q[2])
        out.append(
            {
                "code": "CREATOR_QUIET",
                "params": {"creator_tenant_id": str(tid), "creator": name, "days": days_quiet},
                "action": {"kind": "MESSAGE", "creator_tenant_id": str(tid)},
            }
        )
    # 7. A rising creator.
    rising = [
        c
        for c in facts.creators
        if c.current.orders >= RISING_MIN_ORDERS
        and c.previous.orders > 0
        and (c.current.orders - c.previous.orders) * 100 >= RISING_PCT * c.previous.orders
    ]
    if rising:
        c = max(rising, key=lambda c: c.current.orders / c.previous.orders)
        out.append(
            {
                "code": "RISING",
                "params": {
                    **creator_ref(c),
                    "pct": round((c.current.orders - c.previous.orders) * 100 / c.previous.orders),
                },
                "action": {"kind": "INVITE_ANOTHER", "creator_tenant_id": str(c.creator_tenant_id)},
            }
        )
    return out[:MAX_INSIGHTS]
