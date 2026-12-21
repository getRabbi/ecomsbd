"""Voice call credits (V4 WP3.4).

Every IVR call is paid for before the provider is asked:

*   **What pays.** The month's free calls (``benefits.auto_calls`` of the Pricing Book;
    without end while the book does not meter them, decision D1), then the shop's packs:
    the ad bonus, promotion grants, the oldest pack (:mod:`app.credits.packs`).
*   **Daily caps.** ``VOICE_DAILY_SHOP_CAP`` and ``VOICE_DAILY_GLOBAL_CAP`` (Asia/Dhaka
    day) stop every call past them, whatever pays for it.
*   **Atomic.** Each spend is one conditional ``UPDATE`` whose ``WHERE`` holds
    the check, so two workers dialling at the boundary cannot both take the
    last call. The spend happens in the dispatcher's first transaction, with
    the attempt, so no call can be placed without one.
*   **Metered per placed call.** A call that reached the provider (``PLACED``,
    ``DUPLICATE``) or may have (``UNKNOWN``, a stuck ``CALLING`` row) stays
    charged: the provider may bill it. Only a call the provider certainly never
    placed (``FAILED``, ``REJECTED``, ``NOT_CONFIGURED``) is given back.

Credits are a quota, not money: no ledger row is written here.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import business_date, utc_now
from app.core.config import Settings, get_settings
from app.core.errors import ValidationError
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
from app.voice.models import (
    ChargeSource,
    ChargeState,
    VoiceCallCharge,
    VoiceCreditPack,
    VoiceDailyUsage,
)

__all__ = [
    "MAX_PACK_CALLS",
    "MAX_REPORT_DAYS",
    "SHOP_DAILY_KEY",
    "CreditBalance",
    "Reservation",
    "VoiceCredits",
    "VoiceReport",
    "call_cost",
    "voice_report",
]

#: The shop's calls today, kept in ``usage_counters`` beside the monthly ones.
SHOP_DAILY_KEY = "voice_calls_daily_safety"
#: Largest single pack an operator can grant.
MAX_PACK_CALLS = 10_000
#: Widest admin report, in days.
MAX_REPORT_DAYS = 31

_PLAN = Entitlement.VOICE_CALLS_MONTHLY
#: Statuses of a call somebody picked up.
_ANSWERED = frozenset({"ANSWERED", "CONFIRMED", "CANCELLED", "CALLBACK", "NO_KEY"})


def _rowcount(result: Any) -> int:
    return int(cast("CursorResult[Any]", result).rowcount or 0)


def _day(now: datetime) -> str:
    return business_date(None, at=now).isoformat()


@dataclass(frozen=True, slots=True)
class Reservation:
    """One call's credit, spent and not yet tied to an attempt."""

    tenant_id: uuid.UUID
    source: ChargeSource
    day: str
    period_key: str | None = None
    pack_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class CreditBalance:
    #: Calls are not metered (the name is the admin API's, from before the book).
    free_launch: bool
    has_credit: bool
    #: This month's free calls (``limit`` -1 = not metered).
    allowance_limit: int
    allowance_used: int
    allowance_period: str
    #: Unexpired packs with calls left, in the order they are spent.
    packs: tuple[VoiceCreditPack, ...]
    #: Today's calls against the two daily caps.
    shop_today: int = 0
    shop_cap: int = 0
    global_today: int = 0
    global_cap: int = 0

    @property
    def allowance_remaining(self) -> int | None:
        if self.allowance_limit == UNLIMITED:
            return None
        return max(0, self.allowance_limit - self.allowance_used)

    @property
    def pack_calls_remaining(self) -> int:
        return sum(pack.remaining for pack in self.packs)


