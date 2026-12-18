"""Settled creator deals per shop between two moments.

The one definition of "settled" for the pricing preview and the ad bonus: commission
statements both sides closed, sponsored posts released and hires settled, less what came
back in the same period (statement clawbacks, hire money refunded at the recheck).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.tenancy import allow_cross_tenant

__all__ = ["settled_deals"]


async def settled_deals(
    db: AsyncSession, start: datetime, end: datetime
) -> dict[uuid.UUID, tuple[int, int]]:
    """``{shop: (paisa, deals)}`` for ``start <= settled < end``; never below zero.

    Amounts are the creators' prices, before ecomsbd's fee.
    """
    from app.hires.models import HireSettlement
    from app.market.sponsor_models import MarketSponsorship
    from app.market_ledger.models import MarketStatement, StatementState

    def between(column: Any) -> Any:
        return sa.and_(column >= start, column < end)

    count, total = sa.func.count(), sa.func.sum
    queries: list[tuple[sa.Select[Any], int]] = [
        (
            sa.select(
                MarketStatement.seller_tenant_id,
                total(
                    MarketStatement.gross_paisa
                    + MarketStatement.tds_paisa
                    - MarketStatement.clawback_paisa
                ),
                count,
            )
            .where(
                MarketStatement.state == StatementState.SETTLED,
                between(MarketStatement.confirmed_at),
            )
            .group_by(MarketStatement.seller_tenant_id),
            1,
        ),
        (
            sa.select(
                MarketSponsorship.seller_tenant_id, total(MarketSponsorship.released_paisa), count
            )
            .where(MarketSponsorship.released_paisa > 0, between(MarketSponsorship.ended_at))
            .group_by(MarketSponsorship.seller_tenant_id),
            1,
        ),
        (
            sa.select(
                HireSettlement.seller_tenant_id,
                total(HireSettlement.gross_paisa + HireSettlement.kill_fee_paisa),
                count,
            )
            .where(between(HireSettlement.settled_at))
            .group_by(HireSettlement.seller_tenant_id),
            1,
        ),
        (
            sa.select(
                HireSettlement.seller_tenant_id,
                total(HireSettlement.holdback_refund_paisa),
                sa.literal(0),
            )
            .where(HireSettlement.holdback_refund_paisa > 0, between(HireSettlement.rechecked_at))
            .group_by(HireSettlement.seller_tenant_id),
            -1,
        ),
    ]
    paisa: dict[uuid.UUID, int] = defaultdict(int)
    deals: dict[uuid.UUID, int] = defaultdict(int)
    with allow_cross_tenant("settled creator deals of every shop"):
        for query, sign in queries:
            for tenant_id, amount, rows in (await db.execute(query)).all():
                paisa[tenant_id] += sign * int(amount or 0)
                deals[tenant_id] += int(rows)
    return {tenant_id: (max(0, amount), deals[tenant_id]) for tenant_id, amount in paisa.items()}
