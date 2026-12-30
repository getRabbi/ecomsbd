"""The shop's balance: money paid ahead, and a plan that renews itself from it.

A payment page or a wallet cannot be charged again without the buyer, so a plan can only renew by
itself from money that is already here. The owner adds money (EPS or a TrxID, the same two ways as
for a plan) and says yes once, to one plan, one length and one price.

* Every movement is one row of ``shop_balance_entries`` with a key of its cause, written with the
  new balance under the shop's lock. The balance never goes below zero.
* A renewal is an ordinary plan payment with the method ``BALANCE``: the same grant, the same
  paid end, the same books. A top-up is no income until a plan is renewed from it.
* Nothing is taken for another plan or a higher price than the owner agreed to.
* ``shop_balance_enabled`` off stops new top-ups and new "renew by itself". What a shop has
  already agreed to goes on with the money it already has, until it turns it off itself.
* What is left belongs to the shop. Staff send it back by hand and write it down here.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.balance_models import BalanceEntry, BalanceEntryKind, ShopBalance
from app.billing.manual_payments import (
    ManualPaymentReview,
    PaymentPurpose,
    lock_shop,
    plan_terms,
)
from app.billing.models import (
    BillingPaymentSubmission,
    BillingProviderKind,
    ManualPaymentState,
)
from app.common.audit import AuditAction, record_audit
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import business_date, ensure_utc, utc_now
from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, ValidationError
from app.core.ids import new_id
from app.core.logging import get_logger
from app.db.session import system_session
from app.entitlements.catalog import PlanCode
from app.entitlements.models import Subscription, SubscriptionStatus
from app.pricing.schema import PriceBody
from app.pricing.service import active
from app.tenants.models import Tenant, TenantStatus

__all__ = [
    "AUTO_CONSENT_VERSION",
    "BALANCE_METHOD",
    "BALANCE_PLAN_CODE",
    "MAX_HELD_PAISA",
    "MAX_TOP_UP_PAISA",
    "MIN_TOP_UP_PAISA",
    "balance_renewals",
    "check_top_up",
    "held_paisa",
    "move",
    "newest_plan",
    "outlook",
    "renewable",
    "set_auto_renew",
    "stop_auto_renew",
    "switched_on",
    "take_out",
]

log = get_logger("app.billing.balance")

#: ``BillingPaymentSubmission.method`` of a renewal. Nobody can type a TrxID for it.
BALANCE_METHOD = "BALANCE"
#: ``plan_code`` of a top-up: it buys no plan yet.
BALANCE_PLAN_CODE = "balance"
AUTO_CONSENT_VERSION = "2026-12-30"

MIN_TOP_UP_PAISA = 100_00
MAX_TOP_UP_PAISA = 20_000_00
#: This is for renewing a plan, not for keeping money. What has already arrived still counts.
MAX_HELD_PAISA = 50_000_00

#: The job runs once an hour, so a plan is renewed in the last hour of its paid time.
_AHEAD = timedelta(hours=1)
#: A plan that ended longer ago than its grace is not started again by itself.
_LATE = timedelta(days=3)
#: Not a plan its owner has cancelled.
_RUNS_ON = (str(SubscriptionStatus.ACTIVE), str(SubscriptionStatus.GRACE))


async def switched_on(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    return await FeatureFlagService(db).is_enabled(
        FlagKey.SHOP_BALANCE_ENABLED, tenant_id=tenant_id
    )


async def _row(db: AsyncSession, tenant_id: uuid.UUID) -> ShopBalance | None:
    row: ShopBalance | None = await db.scalar(
        sa.select(ShopBalance)
        .where(ShopBalance.tenant_id == tenant_id)
        .execution_options(populate_existing=True)
    )
    return row


async def held_paisa(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    row = await _row(db, tenant_id)
    return row.balance_paisa if row is not None else 0


async def check_top_up(db: AsyncSession, tenant_id: uuid.UUID, amount_paisa: int) -> None:
    """Whole taka, not too little, not more than a shop would sensibly leave here."""
    if amount_paisa % 100 or not MIN_TOP_UP_PAISA <= amount_paisa <= MAX_TOP_UP_PAISA:
        raise ValidationError(
            f"Add ৳{MIN_TOP_UP_PAISA // 100:,} to ৳{MAX_TOP_UP_PAISA // 100:,} at a time",
            message_bn="একবারে ৳১০০ থেকে ৳২০,০০০ যোগ করা যায়",
            details={"code": "TOP_UP_AMOUNT", "field": "top_up_paisa"},
        )
    if await held_paisa(db, tenant_id) + amount_paisa > MAX_HELD_PAISA:
        raise ValidationError(
            f"A balance can hold ৳{MAX_HELD_PAISA // 100:,} at most",
            message_bn="ব্যালেন্সে সর্বোচ্চ ৳৫০,০০০ রাখা যায়",
            details={"code": "BALANCE_FULL", "field": "top_up_paisa"},
        )


async def move(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    amount_paisa: int,
    kind: BalanceEntryKind,
    key: str,
    *,
    submission_id: uuid.UUID | None = None,
    note: str | None = None,
    by: str | None = None,
) -> tuple[BalanceEntry, bool]:
    """One movement for one ``key``: ``(entry, created)``. The caller holds the shop's lock."""
    known = await db.scalar(sa.select(BalanceEntry).where(BalanceEntry.entry_key == key))
    if known is not None:
        return known, False
    row = await _row(db, tenant_id)
    if row is None:
        row = ShopBalance(tenant_id=tenant_id, balance_paisa=0, auto_renew=False)
        db.add(row)
    after = row.balance_paisa + amount_paisa
    if after < 0:
        raise ConflictError(
            "The balance is lower than that",
            message_bn="ব্যালেন্সে এত টাকা নেই",
            details={"code": "BALANCE_TOO_LOW", "balance_paisa": row.balance_paisa},
        )
    row.balance_paisa = after
    entry = BalanceEntry(
        tenant_id=tenant_id,
        kind=str(kind),
        amount_paisa=amount_paisa,
        balance_after_paisa=after,
        entry_key=key,
        payment_submission_id=submission_id,
        note=note,
        made_by=(by or "")[:120] or None,
    )
    db.add(entry)
    await db.flush()
    return entry, True


