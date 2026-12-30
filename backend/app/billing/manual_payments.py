"""Seller payment by bKash / Nagad TrxID (V4 WP2.5).

A seller sends an exact amount to the operator's own bKash or Nagad number and types the
TrxID their wallet showed. It pays for one of two things: a marketplace fee invoice (V5
WP-M4.2) or a credit pack (fees P3). The submission waits in ``SUBMITTED`` until an operator
finds that TrxID in the receiving wallet and approves it: the invoice is then paid, or the
pack granted. Plans are not sold any more; a plan payment already in the queue can still be
reviewed.

What never happens:

*   nothing is granted on submission. A TrxID is a claim, not evidence;
*   no bKash or Nagad API is called. None is contracted, so the check is a
    person reading the receiving wallet (runbook ``MANUAL_PAYMENTS.md``);
*   the payer's number is stored masked only, and neither it nor the TrxID is
    written to the application log;
*   one TrxID pays twice: ``(method, trx_id)`` is unique across every shop and
    state, enforced by the database rather than a tenant-filtered read.

The form is offered only when ``manual_payments_enabled`` is on, the calling build may show
an external payment option (never a Play build, master spec section 27.1) and at least one
receiving account is set; packs only while the Pricing Book meters SMS and calls. The accounts
are set on the admin's Payments page and live in that flag's global payload; until they are
saved there once, ``MANUAL_PAYMENT_ACCOUNTS`` counts.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.models import (
    BillingPaymentSubmission,
    DistributionChannel,
    ManualPaymentMethod,
    ManualPaymentState,
)
from app.common.audit import AuditAction, record_audit
from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlag, FeatureFlagService, FlagKey, FlagScope
from app.common.outbox import OutboxTopic, enqueue
from app.common.phone import normalize_digits, try_normalize_bd_phone
from app.core.clock import ensure_utc, utc_now
from app.core.config import Settings
from app.core.errors import (
    AppError,
    ConflictError,
    ErrorCode,
    NotFoundError,
    RateLimitedError,
    ValidationError,
)
from app.core.ids import new_id
from app.credits import packs
from app.credits.models import PackSource
from app.entitlements.catalog import PlanCode
from app.entitlements.models import Subscription
from app.pricing.schema import PackKind, PriceBody
from app.pricing.service import active, metered_from
from app.promotions.engine import PACK, Promotions
from app.promotions.offers import OfferService
from app.promotions.people import person_key
from app.tenants.models import Tenant

__all__ = [
    "DAYS_PER_MONTH",
    "MARKET_FEE_PLAN_CODE",
    "MAX_MONTHS",
    "MIN_MONTHS",
    "PACK_PLAN_CODE",
    "Availability",
    "ManualPaymentReview",
    "ManualPaymentService",
    "PaymentPurpose",
    "ReceivingAccount",
    "Unavailable",
    "normalise_trx_id",
    "payment_unavailable",
    "period_end_for",
    "receiving_accounts",
    "save_receiving_accounts",
    "shown_accounts",
    "time_left_on",
]

#: Where the admin's list sits in the ``manual_payments_enabled`` flag's global payload.
_ACCOUNTS = "accounts"

MIN_MONTHS = 1
#: ``plan_code`` of a marketplace fee payment (purpose ``MARKET_FEE``).
MARKET_FEE_PLAN_CODE = "market_fee"
#: ``plan_code`` of a pack payment, by TrxID or in Google Play.
PACK_PLAN_CODE = "credit_pack"


class PaymentPurpose(StrEnum):
    PLAN = "PLAN"
    MARKET_FEE = "MARKET_FEE"
    CREDIT_PACK = "CREDIT_PACK"
    #: Money for the shop's balance (``app.billing.balance``).
    BALANCE = "BALANCE"


MAX_MONTHS = 12
#: A paid month is 30 days, whatever the calendar month.
DAYS_PER_MONTH = 30

#: Per shop. Enough for typos; too few to probe which TrxIDs exist.
SUBMITS_PER_WINDOW = 10
SUBMIT_WINDOW_SECONDS = 3600

#: Letters and digits only. No exact wallet format is assumed (none is
#: documented here), just a sane length.
_TRX_RE = re.compile(r"^[A-Z0-9]{6,20}$")
_SEPARATORS = re.compile(r"[\s\-]+")


class Unavailable(StrEnum):
    FEATURE_OFF = "FEATURE_OFF"
    #: Plans are not sold (the name installed apps know).
    FREE_LAUNCH = "FREE_LAUNCH"
    #: SMS and calls are not metered yet, so there is no pack to buy.
    FREE_NOW = "FREE_NOW"
    CHANNEL = "CHANNEL"
    NO_ACCOUNTS = "NO_ACCOUNTS"


@dataclass(frozen=True, slots=True)
class ReceivingAccount:
    """One of the operator's own wallets a seller sends money to."""

    method: ManualPaymentMethod
    #: 11-digit national form, shown to the seller on purpose.
    number: str
    label: str

    def as_dict(self) -> dict[str, str]:
        return {"method": str(self.method), "number": self.number, "label": self.label}


