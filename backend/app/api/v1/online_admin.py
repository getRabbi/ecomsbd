"""Staff panel: Payments -> Online (EPS).

    GET  /admin/online-payments            what waits first; filters by state, day and purpose
    GET  /admin/online-payments/days       per Bangladesh day: paid, refunded, still open
    GET  /admin/online-payments/{id}       one payment with its timeline
    POST /admin/online-payments/{id}/check            ask EPS again now
    POST /admin/online-payments/{id}/refund-requested a refund was asked for in EPS's dashboard
    POST /admin/online-payments/{id}/refunded         EPS confirmed the refund
    POST /admin/online-payments/{id}/close            a review that found no money

Reading needs ``BILLING_READ``, everything else ``BILLING_GRANT``, as for TrxID payments. No route
here sends money or asks EPS to.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.admin.service import shop_names
from app.api.deps import ProviderRegistryDep, SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.billing.manual_payments import PaymentPurpose
from app.billing.models import BillingPaymentSubmission
from app.billing.online_models import OnlinePayment, OnlinePaymentState
from app.billing.online_payments import RECOVERABLE, check_payment
from app.billing.online_staff import OnlinePaymentStaff, received_paisa
from app.common.cache import RateLimiter
from app.core.clock import business_date
from app.core.errors import RateLimitedError, ValidationError
from app.market_ledger.models import MarketFeeInvoice

__all__ = ["router"]

router = APIRouter(prefix="/admin/online-payments", tags=["admin"], include_in_schema=False)

_MAX_DAYS = 62
_CHECKS_PER_MINUTE = 20


class StaffOnlinePayment(BaseModel):
    """Safe references only: no buyer detail, EPS page or raw answer exists to be shown."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    shop_name: str | None
    merchant_txn_id: str
    state: OnlinePaymentState
    purpose: str
    item: str
    amount_paisa: int
    environment: str
    reason: str | None
    last_result: str | None
    checks: int
    last_checked_at: datetime | None
    next_check_at: datetime | None
    created_at: datetime
    paid_at: datetime | None
    submission_id: uuid.UUID | None
    eps_txn_id: str | None
    financial_entity: str | None
    evidence: dict[str, Any] | None
    #: Asking EPS again can deliver it.
    recoverable: bool
    #: What a full refund of it is, or null when EPS has confirmed no money.
    refundable_paisa: int | None
    refund_requested_at: datetime | None
    refunded_at: datetime | None
    refund_reference: str | None
    refund_note: str | None
    refunded_by: str | None
    refund_result: dict[str, Any] | None
    closed_at: datetime | None


class NotePayload(BaseModel):
    note: str = Field(min_length=3, max_length=400)


class RefundedPayload(BaseModel):
    #: EPS's own reference of the confirmed refund.
    reference: str = Field(min_length=4, max_length=80)
    amount_paisa: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=400)
    #: The person saw the refund confirmed in EPS's dashboard, not only asked for.
    confirmed: bool


def _staff(
    admin: CurrentAdmin, db: AdminDb, settings: SettingsDep, registry: ProviderRegistryDep
) -> OnlinePaymentStaff:
    return OnlinePaymentStaff(db, settings, registry=registry, admin=admin.label)


Staff = Annotated[OnlinePaymentStaff, Depends(_staff)]


def _item(row: OnlinePayment) -> str:
    if row.purpose == PaymentPurpose.MARKET_FEE:
        return f"Marketplace fee {row.snapshot.get('invoice_month') or ''}".strip()
    name = str(row.snapshot.get("name_en") or row.plan_code)
    if row.purpose == PaymentPurpose.PLAN:
        return f"{name}, {row.months} month{'s' if row.months > 1 else ''}"
    return name


def _view(row: OnlinePayment, shop_name: str | None) -> StaffOnlinePayment:
    return StaffOnlinePayment.model_validate(
        {
            **{
                name: getattr(row, name)
                for name in StaffOnlinePayment.model_fields
                if name not in ("shop_name", "item", "recoverable", "refundable_paisa")
            },
            "shop_name": shop_name,
            "item": _item(row),
            "recoverable": row.state == OnlinePaymentState.REVIEW and row.reason in RECOVERABLE,
            "refundable_paisa": None
            if row.state == OnlinePaymentState.REFUNDED
            else received_paisa(row),
        }
    )


async def _shown(db: AdminDb, row: OnlinePayment) -> StaffOnlinePayment:
    return _view(row, (await shop_names(db, [row.tenant_id])).get(row.tenant_id))