class VoiceCredits:
    """One shop's voice credit. Works in a tenant session or an admin one."""

    def __init__(self, session: AsyncSession, *, settings: Settings | None = None) -> None:
        self._db = session
        self._settings = settings or get_settings()

    # ------------------------------------------------------------ spend ---

    async def reserve(self, tenant_id: uuid.UUID, *, now: datetime) -> Reservation | None:
        """Spend one call's credit, or ``None`` when the shop has none or a daily cap is
        reached."""
        day = _day(now)
        if not await self._take_day(tenant_id, day):
            return None
        period = await EntitlementService(self._db, settings=self._settings).try_consume(
            tenant_id, _PLAN, at=now
        )
        from app.credits import balance
        from app.pricing.schema import PackKind

        if period is not None:
            await balance.after_spend(self._db, tenant_id, PackKind.CALLS, 1, now=now)
            return Reservation(tenant_id, ChargeSource.PLAN_ALLOWANCE, day, period_key=period)
        taken = await packs.spend(self._db, VoiceCreditPack, tenant_id, 1, now=now)
        if taken:
            await balance.after_spend(self._db, tenant_id, PackKind.CALLS, 1, now=now)
            return Reservation(tenant_id, ChargeSource.PACK, day, pack_id=taken[0][0])
        await self._give_day(tenant_id, day)
        # Out of calls: the call goes to the manual queue (the caller's path) and the shop
        # hears it once this month.
        await balance.after_spend(self._db, tenant_id, PackKind.CALLS, 0, now=now)
        return None

    async def undo(self, reservation: Reservation) -> None:
        """Give a reserved credit back to where it came from."""
        tenant_id = reservation.tenant_id
        if reservation.source is ChargeSource.PLAN_ALLOWANCE and reservation.period_key:
            await decrement_atomically(
                self._db,
                tenant_id=tenant_id,
                entitlement=_PLAN,
                period_key=reservation.period_key,
                amount=1,
            )
        elif reservation.source is ChargeSource.PACK and reservation.pack_id is not None:
            await packs.give_back(self._db, VoiceCreditPack, tenant_id, reservation.pack_id, 1)
        from app.credits import balance
        from app.pricing.schema import PackKind

        await balance.undo_day(self._db, tenant_id, PackKind.CALLS, 1, utc_now())
        await self._give_day(tenant_id, reservation.day)

    async def _take_day(self, tenant_id: uuid.UUID, day: str) -> bool:
        """One call off today's two caps: the shop's, then every shop together."""
        shop_cap = self._settings.voice_daily_shop_cap
        if shop_cap <= 0:
            return False
        await ensure_counter(
            self._db,
            tenant_id=tenant_id,
            key=SHOP_DAILY_KEY,
            period_key=day,
            period_type=UsagePeriod.DAILY,
            cap=shop_cap,
            plan_code="daily_cap",
        )
        if not await increment_atomically(
            self._db,
            tenant_id=tenant_id,
            entitlement=SHOP_DAILY_KEY,
            period_key=day,
            amount=1,
            limit_value=shop_cap,
        ):
            return False
        if await self._take_global(day):
            return True
        await self._give_shop_day(tenant_id, day)
        return False

    async def _give_day(self, tenant_id: uuid.UUID, day: str) -> None:
        await self._give_shop_day(tenant_id, day)
        await self._give_global(day)

    async def _give_shop_day(self, tenant_id: uuid.UUID, day: str) -> None:
        await decrement_atomically(
            self._db, tenant_id=tenant_id, entitlement=SHOP_DAILY_KEY, period_key=day, amount=1
        )

    async def _take_global(self, day: str) -> bool:
        """One call off ``VOICE_DAILY_GLOBAL_CAP`` for the day (0 = no calls)."""
        global_cap = self._settings.voice_daily_global_cap
        if global_cap <= 0:
            return False
        await self._ensure_global_row(day)
        spent = await self._db.execute(
            sa.update(VoiceDailyUsage)
            .where(VoiceDailyUsage.day == day, VoiceDailyUsage.used + 1 <= global_cap)
            .values(used=VoiceDailyUsage.used + 1, updated_at=utc_now())
            .execution_options(synchronize_session=False)
        )
        return bool(_rowcount(spent))

    async def _give_global(self, day: str) -> None:
        await self._db.execute(
            sa.update(VoiceDailyUsage)
            .where(VoiceDailyUsage.day == day, VoiceDailyUsage.used >= 1)
            .values(used=VoiceDailyUsage.used - 1, updated_at=utc_now())
            .execution_options(synchronize_session=False)
        )

    async def charge(
        self, reservation: Reservation, *, attempt_id: uuid.UUID, provider: str
    ) -> VoiceCallCharge:
        """Tie a reservation to the attempt it pays for (same transaction)."""
        row = VoiceCallCharge(
            tenant_id=reservation.tenant_id,
            attempt_id=attempt_id,
            provider=provider[:40],
            source=str(reservation.source),
            pack_id=reservation.pack_id,
            period_key=reservation.period_key,
            day=reservation.day,
            state=str(ChargeState.CHARGED),
        )
        self._db.add(row)
        await self._db.flush()
        return row

    async def release(self, attempt_id: uuid.UUID, *, now: datetime) -> bool:
        """The provider certainly never placed this call: give its credit back.
        Once only; returns whether anything was given back."""
        row = await self._db.scalar(
            sa.select(VoiceCallCharge)
            .where(
                VoiceCallCharge.attempt_id == attempt_id,
                VoiceCallCharge.state == str(ChargeState.CHARGED),
            )
            .with_for_update()
        )
        if row is None:
            return False
        await self.undo(
            Reservation(
                row.tenant_id,
                ChargeSource(row.source),
                row.day,
                period_key=row.period_key,
                pack_id=row.pack_id,
            )
        )
        row.state = str(ChargeState.RELEASED)
        row.released_at = now
        await self._db.flush()
        return True

    async def _ensure_global_row(self, day: str) -> None:
        if await self._db.scalar(sa.select(VoiceDailyUsage.id).where(VoiceDailyUsage.day == day)):
            return
        savepoint = await self._db.begin_nested()
        try:
            self._db.add(VoiceDailyUsage(day=day, used=0))
            await savepoint.commit()
        except IntegrityError:
            await savepoint.rollback()

    # ----------------------------------------------------------- read ---

    async def balance(self, tenant_id: uuid.UUID, *, now: datetime) -> CreditBalance:
        """What the shop can still call with (read-only)."""
        entitlements = EntitlementService(self._db, settings=self._settings)
        limit = await entitlements.limit(tenant_id, _PLAN)
        period = period_key_for(_PLAN, at=now)
        day = _day(now)
        counters = {
            row.entitlement_key: row.used
            for row in await self._db.execute(
                sa.select(UsageCounter.entitlement_key, UsageCounter.used).where(
                    UsageCounter.tenant_id == tenant_id,
                    sa.or_(
                        sa.and_(
                            UsageCounter.entitlement_key == str(_PLAN),
                            UsageCounter.period_key == period,
                        ),
                        sa.and_(
                            UsageCounter.entitlement_key == SHOP_DAILY_KEY,
                            UsageCounter.period_key == day,
                        ),
                    ),
                )
            )
        }
        used, shop_today = counters.get(str(_PLAN), 0), counters.get(SHOP_DAILY_KEY, 0)
        open_packs = tuple(await packs.open_packs(self._db, VoiceCreditPack, tenant_id, now=now))
        global_today = int(
            await self._db.scalar(sa.select(VoiceDailyUsage.used).where(VoiceDailyUsage.day == day))
            or 0
        )
        shop_cap = self._settings.voice_daily_shop_cap
        global_cap = self._settings.voice_daily_global_cap
        return CreditBalance(
            free_launch=limit == UNLIMITED,
            has_credit=(limit == UNLIMITED or used < limit or bool(open_packs))
            and shop_today < shop_cap
            and global_today < global_cap,
            allowance_limit=limit,
            allowance_used=used,
            allowance_period=period,
            packs=cast("tuple[VoiceCreditPack, ...]", open_packs),
            shop_today=shop_today,
            shop_cap=shop_cap,
            global_today=global_today,
            global_cap=global_cap,
        )

    # --------------------------------------------------------- grant ---

    async def grant_pack(
        self,
        tenant_id: uuid.UUID,
        *,
        calls: int,
        grant_key: str,
        reason: str,
        granted_by: str,
        payment_submission_id: uuid.UUID | None = None,
        now: datetime | None = None,
    ) -> tuple[VoiceCreditPack, bool]:
        """Grant a pack (admin). Returns the pack and whether it is new."""
        if not 1 <= calls <= MAX_PACK_CALLS:
            raise ValidationError(
                f"A pack holds 1 to {MAX_PACK_CALLS} calls",
                message_bn=f"একটি প্যাকে ১ থেকে {MAX_PACK_CALLS}টি কল দেওয়া যায়।",
            )
        pack, created = await packs.grant(
            self._db,
            PackKind.CALLS,
            tenant_id,
            units=calls,
            source=(
                PackSource.PAYMENT_SUBMISSION if payment_submission_id else PackSource.ADMIN_GRANT
            ),
            grant_key=grant_key,
            reason=reason,
            granted_by=granted_by,
            payment_submission_id=payment_submission_id,
            now=now,
        )
        return cast("VoiceCreditPack", pack), created


