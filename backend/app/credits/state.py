"""What a shop has left to send and call with, for the billing screen."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.credits import packs
from app.entitlements.catalog import UNLIMITED, Entitlement
from app.entitlements.service import EntitlementService
from app.entitlements.usage import UsageCounter, period_key_for
from app.pricing.schema import PackKind

__all__ = ["CreditState", "credit_state"]

_BENEFITS = {
    PackKind.SMS: Entitlement.SMS_SEGMENTS_MONTHLY,
    PackKind.CALLS: Entitlement.VOICE_CALLS_MONTHLY,
}


@dataclass(frozen=True, slots=True)
class CreditState:
    kind: PackKind
    #: Off: free without a limit, and nothing below is a ceiling.
    metered: bool
    #: This month's free units, and how many are used.
    included: int | None
    used: int
    remaining: int | None
    #: The ad bonus, promotion grants and packs, in the order they are spent.
    packs: tuple[packs.CreditPack, ...]


async def credit_state(
    db: AsyncSession, tenant_id: uuid.UUID, *, now: datetime
) -> list[CreditState]:
    service = EntitlementService(db)
    out = []
    for kind, benefit in _BENEFITS.items():
        limit = await service.limit(tenant_id, benefit)
        metered = limit != UNLIMITED
        used = int(
            await db.scalar(
                sa.select(UsageCounter.used).where(
                    UsageCounter.tenant_id == tenant_id,
                    UsageCounter.entitlement_key == str(benefit),
                    UsageCounter.period_key == period_key_for(benefit, at=now),
                )
            )
            or 0
        )
        rows = await packs.open_packs(db, packs.PACK_MODELS[kind], tenant_id, now=now)
        out.append(
            CreditState(
                kind=kind,
                metered=metered,
                included=limit if metered else None,
                used=used,
                remaining=max(0, limit - used) if metered else None,
                packs=tuple(rows),
            )
        )
    return out
