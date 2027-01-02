"""Online payments on EPS's hosted page: start one, find out whether it was paid, deliver once.

A payment is delivered by one path only, :func:`check_payment`, whoever asks: the worker, the buyer
who came back, or a person of the staff. It asks EPS with no database transaction open, then decides
under locks. The delivery itself is the existing review of a TrxID payment
(:meth:`~app.billing.manual_payments.ManualPaymentReview.approve`): there is no second way to grant.

*   A returning browser proves nothing. Only EPS's own answer about our own number does.
*   A start is never sent twice. When its answer is lost, the row stays ``CREATED`` and is asked
    about like any other.
*   ``eps_payments_enabled`` off stops new payments and new trips to EPS's page. Everything that
    has already begun is still checked, delivered, shown and refunded.

Locks, always in this order: the shop, the payment, then what is being paid for.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.manual_payments import (
    MARKET_FEE_PLAN_CODE,
    PACK_PLAN_CODE,
    ManualPaymentReview,
    PaymentPurpose,
    Unavailable,
    lock_shop,
    pack_sold,
    pack_terms,
    plan_terms,
)
from app.billing.models import BillingPaymentSubmission, ManualPaymentState
from app.billing.online_models import EPS_METHOD, OnlinePayment, OnlinePaymentState
from app.billing.pack_use import require_usable
from app.billing.providers.eps import (
    Buyer,
    EpsError,
    EpsNotSent,
    EpsRefused,
    EpsStart,
    ReturnUrls,
    Verdict,
    VerdictKind,
    eps_client,
    judge,
    new_merchant_txn_id,
)
from app.common.audit import ActorType, AuditAction, record_audit
from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import ensure_utc, utc_now
from app.core.config import EPS_LIVE_ORIGIN, Settings, get_settings
from app.core.context import use_context
from app.core.errors import (
    AppError,
    ConflictError,
    ErrorCode,
    IdempotencyConflictError,
    NotFoundError,
    RateLimitedError,
    ValidationError,
)
from app.core.ids import new_id
from app.core.logging import get_logger
from app.core.security import CredentialVault
from app.db.session import system_session
from app.market_ledger import wallet
from app.pricing.service import active, metered_from
from app.promotions.engine import PACK, Promotions
from app.promotions.offers import OfferService

__all__ = [
    "CONSENT_VERSION",
    "OnlinePaymentService",
    "Purchase",
    "Started",
    "check_payment",
    "next_check",
    "online_payments_reconcile",
]

log = get_logger("app.billing.online")

#: The terms line the buyer ticks. Changes when its meaning changes.
CONSENT_VERSION = "2026-12-30"
#: How long EPS's page is offered again to the buyer who already has it.
CHECKOUT_LIFE = timedelta(minutes=20)
#: One question about one payment in this time, whoever asks.
MIN_GAP = timedelta(seconds=10)
#: Longer than the slowest exchange with EPS, so a lease only runs out when its owner died.
LEASE = timedelta(minutes=3)

STARTS_PER_HOUR = 10

#: When a payment is asked about, by its age.
_FIRST = (2, 5, 15, 60)
_EVERY = timedelta(hours=3)
#: Unpaid after this, it expires; it is then still asked about daily.
WINDOW = timedelta(hours=48)
_LATE_DAYS = 7
#: The same, when EPS has not given one readable answer: a week is not lost to an outage.
_LATE_DAYS_UNANSWERED = 14

_OPEN = (OnlinePaymentState.CREATED, OnlinePaymentState.PENDING, OnlinePaymentState.EXPIRED)
#: A REVIEW whose cause can go away. Everything else about it stays with a person.
RECOVERABLE = frozenset({"GRANT_FAILED", "MANUAL_CLAIM_WAITING"})


def next_check(created_at: datetime, now: datetime, *, answered: bool = True) -> datetime | None:
    """When to ask next. Counted from the start only, so asking by hand never moves the end."""
    created_at = ensure_utc(created_at)
    age = now - created_at
    for minutes in _FIRST:
        if age < timedelta(minutes=minutes):
            return created_at + timedelta(minutes=minutes)
    if age < WINDOW:
        first = timedelta(minutes=_FIRST[-1])
        step = (age - first) // _EVERY + 1
        return created_at + min(first + step * _EVERY, WINDOW)
    day = (age - WINDOW) // timedelta(days=1) + 1
    if day > (_LATE_DAYS if answered else _LATE_DAYS_UNANSWERED):
        return None
    return created_at + WINDOW + timedelta(days=day)


def environment_of(settings: Settings) -> str:
    return "LIVE" if settings.eps_base_url == EPS_LIVE_ORIGIN else "SANDBOX"


def return_urls(settings: Settings) -> ReturnUrls | None:
    """Our three addresses for EPS, from the API's own public address only. ``None`` when that
    is not https; a developer's own machine may use http."""
    base = settings.public_base_url.rstrip("/")
    parts = urlsplit(base)
    local = parts.hostname in ("localhost", "127.0.0.1") and not settings.app_env.is_deployed
    if parts.scheme != "https" and not local:
        return None
    if parts.username or parts.password or parts.query or parts.fragment:
        return None
    path = f"{base}{settings.api_v1_prefix}/billing/online/return"
    return ReturnUrls(f"{path}/success", f"{path}/fail", f"{path}/cancel")


