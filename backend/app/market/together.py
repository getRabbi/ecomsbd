"""What a shop and its creators did together (seller final): the orders of the last 30 days
and the job that is open now. "Working with you" is a running contract, or a job the creator
said yes to that was not cancelled."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.attribution.models import MarketOrderAttribution
from app.hires.models import Hire, HireState
from app.market import analytics as an
from app.market.deal_models import ContractStatus, MarketContract

__all__ = ["DAYS", "contracts_with", "jobs_with", "open_job", "results"]

DAYS = 30
#: Nothing more happens on these.
_OVER = (
    HireState.SETTLED,
    HireState.DECLINED,
    HireState.EXPIRED,
    HireState.CANCELLED,
    HireState.RESOLVED,
)


def contracts_with(seller: uuid.UUID) -> sa.Select[Any]:
    """The creators with a running contract of this shop."""
    return sa.select(MarketContract.creator_tenant_id).where(
        MarketContract.seller_tenant_id == seller,
        MarketContract.status.in_((ContractStatus.ACTIVE, ContractStatus.PAUSED)),
    )


def jobs_with(seller: uuid.UUID) -> sa.Select[Any]:
    """The creators who took a job of this shop."""
    return sa.select(Hire.creator_tenant_id).where(
        Hire.seller_tenant_id == seller,
        Hire.accepted_at.is_not(None),
        Hire.state != HireState.CANCELLED,
    )


async def results(
    db: AsyncSession, seller: uuid.UUID, creators: Collection[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The orders each of them brought in the last :data:`DAYS` days, as Analytics counts
    them. A creator without one is not in the answer."""
    if not creators:
        return {}
    w = an.window(DAYS)
    who = MarketOrderAttribution.creator_tenant_id
    rows = await an.aggregate(db, seller, w.start, w.end, [who])
    return {
        key[0]: {
            "days": DAYS,
            "orders": t.orders,
            "delivered": t.delivered,
            "returned": t.returned,
            "finished": t.finished,
            "sales_paisa": t.sales_paisa,
            "commission_paisa": t.commission_paisa,
        }
        for key, t in rows
        if key[0] in creators
    }


async def open_job(
    db: AsyncSession, seller: uuid.UUID, creator: uuid.UUID
) -> dict[str, Any] | None:
    """The newest offer or job between them that is not over."""
    row = (
        await db.execute(
            sa.select(Hire.id, Hire.title, Hire.state, Hire.respond_by)
            .where(
                Hire.seller_tenant_id == seller,
                Hire.creator_tenant_id == creator,
                Hire.state.not_in(_OVER),
            )
            .order_by(Hire.created_at.desc())
            .limit(1)
        )
    ).first()
    return dict(row._mapping) if row else None
