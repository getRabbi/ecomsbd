"""Hire fees by plan (V6 spec H10, §2.7): seller fee on hire value, creator fee on payouts.

The amounts themselves come only from :func:`app.hires.settlement.fee_paisa`
inside ``settle()``; this module only picks the rates.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.tenancy import allow_cross_tenant

__all__ = ["creator_fee_bps", "seller_fee_bps", "seller_fee_bps_for_plan"]


def seller_fee_bps_for_plan(plan_code: str, settings: Settings) -> int:
    """FREE 10 % · STARTER 8 % · PRO 5 % by default; an unknown plan pays the FREE rate."""
    code = str(plan_code).lower()
    if code == "pro":
        return settings.hire_fee_seller_bps_pro
    if code == "starter":
        return settings.hire_fee_seller_bps_starter
    return settings.hire_fee_seller_bps_free


def creator_fee_bps(settings: Settings) -> int:
    return settings.hire_fee_creator_bps


async def seller_fee_bps(db: AsyncSession, settings: Settings, seller_tenant_id: uuid.UUID) -> int:
    """The seller's rate from their current plan (read across tenants on purpose)."""
    from app.entitlements.service import EntitlementService

    with allow_cross_tenant("hire fee: the seller's plan"):
        plan = await EntitlementService(db, settings=settings).plan_for(seller_tenant_id)
    return seller_fee_bps_for_plan(str(plan.code), settings)