# --------------------------------------------------------------------------- #
# "Renew my plan from it"
# --------------------------------------------------------------------------- #


async def newest_plan(db: AsyncSession, tenant_id: uuid.UUID) -> Subscription | None:
    row: Subscription | None = await db.scalar(
        sa.select(Subscription)
        .where(Subscription.tenant_id == tenant_id)
        .order_by(Subscription.created_at.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )
    return row


def renewable(subscription: Subscription | None, now: datetime) -> bool:
    """A plan paid here that runs now. Google Play and bKash renew their own; a trial is free."""
    return (
        subscription is not None
        and subscription.plan_code != PlanCode.FREE
        and subscription.source == BillingProviderKind.MANUAL_ADMIN
        and subscription.status in _RUNS_ON
        and subscription.current_period_end is not None
        and subscription.is_current(at=now)
    )


def _price(body: PriceBody, plan_code: str, months: int) -> int | None:
    """What this length of this plan costs today; ``None`` when it is not sold any more."""
    plan = next((p for p in body.plans if p.code == plan_code), None)
    if plan is None or not plan.paid or not plan.on_sale:
        return None
    return plan.price_yearly_paisa if months == 12 else plan.price_monthly_paisa


def outlook(
    body: PriceBody, balance: ShopBalance | None, subscription: Subscription | None
) -> dict[str, Any] | None:
    """What the next renewal will do: ``READY``, ``SHORT`` of money, or ``CONFIRM`` because the
    plan or its price is no longer what the owner agreed to. ``None`` when it is off."""
    if balance is None or not balance.auto_renew or subscription is None:
        return None
    months = balance.auto_months or 1
    price = _price(body, subscription.plan_code, months)
    agreed = balance.auto_price_paisa or 0
    if price is None or subscription.plan_code != balance.auto_plan_code or price > agreed:
        return {"state": "CONFIRM", "amount_paisa": price, "short_paisa": 0, "months": months}
    short = max(0, price - balance.balance_paisa)
    return {
        "state": "SHORT" if short else "READY",
        "amount_paisa": price,
        "short_paisa": short,
        "months": months,
    }


async def set_auto_renew(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    actor_id: uuid.UUID | None,
    period: str,
    expected_price_paisa: int,
) -> ShopBalance:
    """The owner's yes: this plan, this length, at this price or less."""
    await lock_shop(db, tenant_id)
    now = utc_now()
    subscription = await newest_plan(db, tenant_id)
    if subscription is None or not renewable(subscription, now):
        raise ConflictError(
            "Only a plan that is paid on the web can renew from the balance",
            message_bn="শুধু ওয়েবে পেমেন্ট করা প্ল্যান ব্যালেন্স থেকে নবায়ন হতে পারে",
            details={"code": "NO_PLAN_TO_RENEW"},
        )
    _, months, price = plan_terms((await active(db, now)).body, subscription.plan_code, period)
    if price != expected_price_paisa:
        raise ConflictError(
            "The price has changed. Check it and confirm again.",
            message_bn="দাম বদলেছে। নতুন দাম দেখে আবার নিশ্চিত করুন।",
            details={"code": "PRICE_CHANGED", "amount_paisa": price},
        )
    row = await _row(db, tenant_id)
    if row is None:
        row = ShopBalance(tenant_id=tenant_id, balance_paisa=0)
        db.add(row)
    row.auto_renew = True
    row.auto_plan_code, row.auto_months = subscription.plan_code, months
    row.auto_price_paisa = price
    row.auto_set_by, row.auto_set_at = actor_id, now
    row.auto_consent = AUTO_CONSENT_VERSION
    await _said(db, row, on=True)
    return row


async def stop_auto_renew(
    db: AsyncSession, tenant_id: uuid.UUID, *, actor_id: uuid.UUID | None
) -> ShopBalance | None:
    """Always possible, whatever the switch says. The money stays."""
    await lock_shop(db, tenant_id)
    row = await _row(db, tenant_id)
    if row is None or not row.auto_renew:
        return row
    row.auto_renew = False
    row.auto_set_by, row.auto_set_at = actor_id, utc_now()
    await _said(db, row, on=False)
    return row


async def _said(db: AsyncSession, row: ShopBalance, *, on: bool) -> None:
    await db.flush()
    await record_audit(
        db,
        AuditAction.BALANCE_AUTO_RENEW_SET,
        entity_type="shop_balance",
        entity_id=row.id,
        context={
            "on": on,
            "plan": row.auto_plan_code,
            "months": row.auto_months,
            "price_paisa": row.auto_price_paisa,
            "consent": row.auto_consent,
        },
        tenant_id=row.tenant_id,
    )


# --------------------------------------------------------------------------- #
# Staff
# --------------------------------------------------------------------------- #


async def take_out(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    kind: BalanceEntryKind,
    amount_paisa: int,
    reference: str,
    note: str,
    admin: str,
) -> tuple[BalanceEntry, bool]:
    """Money that staff sent back, or a top-up entered by mistake. One reference counts once."""
    reference, note = " ".join(reference.split()), note.strip()
    if kind not in (BalanceEntryKind.PAID_BACK, BalanceEntryKind.CORRECTION):
        raise ValueError("staff only take out what was paid back or entered by mistake")
    if amount_paisa <= 0 or len(reference) < 4 or len(note) < 3:
        raise ValidationError(
            "Give the amount, the reference and the reason", details={"code": "EVIDENCE_REQUIRED"}
        )
    await lock_shop(db, tenant_id)
    entry, created = await move(
        db, tenant_id, -amount_paisa, kind, f"staff:{reference.upper()[:80]}",
        note=f"{reference[:80]}: {note}"[:400], by=admin,
    )  # fmt: skip
    if not created:
        if entry.tenant_id != tenant_id or entry.amount_paisa != -amount_paisa:
            raise ConflictError(
                "This reference was already used", details={"code": "REFERENCE_USED"}
            )
        return entry, False
    await record_audit(
        db,
        AuditAction.BALANCE_TAKEN_OUT,
        entity_type="shop_balance_entry",
        entity_id=entry.id,
        reason=note[:400],
        context={
            "kind": str(kind),
            "amount_paisa": amount_paisa,
            "balance_after_paisa": entry.balance_after_paisa,
            "reference": reference[:80],
            "admin": admin,
        },
        tenant_id=tenant_id,
    )
    return entry, True


# --------------------------------------------------------------------------- #
# The worker
# --------------------------------------------------------------------------- #


async def balance_renewals() -> dict[str, int]:
    """Once an hour, before plans are ended: renew what is due. Each shop on its own, so one
    that fails holds up nobody and is tried again in an hour, through its days of grace."""
    now = utc_now()
    counts = {"renewed": 0, "not_renewed": 0, "failed": 0}
    async with system_session("balance: plans that renew from it") as db:
        shops = (
            await db.scalars(
                sa.select(ShopBalance.tenant_id)
                .join(Subscription, Subscription.tenant_id == ShopBalance.tenant_id)
                .join(Tenant, Tenant.id == ShopBalance.tenant_id)
                .where(
                    ShopBalance.auto_renew.is_(True),
                    Tenant.status == str(TenantStatus.ACTIVE),
                    Tenant.deleted_at.is_(None),
                    Subscription.source == str(BillingProviderKind.MANUAL_ADMIN),
                    Subscription.status.in_(_RUNS_ON),
                    Subscription.current_period_end <= now + _AHEAD,
                    Subscription.current_period_end > now - _LATE - _AHEAD,
                )
                .distinct()
            )
        ).all()
    for shop in shops:
        try:
            async with system_session("balance: renew one plan") as db:
                done = await _renew(db, get_settings(), shop, now)
        except Exception:
            log.exception("a plan could not be renewed from the balance")
            counts["failed"] += 1
            continue
        if done is not None:
            counts["renewed" if done else "not_renewed"] += 1
    log.info("balance renewals", extra=counts)
    return counts


async def _renew(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID, now: datetime
) -> bool | None:
    """Renewed, or not and why the shop was told; ``None`` when it is not due after all."""
    from app.api.deps import get_provider_registry
    from app.billing.plans import tell_plan
    from app.billing.providers.eps import new_merchant_txn_id

    shop = await lock_shop(db, tenant_id)
    if shop is None or shop.deleted_at is not None or shop.status != TenantStatus.ACTIVE:
        return None
    balance = await _row(db, tenant_id)
    subscription = await newest_plan(db, tenant_id)
    # Read again under the lock: a payment may have moved the end, or the owner changed their mind.
    if (
        balance is None
        or not balance.auto_renew
        or subscription is None
        or subscription.current_period_end is None
        or not renewable(subscription, now)
    ):
        return None
    end = ensure_utc(subscription.current_period_end)
    if end > now + _AHEAD:
        return None
    plan_code, period = subscription.plan_code, end.isoformat(timespec="seconds")
    next_one = outlook((await active(db, now)).body, balance, subscription)
    assert next_one is not None  # noqa: S101 - auto_renew was read above
    if next_one["state"] != "READY":
        until = ensure_utc(subscription.grace_until) if subscription.grace_until else end
        await tell_plan(
            db,
            tenant_id,
            "AUTO_CONFIRM" if next_one["state"] == "CONFIRM" else "AUTO_FAILED",
            plan_code,
            key=f"plan:auto_failed:{subscription.id}:{period}",
            date=business_date(at=until).isoformat(),
            amount_paisa=next_one["amount_paisa"],
            short_paisa=next_one["short_paisa"],
        )
        return False

    price, months = int(next_one["amount_paisa"]), int(next_one["months"])
    payment = BillingPaymentSubmission(
        id=new_id(),
        tenant_id=tenant_id,
        plan_code=plan_code,
        months=months,
        amount_paisa=price,
        method=BALANCE_METHOD,
        payer_number_masked="",
        payer_key=None,
        trx_id=new_merchant_txn_id(),
        state=str(ManualPaymentState.SUBMITTED),
        submitted_by=balance.auto_set_by,
        purpose=str(PaymentPurpose.PLAN),
    )
    db.add(payment)
    await db.flush()
    _, created = await move(
        db, tenant_id, -price, BalanceEntryKind.RENEWAL,
        f"renewal:{subscription.id}:{period}", submission_id=payment.id,
    )  # fmt: skip
    if not created:
        # This period was paid from the balance before: never take its money twice.
        raise ConflictError("This period was already renewed", details={"code": "ALREADY_RENEWED"})
    await ManualPaymentReview(
        db,
        settings=settings,
        registry=get_provider_registry(settings),
        admin_id=None,
        admin_label=BALANCE_METHOD,
    ).approve(payment.id)
    return True