@dataclass(frozen=True, slots=True)
class Purchase:
    """What the buyer chose: exactly one of a plan, a pack, a fee invoice or a wallet top-up."""

    purpose: PaymentPurpose
    plan_code: str | None = None
    period: str | None = None
    pack_code: str | None = None
    invoice_id: uuid.UUID | None = None
    #: Money for the shop's wallet for creators. It is also the total the buyer agrees to.
    wallet_paisa: int | None = None

    def selector(self) -> list[str | None]:
        invoice = str(self.invoice_id) if self.invoice_id else None
        return [str(self.purpose), self.plan_code, self.period, self.pack_code, invoice]


@dataclass(frozen=True, slots=True)
class Started:
    payment: OnlinePayment
    #: ``REDIRECT`` (with ``redirect_url``), ``WAIT`` (we are finding out), ``RETRY`` (it never
    #: started: try again), ``DONE``.
    action: str
    redirect_url: str | None
    created: bool


def _unavailable(reason: str) -> AppError:
    return AppError(
        "Paying online is not available",
        code=ErrorCode.FEATURE_DISABLED,
        message_bn="এখন অনলাইনে পেমেন্ট নেওয়া যাচ্ছে না",
        details={"code": "ONLINE_PAYMENT_UNAVAILABLE", "reason": reason},
    )


def _vault_context(payment_id: uuid.UUID) -> str:
    return f"online_payment:{payment_id}"


