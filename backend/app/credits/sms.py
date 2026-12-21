"""The SMS meter: every SMS sent for a shop through ecomsbd's gateway is paid here first.

The three senders (call-back SMS, order-link SMS, order updates in Messages) call
:func:`reserve` before the send and :func:`undo` when the provider certainly did not send
it. One message's segments may come from several places: the monthly benefit, then the ad
bonus, promotion grants and the oldest pack. While the Pricing Book does not meter SMS
(decision D1) nothing is refused and the month's use is still counted.

ecomsbd's own messages (sign-in codes, the shop-number SMS of an inbound call) and whatever
a shop sends through its own connection (WhatsApp) never come here.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.credits import balance, packs
from app.credits.models import SmsCreditPack
from app.entitlements.catalog import UNLIMITED, Entitlement
from app.entitlements.service import EntitlementService
from app.entitlements.usage import (
    UsageCounter,
    UsagePeriod,
    decrement_atomically,
    ensure_counter,
    increment_atomically,
    period_key_for,
)
from app.notifications.transport import DeliveryOutcome
from app.pricing.schema import PackKind

__all__ = ["PACK_USE_KEY", "SmsSpend", "may_have_left", "reserve", "undo"]

#: A month's segments paid from packs, kept beside the benefit's own counter.
PACK_USE_KEY = "sms_segments_packs"

_BENEFIT = Entitlement.SMS_SEGMENTS_MONTHLY


@dataclass(frozen=True, slots=True)
class SmsSpend:
    """What one message took: enough to give it all back."""

    tenant_id: uuid.UUID
    period_key: str
    benefit: int
    packs: tuple[tuple[uuid.UUID, int], ...] = ()


def may_have_left(outcome: DeliveryOutcome) -> bool:
    """Whether the gateway sent, or may have sent, the message (then it stays charged)."""
    return outcome in (DeliveryOutcome.SENT, DeliveryOutcome.DUPLICATE, DeliveryOutcome.UNKNOWN)


async def reserve(
    db: AsyncSession, tenant_id: uuid.UUID, segments: int, *, now: datetime | None = None
) -> SmsSpend | None:
    """Pay for ``segments``, all of them or none (``None``: the shop has too few left)."""
    now = now or utc_now()
    segments = max(1, segments)
    period = period_key_for(_BENEFIT, at=now)
    service = EntitlementService(db)
    if await service.try_consume(tenant_id, _BENEFIT, amount=segments, at=now):
        await balance.after_spend(db, tenant_id, PackKind.SMS, segments, now=now)
        return SmsSpend(tenant_id, period, segments)
    benefit = await _rest_of_benefit(db, service, tenant_id, period, segments, now)
    taken = await packs.spend(db, SmsCreditPack, tenant_id, segments - benefit, now=now)
    from_packs = sum(units for _id, units in taken)
    if from_packs:
        await ensure_counter(
            db,
            tenant_id=tenant_id,
            key=PACK_USE_KEY,
            period_key=period,
            period_type=UsagePeriod.MONTHLY,
            cap=UNLIMITED,
            plan_code="packs",
        )
        await increment_atomically(
            db,
            tenant_id=tenant_id,
            entitlement=PACK_USE_KEY,
            period_key=period,
            amount=from_packs,
            limit_value=UNLIMITED,
        )
    spent = SmsSpend(tenant_id, period, benefit, tuple(taken))
    if benefit + from_packs < segments:
        await undo(db, spent, counted=False)
        await balance.after_spend(db, tenant_id, PackKind.SMS, 0, now=now)
        return None
    await balance.after_spend(db, tenant_id, PackKind.SMS, segments, now=now)
    return spent


async def _rest_of_benefit(
    db: AsyncSession,
    service: EntitlementService,
    tenant_id: uuid.UUID,
    period: str,
    segments: int,
    now: datetime,
) -> int:
    """What is left of the month's benefit when it is less than the message needs."""
    used = await db.scalar(
        sa.select(UsageCounter.used)
        .where(
            UsageCounter.tenant_id == tenant_id,
            UsageCounter.entitlement_key == str(_BENEFIT),
            UsageCounter.period_key == period,
        )
        .execution_options(populate_existing=True)
    )
    left = min(segments, await service.limit(tenant_id, _BENEFIT) - int(used or 0))
    if left > 0 and await service.try_consume(tenant_id, _BENEFIT, amount=left, at=now):
        return left
    return 0


async def undo(db: AsyncSession, spent: SmsSpend, *, counted: bool = True) -> None:
    """The message was certainly not sent: everything goes back where it came from."""
    units = spent.benefit + sum(n for _id, n in spent.packs)
    if units and counted:
        await balance.undo_day(db, spent.tenant_id, PackKind.SMS, units, utc_now())
    if spent.benefit:
        await decrement_atomically(
            db,
            tenant_id=spent.tenant_id,
            entitlement=_BENEFIT,
            period_key=spent.period_key,
            amount=spent.benefit,
        )
    for pack_id, units in spent.packs:
        await packs.give_back(db, SmsCreditPack, spent.tenant_id, pack_id, units)
        await decrement_atomically(
            db,
            tenant_id=spent.tenant_id,
            entitlement=PACK_USE_KEY,
            period_key=spent.period_key,
            amount=units,
        )
