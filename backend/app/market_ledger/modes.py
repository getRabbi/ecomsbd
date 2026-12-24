"""Shared money helpers: settlement mode, adjustment parts, money events (§3.9)."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxTopic, enqueue
from app.core.config import Settings
from app.db.tenancy import allow_cross_tenant
from app.market_ledger.models import SettlementMode

__all__ = ["adjustment_parts", "escrow_sellers", "money_event", "settlement_mode_for"]


async def settlement_mode_for(
    db: AsyncSession, settings: Settings, seller_tenant_id: uuid.UUID
) -> SettlementMode:
    """``ESCROW`` only when the global flag is on, a rail is configured and the
    seller's override (or ``MARKET_SETTLEMENT_MODE``) says so; else ``DIRECT``."""
    held = await escrow_sellers(db, settings, [seller_tenant_id])
    return SettlementMode.ESCROW if held else SettlementMode.DIRECT


async def escrow_sellers(
    db: AsyncSession, settings: Settings, seller_tenant_ids: Collection[uuid.UUID]
) -> set[uuid.UUID]:
    """Which of these sellers pay through ``ESCROW`` (one read for a whole list)."""
    from app.common.feature_flags import FeatureFlagService, FlagKey
    from app.market.models import SellerMarketSettings
    from app.payment_rails.registry import rail_for

    if not seller_tenant_ids or rail_for(settings) is None:
        return set()
    if not await FeatureFlagService(db).is_enabled(FlagKey.MARKET_ESCROW_ENABLED):
        return set()
    with allow_cross_tenant("market settlement: the sellers' mode"):
        rows = await db.execute(
            sa.select(SellerMarketSettings.tenant_id, SellerMarketSettings.settlement_mode).where(
                SellerMarketSettings.tenant_id.in_(seller_tenant_ids)
            )
        )
        own = dict(rows.tuples().all())
    usual = settings.market_settlement_mode or "DIRECT"
    return {
        seller
        for seller in seller_tenant_ids
        if (own.get(seller) or usual).upper() == SettlementMode.ESCROW
    }


def adjustment_parts(adjustment: Any, commission: Any) -> tuple[int, int, int]:
    """``(creator part, tds part, fee part)`` of an adjustment.

    A clawback (or a support void) gives back the whole commission + bonus: the
    creator's part is what they received (net of TDS); TDS and the fee go back
    to the seller. A dispute amount splits its TDS in proportion and carries no
    fee (a dispute outcome is not a sale).
    """
    amount = int(adjustment.amount_paisa)
    gross = int(commission.commission_paisa) + int(commission.bonus_paisa)
    tds = int(commission.tds_paisa)
    if adjustment.kind != "DISPUTE" and amount == gross:
        tds_part = tds
    else:
        tds_part = (tds * amount) // gross if gross > 0 else 0
    tds_part = min(tds_part, amount)
    return amount - tds_part, tds_part, int(adjustment.fee_paisa or 0)


async def money_event(
    db: AsyncSession,
    event: str,
    *,
    seller_tenant_id: uuid.UUID | None,
    creator_tenant_id: uuid.UUID | None = None,
    **ids: Any,
) -> None:
    """One ``market.statement.changed`` event (payload ``event`` + ids).

    Statements, fee invoices, wallet and payout moments all use this topic,
    like ``market.contract.changed`` carries every deal event (§7)."""
    payload: dict[str, Any] = {"event": event}
    if seller_tenant_id is not None:
        payload["seller_tenant_id"] = str(seller_tenant_id)
    if creator_tenant_id is not None:
        payload["creator_tenant_id"] = str(creator_tenant_id)
    payload.update({key: str(value) for key, value in ids.items() if value is not None})
    await enqueue(
        db,
        OutboxTopic.MARKET_STATEMENT_CHANGED,
        payload,
        tenant_id=seller_tenant_id or creator_tenant_id,
    )