def receiving_accounts(settings: Settings) -> list[ReceivingAccount]:
    """``MANUAL_PAYMENT_ACCOUNTS``, keeping only entries that make sense."""
    return _sensible(settings.manual_payment_accounts or [])


def _sensible(entries: list[Any]) -> list[ReceivingAccount]:
    accounts: list[ReceivingAccount] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        try:
            method = ManualPaymentMethod(str(entry.get("method") or "").strip().upper())
        except ValueError:
            continue
        phone = try_normalize_bd_phone(str(entry.get("number") or ""))
        if phone is None:
            continue
        label = str(entry.get("label") or "").strip()[:40]
        accounts.append(ReceivingAccount(method=method, number=phone.national, label=label))
    return accounts


async def shown_accounts(
    db: AsyncSession, settings: Settings
) -> tuple[list[ReceivingAccount], bool]:
    """The accounts a seller is shown, and whether the admin page set them.

    Read from the database each time, never from the flag cache: money goes to these numbers.
    An empty list saved by the admin means "take no payments", not "use the server's list".
    """
    saved = (await FeatureFlagService(db).payload(FlagKey.MANUAL_PAYMENTS_ENABLED)).get(_ACCOUNTS)
    if isinstance(saved, list):
        return _sensible(saved), True
    return receiving_accounts(settings), False


async def save_receiving_accounts(
    db: AsyncSession, settings: Settings, entries: list[dict[str, str]], *, admin: str, reason: str
) -> None:
    """Replace the whole list. A bad entry refuses all of it: here a typo must not pass."""
    accounts: list[ReceivingAccount] = []
    for index, entry in enumerate(entries):
        found = _sensible([entry])
        if not found:
            raise ValidationError(
                f"Account {index + 1}: not a valid Bangladeshi mobile number",
                code=ErrorCode.INVALID_PHONE_NUMBER,
                details={"field": f"accounts.{index}.number"},
            )
        if any((a.method, a.number) == (found[0].method, found[0].number) for a in accounts):
            raise ValidationError(
                f"Account {index + 1} is in the list twice",
                details={"code": "ACCOUNT_REPEATED", "field": f"accounts.{index}.number"},
            )
        accounts += found
    before, _by_admin = await shown_accounts(db, settings)
    row = await db.scalar(
        sa.select(FeatureFlag)
        .where(
            FeatureFlag.key == str(FlagKey.MANUAL_PAYMENTS_ENABLED),
            FeatureFlag.tenant_id.is_(None),
        )
        .with_for_update()
    )
    if row is None:
        # Setting a number does not start selling: the switch keeps its default, off.
        row = FeatureFlag(
            key=str(FlagKey.MANUAL_PAYMENTS_ENABLED), scope=str(FlagScope.GLOBAL), enabled=False
        )
        db.add(row)
    row.payload = {**(row.payload or {}), _ACCOUNTS: [account.as_dict() for account in accounts]}
    # The audit masks the numbers; the full ones are on the page and in the payload.
    await record_audit(
        db,
        AuditAction.ADMIN_PAYMENT_ACCOUNTS_SET,
        entity_type="feature_flag",
        entity_id=str(FlagKey.MANUAL_PAYMENTS_ENABLED),
        reason=reason,
        context={
            "admin": admin,
            "before": [account.as_dict() for account in before],
            "after": [account.as_dict() for account in accounts],
        },
    )
    await db.flush()