# --------------------------------------------------------------------------- #
# The admin report
# --------------------------------------------------------------------------- #


def call_cost(
    *,
    reported_paisa: int | None,
    duration_seconds: int | None,
    price_per_call_paisa: int | None,
    price_per_minute_paisa: int | None,
) -> tuple[int | None, bool]:
    """One call's cost in paisa and whether it is an estimate.

    The provider's own figure when it reported one; else the manifest price
    (per call, or per started minute of a known length), marked estimated;
    else unknown (``None``)."""
    if reported_paisa is not None:
        return reported_paisa, False
    if price_per_call_paisa is not None:
        return price_per_call_paisa, True
    if price_per_minute_paisa is not None and duration_seconds is not None:
        minutes = max(1, math.ceil(duration_seconds / 60))
        return price_per_minute_paisa * minutes, True
    return None, True


@dataclass(slots=True)
class VoiceReport:
    """One shop's calls on one Asia/Dhaka day."""

    tenant_id: uuid.UUID
    day: str
    calls: int = 0
    answered: int = 0
    confirmed: int = 0
    #: Sum over the calls whose cost is known.
    cost_paisa: int = 0
    #: Any part of ``cost_paisa`` came from the manifest price, not the provider.
    cost_estimated: bool = False
    calls_without_cost: int = 0
    shop_name: str = ""
    providers: set[str] = field(default_factory=set)

    @staticmethod
    def _bps(part: int, whole: int) -> int:
        return part * 10_000 // whole if whole else 0

    def as_dict(self) -> dict[str, Any]:
        known = self.calls - self.calls_without_cost
        return {
            "tenant_id": str(self.tenant_id),
            "shop_name": self.shop_name,
            "day": self.day,
            "calls": self.calls,
            "answered": self.answered,
            "confirmed": self.confirmed,
            "answer_rate_bps": self._bps(self.answered, self.calls),
            "confirm_rate_bps": self._bps(self.confirmed, self.calls),
            "cost_paisa": self.cost_paisa if known else None,
            "cost_per_call_paisa": self.cost_paisa // known if known else None,
            "cost_estimated": self.cost_estimated,
            "calls_without_cost": self.calls_without_cost,
            "providers": sorted(self.providers),
        }


