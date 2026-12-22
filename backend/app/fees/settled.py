"""Settled creator deals.

The one definition of "settled" for the pricing preview, the ad bonus, the referral reward
and a promotion's return: commission statements both sides closed, sponsored posts released
and hires settled, less hire money refunded at the recheck.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import ensure_utc
from app.db.reads import together
from app.db.tenancy import allow_cross_tenant
from app.fees.quote import DealType

__all__ = ["SettledDeal", "settled_deals", "settled_events", "settled_paisa"]


@dataclass(frozen=True, slots=True)
class SettledDeal:
    tenant_id: uuid.UUID
    creator_tenant_id: uuid.UUID
    at: datetime
    type: DealType
    #: The statement, the sponsored post or the hire.
    id: uuid.UUID
    #: The creator's price, before ecomsbd's fee. Negative on money that came back.
    paisa: int
    #: The fee ecomsbd charged on it, after discounts.
    fee_paisa: int
    #: 0 on money that came back: not another deal.
    count: int = 1


async def settled_events(
    db: AsyncSession, start: datetime, end: datetime, *, shops: Collection[uuid.UUID] | None = None
) -> list[SettledDeal]:
    """Every deal settled in ``start <= at < end``, oldest first (of ``shops``, or all)."""
    from app.hires.models import HireSettlement
    from app.market.sponsor_models import MarketSponsorship
    from app.market_ledger.models import MarketStatement, StatementState

    def wanted(model: Any, column: Any) -> Any:
        inside = sa.and_(column >= start, column < end)
        return inside if shops is None else sa.and_(inside, model.seller_tenant_id.in_(shops))

    out: list[SettledDeal] = []
    with allow_cross_tenant("settled creator deals of many shops"):
        statements = await db.scalars(
            sa.select(MarketStatement).where(
                MarketStatement.state == StatementState.SETTLED,
                wanted(MarketStatement, MarketStatement.confirmed_at),
            )
        )
        for row in statements:
            out.append(
                SettledDeal(
                    row.seller_tenant_id,
                    row.creator_tenant_id,
                    ensure_utc(row.confirmed_at or row.created_at),
                    DealType.COMMISSION,
                    row.id,
                    row.gross_paisa + row.tds_paisa - row.clawback_paisa,
                    row.fee_paisa - row.fee_credit_paisa,
                )
            )
        sponsored = await db.scalars(
            sa.select(MarketSponsorship).where(
                MarketSponsorship.released_paisa > 0,
                wanted(MarketSponsorship, MarketSponsorship.ended_at),
            )
        )
        for post in sponsored:
            out.append(
                SettledDeal(
                    post.seller_tenant_id,
                    post.creator_tenant_id,
                    ensure_utc(post.ended_at or post.created_at),
                    DealType.SPONSOR,
                    post.id,
                    post.released_paisa,
                    post.platform_fee_paisa * post.released_paisa // post.fee_paisa,
                )
            )
        for column in (HireSettlement.settled_at, HireSettlement.rechecked_at):
            recheck = column is HireSettlement.rechecked_at
            hires = await db.scalars(
                sa.select(HireSettlement).where(
                    wanted(HireSettlement, column),
                    HireSettlement.holdback_refund_paisa > 0 if recheck else sa.true(),
                )
            )
            for hire in hires:
                fee_back = int((hire.recheck or {}).get("fee_seller_refund_paisa") or 0)
                out.append(
                    SettledDeal(
                        hire.seller_tenant_id,
                        hire.creator_tenant_id,
                        ensure_utc((hire.rechecked_at if recheck else None) or hire.settled_at),
                        DealType.HIRE,
                        hire.hire_id,
                        fee_back - hire.holdback_refund_paisa if recheck else hire.gross_paisa,
                        -fee_back if recheck else hire.fee_seller_paisa,
                        0 if recheck else 1,
                    )
                )
    return sorted(out, key=lambda deal: deal.at)


async def settled_paisa(
    db: AsyncSession, tenant_id: uuid.UUID, start: datetime, end: datetime
) -> int:
    """One shop's part of :func:`settled_deals` (the paisa), in one read. The two are kept
    the same by ``test_settled_deals_count_the_creators_price_less_what_came_back``."""
    from app.hires.models import HireSettlement
    from app.market.sponsor_models import MarketSponsorship
    from app.market_ledger.models import MarketStatement, StatementState

    def total(model: Any, column: Any, amount: Any, *also: Any) -> sa.Select[Any]:
        return sa.select(sa.func.coalesce(sa.func.sum(amount), 0)).where(
            model.seller_tenant_id == tenant_id, column >= start, column < end, *also
        )

    fee_back = HireSettlement.recheck["fee_seller_refund_paisa"].as_integer()
    parts = await together(
        db,
        total(
            MarketStatement,
            MarketStatement.confirmed_at,
            MarketStatement.gross_paisa
            + MarketStatement.tds_paisa
            - MarketStatement.clawback_paisa,
            MarketStatement.state == StatementState.SETTLED,
        ),
        total(MarketSponsorship, MarketSponsorship.ended_at, MarketSponsorship.released_paisa),
        total(HireSettlement, HireSettlement.settled_at, HireSettlement.gross_paisa),
        total(
            HireSettlement,
            HireSettlement.rechecked_at,
            sa.func.coalesce(fee_back, 0) - HireSettlement.holdback_refund_paisa,
            HireSettlement.holdback_refund_paisa > 0,
        ),
    )
    return max(0, sum(int(part or 0) for part in parts))


async def settled_deals(
    db: AsyncSession, start: datetime, end: datetime
) -> dict[uuid.UUID, tuple[int, int]]:
    """``{shop: (paisa, deals)}`` for ``start <= settled < end``; never below zero."""
    paisa: dict[uuid.UUID, int] = defaultdict(int)
    deals: dict[uuid.UUID, int] = defaultdict(int)
    for deal in await settled_events(db, start, end):
        paisa[deal.tenant_id] += deal.paisa
        deals[deal.tenant_id] += deal.count
    return {tenant_id: (max(0, amount), deals[tenant_id]) for tenant_id, amount in paisa.items()}
