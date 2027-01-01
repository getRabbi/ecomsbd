"""When a creator may withdraw, and what their screen says about it.

The numbers come from the Pricing Book when it has them, else from the settings:

* the minimum (``payout_min_paisa``, ``MARKET_MIN_PAYOUT_PAISA``);
* one withdrawal every N days (``payout_cooldown_days``, ``MARKET_PAYOUT_COOLDOWN_DAYS``).
  The days start with the request and end at 00:00 in Dhaka on the Nth day: asked on
  Thursday 31 December, open again on Thursday 7 January. A failed one does not count;
* a changed payout method waits ``MARKET_PAYOUT_METHOD_WAIT_HOURS``. The first one does not;
* staff can stop new withdrawals for a while (:func:`is_paused`).

:class:`~app.market_ledger.escrow.EscrowService` applies them; screens show :func:`state_of`
and work nothing out themselves.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import business_date, business_day_bounds, ensure_utc
from app.core.config import Settings
from app.market_ledger.models import MarketPayoutDeskEntry, MarketRailOperation, PayoutDeskKind
from app.payment_rails.manual import MANUAL
from app.pricing.schema import PriceBody

__all__ = [
    "PayoutRules",
    "PayoutState",
    "is_paused",
    "method_ready",
    "next_open",
    "rules_of",
    "state_of",
    "tell_staff",
]


class PayoutState(StrEnum):
    READY = "READY"
    BELOW_MIN = "BELOW_MIN"
    COOLDOWN = "COOLDOWN"
    IN_PROGRESS = "IN_PROGRESS"
    NO_METHOD = "NO_METHOD"
    METHOD_WAIT = "METHOD_WAIT"
    #: The last one did not arrive. A new request can be made at once.
    FAILED = "FAILED"
    NOT_VERIFIED = "NOT_VERIFIED"


@dataclass(frozen=True, slots=True)
class PayoutRules:
    min_paisa: int
    cooldown_days: int
    method_wait_hours: int


def rules_of(body: PriceBody, settings: Settings) -> PayoutRules:
    least, days = body.payout_min_paisa, body.payout_cooldown_days
    return PayoutRules(
        min_paisa=settings.market_min_payout_paisa if least is None else least,
        cooldown_days=settings.market_payout_cooldown_days if days is None else days,
        method_wait_hours=settings.market_payout_method_wait_hours,
    )


def next_open(asked_at: datetime | None, days: int) -> datetime | None:
    """When the next withdrawal opens after one asked at ``asked_at`` (UTC)."""
    if asked_at is None or days <= 0:
        return None
    return business_day_bounds(business_date(at=asked_at) + timedelta(days=days))[0]


def method_ready(changed_at: datetime | None, hours: int) -> datetime | None:
    if changed_at is None or hours <= 0:
        return None
    return ensure_utc(changed_at) + timedelta(hours=hours)


def state_of(
    *,
    now: datetime,
    approved: bool,
    has_method: bool,
    in_progress: bool,
    method_ready_at: datetime | None,
    next_payout_at: datetime | None,
    last_failed: bool,
    available_paisa: int,
    min_paisa: int,
) -> PayoutState:
    """The one state to show: the first of these that applies."""
    if not approved:
        return PayoutState.NOT_VERIFIED
    if not has_method:
        return PayoutState.NO_METHOD
    if in_progress:
        return PayoutState.IN_PROGRESS
    if method_ready_at is not None and now < method_ready_at:
        return PayoutState.METHOD_WAIT
    if next_payout_at is not None and now < next_payout_at:
        return PayoutState.COOLDOWN
    if last_failed:
        return PayoutState.FAILED
    if available_paisa <= 0 or available_paisa < min_paisa:
        return PayoutState.BELOW_MIN
    return PayoutState.READY


async def is_paused(db: AsyncSession) -> bool:
    """Whether staff stopped new withdrawals. Read in the request's own transaction."""
    entry = MarketPayoutDeskEntry
    last = await db.scalar(
        sa.select(entry.kind)
        .where(entry.kind.in_([PayoutDeskKind.PAUSED.value, PayoutDeskKind.RESUMED.value]))
        .order_by(entry.created_at.desc(), entry.id.desc())
        .limit(1)
    )
    return last == PayoutDeskKind.PAUSED


async def tell_staff(db: AsyncSession, row: MarketRailOperation) -> None:
    """A new withdrawal waits for a person."""
    if row.rail == MANUAL:
        await enqueue(
            db,
            OutboxTopic.STAFF_ALERT,
            {"kind": "WITHDRAWAL", "id": str(row.id)},
            tenant_id=row.tenant_id,
            dedupe_key=f"staff.alert:withdrawal:{row.id}",
        )
