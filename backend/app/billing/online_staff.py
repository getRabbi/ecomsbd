"""The staff's side of online payments: what waits, what came in, and refunds that were made.

A refund is made by the operator in EPS's own dashboard. Nothing here sends money or asks EPS to:
:meth:`OnlinePaymentStaff.mark_refunded` writes down a refund EPS has already confirmed, and takes
back what the payment had bought, as far as that is still this payment's to take.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import balance
from app.billing.balance_models import BalanceEntryKind
from app.billing.manual_payments import DAYS_PER_MONTH, PaymentPurpose, lock_shop
from app.billing.models import (
    BillingPaymentSubmission,
    BillingProviderKind,
    BillingTransaction,
    TransactionKind,
)
from app.billing.online_models import OnlinePayment, OnlinePaymentState
from app.billing.service import BillingService
from app.common.audit import AuditAction, AuditLog, record_audit
from app.core.clock import business_date, business_day_bounds, ensure_utc, utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.credits import packs
from app.entitlements.models import Subscription, SubscriptionStatus
from app.pricing.schema import PackKind

__all__ = ["WAITING", "OnlinePaymentStaff", "received_paisa"]

#: What a person still has to deal with. Also the count on the panel's first page.
WAITING = (
    OnlinePayment.state == str(OnlinePaymentState.REVIEW),
    OnlinePayment.closed_at.is_(None),
)
_UNRESOLVED = (str(OnlinePaymentState.CREATED), str(OnlinePaymentState.PENDING))


def received_paisa(row: OnlinePayment) -> int | None:
    """How much EPS says came in, or ``None``. For a payment in review it can be another amount
    than was asked for; an answer about somebody else's number says nothing about ours."""
    if row.paid_at is not None:
        return row.amount_paisa
    said = (row.evidence or {}).get("amount_paisa")
    if row.state != OnlinePaymentState.REVIEW or row.reason == "OTHER_PAYMENT":
        return None
    return said if isinstance(said, int) and said > 0 else None


def _refused(message: str, code: str) -> ConflictError:
    return ConflictError(message, details={"code": code})


