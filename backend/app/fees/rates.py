"""Which fee rates a deal has: the Pricing Book's for a new one, its own for an old one.

Since plans (PLANS_PROMPT.md Part 1 §1.5 rule 2) the seller fee also depends on the shop's
plan: a sponsored post or a hire takes the plan's rate at creation and stores it with the
plan code; a commission contract pays, per delivered order, the lower of its stored rate
and the shop's plan rate that day. Promotions still win when they are cheaper.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from app.fees.quote import DealType
from app.pricing.service import active

if TYPE_CHECKING:
    from app.market.deal_models import MarketContract

__all__ = ["Rates", "contract_fee_bps", "current", "seller_fee_bps", "shop_plan"]


@dataclass(frozen=True, slots=True)
class Rates:
    version_id: uuid.UUID
    number: int
    seller_fee_bps: int
    creator_fee_bps: int
    vat_bps: int
    #: The plan whose rate this is; store it on the deal.
    plan_code: str = "free"


async def shop_plan(db: AsyncSession, shop: uuid.UUID) -> str:
    """The plan a shop is on now (``free`` when nothing is paid for)."""
    from app.entitlements.service import EntitlementService

    return str(await EntitlementService(db).plan_code(shop))


async def current(db: AsyncSession, shop: uuid.UUID | None = None) -> Rates:
    """For a deal made now. Store ``version_id``, the rates and ``plan_code`` on the deal.

    Without ``shop`` (a public quote, a ranking signal) the free plan's rate."""
    version = await active(db)
    plan = await shop_plan(db, shop) if shop is not None else "free"
    return Rates(
        version_id=version.id,
        number=version.number,
        seller_fee_bps=version.body.plan_terms(plan).seller_fee_bps,
        creator_fee_bps=version.body.creator_fee_bps,
        vat_bps=version.body.vat_bps,
        plan_code=plan,
    )


async def seller_fee_bps(
    db: AsyncSession,
    shop: uuid.UUID,
    at: datetime | None,
    deal_type: DealType,
    *,
    stored_bps: int | None = None,
) -> int:
    """Part 1 §1.5 rule 2. ``stored_bps`` is what the deal was made under, if it exists."""
    plan_rate = (await active(db, at)).body.plan_terms(await shop_plan(db, shop)).seller_fee_bps
    if stored_bps is None:
        return plan_rate
    if deal_type is DealType.COMMISSION:
        return min(stored_bps, plan_rate)
    # A sponsored post or a hire keeps the rate it was made under.
    return stored_bps


async def contract_fee_bps(db: AsyncSession, contract: MarketContract) -> int:
    """The seller fee of one delivered order of a commission contract, today."""
    stored = contract.seller_fee_bps
    if stored is None:
        # Made by the previous build between the migration and the deploy.
        stored = (await active(db, contract.started_at)).body.seller_fee_bps
    return await seller_fee_bps(
        db, contract.seller_tenant_id, None, DealType.COMMISSION, stored_bps=stored
    )
