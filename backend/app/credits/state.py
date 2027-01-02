"""What a shop has left to send and call with, for the billing screen."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.credits import packs
from app.credits.models import SmsCreditPack
from app.entitlements.catalog import UNLIMITED, Entitlement
from app.entitlements.service import EntitlementService
from app.entitlements.usage import UsageCounter, period_key_for
from app.pricing.schema import PackKind
from app.voice.models import VoiceCreditPack

__all__ = ["CreditState", "OpenPack", "credit_state"]

_BENEFITS = {
    PackKind.SMS: Entitlement.SMS_SEGMENTS_MONTHLY,
    PackKind.CALLS: Entitlement.VOICE_CALLS_MONTHLY,
}


@dataclass(frozen=True, slots=True)
class OpenPack:
    source: str
    units: int
    remaining: int
    expires_at: datetime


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
    packs: tuple[OpenPack, ...]


async def _used(db: AsyncSession, tenant_id: uuid.UUID, now: datetime) -> dict[str, int]:
    counter = UsageCounter
    rows = await db.execute(
        sa.select(counter.entitlement_key, counter.used).where(
            counter.tenant_id == tenant_id,
            sa.or_(
                *(
                    sa.and_(
                        counter.entitlement_key == str(benefit),
                        counter.period_key == period_key_for(benefit, at=now),
                    )
                    for benefit in _BENEFITS.values()
                )
            ),
        )
    )
    return dict(rows.tuples().all())


async def _open(
    db: AsyncSession, tenant_id: uuid.UUID, now: datetime
) -> dict[PackKind, list[OpenPack]]:
    """The open packs of both kinds in one read, in the order of :func:`packs.open_packs`."""
    parts = [
        sa.select(
            sa.literal(str(kind)).label("kind"),
            model.source,
            size.label("units"),
            model.remaining,
            model.expires_at,
            packs.spend_rank(model).label("rank"),
            model.created_at,
            model.id,
        ).where(model.tenant_id == tenant_id, model.remaining > 0, model.expires_at > now)
        for kind, model, size in (
            (PackKind.SMS, SmsCreditPack, SmsCreditPack.units),
            (PackKind.CALLS, VoiceCreditPack, VoiceCreditPack.calls),
        )
    ]
    every = sa.union_all(*parts).subquery()
    rows = await db.execute(sa.select(every).order_by(every.c.rank, every.c.created_at, every.c.id))
    found: dict[PackKind, list[OpenPack]] = {kind: [] for kind in _BENEFITS}
    for row in rows:
        found[PackKind(row.kind)].append(
            OpenPack(row.source, row.units, row.remaining, row.expires_at)
        )
    return found


async def credit_state(
    db: AsyncSession, tenant_id: uuid.UUID, *, now: datetime
) -> list[CreditState]:
    service = EntitlementService(db)
    used_by, open_by = await _used(db, tenant_id, now), await _open(db, tenant_id, now)
    out = []
    for kind, benefit in _BENEFITS.items():
        limit = await service.limit(tenant_id, benefit)
        metered = limit != UNLIMITED
        used = int(used_by.get(str(benefit), 0))
        out.append(
            CreditState(
                kind=kind,
                metered=metered,
                included=limit if metered else None,
                used=used,
                remaining=max(0, limit - used) if metered else None,
                packs=tuple(open_by[kind]),
            )
        )
    return out