class OnlinePaymentStaff:
    """Runs in the staff panel's unscoped session: every query names its row or its filter."""

    def __init__(self, db: AsyncSession, settings: Settings, *, registry: Any, admin: str) -> None:
        self._db = db
        self._settings = settings
        self._registry = registry
        self._admin = admin[:120]

    # ----------------------------------------------------------------------- read ---

    async def find(
        self,
        *,
        state: OnlinePaymentState | None = None,
        purpose: str | None = None,
        tenant_id: uuid.UUID | None = None,
        first: date | None = None,
        last: date | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[OnlinePayment]:
        """What waits for a person first, then the newest."""
        stmt = sa.select(OnlinePayment)
        if state is not None:
            stmt = stmt.where(OnlinePayment.state == str(state))
        if purpose is not None:
            stmt = stmt.where(OnlinePayment.purpose == purpose)
        if tenant_id is not None:
            stmt = stmt.where(OnlinePayment.tenant_id == tenant_id)
        if first is not None:
            stmt = stmt.where(OnlinePayment.created_at >= business_day_bounds(first)[0])
        if last is not None:
            stmt = stmt.where(OnlinePayment.created_at < business_day_bounds(last)[1])
        waits = sa.case((sa.and_(*WAITING), 0), else_=1)
        rows = await self._db.scalars(
            stmt.order_by(waits, OnlinePayment.created_at.desc()).offset(offset).limit(limit)
        )
        return list(rows)

    async def one(self, payment_id: uuid.UUID) -> OnlinePayment:
        row = await self._db.get(OnlinePayment, payment_id, populate_existing=True)
        if row is None:
            raise NotFoundError("No such online payment")
        return row

    async def timeline(self, payment_id: uuid.UUID) -> list[dict[str, Any]]:
        rows = await self._db.scalars(
            sa.select(AuditLog)
            .where(AuditLog.entity_type == "online_payment", AuditLog.entity_id == str(payment_id))
            .order_by(AuditLog.created_at)
            .limit(200)
        )
        return [
            {
                "at": entry.created_at,
                "event": entry.action.removeprefix("billing.online_payment_"),
                "by": (entry.context or {}).get("admin"),
                "note": entry.reason,
            }
            for entry in rows
        ]

    async def days(self, first: date, last: date) -> list[dict[str, Any]]:
        """Per Bangladesh day: money that came in, money returned, and what is still open from
        that day. A refund counts on its own day and never lowers an earlier day's total."""
        start, end = business_day_bounds(first)[0], business_day_bounds(last)[1]

        def within(column: Any) -> Any:
            return sa.and_(column >= start, column < end)

        rows = await self._db.execute(
            sa.select(
                OnlinePayment.amount_paisa,
                OnlinePayment.created_at,
                OnlinePayment.paid_at,
                OnlinePayment.refunded_at,
                OnlinePayment.state,
                OnlinePayment.closed_at,
                OnlinePayment.refund_result,
            ).where(
                sa.or_(
                    within(OnlinePayment.created_at),
                    within(OnlinePayment.paid_at),
                    within(OnlinePayment.refunded_at),
                )
            )
        )
        names = ("paid", "refunded", "unresolved")
        table: dict[date, dict[str, int]] = {
            first + timedelta(days=i): {
                f"{n}_{part}": 0 for n in names for part in ("count", "paisa")
            }
            for i in range((last - first).days + 1)
        }

        def add(name: str, at: datetime | None, amount: int) -> None:
            day = table.get(business_date(at=at)) if at is not None else None
            if day is not None:
                day[f"{name}_count"] += 1
                day[f"{name}_paisa"] += amount

        for asked, created_at, paid_at, refunded_at, state, closed_at, result in rows.tuples():
            amount = (result or {}).get("received_paisa") or asked
            add("paid", paid_at, amount)
            add("refunded", refunded_at, amount)
            if state in _UNRESOLVED or (state == OnlinePaymentState.REVIEW and closed_at is None):
                add("unresolved", created_at, amount)
        return [{"day": day, **numbers} for day, numbers in sorted(table.items(), reverse=True)]

    # -------------------------------------------------------------------- decide ---

    async def _locked(self, payment_id: uuid.UUID) -> OnlinePayment:
        """The shop first, then the payment: the order of a delivery."""
        row = await self.one(payment_id)
        await lock_shop(self._db, row.tenant_id)
        await self._db.refresh(row, with_for_update=True)
        return row

    async def _note(self, row: OnlinePayment, action: AuditAction, **context: Any) -> None:
        await self._db.flush()
        await record_audit(
            self._db,
            action,
            entity_type="online_payment",
            entity_id=row.id,
            reason=context.pop("reason", None),
            context={"admin": self._admin, **context},
            tenant_id=row.tenant_id,
        )

    async def looked_again(self, payment_id: uuid.UUID) -> None:
        """A person asked EPS again. Written down whether or not anything changed."""
        await self._note(await self.one(payment_id), AuditAction.ONLINE_PAYMENT_CHECKED)

    async def refund_requested(self, payment_id: uuid.UUID, *, note: str) -> OnlinePayment:
        """Asked for in EPS's dashboard. The purchase stays until EPS confirms the refund."""
        row = await self._locked(payment_id)
        self._refundable(row)
        if row.refund_requested_at is None:
            row.refund_requested_at = utc_now()
            await self._note(row, AuditAction.ONLINE_PAYMENT_REFUND_REQUESTED, reason=note[:400])
        return row

    async def mark_refunded(
        self, payment_id: uuid.UUID, *, reference: str, amount_paisa: int, reason: str
    ) -> tuple[OnlinePayment, bool]:
        """EPS confirmed that the whole amount went back. Returns ``(row, changed)``: the same
        reference again changes nothing."""
        reference, reason = " ".join(reference.split()), reason.strip()
        if len(reference) < 4 or len(reason) < 3:
            raise ValidationError(
                "Give EPS's refund reference and the reason", details={"code": "REFUND_EVIDENCE"}
            )
        row = await self._locked(payment_id)
        if row.state == OnlinePaymentState.REFUNDED:
            if row.refund_reference == reference:
                return row, False
            raise _refused("This payment was already refunded", "ALREADY_REFUNDED")
        received = self._refundable(row)
        if amount_paisa != received:
            raise ValidationError(
                "Only a refund of the whole amount can be recorded",
                details={"code": "NOT_THE_FULL_AMOUNT", "amount_paisa": received},
            )
        used = await self._db.scalar(
            sa.select(OnlinePayment.merchant_txn_id).where(
                OnlinePayment.refund_reference == reference, OnlinePayment.id != row.id
            )
        )
        if used is not None:
            raise _refused("This refund reference belongs to another payment", "REFERENCE_USED")

        submission = (
            await self._db.get(BillingPaymentSubmission, row.submission_id)
            if row.submission_id
            else None
        )
        if submission is None:
            # The money never bought anything, so there is nothing to take back.
            result: dict[str, Any] = {"kind": "NOT_DELIVERED", "received_paisa": received}
        elif submission.pack is not None:
            result = await self._take_pack(row, submission)
        elif submission.purpose == PaymentPurpose.BALANCE:
            result = await self._take_top_up(row)
        elif submission.market_fee_invoice_id is not None:
            # The invoice stays paid in the books; opening it again is a person's own step.
            result = {"kind": "INVOICE_KEPT"}
        else:
            result = await self._end_plan(row, submission)

        row.state = OnlinePaymentState.REFUNDED
        row.refunded_at = utc_now()
        # A mismatch had no proof of its money until now: EPS sent it back, so it was here.
        row.paid_at = row.paid_at or row.refunded_at
        row.refund_reference = reference[:80]
        row.refund_note = reason[:400]
        row.refunded_by = self._admin
        row.refund_result = result
        row.next_check_at = row.lease_id = row.lease_until = row.checkout_enc = None
        await self._note(
            row,
            AuditAction.ONLINE_PAYMENT_REFUNDED,
            reason=reason[:400],
            reference=reference[:80],
            amount_paisa=received,
            result=result,
        )
        return row, True

    @staticmethod
    def _refundable(row: OnlinePayment) -> int:
        received = received_paisa(row)
        if (
            row.state not in (OnlinePaymentState.PAID, OnlinePaymentState.REVIEW)
            or received is None
        ):
            raise _refused(
                "EPS has not confirmed money for this payment, so there is nothing to refund",
                "NO_CONFIRMED_MONEY",
            )
        return received

    async def _take_pack(
        self, row: OnlinePayment, submission: BillingPaymentSubmission
    ) -> dict[str, Any]:
        """What is left of this pack only. Units already used stay used."""
        model = packs.PACK_MODELS[PackKind((submission.pack or {})["kind"])]
        pack_id = await self._db.scalar(
            sa.select(model.id).where(
                model.tenant_id == row.tenant_id, model.payment_submission_id == submission.id
            )
        )
        if pack_id is None:
            return {"kind": "PACK_MISSING"}
        taken, used = await packs.take_back(self._db, model, row.tenant_id, pack_id, units=None)
        await record_audit(
            self._db,
            AuditAction.BILLING_PACK_REFUNDED,
            entity_type="credit_pack",
            entity_id=pack_id,
            context={"taken_back": taken, "already_used": used, "admin": self._admin},
            tenant_id=row.tenant_id,
        )
        return {"kind": "PACK", "taken_back": taken, "already_used": used}

    async def _take_top_up(self, row: OnlinePayment) -> dict[str, Any]:
        """What is left of the balance, up to this top-up. What a renewal used stays used."""
        taken = min(row.amount_paisa, await balance.held_paisa(self._db, row.tenant_id))
        if taken:
            await balance.move(
                self._db,
                row.tenant_id,
                -taken,
                BalanceEntryKind.TOP_UP_REFUNDED,
                f"online_refund:{row.id}",
                submission_id=row.submission_id,
                by=self._admin,
            )
        return {"kind": "BALANCE", "taken_paisa": taken, "used_paisa": row.amount_paisa - taken}

    async def _end_plan(
        self, row: OnlinePayment, submission: BillingPaymentSubmission
    ) -> dict[str, Any]:
        """End the plan only when this payment alone holds it up. Otherwise the plan is left as
        it is and the answer says why: a person can still change it on the shop's page."""
        now = utc_now()
        subscription = await self._db.scalar(
            sa.select(Subscription)
            .where(Subscription.id == submission.subscription_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        kept = await self._why_kept(row, submission, subscription, now)
        if subscription is None or kept is not None:
            return {"kind": "PLAN_KEPT", "why": kept or "NO_PLAN"}
        await BillingService(
            self._db, settings=self._settings, registry=self._registry
        ).refund_subscription(
            subscription=subscription,
            provider=BillingProviderKind.MANUAL_ADMIN,
            amount_paisa=row.amount_paisa,
            reason=f"EPS refund of {row.merchant_txn_id}",
            provider_event_id=f"online_refund:{row.id}",
        )
        return {"kind": "PLAN_ENDED"}

    async def _why_kept(
        self,
        row: OnlinePayment,
        submission: BillingPaymentSubmission,
        subscription: Subscription | None,
        now: datetime,
    ) -> str | None:
        if subscription is None or submission.period_end is None:
            return "NO_PLAN"
        end = ensure_utc(submission.period_end)
        newest = await self._db.scalar(
            sa.select(Subscription.id)
            .where(Subscription.tenant_id == row.tenant_id)
            .order_by(Subscription.created_at.desc())
            .limit(1)
        )
        latest = await self._db.scalar(
            sa.select(BillingTransaction.provider_event_id)
            .where(
                BillingTransaction.tenant_id == row.tenant_id,
                BillingTransaction.subscription_id == subscription.id,
                BillingTransaction.kind.in_(
                    [
                        str(TransactionKind.PURCHASE),
                        str(TransactionKind.RENEWAL),
                        str(TransactionKind.CREDIT),
                    ]
                ),
            )
            .order_by(BillingTransaction.occurred_at.desc(), BillingTransaction.created_at.desc())
            .limit(1)
        )
        if (
            newest != subscription.id
            or latest != f"manual_payment:{submission.id}"
            or subscription.source != str(BillingProviderKind.MANUAL_ADMIN)
            or subscription.plan_code != submission.plan_code
            or subscription.current_period_end is None
            or ensure_utc(subscription.current_period_end) != end
        ):
            return "CHANGED_SINCE"
        if subscription.status != str(SubscriptionStatus.ACTIVE) or end <= now:
            return "ALREADY_ENDED"
        # This payment's time began where the time before it ended.
        if end - timedelta(days=DAYS_PER_MONTH * submission.months) > now:
            return "EARLIER_TIME_LEFT"
        if subscription.trial_end is not None and ensure_utc(subscription.trial_end) > now:
            return "TRIAL_LEFT"
        return None

    async def close(self, payment_id: uuid.UUID, *, note: str) -> OnlinePayment:
        """A review that found no money to return. Off the queue; the payment stays in REVIEW.
        Money that EPS did confirm is never closed: it is delivered or refunded."""
        if len(note.strip()) < 3:
            raise ValidationError(
                "Say what you found in EPS's dashboard", details={"code": "REASON_REQUIRED"}
            )
        row = await self._locked(payment_id)
        if row.state != OnlinePaymentState.REVIEW or row.paid_at is not None:
            raise _refused("Only a review without confirmed money can be closed", "NOT_CLOSABLE")
        if row.closed_at is None:
            row.closed_at = utc_now()
            await self._note(row, AuditAction.ONLINE_PAYMENT_CLOSED, reason=note.strip()[:400])
        return row
