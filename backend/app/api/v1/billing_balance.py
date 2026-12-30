"""The shop's balance, and a plan that renews from it (``app.billing.balance``).

    GET  /v1/billing/balance               what is there, the next renewal, the last movements
    PUT  /v1/billing/balance/auto-renew    the owner's yes or no
    POST /v1/billing/balance/top-up        add money by a bKash / Nagad TrxID

Adding money online is ``POST /v1/billing/online/start`` with ``top_up_paisa``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import DbSession, DistributionChannelDep, SettingsDep, TenantPrincipal
from app.api.v1.billing import BillingManager, ManualPaymentsDep, manual_payment_response
from app.api.v1.billing_online import WebSession
from app.api.v1.billing_schemas import (
    ManualPaymentAccountResponse,
    ManualPaymentSubmissionResponse,
    OnlineOffer,
)
from app.billing import balance
from app.billing.balance_models import BalanceEntry, ShopBalance
from app.billing.manual_payments import PaymentPurpose, Unavailable
from app.billing.online_payments import OnlinePaymentService
from app.core.clock import utc_now
from app.core.errors import AppError, ErrorCode, ValidationError
from app.pricing.service import active

__all__ = ["router"]

router = APIRouter(prefix="/billing/balance", tags=["billing"])

_SHOWN = 30


class BalanceEntryView(BaseModel):
    """One movement. Staff's note and name stay with staff."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    amount_paisa: int
    balance_after_paisa: int
    created_at: datetime


class NextRenewal(BaseModel):
    """``READY``, ``SHORT`` of money, or ``CONFIRM``: the plan or its price changed since the yes."""

    state: Literal["READY", "SHORT", "CONFIRM"]
    amount_paisa: int | None
    short_paisa: int
    months: int
    at: datetime | None


class RenewablePlan(BaseModel):
    code: str
    name_en: str
    name_bn: str
    price_monthly_paisa: int
    price_yearly_paisa: int
    ends_at: datetime


class BalanceView(BaseModel):
    #: Money may be added here, and "renew by itself" turned on. What is there is shown anyway.
    enabled: bool
    balance_paisa: int
    #: Whole taka between these, and never more than ``room_paisa``.
    min_top_up_paisa: int = balance.MIN_TOP_UP_PAISA
    max_top_up_paisa: int = balance.MAX_TOP_UP_PAISA
    room_paisa: int
    auto_renew: bool
    #: MONTHLY or YEARLY, as agreed to.
    auto_period: str | None
    auto_price_paisa: int | None
    next_renewal: NextRenewal | None
    #: The plan that can renew from here; ``None`` on Free, a trial or a Google Play plan.
    plan: RenewablePlan | None
    online: OnlineOffer
    accounts: list[ManualPaymentAccountResponse]
    entries: list[BalanceEntryView]


class AutoRenewPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool
    #: Needed to turn it on: the length, and the price the owner saw.
    period: Literal["MONTHLY", "YEARLY"] | None = None
    expected_price_paisa: int | None = Field(default=None, gt=0)


class TopUpPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    amount_paisa: int = Field(gt=0, le=100_000_000_00)
    method: str = Field(min_length=1, max_length=16)
    #: The number the money was sent from. Stored masked, and as a keyed hash.
    payer_number: str = Field(min_length=6, max_length=20)
    trx_id: str = Field(min_length=1, max_length=40)


def _not_offered(reason: Unavailable) -> AppError:
    return AppError(
        "Renewing a plan from the balance is not available here",
        code=ErrorCode.FEATURE_DISABLED,
        message_bn="ব্যালেন্স থেকে প্ল্যান নবায়ন এখানে চালু করা যাচ্ছে না",
        details={"code": "BALANCE_UNAVAILABLE", "reason": str(reason)},
    )