async def voice_report(
    db: AsyncSession,
    *,
    day_from: date,
    day_to: date,
    tenant_id: uuid.UUID | None = None,
    prices: Mapping[str, tuple[int | None, int | None]] | None = None,
) -> list[VoiceReport]:
    """Charged calls per shop per day, from an admin (cross-shop) session.

    ``prices`` maps a provider to its manifest's (per call, per minute) price.
    """
    from app.confirmations.models import ConfirmationAttempt
    from app.tenants.models import Tenant

    if day_to < day_from:
        raise ValidationError("The report ends before it starts")
    if (day_to - day_from).days + 1 > MAX_REPORT_DAYS:
        raise ValidationError(f"A report covers at most {MAX_REPORT_DAYS} days")
    query = (
        sa.select(
            VoiceCallCharge.tenant_id,
            VoiceCallCharge.day,
            VoiceCallCharge.provider,
            ConfirmationAttempt.status,
            ConfirmationAttempt.duration_seconds,
            ConfirmationAttempt.cost_paisa,
            Tenant.name,
        )
        .join(ConfirmationAttempt, ConfirmationAttempt.id == VoiceCallCharge.attempt_id)
        .join(Tenant, Tenant.id == VoiceCallCharge.tenant_id)
        .where(
            VoiceCallCharge.state == str(ChargeState.CHARGED),
            VoiceCallCharge.day >= day_from.isoformat(),
            VoiceCallCharge.day <= day_to.isoformat(),
        )
    )
    if tenant_id is not None:
        query = query.where(VoiceCallCharge.tenant_id == tenant_id)
    rows: dict[tuple[uuid.UUID, str], VoiceReport] = {}
    for shop, day, provider, status, duration, reported, name in (await db.execute(query)).all():
        item = rows.get((shop, day))
        if item is None:
            item = rows[(shop, day)] = VoiceReport(shop, day, shop_name=name or "")
        item.calls += 1
        item.providers.add(provider)
        if status in _ANSWERED:
            item.answered += 1
        if status == "CONFIRMED":
            item.confirmed += 1
        per_call, per_minute = (prices or {}).get(provider, (None, None))
        cost, estimated = call_cost(
            reported_paisa=reported,
            duration_seconds=duration,
            price_per_call_paisa=per_call,
            price_per_minute_paisa=per_minute,
        )
        if cost is None:
            item.calls_without_cost += 1
        else:
            item.cost_paisa += cost
            item.cost_estimated = item.cost_estimated or estimated
    return sorted(rows.values(), key=lambda item: (item.day, item.shop_name, str(item.tenant_id)))