class OnlinePaymentService:
    """The buyer's side. Runs in the shop's tenant-scoped session."""

    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    # ------------------------------------------------------------- may it be offered ---

    async def switched_on(self, tenant_id: uuid.UUID) -> bool:
        return await FeatureFlagService(self._db).is_enabled(
            FlagKey.EPS_PAYMENTS_ENABLED, tenant_id=tenant_id
        )

    async def unavailable(
        self, tenant_id: uuid.UUID, purpose: PaymentPurpose, *, web: bool
    ) -> str | None:
        """Why not, or ``None``. Needs no receiving number and no manual-payment flag."""
        if not await self.switched_on(tenant_id):
            return str(Unavailable.FEATURE_OFF)
        if not web:
            return str(Unavailable.CHANNEL)
        if not self._settings.eps_configured or return_urls(self._settings) is None:
            return "NOT_CONFIGURED"
        if purpose is PaymentPurpose.MARKET_WALLET and not await wallet.open_for(
            self._db, self._settings, tenant_id
        ):
            return str(Unavailable.FEATURE_OFF)
        if purpose is PaymentPurpose.PLAN and not any(
            plan.paid and plan.on_sale for plan in (await active(self._db)).body.plans
        ):
            return str(Unavailable.FREE_LAUNCH)
        if purpose is PaymentPurpose.CREDIT_PACK and await metered_from(self._db) is None:
            return str(Unavailable.FREE_NOW)
        return None

    async def offer(
        self, tenant_id: uuid.UUID, purpose: PaymentPurpose, *, web: bool
    ) -> dict[str, Any]:
        """The ``online`` part of the plan, pack and invoice answers."""
        reason = await self.unavailable(tenant_id, purpose, web=web)
        return {
            "available": reason is None,
            "reason": reason,
            "merchant_name": self._settings.eps_merchant_name if reason is None else None,
        }

    # ---------------------------------------------------------------------- start ---

    async def start(
        self,
        *,
        tenant_id: uuid.UUID,
        actor_id: uuid.UUID,
        web: bool,
        purchase: Purchase,
        expected_total_paisa: int,
        request_key: str,
        buyer: Buyer,
        retry_of: str | None = None,
    ) -> Started:
        """One payment for one ``request_key``. EPS is asked for a page at most once for it."""
        intent = hashlib.sha256(
            json.dumps(
                [str(actor_id), *purchase.selector(), expected_total_paisa, retry_of],
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        known = await self._by_key(tenant_id, request_key)
        if known is not None:
            return await self._again(known, intent, web=web)

        reason = await self.unavailable(tenant_id, purchase.purpose, web=web)
        if reason is not None:
            raise _unavailable(reason)
        for scope, who in (("online-pay-shop", tenant_id), ("online-pay-user", actor_id)):
            turn = await RateLimiter().hit(
                scope, str(who), limit=STARTS_PER_HOUR, window_seconds=3600
            )
            if not turn.allowed:
                raise RateLimitedError(retry_after_seconds=turn.retry_after_seconds)

        row, name = await self._resolve(tenant_id, purchase)
        row.order_id = await self._order_id(tenant_id, row, retry_of)
        row.initiated_by = actor_id
        row.request_key = request_key
        row.intent_hash = intent
        # Written before the offer is reserved: the second of two identical clicks waits here
        # for the first, then finds its row.
        self._db.add(row)
        try:
            await self._db.flush()
        except IntegrityError:
            await self._db.rollback()
            known = await self._by_key(tenant_id, request_key)
            if known is None:
                raise
            return await self._again(known, intent, web=web)

        if row.pack is not None:
            if retry_of is not None:
                # One purchase, one offer: it moves from the earlier try to this one.
                await _release_twins(self._db, row, self._settings)
            offer = await OfferService(self._db, self._settings).reserve_pack(
                tenant_id, row.amount_paisa, row.id
            )
            discount = offer.reserved_paisa if offer is not None else 0
            row.pack = {**row.pack, "discount_paisa": discount}
            row.snapshot = {**row.snapshot, "discount_paisa": discount}
            if row.amount_paisa <= discount:
                raise ValidationError(
                    "There is nothing to pay online", details={"code": "NOTHING_TO_PAY"}
                )
            row.amount_paisa -= discount
        if row.amount_paisa != expected_total_paisa:
            # The buyer agreed to another number. Nothing is kept; they look and decide again.
            raise ConflictError(
                "The price has changed. Check the new total and confirm again.",
                message_bn="দাম বদলেছে। নতুন মোট টাকা দেখে আবার নিশ্চিত করুন।",
                details={"code": "PRICE_CHANGED", "amount_paisa": row.amount_paisa},
            )
        await record_audit(
            self._db,
            AuditAction.ONLINE_PAYMENT_STARTED,
            entity_type="online_payment",
            entity_id=row.id,
            context={
                "purpose": row.purpose,
                "amount_paisa": row.amount_paisa,
                "order_id": str(row.order_id),
                "merchant_txn_id": row.merchant_txn_id,
                "environment": row.environment,
            },
            tenant_id=tenant_id,
        )
        await self._db.commit()

        # No transaction is open from here until EPS has answered.
        found: EpsStart | EpsError
        try:
            urls = return_urls(self._settings)
            assert urls is not None  # noqa: S101 - unavailable() refused it above
            found = await eps_client(self._settings).start(
                merchant_txn_id=row.merchant_txn_id,
                customer_order_id=row.customer_order_id,
                amount_paisa=row.amount_paisa,
                product_name=name,
                buyer=buyer,
                urls=urls,
            )
        except EpsError as exc:
            found = exc
        return await self._answered(row, found)

    async def _by_key(self, tenant_id: uuid.UUID, request_key: str) -> OnlinePayment | None:
        row: OnlinePayment | None = await self._db.scalar(
            sa.select(OnlinePayment)
            .where(OnlinePayment.tenant_id == tenant_id, OnlinePayment.request_key == request_key)
            .execution_options(populate_existing=True)
        )
        return row

    async def _again(self, row: OnlinePayment, intent: str, *, web: bool) -> Started:
        """The same click again: the same payment, and the page only while it may be used."""
        if row.intent_hash != intent:
            raise IdempotencyConflictError(
                "This payment request was already used for something else",
                details={"code": "REQUEST_KEY_REUSED"},
            )
        url = None
        if (
            row.state == OnlinePaymentState.PENDING
            and web
            and self._settings.eps_configured
            and row.checkout_enc
            and row.checkout_expires_at is not None
            and ensure_utc(row.checkout_expires_at) > utc_now()
            and await self.switched_on(row.tenant_id)
        ):
            url = CredentialVault(self._settings).decrypt(
                row.checkout_enc, context=_vault_context(row.id)
            )
        return Started(row, _action(row, url), url, created=False)

    async def _resolve(self, tenant_id: uuid.UUID, purchase: Purchase) -> tuple[OnlinePayment, str]:
        """The purchase at today's terms, all from our side, and its name for EPS's page."""
        version = await active(self._db)
        number = new_merchant_txn_id()
        now = utc_now()
        row = OnlinePayment(
            id=new_id(),
            tenant_id=tenant_id,
            purpose=str(purchase.purpose),
            months=1,
            currency="BDT",
            environment=environment_of(self._settings),
            consent_version=CONSENT_VERSION,
            merchant_txn_id=number,
            customer_order_id=f"EB{number}",
            state=OnlinePaymentState.CREATED,
            checks=0,
            created_at=now,
            next_check_at=next_check(now, now),
        )
        if purchase.purpose is PaymentPurpose.PLAN:
            terms, months, price = plan_terms(
                version.body, purchase.plan_code or "", purchase.period or ""
            )
            row.plan_code, row.months, row.amount_paisa = terms.code, months, price
            row.snapshot = {"name_en": terms.name_en, "name_bn": terms.name_bn}
            name = f"ecomsbd {terms.name_en} plan, {months} month{'s' if months > 1 else ''}"
        elif purchase.purpose is PaymentPurpose.CREDIT_PACK:
            pack = pack_terms(version.body, purchase.pack_code or "")
            await require_usable(self._db, tenant_id, pack)
            row.plan_code, row.amount_paisa = PACK_PLAN_CODE, pack.price_paisa
            row.pack = pack_sold(pack, version.id, 0)
            row.snapshot = {
                "name_en": pack.name_en,
                "name_bn": pack.name_bn,
                "units": pack.units,
                "discount_paisa": 0,
            }
            name = f"ecomsbd {pack.name_en}"
        elif purchase.purpose is PaymentPurpose.MARKET_WALLET:
            row.plan_code = wallet.WALLET_PLAN_CODE
            row.amount_paisa = wallet.check_top_up(purchase.wallet_paisa or 0)
            row.snapshot = {"name_en": "Wallet for creators", "name_bn": "ক্রিয়েটরদের ওয়ালেট"}
            name = "ecomsbd wallet for creators"
        else:
            from app.market_ledger.fees import FeeInvoiceService
            from app.market_ledger.models import FeeInvoiceState

            if purchase.invoice_id is None:
                raise NotFoundError("Fee invoice not found")
            invoice = await FeeInvoiceService(self._db, self._settings).locked(purchase.invoice_id)
            if invoice.tenant_id != tenant_id:
                raise NotFoundError("Fee invoice not found")
            if invoice.state != FeeInvoiceState.OPEN:
                raise AppError(
                    code=ErrorCode.MARKET_STATEMENT_STATE,
                    details={"state": invoice.state, "reason": "not_open"},
                )
            if invoice.amount_paisa <= 0:
                raise ValidationError(
                    "There is nothing to pay online", details={"code": "NOTHING_TO_PAY"}
                )
            row.plan_code, row.amount_paisa = MARKET_FEE_PLAN_CODE, invoice.amount_paisa
            row.market_fee_invoice_id = invoice.id
            row.snapshot = {"invoice_month": str(invoice.month)}
            name = f"ecomsbd marketplace fee {invoice.month}"
        row.snapshot = {
            **row.snapshot,
            "pricing_version_id": str(version.id),
            "price_paisa": row.amount_paisa,
        }
        return row, name[:100]

    async def _order_id(
        self, tenant_id: uuid.UUID, row: OnlinePayment, retry_of: str | None
    ) -> uuid.UUID:
        """A new purchase, or the one an earlier try was for. A fee invoice is its own order."""
        order_id = row.market_fee_invoice_id
        if order_id is None and retry_of is None:
            return new_id()
        if order_id is None:
            earlier = await self._db.scalar(
                sa.select(OnlinePayment).where(
                    OnlinePayment.tenant_id == tenant_id,
                    OnlinePayment.merchant_txn_id == retry_of,
                )
            )
            if earlier is None:
                raise NotFoundError("No such payment")
            if earlier.state == OnlinePaymentState.REFUNDED:
                return new_id()
            same = (earlier.purpose, earlier.plan_code, earlier.months) == (
                row.purpose,
                row.plan_code,
                row.months,
            ) and (earlier.pack or {}).get("code") == (row.pack or {}).get("code")
            if row.purpose == PaymentPurpose.MARKET_WALLET:
                same = same and earlier.amount_paisa == row.amount_paisa
            if not same:
                return new_id()
            order_id = earlier.order_id
        paid = await self._db.scalar(
            sa.select(OnlinePayment.merchant_txn_id).where(
                OnlinePayment.tenant_id == tenant_id,
                OnlinePayment.order_id == order_id,
                OnlinePayment.paid_at.is_not(None),
                OnlinePayment.state != str(OnlinePaymentState.REFUNDED),
            )
        )
        if paid is not None:
            raise ConflictError(
                "This was already paid for",
                message_bn="এটির পেমেন্ট আগেই হয়ে গেছে",
                details={"code": "ALREADY_PAID", "payment": paid},
            )
        return order_id

    async def _answered(self, row: OnlinePayment, found: EpsStart | EpsError) -> Started:
        """Write down what EPS said, only while nothing newer has been written."""
        now = utc_now()
        values: dict[str, Any] = {"updated_at": now}
        ended = False
        url = None
        if isinstance(found, EpsStart):
            url = found.redirect_url
            values |= {
                "state": OnlinePaymentState.PENDING,
                "initialization_id": found.transaction_id,
                "checkout_enc": CredentialVault(self._settings).encrypt(
                    url, context=_vault_context(row.id)
                ),
                "checkout_expires_at": now + CHECKOUT_LIFE,
            }
        else:
            values["last_result"] = found.code
            # Only these two mean that nobody can pay it. Any other error stays open.
            ended = isinstance(found, (EpsNotSent, EpsRefused))
            if ended:
                values |= {
                    "state": OnlinePaymentState.EXPIRED,
                    "reason": "NOT_STARTED",
                    # Refused is EPS's word, so it is still looked at for the usual week.
                    "next_check_at": row.next_check_at if isinstance(found, EpsRefused) else None,
                }
        written = await self._db.execute(
            sa.update(OnlinePayment)
            .where(
                OnlinePayment.id == row.id,
                OnlinePayment.tenant_id == row.tenant_id,
                OnlinePayment.state == OnlinePaymentState.CREATED,
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        if not written.rowcount:  # type: ignore[attr-defined]
            url = None
        elif not isinstance(found, EpsStart):
            log.warning("online payment not started", extra={"code": found.code, "ended": ended})
            if ended and row.pack is not None:
                await Promotions(self._db, self._settings).release(PACK, row.id)
            await record_audit(
                self._db,
                AuditAction.ONLINE_PAYMENT_NOT_STARTED,
                entity_type="online_payment",
                entity_id=row.id,
                reason=found.code,
                context={"ended": ended},
                tenant_id=row.tenant_id,
            )
            if found.code == "CHECKOUT_PAGE_NOT_ALLOWED":
                await _tell_staff(self._db, row, found.code)
        await self._db.commit()
        await self._db.refresh(row)
        return Started(row, _action(row, url), url, created=True)

    # ----------------------------------------------------------------------- read ---

    async def mine(
        self, tenant_id: uuid.UUID, purposes: list[PaymentPurpose], *, limit: int = 30
    ) -> list[tuple[OnlinePayment, BillingPaymentSubmission | None]]:
        rows = await self._db.execute(
            sa.select(OnlinePayment, BillingPaymentSubmission)
            .outerjoin(
                BillingPaymentSubmission, BillingPaymentSubmission.id == OnlinePayment.submission_id
            )
            .where(
                OnlinePayment.tenant_id == tenant_id,
                OnlinePayment.purpose.in_([str(p) for p in purposes]),
            )
            .order_by(OnlinePayment.created_at.desc())
            .limit(limit)
        )
        return [(payment, submission) for payment, submission in rows.tuples()]

    async def one(
        self, tenant_id: uuid.UUID, purposes: list[PaymentPurpose], number: str
    ) -> tuple[OnlinePayment, BillingPaymentSubmission | None]:
        """This shop's own payment; any other number does not exist."""
        row = await self._db.scalar(
            sa.select(OnlinePayment)
            .where(
                OnlinePayment.tenant_id == tenant_id,
                OnlinePayment.merchant_txn_id == number,
                OnlinePayment.purpose.in_([str(p) for p in purposes]),
            )
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise NotFoundError("No such payment")
        submission = (
            await self._db.get(BillingPaymentSubmission, row.submission_id)
            if row.submission_id
            else None
        )
        return row, submission


def _action(row: OnlinePayment, url: str | None) -> str:
    if url is not None:
        return "REDIRECT"
    if row.state in (OnlinePaymentState.PAID, OnlinePaymentState.REFUNDED):
        return "DONE"
    if row.state == OnlinePaymentState.EXPIRED:
        return "RETRY"
    return "WAIT"


# --------------------------------------------------------------------------- #
# Finding out, and delivering
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class _Claim:
    """The right to ask EPS about one payment, for :data:`LEASE`."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    lease_id: uuid.UUID
    merchant_txn_id: str
    customer_order_id: str
    initialization_id: str | None
    amount_paisa: int
    environment: str


_CLAIM = (
    OnlinePayment.id,
    OnlinePayment.tenant_id,
    OnlinePayment.merchant_txn_id,
    OnlinePayment.customer_order_id,
    OnlinePayment.initialization_id,
    OnlinePayment.amount_paisa,
    OnlinePayment.environment,
)


async def _claim(db: AsyncSession, ids: list[uuid.UUID], *where: Any) -> list[_Claim]:
    """Take the lease of each, if it is free. One conditional ``UPDATE`` each: of two askers at
    the same moment one gets it."""
    now, claims = utc_now(), []
    for payment_id in ids:
        lease = new_id()
        taken = await db.execute(
            sa.update(OnlinePayment)
            .where(
                OnlinePayment.id == payment_id,
                sa.or_(OnlinePayment.lease_until.is_(None), OnlinePayment.lease_until < now),
                *where,
            )
            .values(
                lease_id=lease,
                lease_until=now + LEASE,
                last_checked_at=now,
                checks=OnlinePayment.checks + 1,
            )
            .execution_options(synchronize_session=False)
        )
        if taken.rowcount:  # type: ignore[attr-defined]
            row = (await db.execute(sa.select(*_CLAIM).where(OnlinePayment.id == payment_id))).one()
            claims.append(
                _Claim(
                    id=row.id,
                    tenant_id=row.tenant_id,
                    lease_id=lease,
                    merchant_txn_id=row.merchant_txn_id,
                    customer_order_id=row.customer_order_id,
                    initialization_id=row.initialization_id,
                    amount_paisa=row.amount_paisa,
                    environment=row.environment,
                )
            )
    return claims


async def check_payment(
    payment_id: uuid.UUID, *, settings: Settings | None = None, staff: bool = False
) -> bool:
    """Ask EPS about one payment now, if nobody just did. True when it was asked.

    ``staff`` also takes a REVIEW whose cause can go away. Nothing here extends the time a
    payment is looked at, and nothing is delivered on the word of whoever asked."""
    settings = settings or get_settings()
    if not settings.eps_configured:
        return False
    now = utc_now()
    states: list[Any] = [
        sa.and_(
            OnlinePayment.state.in_([str(s) for s in _OPEN]),
            sa.true() if staff else OnlinePayment.next_check_at.is_not(None),
        )
    ]
    if staff:
        states.append(OnlinePayment.state == str(OnlinePaymentState.REVIEW))
    async with system_session("online payments: check one") as db:
        claims = await _claim(
            db,
            [payment_id],
            OnlinePayment.environment == environment_of(settings),
            sa.or_(
                OnlinePayment.last_checked_at.is_(None),
                OnlinePayment.last_checked_at <= now - MIN_GAP,
            ),
            sa.or_(*states),
        )
    if not claims:
        return False
    await _decide(claims[0], await _ask(claims[0], settings), settings, staff=staff)
    return True


async def _ask(claim: _Claim, settings: Settings) -> Verdict | EpsError:
    """EPS's answer, judged. No database session is open here."""
    try:
        client = eps_client(settings)
        answer = await client.check(claim.merchant_txn_id)
    except EpsError as exc:
        return exc
    return judge(
        answer,
        merchant_txn_id=claim.merchant_txn_id,
        amount_paisa=claim.amount_paisa,
        customer_order_id=claim.customer_order_id,
        initialization_id=claim.initialization_id,
        merchant_id=client.merchant_id,
        store_id=client.store_id,
    )


async def _held(db: AsyncSession, claim: _Claim) -> OnlinePayment | None:
    """The payment, locked, if this answer still counts: its lease is ours and nothing final has
    been written since the question was asked."""
    row: OnlinePayment | None = await db.scalar(
        sa.select(OnlinePayment)
        .where(OnlinePayment.id == claim.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None or row.lease_id != claim.lease_id:
        return None
    if row.state in (OnlinePaymentState.PAID, OnlinePaymentState.REFUNDED):
        return None
    return row


async def _decide(
    claim: _Claim, found: Verdict | EpsError, settings: Settings, *, staff: bool = False
) -> None:
    with use_context(
        tenant_id=claim.tenant_id,
        user_id=None,
        actor_type=ActorType.SYSTEM,
        job_name="online_payments",
    ):
        if isinstance(found, Verdict) and found.kind is VerdictKind.PAID:
            try:
                async with system_session("online payments: deliver one") as db:
                    await _deliver(db, claim, found, settings)
                return
            except Exception as exc:
                # The whole delivery was rolled back. The money is still here, so it is written
                # down on its own; the error's text may hold a statement, so only its kind is.
                log.error(
                    "online payment paid but not delivered",
                    extra={"payment_id": str(claim.id), "error": type(exc).__name__},
                )
            async with system_session("online payments: money without delivery") as db:
                row = await _held(db, claim)
                if row is not None:
                    await _to_review(db, row, "GRANT_FAILED", found, money=True)
            return
        async with system_session("online payments: note an answer") as db:
            row = await _held(db, claim)
            if row is not None:
                await _note(db, row, found, settings, staff=staff)


async def _note(
    db: AsyncSession,
    row: OnlinePayment,
    found: Verdict | EpsError,
    settings: Settings,
    *,
    staff: bool,
) -> None:
    """An answer that is not a payment: a mismatch for a person, or one more look later."""
    now = utc_now()
    _let_go(row, now)
    answered = isinstance(found, Verdict)
    row.last_result = (
        ((found.status_word or found.reason) if isinstance(found, Verdict) else found.code) or ""
    )[:40]
    if staff:
        await record_audit(
            db,
            AuditAction.ONLINE_PAYMENT_CHECKED,
            entity_type="online_payment",
            entity_id=row.id,
            reason=row.last_result,
            tenant_id=row.tenant_id,
        )
    if row.state == OnlinePaymentState.REVIEW:
        return
    if isinstance(found, Verdict) and found.kind is VerdictKind.MISMATCH:
        await _to_review(db, row, found.reason or "MISMATCH", found, money=False)
        return
    if now - ensure_utc(row.created_at) >= WINDOW and row.state != OnlinePaymentState.EXPIRED:
        row.state = OnlinePaymentState.EXPIRED
        row.reason = "NOT_PAID_IN_TIME"
        if row.pack is not None:
            await Promotions(db, settings).release(PACK, row.id)
        await record_audit(
            db,
            AuditAction.ONLINE_PAYMENT_EXPIRED,
            entity_type="online_payment",
            entity_id=row.id,
            reason=row.last_result,
            tenant_id=row.tenant_id,
        )
    row.next_check_at = next_check(row.created_at, now, answered=answered)


def _let_go(row: OnlinePayment, now: datetime) -> None:
    row.lease_id = row.lease_until = None
    if row.checkout_expires_at is not None and ensure_utc(row.checkout_expires_at) <= now:
        row.checkout_enc = None


def _proof(row: OnlinePayment, found: Verdict, **more: Any) -> dict[str, Any]:
    return {
        "status_word": found.status_word,
        "amount_paisa": found.amount_paisa,
        "eps_txn_id": found.eps_txn_id,
        "financial_entity": found.financial_entity,
        "merchant_txn_id": row.merchant_txn_id,
        "environment": row.environment,
        "seen_at": utc_now().isoformat(),
        **more,
    }


async def _to_review(
    db: AsyncSession,
    row: OnlinePayment,
    reason: str,
    found: Verdict,
    *,
    money: bool,
    **more: Any,
) -> None:
    """A person decides. ``money``: EPS confirmed exactly what we asked for."""
    now = utc_now()
    _let_go(row, now)
    news = row.state != OnlinePaymentState.REVIEW or row.reason != reason
    row.state = OnlinePaymentState.REVIEW
    row.reason = reason
    row.last_result = (found.status_word or reason)[:40]
    row.next_check_at = None
    row.checkout_enc = None
    proof = _proof(row, found, **more)
    if row.evidence is None:
        row.evidence = proof
    if money:
        row.paid_at = row.paid_at or now
        row.financial_entity = row.financial_entity or found.financial_entity
        # Their number is unique here; when another payment has it, the proof still shows it.
        if found.eps_txn_id and not await _eps_number_used(db, row, found.eps_txn_id):
            row.eps_txn_id = row.eps_txn_id or found.eps_txn_id
    if not news:
        return
    await record_audit(
        db,
        AuditAction.ONLINE_PAYMENT_REVIEW,
        entity_type="online_payment",
        entity_id=row.id,
        reason=reason,
        context=proof,
        tenant_id=row.tenant_id,
    )
    await _tell_staff(db, row, reason)


async def _tell_staff(db: AsyncSession, row: OnlinePayment, reason: str) -> None:
    await enqueue(
        db,
        OutboxTopic.STAFF_ALERT,
        {"kind": "ONLINE_PAYMENT", "id": str(row.id)},
        tenant_id=row.tenant_id,
        # ``checks``: the same reason can come back after a person dealt with it.
        dedupe_key=f"staff.alert:online:{row.id}:{reason}:{row.checks}",
    )


async def _eps_number_used(db: AsyncSession, row: OnlinePayment, eps_txn_id: str) -> bool:
    return (
        await db.scalar(
            sa.select(OnlinePayment.id).where(
                OnlinePayment.eps_txn_id == eps_txn_id, OnlinePayment.id != row.id
            )
        )
        is not None
    )


async def _deliver(db: AsyncSession, claim: _Claim, found: Verdict, settings: Settings) -> None:
    """The money is there. Give what was bought, once, or say why a person must look."""
    from app.api.deps import get_provider_registry

    shop = await lock_shop(db, claim.tenant_id)
    row = await _held(db, claim)
    if row is None:
        return
    if row.state == OnlinePaymentState.REVIEW and row.reason not in RECOVERABLE:
        # A mismatch or a double payment never turns into a delivery by itself.
        _let_go(row, utc_now())
        row.last_result = (found.status_word or "")[:40]
        return

    blocked, more = await _obstacle(db, row, found, settings, shop_gone=_gone(shop))
    if blocked is not None:
        await _to_review(db, row, blocked, found, money=True, **more)
        return

    now = utc_now()
    shortfall = await _offer_again(db, row, settings)
    db.add(
        BillingPaymentSubmission(
            id=row.id,
            tenant_id=row.tenant_id,
            plan_code=row.plan_code,
            months=row.months,
            amount_paisa=row.amount_paisa,
            method=EPS_METHOD,
            # Who paid is not known: a phone typed at the checkout proves nothing about a wallet.
            payer_number_masked="",
            payer_key=None,
            trx_id=row.merchant_txn_id,
            state=str(ManualPaymentState.SUBMITTED),
            submitted_by=row.initiated_by,
            purpose=row.purpose,
            market_fee_invoice_id=row.market_fee_invoice_id,
            pack=row.pack,
        )
    )
    await db.flush()
    if row.market_fee_invoice_id is not None:
        from app.market_ledger.fees import FeeInvoiceService

        fees = FeeInvoiceService(db, settings)
        await fees.submitted(await fees.locked(row.market_fee_invoice_id), row.id)
    await ManualPaymentReview(
        db,
        settings=settings,
        registry=get_provider_registry(settings),
        admin_id=None,
        admin_label=EPS_METHOD,
    ).approve(row.id)

    _let_go(row, now)
    row.state = OnlinePaymentState.PAID
    row.reason = None
    row.last_result = (found.status_word or "")[:40]
    row.next_check_at = None
    row.checkout_enc = None
    row.paid_at = row.paid_at or now
    row.submission_id = row.id
    row.eps_txn_id = row.eps_txn_id or found.eps_txn_id
    row.financial_entity = row.financial_entity or found.financial_entity
    proof = _proof(row, found, **({"discount_shortfall_paisa": shortfall} if shortfall else {}))
    row.evidence = row.evidence or proof
    if shortfall:
        row.evidence = {**row.evidence, "discount_shortfall_paisa": shortfall}
        await _tell_staff(db, row, "DISCOUNT_SHORTFALL")
    await record_audit(
        db,
        AuditAction.ONLINE_PAYMENT_PAID,
        entity_type="online_payment",
        entity_id=row.id,
        context={"purpose": row.purpose, **proof},
        tenant_id=row.tenant_id,
    )
    await db.flush()


def _gone(shop: Any) -> bool:
    return shop is None or shop.deleted_at is not None


async def _obstacle(
    db: AsyncSession, row: OnlinePayment, found: Verdict, settings: Settings, *, shop_gone: bool
) -> tuple[str | None, dict[str, Any]]:
    """Why this money must not deliver anything by itself. Read under the shop's lock."""
    if shop_gone:
        return "SHOP_GONE", {}
    if found.eps_txn_id and await _eps_number_used(db, row, found.eps_txn_id):
        return "EPS_ID_REUSED", {}
    twin = await db.scalar(
        sa.select(OnlinePayment.merchant_txn_id)
        .where(
            OnlinePayment.tenant_id == row.tenant_id,
            OnlinePayment.order_id == row.order_id,
            OnlinePayment.id != row.id,
            OnlinePayment.submission_id.is_not(None),
        )
        .limit(1)
    )
    if twin is not None:
        return "PAID_TWICE", {"other_payment": twin}
    if row.market_fee_invoice_id is None:
        return None, {}

    from app.market_ledger.fees import FeeInvoiceService
    from app.market_ledger.models import FeeInvoiceState

    invoice = await FeeInvoiceService(db, settings).locked(row.market_fee_invoice_id)
    other = str(invoice.payment_submission_id) if invoice.payment_submission_id else None
    if invoice.tenant_id != row.tenant_id or invoice.amount_paisa != row.amount_paisa:
        return "INVOICE_CHANGED", {}
    if invoice.state == FeeInvoiceState.PAID:
        return "PAID_TWICE", {"other_submission": other}
    if invoice.state != FeeInvoiceState.OPEN:
        # A TrxID for the same invoice waits for a person: only they can tell which one counts.
        return "MANUAL_CLAIM_WAITING", {"other_submission": other}
    return None, {}


async def _release_twins(db: AsyncSession, row: OnlinePayment, settings: Settings) -> None:
    """Free what other tries of the same purchase have set aside. A delivered one is not touched:
    its offer is spent."""
    twins = await db.scalars(
        sa.select(OnlinePayment.id).where(
            OnlinePayment.tenant_id == row.tenant_id,
            OnlinePayment.order_id == row.order_id,
            OnlinePayment.id != row.id,
            OnlinePayment.submission_id.is_(None),
        )
    )
    engine = Promotions(db, settings)
    for twin in twins.all():
        await engine.release(PACK, twin)


async def _offer_again(db: AsyncSession, row: OnlinePayment, settings: Settings) -> int:
    """A pack's discount, still reserved or reserved again. What cannot be covered is returned:
    the buyer paid the agreed price and gets the units either way."""
    if row.pack is not None:
        await _release_twins(db, row, settings)
    discount = int((row.pack or {}).get("discount_paisa") or 0)
    if not discount:
        return 0
    return 0 if await Promotions(db, settings).take_again(PACK, row.id, discount) else discount


# --------------------------------------------------------------------------- #
# The worker
# --------------------------------------------------------------------------- #

_BATCH = 5
#: The job runs every minute; it starts nothing new after this.
_BUDGET = timedelta(seconds=40)


async def online_payments_reconcile(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Job, every minute: ask about the payments whose time has come. Safe to run twice at once."""
    settings = get_settings()
    counts = {"asked": 0}
    if not settings.eps_configured:
        await _stranded(None)
        return counts
    here = environment_of(settings)
    until = utc_now() + _BUDGET
    while utc_now() < until:
        now = utc_now()
        async with system_session("online payments: due checks") as db:
            ids = list(
                await db.scalars(
                    sa.select(OnlinePayment.id)
                    .where(
                        OnlinePayment.next_check_at <= now,
                        OnlinePayment.environment == here,
                        sa.or_(
                            OnlinePayment.lease_until.is_(None), OnlinePayment.lease_until < now
                        ),
                    )
                    .order_by(OnlinePayment.next_check_at)
                    .limit(_BATCH)
                    .with_for_update(skip_locked=True)
                )
            )
            claims = await _claim(db, ids, OnlinePayment.next_check_at <= now)
        if not claims:
            break
        answers = await asyncio.gather(*(_ask(claim, settings) for claim in claims))
        for claim, found in zip(claims, answers, strict=True):
            try:
                await _decide(claim, found, settings)
            except Exception as exc:
                # The lease runs out and the row is looked at again: one bad row stops no other.
                log.error(
                    "online payment check failed",
                    extra={"payment_id": str(claim.id), "error": type(exc).__name__},
                )
        counts["asked"] += len(claims)
    await _stranded(here)
    if counts["asked"]:
        log.info("online payments reconciled", extra=counts)
    return counts


async def _stranded(here: str | None) -> None:
    """Payments that nobody can ask about: the settings are gone, or are for the other
    environment. Told to the staff once a day; a system that never sold anything stays quiet."""
    now = utc_now()
    lost = [
        OnlinePayment.next_check_at <= now - timedelta(minutes=10),
        OnlinePayment.state.in_([str(s) for s in _OPEN]),
    ]
    if here is not None:
        lost.append(OnlinePayment.environment != here)
    async with system_session("online payments: stranded work") as db:
        oldest = await db.scalar(
            sa.select(OnlinePayment.id).where(*lost).order_by(OnlinePayment.created_at).limit(1)
        )
        if oldest is None:
            return
        turn = await RateLimiter().hit("online-stranded", "all", limit=1, window_seconds=86_400)
        if turn.allowed:
            log.error("online payments cannot be checked", extra={"oldest": str(oldest)})
            await enqueue(
                db,
                OutboxTopic.STAFF_ALERT,
                {"kind": "ONLINE_STRANDED", "id": str(oldest)},
            )