def normalise_trx_id(raw: str | None) -> str:
    """Upper-case, Bangla digits folded, spaces and dashes dropped."""
    text = _SEPARATORS.sub("", normalize_digits(raw or "")).upper()
    if not _TRX_RE.match(text):
        raise ValidationError(
            "A TrxID is 6 to 20 letters and digits",
            message_bn="TrxID ৬ থেকে ২০টি ইংরেজি অক্ষর ও সংখ্যা হয়",
            details={"code": "TRX_ID_INVALID", "field": "trx_id"},
        )
    return text


async def lock_shop(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant | None:
    """One purchase of a shop is delivered at a time, until commit. The shop's own row, because
    a first plan has no subscription to lock. Rows that point at the shop can still be written."""
    row: Tenant | None = await db.scalar(
        sa.select(Tenant)
        .where(Tenant.id == tenant_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    return row


def plan_terms(body: PriceBody, plan_code: str, period: str) -> tuple[Any, int, int]:
    """A plan on sale, its months and its price in paisa."""
    from app.billing.plans import PERIOD_MONTHS

    months = PERIOD_MONTHS.get(str(period).upper())
    terms = next((p for p in body.plans if p.code == plan_code), None)
    if months is None or terms is None or not terms.paid or not terms.on_sale:
        raise ValidationError(
            "Choose Growth or Pro, monthly or yearly",
            message_bn="গ্রোথ বা প্রো, মাসিক বা বার্ষিক বেছে নিন",
            details={"code": "PLAN_NOT_SOLD", "field": "plan_code"},
        )
    return terms, months, terms.price_yearly_paisa if months == 12 else terms.price_monthly_paisa


def pack_terms(body: PriceBody, pack_code: str) -> Any:
    """A pack on sale."""
    pack = next((p for p in body.packs if p.code == pack_code), None)
    if pack is None:
        raise ValidationError(
            "Choose one of the packs",
            message_bn="একটি প্যাক বেছে নিন",
            details={"code": "PACK_NOT_SOLD", "field": "pack_code"},
        )
    return pack


def pack_sold(pack: Any, version_id: uuid.UUID, discount_paisa: int) -> dict[str, Any]:
    """The pack as it was sold: a later price change never alters what was paid for."""
    return {
        **pack.model_dump(mode="json"),
        "pricing_version_id": str(version_id),
        "discount_paisa": discount_paisa,
    }


def period_end_for(current_end: datetime | None, months: int, now: datetime) -> datetime:
    """From the later of now and the current paid end: paid time is never lost."""
    base = max(now, ensure_utc(current_end)) if current_end is not None else now
    return base + timedelta(days=DAYS_PER_MONTH * months)


def time_left_on(
    body: PriceBody, subscription: Subscription | None, plan_code: str, now: datetime
) -> timedelta:
    """The time a shop has left, as time on ``plan_code``.

    The same plan keeps it as it is. On another plan it becomes time of the same worth by the
    two monthly prices in the book, in whole days rounded up: a year of a plan that costs a
    third is four months here. A plan that the book does not hold has no price to compare, so
    its time stays as it is.
    """
    if subscription is None or subscription.current_period_end is None:
        return timedelta(0)
    left = ensure_utc(subscription.current_period_end) - now
    if left <= timedelta(0):
        return timedelta(0)
    prices = {plan.code: plan.price_monthly_paisa for plan in body.plans}
    was, new = prices.get(subscription.plan_code), prices.get(plan_code)
    if subscription.plan_code == plan_code or was is None or not new:
        return left
    worth = (left // timedelta(microseconds=1)) * was
    a_day = (timedelta(days=1) // timedelta(microseconds=1)) * new
    return timedelta(days=-(-worth // a_day))


@dataclass(frozen=True, slots=True)
class Availability:
    available: bool
    reason: Unavailable | None
    accounts: tuple[ReceivingAccount, ...] = ()


@dataclass(frozen=True, slots=True)
class _Claim:
    """A checked "I sent the money": the wallet, the masked payer, the TrxID."""

    method: str
    payer_masked: str
    trx_id: str
    #: This shop's earlier submission with the same TrxID.
    earlier: BillingPaymentSubmission | None
    #: Keyed hash of the paying number; never the number.
    payer_key: str | None


def _already_used() -> ConflictError:
    return ConflictError(
        "This TrxID has already been submitted",
        message_bn="এই TrxID আগেই জমা দেওয়া হয়েছে",
        details={"code": "TRX_ID_ALREADY_USED", "field": "trx_id"},
    )


def payment_unavailable(reason: Unavailable | None) -> AppError:
    return AppError(
        "Paying by bKash or Nagad is not available",
        code=ErrorCode.FEATURE_DISABLED,
        message_bn="এখন বিকাশ বা নগদে পেমেন্ট নেওয়া যাচ্ছে না",
        details={"code": "MANUAL_PAYMENT_UNAVAILABLE", "reason": str(reason)},
    )


class ManualPaymentService:
    """The seller's side. Runs in the shop's tenant-scoped session."""

    def __init__(
        self,
        db: AsyncSession,
        *,
        settings: Settings,
        flags: FeatureFlagService | None = None,
        limiter: RateLimiter | None = None,
    ) -> None:
        self._db = db
        self._settings = settings
        self._flags = flags or FeatureFlagService(db)
        self._limiter = limiter

    async def availability(
        self,
        tenant_id: uuid.UUID,
        channel: DistributionChannel,
        *,
        purpose: PaymentPurpose = PaymentPurpose.PLAN,
    ) -> Availability:
        if not await self._flags.is_enabled(FlagKey.MANUAL_PAYMENTS_ENABLED, tenant_id=tenant_id):
            return Availability(False, Unavailable.FEATURE_OFF)
        if purpose is PaymentPurpose.BALANCE and not await self._flags.is_enabled(
            FlagKey.SHOP_BALANCE_ENABLED, tenant_id=tenant_id
        ):
            return Availability(False, Unavailable.FEATURE_OFF)
        if purpose is PaymentPurpose.PLAN and not any(
            plan.paid and plan.on_sale for plan in (await active(self._db)).body.plans
        ):
            return Availability(False, Unavailable.FREE_LAUNCH)
        if not channel.allows_external_payment_cta:
            return Availability(False, Unavailable.CHANNEL)
        if purpose is PaymentPurpose.CREDIT_PACK and await metered_from(self._db) is None:
            return Availability(False, Unavailable.FREE_NOW)
        accounts, _by_admin = await shown_accounts(self._db, self._settings)
        if not accounts:
            return Availability(False, Unavailable.NO_ACCOUNTS)
        return Availability(True, None, tuple(accounts))

    async def _claim(
        self,
        tenant_id: uuid.UUID,
        channel: DistributionChannel,
        purpose: PaymentPurpose,
        *,
        method: str,
        payer_number: str,
        trx_id: str,
    ) -> _Claim:
        availability = await self.availability(tenant_id, channel, purpose=purpose)
        if not availability.available:
            raise payment_unavailable(availability.reason)
        chosen = str(method).strip().upper()
        if all(str(account.method) != chosen for account in availability.accounts):
            raise ValidationError(
                "Choose bKash or Nagad",
                message_bn="বিকাশ বা নগদ বেছে নিন",
                details={"code": "METHOD_NOT_OFFERED", "field": "method"},
            )
        payer = try_normalize_bd_phone(payer_number)
        if payer is None:
            raise ValidationError(
                "Not a valid Bangladeshi mobile number",
                code=ErrorCode.INVALID_PHONE_NUMBER,
                details={"field": "payer_number"},
            )
        trx = normalise_trx_id(trx_id)
        earlier = await self._db.scalar(
            sa.select(BillingPaymentSubmission).where(
                BillingPaymentSubmission.tenant_id == tenant_id,
                BillingPaymentSubmission.method == chosen,
                BillingPaymentSubmission.trx_id == trx,
            )
        )
        return _Claim(chosen, payer.masked, trx, earlier, person_key(self._settings, payer.e164))

    async def _record(
        self,
        claim: _Claim,
        *,
        tenant_id: uuid.UUID,
        actor_id: uuid.UUID | None,
        purpose: PaymentPurpose,
        plan_code: str,
        amount_paisa: int,
        audit: dict[str, Any],
        months: int = 1,
        **columns: Any,
    ) -> BillingPaymentSubmission:
        limited = await (self._limiter or RateLimiter()).hit(
            "manual-payment-submit",
            str(tenant_id),
            limit=SUBMITS_PER_WINDOW,
            window_seconds=SUBMIT_WINDOW_SECONDS,
        )
        if not limited.allowed:
            raise RateLimitedError(retry_after_seconds=limited.retry_after_seconds)
        # Created inside the savepoint, so a refused insert leaves nothing
        # pending for the next flush (see BillingService._record_transaction).
        savepoint = await self._db.begin_nested()
        try:
            row = BillingPaymentSubmission(
                tenant_id=tenant_id,
                plan_code=plan_code,
                months=months,
                amount_paisa=amount_paisa,
                method=claim.method,
                payer_number_masked=claim.payer_masked,
                payer_key=claim.payer_key,
                trx_id=claim.trx_id,
                state=str(ManualPaymentState.SUBMITTED),
                submitted_by=actor_id,
                purpose=str(purpose),
                **columns,
            )
            self._db.add(row)
            await self._db.flush()
            await savepoint.commit()
        except IntegrityError:
            await savepoint.rollback()
            # Another shop's row: this read cannot see it, the constraint can.
            raise _already_used() from None
        await record_audit(
            self._db,
            AuditAction.BILLING_MANUAL_PAYMENT_SUBMITTED,
            entity_type="billing_payment_submission",
            entity_id=row.id,
            context={
                "purpose": str(purpose),
                "amount_paisa": amount_paisa,
                "method": claim.method,
                **audit,
            },
            tenant_id=tenant_id,
        )
        await enqueue(
            self._db,
            OutboxTopic.STAFF_ALERT,
            {"kind": "PAYMENT", "id": str(row.id)},
            tenant_id=tenant_id,
            dedupe_key=f"staff.alert:payment:{row.id}",
        )
        return row

    async def submit_pack(
        self,
        *,
        tenant_id: uuid.UUID,
        actor_id: uuid.UUID | None,
        channel: DistributionChannel,
        pack_code: str,
        method: str,
        payer_number: str,
        trx_id: str,
    ) -> tuple[BillingPaymentSubmission, bool]:
        """Record a claim for one credit pack at today's price. Returns ``(row, created)``.

        The same shop sending the same TrxID for the same pack again (a retry
        after a dropped connection) gets its first row back; anything else
        with a used TrxID is refused.
        """
        claim = await self._claim(
            tenant_id,
            channel,
            PaymentPurpose.CREDIT_PACK,
            method=method,
            payer_number=payer_number,
            trx_id=trx_id,
        )
        if claim.earlier is not None:
            if (claim.earlier.pack or {}).get("code") == pack_code:
                return claim.earlier, False
            raise _already_used()
        version = await active(self._db)
        pack = pack_terms(version.body, pack_code)
        payment_id = new_id()
        offer = await OfferService(self._db, self._settings).reserve_pack(
            tenant_id, pack.price_paisa, payment_id
        )
        discount = offer.reserved_paisa if offer is not None else 0
        row = await self._record(
            claim,
            tenant_id=tenant_id,
            actor_id=actor_id,
            purpose=PaymentPurpose.CREDIT_PACK,
            plan_code=PACK_PLAN_CODE,
            amount_paisa=pack.price_paisa - discount,
            audit={"pack": pack.code, "discount_paisa": discount},
            id=payment_id,
            pack=pack_sold(pack, version.id, discount),
        )
        return row, True

    async def submit_plan(
        self,
        *,
        tenant_id: uuid.UUID,
        actor_id: uuid.UUID | None,
        channel: DistributionChannel,
        plan_code: str,
        period: str,
        method: str,
        payer_number: str,
        trx_id: str,
    ) -> tuple[BillingPaymentSubmission, bool]:
        """A TrxID for a plan, a month or a year, at today's Pricing Book price.

        An admin approves it; the plan then runs to the paid end plus a 3-day grace.
        """
        _, months, price = plan_terms((await active(self._db)).body, plan_code, period)
        claim = await self._claim(
            tenant_id,
            channel,
            PaymentPurpose.PLAN,
            method=method,
            payer_number=payer_number,
            trx_id=trx_id,
        )
        if claim.earlier is not None:
            if (claim.earlier.plan_code, claim.earlier.months) == (plan_code, months):
                return claim.earlier, False
            raise _already_used()
        row = await self._record(
            claim,
            tenant_id=tenant_id,
            actor_id=actor_id,
            purpose=PaymentPurpose.PLAN,
            plan_code=plan_code,
            amount_paisa=price,
            audit={"plan": plan_code, "months": months},
            months=months,
        )
        return row, True

    async def submit_balance(
        self,
        *,
        tenant_id: uuid.UUID,
        actor_id: uuid.UUID | None,
        channel: DistributionChannel,
        amount_paisa: int,
        method: str,
        payer_number: str,
        trx_id: str,
    ) -> tuple[BillingPaymentSubmission, bool]:
        """A TrxID for money that goes to the shop's balance, once an admin has found it."""
        from app.billing.balance import BALANCE_PLAN_CODE, check_top_up

        claim = await self._claim(
            tenant_id,
            channel,
            PaymentPurpose.BALANCE,
            method=method,
            payer_number=payer_number,
            trx_id=trx_id,
        )
        if claim.earlier is not None:
            if (claim.earlier.purpose, claim.earlier.amount_paisa) == (
                PaymentPurpose.BALANCE,
                amount_paisa,
            ):
                return claim.earlier, False
            raise _already_used()
        await check_top_up(self._db, tenant_id, amount_paisa)
        row = await self._record(
            claim,
            tenant_id=tenant_id,
            actor_id=actor_id,
            purpose=PaymentPurpose.BALANCE,
            plan_code=BALANCE_PLAN_CODE,
            amount_paisa=amount_paisa,
            audit={},
        )
        return row, True

    async def submit_fee(
        self,
        *,
        tenant_id: uuid.UUID,
        actor_id: uuid.UUID | None,
        channel: DistributionChannel,
        invoice_id: uuid.UUID,
        method: str,
        payer_number: str,
        trx_id: str,
    ) -> tuple[BillingPaymentSubmission, bool]:
        """V5 WP-M4.2: a TrxID for one marketplace fee invoice (its exact amount)."""
        from app.market_ledger.fees import FeeInvoiceService
        from app.market_ledger.models import FeeInvoiceState

        claim = await self._claim(
            tenant_id,
            channel,
            PaymentPurpose.MARKET_FEE,
            method=method,
            payer_number=payer_number,
            trx_id=trx_id,
        )
        fees = FeeInvoiceService(self._db, self._settings)
        invoice = await fees.locked(invoice_id)
        if invoice.tenant_id != tenant_id:
            raise NotFoundError("Fee invoice not found")
        if claim.earlier is not None:
            if claim.earlier.market_fee_invoice_id == invoice.id:
                return claim.earlier, False
            raise _already_used()
        if invoice.state != FeeInvoiceState.OPEN:
            raise AppError(
                code=ErrorCode.MARKET_STATEMENT_STATE,
                details={"state": invoice.state, "reason": "not_open"},
            )
        row = await self._record(
            claim,
            tenant_id=tenant_id,
            actor_id=actor_id,
            purpose=PaymentPurpose.MARKET_FEE,
            plan_code=MARKET_FEE_PLAN_CODE,
            amount_paisa=invoice.amount_paisa,
            audit={"invoice_month": invoice.month},
            market_fee_invoice_id=invoice.id,
        )
        await fees.submitted(invoice, row.id)
        return row, True

    async def list_mine(
        self, tenant_id: uuid.UUID, *, limit: int = 20
    ) -> list[BillingPaymentSubmission]:
        rows = await self._db.scalars(
            sa.select(BillingPaymentSubmission)
            .where(BillingPaymentSubmission.tenant_id == tenant_id)
            .order_by(BillingPaymentSubmission.created_at.desc())
            .limit(limit)
        )
        return list(rows.all())

    async def refunded(self, ids: list[uuid.UUID]) -> dict[uuid.UUID, datetime]:
        """When the money of these went back, for those paid online."""
        from app.billing.online_models import OnlinePayment

        rows = await self._db.execute(
            sa.select(OnlinePayment.submission_id, OnlinePayment.refunded_at).where(
                OnlinePayment.submission_id.in_(ids), OnlinePayment.refunded_at.is_not(None)
            )
        )
        return {one: at for one, at in rows.tuples() if one is not None and at is not None}


class ManualPaymentReview:
    """The operator's side. Runs in the admin console's unscoped session, so
    every query names its row or tenant."""

    def __init__(
        self,
        db: AsyncSession,
        *,
        settings: Settings,
        registry: Any,
        admin_id: uuid.UUID | None,
        admin_label: str,
    ) -> None:
        self._db = db
        self._settings = settings
        self._registry = registry
        self._admin_id = admin_id
        self._admin_label = admin_label

    async def list(
        self,
        *,
        state: ManualPaymentState | None = None,
        tenant_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[BillingPaymentSubmission]:
        stmt = sa.select(BillingPaymentSubmission)
        if state is not None:
            stmt = stmt.where(BillingPaymentSubmission.state == str(state))
        if tenant_id is not None:
            stmt = stmt.where(BillingPaymentSubmission.tenant_id == tenant_id)
        # Oldest waiting first: a seller who paid yesterday is served before today.
        order = (
            BillingPaymentSubmission.created_at.asc()
            if state is ManualPaymentState.SUBMITTED
            else BillingPaymentSubmission.created_at.desc()
        )
        return list(
            (await self._db.scalars(stmt.order_by(order).offset(offset).limit(limit))).all()
        )

    async def _locked(self, submission_id: uuid.UUID) -> BillingPaymentSubmission:
        row = (
            await self._db.execute(
                sa.select(BillingPaymentSubmission)
                .where(BillingPaymentSubmission.id == submission_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("No such payment submission")
        return row

    @staticmethod
    def _already_reviewed(row: BillingPaymentSubmission) -> ConflictError:
        return ConflictError(
            f"This payment was already {row.state.lower()}",
            message_bn="এই পেমেন্ট আগেই যাচাই করা হয়েছে",
            details={"code": "PAYMENT_ALREADY_REVIEWED", "state": row.state},
        )

    async def approve(
        self, submission_id: uuid.UUID, *, note: str | None = None
    ) -> tuple[BillingPaymentSubmission, bool]:
        """Grant what was paid for, once. A repeat returns the stored result unchanged."""
        from app.billing.service import BillingService

        row = await self._locked(submission_id)
        if row.state == ManualPaymentState.APPROVED:
            return row, False
        if row.state != ManualPaymentState.SUBMITTED:
            raise self._already_reviewed(row)
        if row.purpose == PaymentPurpose.MARKET_FEE and row.market_fee_invoice_id is not None:
            from app.market_ledger.fees import FeeInvoiceService
            from app.market_ledger.models import FeeInvoiceState

            fees = FeeInvoiceService(self._db, self._settings)
            invoice = await fees.locked(row.market_fee_invoice_id)
            if invoice.state == FeeInvoiceState.PAID or invoice.payment_submission_id not in (
                None,
                row.id,
            ):
                # ``mark_paid`` says nothing for a paid invoice: this money would look settled.
                raise ConflictError(
                    "Another payment already covers this invoice. Return this one.",
                    message_bn="এই ইনভয়েস আগেই অন্য পেমেন্টে পরিশোধ হয়েছে",
                    details={"code": "INVOICE_ALREADY_PAID", "state": invoice.state},
                )
            await fees.mark_paid(row.market_fee_invoice_id, by=self._admin_label[:60])
            row.state = str(ManualPaymentState.APPROVED)
            row.reviewed_by = self._admin_label[:120]
            row.reviewed_at = utc_now()
            row.reason = (note or "").strip()[:300] or None
            await self._reviewed(row, AuditAction.BILLING_MANUAL_PAYMENT_APPROVED)
            return row, True

        if row.purpose == PaymentPurpose.CREDIT_PACK and row.pack is not None:
            row.state = str(ManualPaymentState.APPROVED)
            row.reviewed_by = self._admin_label[:120]
            row.reviewed_at = utc_now()
            row.reason = (note or "").strip()[:300] or None
            await self._db.flush()
            pack, _created = await packs.grant(
                self._db,
                PackKind(row.pack["kind"]),
                row.tenant_id,
                units=int(row.pack["units"]),
                source=PackSource.PAYMENT_SUBMISSION,
                grant_key=f"payment:{row.id}",
                reason=f"{row.method} TrxID {row.trx_id}: {row.pack['code']}",
                granted_by=self._admin_label,
                expires_at=await packs.bought_until(self._db),
                payment_submission_id=row.id,
            )
            row.period_end = pack.expires_at
            price, off = int(row.pack["price_paisa"]), int(row.pack.get("discount_paisa") or 0)
            await Promotions(self._db, self._settings).settle(
                PACK, row.id, price, bps=0, discount_paisa=off
            )
            await self._reviewed(row, AuditAction.BILLING_MANUAL_PAYMENT_APPROVED)
            return row, True

        if row.purpose == PaymentPurpose.BALANCE:
            from app.billing.balance import move
            from app.billing.balance_models import BalanceEntryKind

            await lock_shop(self._db, row.tenant_id)
            await move(
                self._db,
                row.tenant_id,
                row.amount_paisa,
                BalanceEntryKind.TOP_UP,
                f"payment:{row.id}",
                submission_id=row.id,
                by=self._admin_label,
            )
            row.state = str(ManualPaymentState.APPROVED)
            row.reviewed_by = self._admin_label[:120]
            row.reviewed_at = utc_now()
            row.reason = (note or "").strip()[:300] or None
            await self._reviewed(row, AuditAction.BILLING_MANUAL_PAYMENT_APPROVED)
            return row, True

        plan = PlanCode(row.plan_code)
        # Before the current end is read: two payments approved at once both count.
        await lock_shop(self._db, row.tenant_id)
        billing = BillingService(self._db, settings=self._settings, registry=self._registry)
        current = await billing.current_subscription(row.tenant_id)
        now = utc_now()
        body = (await active(self._db, now)).body
        period_end = period_end_for(
            now + time_left_on(body, current, str(plan), now), row.months, now
        )
        note = (note or "").strip()[:300] or None
        reason = f"{row.method} TrxID {row.trx_id}: {plan} × {row.months} month(s)"
        subscription = await billing.grant_manual_subscription(
            tenant_id=row.tenant_id,
            plan=plan,
            until=period_end,
            reason=reason + (f" ({note})" if note else ""),
            actor_id=self._admin_id,
            actor_label=self._admin_label,
            amount_paisa=row.amount_paisa,
            provider_reference=f"{row.method}:{row.trx_id}",
            provider_event_id=f"manual_payment:{row.id}",
        )
        # Plans: 3 days of grace after the paid end, then Free (PLANS_PROMPT.md §1.5 rule 3).
        from app.billing.plans import GRACE_DAYS

        subscription.grace_until = period_end + timedelta(days=GRACE_DAYS)
        row.state = str(ManualPaymentState.APPROVED)
        row.reviewed_by = self._admin_label[:120]
        row.reviewed_at = now
        row.reason = note
        row.period_end = period_end
        row.subscription_id = subscription.id
        await self._reviewed(row, AuditAction.BILLING_MANUAL_PAYMENT_APPROVED)
        return row, True

    async def reject(
        self, submission_id: uuid.UUID, *, reason: str
    ) -> tuple[BillingPaymentSubmission, bool]:
        """Refuse it with a reason the seller sees. A repeat changes nothing."""
        text = (reason or "").strip()
        if len(text) < 3:
            raise ValidationError(
                "Say why the payment is rejected", details={"code": "REASON_REQUIRED"}
            )
        row = await self._locked(submission_id)
        if row.state == ManualPaymentState.REJECTED:
            return row, False
        if row.state != ManualPaymentState.SUBMITTED:
            raise self._already_reviewed(row)
        row.state = str(ManualPaymentState.REJECTED)
        row.reviewed_by = self._admin_label[:120]
        row.reviewed_at = utc_now()
        row.reason = text[:400]
        if row.purpose == PaymentPurpose.MARKET_FEE and row.market_fee_invoice_id is not None:
            from app.market_ledger.fees import FeeInvoiceService

            await FeeInvoiceService(self._db, self._settings).payment_rejected(
                row.market_fee_invoice_id, row.id
            )
        if row.purpose == PaymentPurpose.CREDIT_PACK:
            await Promotions(self._db, self._settings).release(PACK, row.id)
        await self._reviewed(row, AuditAction.BILLING_MANUAL_PAYMENT_REJECTED)
        return row, True

    async def _reviewed(self, row: BillingPaymentSubmission, action: AuditAction) -> None:
        await self._db.flush()
        await record_audit(
            self._db,
            action,
            entity_type="billing_payment_submission",
            entity_id=row.id,
            reason=row.reason,
            context={
                "plan": row.plan_code,
                "months": row.months,
                "amount_paisa": row.amount_paisa,
                "method": row.method,
                "admin": self._admin_label,
                "period_end": row.period_end.isoformat() if row.period_end else None,
            },
            tenant_id=row.tenant_id,
        )
        # The seller's notification, in their own tenant scope (app.billing.jobs).
        await enqueue(
            self._db,
            OutboxTopic.BILLING_MANUAL_PAYMENT_REVIEWED,
            {"submission_id": str(row.id), "state": row.state},
            tenant_id=row.tenant_id,
            dedupe_key=f"manual_payment:{row.id}:{row.state}",
        )