async def _view(
    db: DbSession,
    settings: SettingsDep,
    service: ManualPaymentsDep,
    channel: DistributionChannelDep,
    tenant_id: uuid.UUID,
    *,
    web: bool,
) -> BalanceView:
    now = utc_now()
    row = await db.scalar(sa.select(ShopBalance).where(ShopBalance.tenant_id == tenant_id))
    entries = await db.scalars(
        sa.select(BalanceEntry)
        .where(BalanceEntry.tenant_id == tenant_id)
        .order_by(BalanceEntry.created_at.desc(), BalanceEntry.id.desc())
        .limit(_SHOWN)
    )
    body = (await active(db, now)).body
    subscription = await balance.newest_plan(db, tenant_id)
    if not balance.renewable(subscription, now):
        subscription = None
    sold = next((p for p in body.plans if subscription and p.code == subscription.plan_code), None)
    upcoming: dict[str, Any] | None = balance.outlook(body, row, subscription)
    trx = await service.availability(tenant_id, channel, purpose=PaymentPurpose.BALANCE)
    held = row.balance_paisa if row else 0
    ends_at = subscription.current_period_end if subscription else None
    return BalanceView(
        enabled=web and await balance.switched_on(db, tenant_id),
        balance_paisa=held,
        room_paisa=max(0, balance.MAX_HELD_PAISA - held),
        auto_renew=bool(row and row.auto_renew),
        auto_period=None
        if row is None or row.auto_months is None
        else "YEARLY"
        if row.auto_months == 12
        else "MONTHLY",
        auto_price_paisa=row.auto_price_paisa if row else None,
        next_renewal=NextRenewal(**upcoming, at=ends_at) if upcoming else None,
        plan=RenewablePlan(
            code=sold.code,
            name_en=sold.name_en,
            name_bn=sold.name_bn,
            price_monthly_paisa=sold.price_monthly_paisa,
            price_yearly_paisa=sold.price_yearly_paisa,
            ends_at=ends_at,
        )
        if sold and sold.on_sale and ends_at
        else None,
        online=OnlineOffer(
            **await OnlinePaymentService(db, settings).offer(
                tenant_id, PaymentPurpose.BALANCE, web=web
            )
        ),
        accounts=[ManualPaymentAccountResponse(**a.as_dict()) for a in trx.accounts],
        entries=[BalanceEntryView.model_validate(entry) for entry in entries.all()],
    )


@router.get("", response_model=BalanceView, summary="The shop's balance and the next renewal")
async def shop_balance(
    principal: TenantPrincipal,
    _: BillingManager,
    db: DbSession,
    settings: SettingsDep,
    service: ManualPaymentsDep,
    channel: DistributionChannelDep,
    web: WebSession,
) -> BalanceView:
    return await _view(db, settings, service, channel, principal.require_tenant(), web=web)


@router.put("/auto-renew", response_model=BalanceView, summary="Renew the plan from the balance")
async def auto_renew(
    payload: AutoRenewPayload,
    principal: TenantPrincipal,
    _: BillingManager,
    db: DbSession,
    settings: SettingsDep,
    service: ManualPaymentsDep,
    channel: DistributionChannelDep,
    web: WebSession,
) -> BalanceView:
    """Off works always and from anywhere. On is for the web, like every payment there."""
    tenant_id = principal.require_tenant()
    if not payload.on:
        await balance.stop_auto_renew(db, tenant_id, actor_id=principal.user_id)
    else:
        if not web:
            raise _not_offered(Unavailable.CHANNEL)
        if not await balance.switched_on(db, tenant_id):
            raise _not_offered(Unavailable.FEATURE_OFF)
        if payload.period is None or payload.expected_price_paisa is None:
            raise ValidationError("Say for how long, and the price you saw")
        await balance.set_auto_renew(
            db,
            tenant_id,
            actor_id=principal.user_id,
            period=payload.period,
            expected_price_paisa=payload.expected_price_paisa,
        )
    return await _view(db, settings, service, channel, tenant_id, web=web)


@router.post(
    "/top-up",
    response_model=ManualPaymentSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a bKash / Nagad TrxID for the balance",
)
async def top_up(
    payload: TopUpPayload,
    response: Response,
    principal: TenantPrincipal,
    _: BillingManager,
    service: ManualPaymentsDep,
    channel: DistributionChannelDep,
) -> ManualPaymentSubmissionResponse:
    """Nothing is added here: an operator finds the TrxID first."""
    row, created = await service.submit_balance(
        tenant_id=principal.require_tenant(),
        actor_id=principal.user_id,
        channel=channel,
        amount_paisa=payload.amount_paisa,
        method=payload.method,
        payer_number=payload.payer_number,
        trx_id=payload.trx_id,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return manual_payment_response(row)
