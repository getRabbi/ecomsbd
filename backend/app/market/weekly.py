"""The creator section of a shop's Friday summary (V5 §3.15, §5.4, WP-M6.2).

"Weekly creator ROI": for the summary's Dhaka week, the orders creators
brought (attributed), delivered and returned, the sales and what the seller
paid for them (commission + platform fee), the cost per delivered order next
to the shop's ad cost per delivered order, the contribution left after
commission (current profit snapshots) and the creator with the most delivered
orders. ``None`` when creators did nothing for the shop that week, so a shop
without creators sees the summary it always had.

Aggregates only, read in the shop's own session (the ``PartyOwned`` guard
keeps them to its rows); never a customer, never a creator's payout detail.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import MarketCommission
from app.core.clock import business_day_bounds
from app.reviews.nightly import delivered_clause, failed_clause

__all__ = ["creator_week"]


async def creator_week(
    db: AsyncSession,
    *,
    seller_tenant_id: uuid.UUID,
    start: date,
    end: date,
    ad_spend_paisa: int = 0,
    shop_delivered: int = 0,
) -> dict[str, Any] | None:
    from app.creators.models import CreatorProfile
    from app.db.tenancy import allow_cross_tenant
    from app.profit.models import ProfitSnapshot

    since, _ = business_day_bounds(start)
    _, until = business_day_bounds(end)
    c = MarketCommission
    own = c.seller_tenant_id == seller_tenant_id
    attributed = int(
        await db.scalar(
            sa.select(sa.func.count(sa.distinct(c.order_id))).where(
                own, c.created_at >= since, c.created_at < until
            )
        )
        or 0
    )
    earned = sa.and_(own, delivered_clause(), c.earned_at >= since, c.earned_at < until)
    delivered, sales, cost = (
        await db.execute(
            sa.select(
                sa.func.count(sa.distinct(c.order_id)),
                sa.func.coalesce(sa.func.sum(c.base_paisa), 0),
                sa.func.coalesce(sa.func.sum(c.seller_cost_paisa), 0),
            ).where(earned)
        )
    ).one()
    returned = int(
        await db.scalar(
            sa.select(sa.func.count(sa.distinct(c.order_id))).where(
                own, failed_clause(), c.voided_at >= since, c.voided_at < until
            )
        )
        or 0
    )
    delivered, sales, cost = int(delivered or 0), int(sales or 0), int(cost or 0)
    if attributed == 0 and delivered == 0 and returned == 0:
        return None
    net = int(
        await db.scalar(
            sa.select(
                sa.func.coalesce(sa.func.sum(ProfitSnapshot.contribution_profit_paisa), 0)
            ).where(
                ProfitSnapshot.is_current.is_(True),
                ProfitSnapshot.order_id.in_(sa.select(c.order_id).where(earned)),
            )
        )
        or 0
    )
    top = (
        await db.execute(
            sa.select(c.creator_tenant_id, sa.func.count(sa.distinct(c.order_id)).label("n"))
            .where(earned)
            .group_by(c.creator_tenant_id)
            .order_by(sa.desc("n"), c.creator_tenant_id)
            .limit(1)
        )
    ).first()
    top_creator = None
    if top is not None:
        with allow_cross_tenant("friday summary: the top creator's public name"):
            profile = await db.scalar(
                sa.select(CreatorProfile).where(CreatorProfile.tenant_id == top[0])
            )
        if profile is not None:
            top_creator = {
                "name": profile.display_name,
                "handle": profile.handle,
                "delivered": int(top[1]),
            }
    return {
        "attributed_orders": attributed,
        "delivered_orders": delivered,
        "returned_orders": returned,
        "sales_paisa": sales,
        "commission_cost_paisa": cost,
        "cost_per_delivered_paisa": cost // delivered if delivered else None,
        "ad_cost_per_delivered_paisa": (
            ad_spend_paisa // shop_delivered if ad_spend_paisa and shop_delivered else None
        ),
        "net_contribution_paisa": net,
        "top_creator": top_creator,
    }
