"""The live campaign dashboard (V6 spec §5, §6.4 ``GET /campaigns/{id}/dashboard``, WP-H3.5).

For each hire of one of the seller's campaigns: the creator, the step, verified views
from the newest stored snapshot (never a live API call), clicks on the hire's own
link (the link's counters, which retention never shrinks), orders through its code or
link and its CPA part, and the money: what was spent (settled) or committed (funded,
not settled yet). Totals add up the rows; the clients divide for cost per 1,000
views, per click and per order. Both kinds of rows refresh through the HIRE realtime
topic (every reading touches the deliverable). A platform whose numbers a shop may not see
(``shop_sees_numbers`` in its manifest) looks like one that has not been read yet.

:func:`sales_of` is the sales side: what the shop's own orders say about a hire. It comes
from the hire's link, its code and its CPA contract only. A view, a like or a comment is
never turned into an order.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.attribution.models import AttributionStatus, MarketOrderAttribution
from app.commissions.models import OPEN_STATES, CommissionState, MarketCommission
from app.db.tenancy import allow_cross_tenant
from app.hires.models import STARTED, Hire, HireDeliverable, HireOrder, HireSettlement
from app.market.deal_models import MarketTrackingLink
from app.metrics.models import MetricSnapshot
from app.metrics.tracking import engagement_bps
from app.orders.models import Order, OrderStatus
from app.social.port import withheld_from_shops

__all__ = ["campaign_dashboard", "per_unit", "sales_of", "sales_view"]


def per_unit(spent_paisa: int, units: int, per: int = 1) -> int | None:
    """Paisa per ``per`` units (``None`` without units), rounded down."""
    if units <= 0:
        return None
    return spent_paisa * per // units


def _ratio_bps(part: int, whole: int) -> int | None:
    return part * 10_000 // whole if whole > 0 else None


async def sales_of(db: AsyncSession, hires: list[Hire]) -> dict[uuid.UUID, dict[str, int]]:
    """Per hire, from the shop's orders: attributed orders that were not cancelled, those
    completed (or, on a CPA part, earned), their item revenue, and the CPA commission owed
    for them. For the shop only: the creator sees its commissions elsewhere."""
    out = {
        h.id: {"orders": 0, "confirmed": 0, "revenue_paisa": 0, "commission_paisa": 0}
        for h in hires
    }
    if not hires:
        return out
    shops = {h.seller_tenant_id for h in hires}
    completed = sa.case((Order.status == OrderStatus.COMPLETED, 1), else_=0)
    rows = await db.execute(
        sa.select(
            HireOrder.hire_id,
            sa.func.count(),
            sa.func.sum(completed),
            sa.func.sum(HireOrder.item_revenue_paisa),
        )
        .join(Order, Order.id == HireOrder.order_id)
        .where(
            HireOrder.hire_id.in_(list(out)),
            Order.tenant_id.in_(shops),
            Order.status != OrderStatus.CANCELLED,
        )
        .group_by(HireOrder.hire_id)
    )
    for hire_id, count, done, revenue in rows.tuples().all():
        sums = out[hire_id]
        sums["orders"] += int(count or 0)
        sums["confirmed"] += int(done or 0)
        sums["revenue_paisa"] += int(revenue or 0)
    by_contract = {h.v5_contract_id: h.id for h in hires if h.v5_contract_id}
    if not by_contract:
        return out
    earned = MarketCommission.state.not_in([*OPEN_STATES, CommissionState.VOID])
    with allow_cross_tenant("hire dashboard: sales through the hires' CPA contracts"):
        cpa = await db.execute(
            sa.select(
                MarketOrderAttribution.contract_id,
                sa.func.count(),
                sa.func.sum(sa.case((earned, 1), else_=0)),
                sa.func.sum(MarketOrderAttribution.item_revenue_paisa),
                sa.func.sum(MarketCommission.commission_paisa + MarketCommission.bonus_paisa),
            )
            .join(MarketCommission, MarketCommission.attribution_id == MarketOrderAttribution.id)
            .where(
                MarketOrderAttribution.contract_id.in_(list(by_contract)),
                MarketOrderAttribution.status == AttributionStatus.ACTIVE,
                MarketCommission.state != CommissionState.VOID,
            )
            .group_by(MarketOrderAttribution.contract_id)
        )
        for contract_id, count, done, revenue, commission in cpa.tuples().all():
            sums = out[by_contract[contract_id]]
            sums["orders"] += int(count or 0)
            sums["confirmed"] += int(done or 0)
            sums["revenue_paisa"] += int(revenue or 0)
            sums["commission_paisa"] += int(commission or 0)
    return out


def sales_view(sales: dict[str, int], *, clicks_human: int, money_paisa: int) -> dict[str, Any]:
    """The sales columns. ``roi_bps`` counts everything the shop pays for the hire: its
    price with the fee, and the CPA commission. It is about revenue, not profit."""
    cost = money_paisa + sales["commission_paisa"]
    revenue = sales["revenue_paisa"]
    return {
        "orders_confirmed": sales["confirmed"],
        "revenue_paisa": revenue,
        "commission_paisa": sales["commission_paisa"],
        "conversion_bps": _ratio_bps(sales["orders"], clicks_human),
        "roi_bps": _ratio_bps(revenue - cost, cost) if sales["orders"] else None,
    }


async def campaign_dashboard(
    db: AsyncSession, hires: list[Hire], cards: dict[uuid.UUID, dict[str, Any]]
) -> dict[str, Any]:
    ids = [h.id for h in hires]
    if not ids:
        return {"items": [], "totals": _totals([])}
    newest = (
        sa.select(
            MetricSnapshot.hire_id,
            sa.func.max(MetricSnapshot.read_at).label("read_at"),
        )
        .where(MetricSnapshot.hire_id.in_(ids), MetricSnapshot.available.is_(True))
        .group_by(MetricSnapshot.hire_id)
        .subquery()
    )
    views = {
        hire_id: (int(v or 0), read_at, level, likes, comments, shares)
        for hire_id, v, read_at, level, likes, comments, shares in (
            await db.execute(
                sa.select(
                    MetricSnapshot.hire_id,
                    MetricSnapshot.views,
                    MetricSnapshot.read_at,
                    MetricSnapshot.source_level,
                    MetricSnapshot.likes,
                    MetricSnapshot.comments,
                    MetricSnapshot.shares,
                ).join(
                    newest,
                    sa.and_(
                        newest.c.hire_id == MetricSnapshot.hire_id,
                        newest.c.read_at == MetricSnapshot.read_at,
                    ),
                )
            )
        ).tuples()
    }
    links = {
        link_id: (int(total or 0), int(human or 0))
        for link_id, total, human in (
            await db.execute(
                sa.select(
                    MarketTrackingLink.id,
                    MarketTrackingLink.clicks_total,
                    MarketTrackingLink.clicks_human,
                ).where(MarketTrackingLink.id.in_([h.link_id for h in hires if h.link_id]))
            )
        ).tuples()
    }
    orders = dict(
        (
            await db.execute(
                sa.select(HireOrder.hire_id, sa.func.count())
                .where(HireOrder.hire_id.in_(ids))
                .group_by(HireOrder.hire_id)
            )
        )
        .tuples()
        .all()
    )
    contracts = [h.v5_contract_id for h in hires if h.v5_contract_id]
    cpa: dict[uuid.UUID, int] = {}
    if contracts:
        with allow_cross_tenant("hire dashboard: orders through the hires' CPA contracts"):
            cpa = dict(
                (
                    await db.execute(
                        sa.select(MarketCommission.contract_id, sa.func.count())
                        .where(MarketCommission.contract_id.in_(contracts))
                        .group_by(MarketCommission.contract_id)
                    )
                )
                .tuples()
                .all()
            )
    settled = {
        r.hire_id: r
        for r in (
            await db.scalars(sa.select(HireSettlement).where(HireSettlement.hire_id.in_(ids)))
        ).all()
    }
    posts = dict(
        (
            await db.execute(
                sa.select(HireDeliverable.hire_id, HireDeliverable.published_url).where(
                    HireDeliverable.hire_id.in_(ids)
                )
            )
        )
        .tuples()
        .all()
    )
    sales = await sales_of(db, hires)
    items = []
    for hire in hires:
        record = settled.get(hire.id)
        if record is not None:
            spent, committed = record.gross_paisa + record.fee_seller_paisa, 0
        elif hire.state in STARTED:
            spent, committed = 0, hire.funding_paisa + hire.seller_fee_paisa
        else:
            spent = committed = 0
        nothing = (0, None, None, None, None, None)
        seen, read_at, level, likes, comments, shares = (
            nothing if withheld_from_shops(hire.platform) else views.get(hire.id, nothing)
        )
        total, human = links.get(hire.link_id, (0, 0)) if hire.link_id else (0, 0)
        order_count = int(orders.get(hire.id, 0)) + int(
            cpa.get(hire.v5_contract_id, 0) if hire.v5_contract_id else 0
        )
        items.append(
            {
                "hire_id": hire.id,
                "creator": cards.get(hire.creator_tenant_id, {}),
                "state": hire.state,
                "format": hire.format,
                "platform": hire.platform,
                "pricing_model": hire.pricing_model,
                "views": seen,
                "views_read_at": read_at,
                "views_level": level,
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "engagement_bps": engagement_bps(seen, likes, comments, shares),
                "published_url": posts.get(hire.id),
                "clicks": total,
                "clicks_human": human,
                "orders": order_count,
                "spent_paisa": spent,
                "committed_paisa": committed,
                "per_1000_views_paisa": per_unit(spent or committed, seen, 1000),
                "per_click_paisa": per_unit(spent or committed, human),
                "per_order_paisa": per_unit(spent or committed, order_count),
                **sales_view(sales[hire.id], clicks_human=human, money_paisa=spent or committed),
            }
        )
    return {"items": items, "totals": _totals(items)}


def _totals(items: list[dict[str, Any]]) -> dict[str, Any]:
    keys = ("views", "clicks", "clicks_human", "orders", "spent_paisa", "committed_paisa")
    out: dict[str, Any] = {k: sum(int(i[k]) for i in items) for k in keys}
    money = out["spent_paisa"] + out["committed_paisa"]
    out["hires"] = len(items)
    out["per_1000_views_paisa"] = per_unit(money, out["views"], 1000)
    out["per_click_paisa"] = per_unit(money, out["clicks_human"])
    out["per_order_paisa"] = per_unit(money, out["orders"])
    for key in ("orders_confirmed", "revenue_paisa", "commission_paisa"):
        out[key] = sum(int(i[key]) for i in items)
    cost = money + out["commission_paisa"]
    out["conversion_bps"] = _ratio_bps(out["orders"], out["clicks_human"])
    out["roi_bps"] = _ratio_bps(out["revenue_paisa"] - cost, cost) if out["orders"] else None
    return out