@router.get("", response_model=list[StaffOnlinePayment], summary="Online payments")
async def list_online(
    admin: CurrentAdmin,
    db: AdminDb,
    staff: Staff,
    payment_state: Annotated[OnlinePaymentState | None, Query(alias="state")] = None,
    purpose: PaymentPurpose | None = None,
    tenant_id: uuid.UUID | None = None,
    first: Annotated[date | None, Query(alias="from")] = None,
    last: Annotated[date | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=201)] = 50,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> list[StaffOnlinePayment]:
    admin.require(AdminPermission.BILLING_READ)
    rows = await staff.find(
        state=payment_state,
        purpose=str(purpose) if purpose else None,
        tenant_id=tenant_id,
        first=first,
        last=last,
        limit=limit,
        offset=offset,
    )
    names = await shop_names(db, (row.tenant_id for row in rows))
    return [_view(row, names.get(row.tenant_id)) for row in rows]


@router.get("/days", summary="Paid, refunded and still open, per Bangladesh day")
async def online_days(
    admin: CurrentAdmin,
    staff: Staff,
    first: Annotated[date | None, Query(alias="from")] = None,
    last: Annotated[date | None, Query(alias="to")] = None,
) -> list[dict[str, Any]]:
    admin.require(AdminPermission.BILLING_READ)
    last = last or business_date()
    first = first or last - timedelta(days=13)
    if not 0 <= (last - first).days < _MAX_DAYS:
        raise ValidationError(f"Choose at most {_MAX_DAYS} days")
    return await staff.days(first, last)


@router.get("/{payment_id}", summary="One online payment with its timeline")
async def one_online(
    payment_id: uuid.UUID, admin: CurrentAdmin, db: AdminDb, staff: Staff
) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    row = await staff.one(payment_id)
    other = None
    waiting = (row.evidence or {}).get("other_submission")
    if waiting is None and row.market_fee_invoice_id is not None:
        waiting = await db.scalar(
            sa.select(MarketFeeInvoice.payment_submission_id).where(
                MarketFeeInvoice.id == row.market_fee_invoice_id
            )
        )
    if waiting is not None and str(waiting) != str(row.submission_id):
        claim = await db.get(BillingPaymentSubmission, uuid.UUID(str(waiting)))
        if claim is not None:
            # Both references of an invoice paid in two ways, side by side.
            other = {
                "id": claim.id,
                "method": claim.method,
                "trx_id": claim.trx_id,
                "state": claim.state,
            }
    return {
        "payment": await _shown(db, row),
        "other_claim": other,
        "timeline": await staff.timeline(payment_id),
    }


@router.post("/{payment_id}/check", summary="Ask EPS about this payment again")
async def check_online(
    payment_id: uuid.UUID, admin: CurrentAdmin, db: AdminDb, staff: Staff, settings: SettingsDep
) -> dict[str, Any]:
    """Asks EPS; what it says decides. A mismatch, a double payment or a refunded payment is
    never delivered by this, whatever EPS says now."""
    admin.require(AdminPermission.BILLING_GRANT)
    turn = await RateLimiter().hit(
        "online-staff-check", admin.label, limit=_CHECKS_PER_MINUTE, window_seconds=60
    )
    if not turn.allowed:
        raise RateLimitedError(retry_after_seconds=turn.retry_after_seconds)
    await staff.looked_again(payment_id)
    # Written and over before EPS is asked: the check has sessions of its own.
    await db.commit()
    asked = await check_payment(payment_id, settings=settings, staff=True)
    return {"asked": asked, "payment": await _shown(db, await staff.one(payment_id))}


@router.post("/{payment_id}/refund-requested", response_model=StaffOnlinePayment)
async def refund_requested(
    payment_id: uuid.UUID, payload: NotePayload, admin: CurrentAdmin, db: AdminDb, staff: Staff
) -> StaffOnlinePayment:
    admin.require(AdminPermission.BILLING_GRANT)
    return await _shown(db, await staff.refund_requested(payment_id, note=payload.note))


@router.post("/{payment_id}/refunded", response_model=StaffOnlinePayment)
async def mark_refunded(
    payment_id: uuid.UUID, payload: RefundedPayload, admin: CurrentAdmin, db: AdminDb, staff: Staff
) -> StaffOnlinePayment:
    """Records a refund that EPS has confirmed. It sends no money."""
    admin.require(AdminPermission.BILLING_GRANT)
    if not payload.confirmed:
        raise ValidationError(
            "Record a refund only after EPS shows it as done",
            details={"code": "REFUND_NOT_CONFIRMED"},
        )
    row, _changed = await staff.mark_refunded(
        payment_id,
        reference=payload.reference,
        amount_paisa=payload.amount_paisa,
        reason=payload.reason,
    )
    return await _shown(db, row)


@router.post("/{payment_id}/close", response_model=StaffOnlinePayment)
async def close_online(
    payment_id: uuid.UUID, payload: NotePayload, admin: CurrentAdmin, db: AdminDb, staff: Staff
) -> StaffOnlinePayment:
    admin.require(AdminPermission.BILLING_GRANT)
    return await _shown(db, await staff.close(payment_id, note=payload.note))
