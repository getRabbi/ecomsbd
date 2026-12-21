"""What a shop has left to send and call with, by source, and the warnings when it runs low.

PLANS_PROMPT.md Part 1 §1.3. Spent in this order: the plan's month, the ad bonus, grants
(a coupon or an admin), then bought packs, oldest first (:mod:`app.credits.packs`).

* :func:`balance` gives each source, the total and "about N days left" from the last seven
  days' average. The days come from a daily counter kept beside the monthly one.
* :func:`after_spend` is called by both meters: it counts the day and, when what is left of
  the month falls to the book's ``alerts.low_balance_pct`` (20 %) or to 0, queues one
  ``credits.low`` event. Its dedupe key holds the month, so each warning goes once a month.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent, OutboxTopic, enqueue
from app.core.clock import business_date
from app.credits import packs
from app.credits.models import PackSource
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
from app.pricing.schema import PackKind
from app.pricing.service import active

__all__ = ["Balance", "after_spend", "balance", "balances", "low_level", "top_up", "undo_day"]

_BENEFITS = {
    PackKind.SMS: Entitlement.SMS_SEGMENTS_MONTHLY,
    PackKind.CALLS: Entitlement.VOICE_CALLS_MONTHLY,
}
#: Units used a day, both meters, for "days left".
_DAY_KEYS = {PackKind.SMS: "sms_used_daily", PackKind.CALLS: "calls_used_daily"}
_SOURCE_OF = {
    str(PackSource.AD_BONUS): "ad_bonus",
    str(PackSource.PROMO): "grants",
    str(PackSource.ADMIN_GRANT): "grants",
}
AVERAGE_DAYS = 7


@dataclass(frozen=True, slots=True)
class Balance:
    kind: PackKind
    #: Off: SMS / calls are not counted against anything; the rest is informative.
    metered: bool
    plan_included: int | None
    plan_used: int
    plan_left: int | None
    ad_bonus: int
    grants: int
    bought: int
    #: Everything left now, and the month's whole (what was there to spend).
    total_left: int | None
    total_month: int | None
    per_day: float
    days_left: int | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": str(self.kind),
            "metered": self.metered,
            "sources": {
                "plan": {
                    "included": self.plan_included,
                    "used": self.plan_used,
                    "left": self.plan_left,
                },
                "ad_bonus": self.ad_bonus,
                "grants": self.grants,
                "bought": self.bought,
            },
            "total_left": self.total_left,
            "total_month": self.total_month,
            "per_day": round(self.per_day, 1),
            "days_left": self.days_left,
        }


async def _used(db: AsyncSession, tenant_id: uuid.UUID, key: str, period: str) -> int:
    return int(
        await db.scalar(
            sa.select(UsageCounter.used)
            .where(
                UsageCounter.tenant_id == tenant_id,
                UsageCounter.entitlement_key == key,
                UsageCounter.period_key == period,
            )
            .execution_options(populate_existing=True)
        )
        or 0
    )


async def _per_day(db: AsyncSession, tenant_id: uuid.UUID, kind: PackKind, now: datetime) -> float:
    today = business_date(at=now)
    days = [(today - timedelta(days=n)).isoformat() for n in range(AVERAGE_DAYS)]
    total = await db.scalar(
        sa.select(sa.func.coalesce(sa.func.sum(UsageCounter.used), 0)).where(
            UsageCounter.tenant_id == tenant_id,
            UsageCounter.entitlement_key == _DAY_KEYS[kind],
            UsageCounter.period_key.in_(days),
        )
    )
    return int(total or 0) / AVERAGE_DAYS


async def balance(
    db: AsyncSession, tenant_id: uuid.UUID, kind: PackKind, *, now: datetime
) -> Balance:
    benefit = _BENEFITS[kind]
    limit = await EntitlementService(db).limit(tenant_id, benefit)
    metered = limit != UNLIMITED
    used = await _used(db, tenant_id, str(benefit), period_key_for(benefit, at=now))
    by_source = {"ad_bonus": 0, "grants": 0, "bought": 0}
    whole = 0
    for pack in await packs.open_packs(db, packs.PACK_MODELS[kind], tenant_id, now=now):
        by_source[_SOURCE_OF.get(pack.source, "bought")] += pack.remaining
        whole += pack.units
    plan_left = max(0, limit - used) if metered else None
    per_day = await _per_day(db, tenant_id, kind, now)
    total = (plan_left or 0) + sum(by_source.values()) if metered else None
    days = None
    if total is not None and per_day > 0:
        days = int(total // per_day)
    return Balance(
        kind=kind,
        metered=metered,
        plan_included=limit if metered else None,
        plan_used=used,
        plan_left=plan_left,
        ad_bonus=by_source["ad_bonus"],
        grants=by_source["grants"],
        bought=by_source["bought"],
        total_left=total,
        total_month=limit + whole if metered else None,
        per_day=per_day,
        days_left=days,
    )


async def balances(db: AsyncSession, tenant_id: uuid.UUID, *, now: datetime) -> list[Balance]:
    return [await balance(db, tenant_id, kind, now=now) for kind in _BENEFITS]


def low_level(state: Balance, low_pct: int) -> int | None:
    """``0`` when nothing is left, ``low_pct`` when at or under it, else ``None``."""
    if not state.metered or state.total_left is None:
        return None
    if state.total_left <= 0:
        return 0
    if state.total_month and state.total_left * 100 <= low_pct * state.total_month:
        return low_pct
    return None


async def _count_day(
    db: AsyncSession, tenant_id: uuid.UUID, kind: PackKind, units: int, now: datetime
) -> None:
    day = business_date(at=now).isoformat()
    key = _DAY_KEYS[kind]
    await ensure_counter(
        db,
        tenant_id=tenant_id,
        key=key,
        period_key=day,
        period_type=UsagePeriod.DAILY,
        cap=UNLIMITED,
        plan_code="usage",
    )
    await increment_atomically(
        db,
        tenant_id=tenant_id,
        entitlement=key,
        period_key=day,
        amount=units,
        limit_value=UNLIMITED,
    )


async def undo_day(
    db: AsyncSession, tenant_id: uuid.UUID, kind: PackKind, units: int, now: datetime
) -> None:
    await decrement_atomically(
        db,
        tenant_id=tenant_id,
        entitlement=_DAY_KEYS[kind],
        period_key=business_date(at=now).isoformat(),
        amount=units,
    )


async def after_spend(
    db: AsyncSession, tenant_id: uuid.UUID, kind: PackKind, units: int, *, now: datetime
) -> int | None:
    """Count ``units`` spent today (0 when a spend was refused) and warn when it runs low.

    Returns the level warned about now, if any."""
    if units > 0:
        await _count_day(db, tenant_id, kind, units, now)
    state = await balance(db, tenant_id, kind, now=now)
    level = low_level(state, (await active(db, now)).body.alerts.low_balance_pct)
    if level is None:
        return None
    month = period_key_for(_BENEFITS[kind], at=now)
    key = f"credits:low:{tenant_id}:{kind}:{month}:{level}"
    if await db.scalar(sa.select(OutboxEvent.id).where(OutboxEvent.dedupe_key == key)):
        return None
    savepoint = await db.begin_nested()
    try:
        await enqueue(
            db,
            OutboxTopic.CREDITS_LOW,
            {"kind": str(kind), "level": level, "left": state.total_left, "month": month},
            tenant_id=tenant_id,
            dedupe_key=key,
        )
        await db.flush()
        await savepoint.commit()
    except IntegrityError:
        await savepoint.rollback()
        return None
    return level


async def top_up(db: AsyncSession, kind: PackKind) -> dict[str, Any]:
    """What every SMS or call limit error carries: the Top up button and today's packs."""
    sold = (await active(db)).body.packs
    return {
        "top_up": True,
        "packs": [pack.model_dump(mode="json") for pack in sold if pack.kind is kind],
    }
