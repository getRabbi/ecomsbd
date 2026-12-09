"""The live campaign dashboard (V6 spec §5, §6.4 ``GET /campaigns/{id}/dashboard``, WP-H3.5).

For each hire of one of the seller's campaigns: the creator, the step, verified views
from the newest stored snapshot (never a live API call), clicks on the hire's own
link (the link's counters, which retention never shrinks), orders through its code or
link and its CPA part, and the money: what was spent (settled) or committed (funded,
not settled yet). Totals add up the rows; the clients divide for cost per 1,000
views, per click and per order. Both kinds of rows refresh through the HIRE realtime
topic (every reading touches the deliverable).
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import MarketCommission
from app.db.tenancy import allow_cross_tenant
from app.hires.models import STARTED, Hire, HireOrder, HireSettlement
from app.market.deal_models import MarketTrackingLink
from app.metrics.models import MetricSnapshot

__all__ = ["campaign_dashboard", "per_unit"]


def per_unit(spent_paisa: int, units: int, per: int = 1) -> int | None:
    """Paisa per ``per`` units (``None`` without units), rounded down."""
    if units <= 0:
        return None
    return spent_paisa * per // units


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
        hire_id: (int(v or 0), read_at, level)
        for hire_id, v, read_at, level in (
            await db.execute(
                sa.select(
                    MetricSnapshot.hire_id,
                    MetricSnapshot.views,
                    MetricSnapshot.read_at,
                    MetricSnapshot.source_level,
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
    items = []
    for hire in hires:
        record = settled.get(hire.id)
        if record is not None:
            spent, committed = record.gross_paisa + record.fee_seller_paisa, 0
        elif hire.state in STARTED:
            spent, committed = 0, hire.funding_paisa + hire.seller_fee_paisa
        else:
            spent = committed = 0
        seen, read_at, level = views.get(hire.id, (0, None, None))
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
                "clicks": total,
                "clicks_human": human,
                "orders": order_count,
                "spent_paisa": spent,
                "committed_paisa": committed,
                "per_1000_views_paisa": per_unit(spent or committed, seen, 1000),
                "per_click_paisa": per_unit(spent or committed, human),
                "per_order_paisa": per_unit(spent or committed, order_count),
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
    return out
