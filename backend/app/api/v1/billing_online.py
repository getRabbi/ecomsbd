"""Paying online on EPS's hosted page (web only). docs/providers/eps/CONTRACT.md.

    POST /v1/billing/online/start
    GET  /v1/billing/online                      this shop's online payments
    GET  /v1/billing/online/buyer                what we already know for the checkout form
    GET  /v1/billing/online/{merchant_txn_id}    one of them; asks EPS again at most every 10 s
    GET, POST /v1/billing/online/return/{result} where EPS sends the browser back (no session)

The return address changes nothing and believes nothing: it only looks for our own payment number
and sends the browser on to the signed-in page, which asks the server.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import parse_qsl

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Path, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.api.deps import (
    DbSession,
    Principal,
    SettingsDep,
    TenantPrincipal,
)
from app.billing.manual_payments import PaymentPurpose
from app.billing.models import BillingPaymentSubmission, DistributionChannel
from app.billing.online_models import OnlinePayment, OnlinePaymentState
from app.billing.online_payments import OnlinePaymentService, Purchase, check_payment
from app.billing.providers.eps import Buyer
from app.billing.providers.registry import resolve_channel
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.phone import try_normalize_bd_phone
from app.core.config import Settings
from app.core.errors import ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.tenants.contact import shop_contact_of
from app.tenants.models import Tenant
from app.tenants.roles import Permission

__all__ = ["WebSession", "online_view", "return_router", "router"]

log = get_logger("app.billing.online")

router = APIRouter(prefix="/billing/online", tags=["billing"])
#: No session: EPS sends the buyer's browser here.
return_router = APIRouter(prefix="/billing/online/return", tags=["billing"])

_NO_STORE = {"cache-control": "no-store", "referrer-policy": "no-referrer"}
#: The signed-in web page that shows a payment, and the list when no number came back.
_RESULT_PAGE = "/billing/online"
_DEFAULT_WEB = "https://app.ecomsbd.com"
_NUMBER = re.compile(r"[1-9][0-9]{19}")
#: Where EPS's documents and samples put our number, without upper case.
_NUMBER_FIELDS = frozenset({"merchanttransactionid", "merchanttransactonid"})
_MAX_RETURN = 16 * 1024


# --------------------------------------------------------------------------- #
# Is this the web?
# --------------------------------------------------------------------------- #


def from_our_web(request: Request, settings: Settings, principal: Principal) -> bool:
    """Whether a browser page of ours sent this, as far as a server can tell.

    The proof is ``Origin``: the browser writes it, a page's script cannot, and the phone app has
    none. The channel header alone proves nothing, because anybody can write ``WEB`` in it; it can
    only say no, and so does every mark of the installed app.
    """
    headers = request.headers
    if resolve_channel(headers.get("x-distribution-channel"), settings) is DistributionChannel.PLAY:
        return False
    if (headers.get("x-distribution-channel") or "WEB").strip().upper() != "WEB":
        return False
    if headers.get("x-app-version") or headers.get("x-install-id"):
        return False
    if principal.session.device_id is not None:
        return False
    origin = headers.get("origin")
    return bool(origin) and origin != "*" and origin in settings.cors_allow_origins


async def _web_session(request: Request, settings: SettingsDep, principal: TenantPrincipal) -> bool:
    return from_our_web(request, settings, principal)


WebSession = Annotated[bool, Depends(_web_session)]


async def _payable(db: DbSession, principal: TenantPrincipal) -> list[PaymentPurpose]:
    """What this person may pay for and see: the rules of the TrxID routes."""
    allowed: list[PaymentPurpose] = []
    if principal.can(Permission.BILLING_MANAGE):
        allowed += [PaymentPurpose.PLAN, PaymentPurpose.CREDIT_PACK]
    if principal.can(Permission.MARKET_MONEY) and await FeatureFlagService(db).is_enabled(
        FlagKey.MARKET_ENABLED, tenant_id=principal.require_tenant()
    ):
        allowed += [PaymentPurpose.MARKET_FEE, PaymentPurpose.MARKET_WALLET]
    if not allowed:
        raise ForbiddenError("Your role does not allow payments")
    return allowed


Payable = Annotated[list[PaymentPurpose], Depends(_payable)]


# --------------------------------------------------------------------------- #
# Shapes
# --------------------------------------------------------------------------- #


def _plain(value: str) -> str:
    value = " ".join(value.split())
    if any(not char.isprintable() or char in "<>" for char in value):
        raise ValueError("contains a character that cannot be used")
    return value


class BuyerPayload(BaseModel):
    """What EPS asks about the payer. Sent to EPS; not kept with the payment."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    name: str = Field(min_length=2, max_length=100)
    email: str = Field(
        max_length=120, pattern=r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,50}\.[A-Za-z]{2,24}$"
    )
    phone: str = Field(min_length=6, max_length=20)
    address: str = Field(min_length=3, max_length=200)
    city: str = Field(min_length=2, max_length=60)
    #: Division or district.
    state: str = Field(min_length=2, max_length=60)
    postcode: str = Field(pattern=r"^[1-9][0-9]{3}$")
    country: Literal["BD"] = "BD"

    _clean = field_validator("name", "address", "city", "state")(_plain)

    @field_validator("name", "address", "city", "state", mode="after")
    @classmethod
    def _something_left(cls, value: str) -> str:
        if len(value) < 2:
            raise ValueError("is too short")
        return value

    @field_validator("phone")
    @classmethod
    def _a_bangladeshi_mobile(cls, value: str) -> str:
        phone = try_normalize_bd_phone(value)
        if phone is None:
            raise ValueError("is not a Bangladeshi mobile number")
        return phone.national

    def buyer(self) -> Buyer:
        return Buyer(**self.model_dump())


class StartPayload(BaseModel):
    """Exactly one purchase. ``expected_total_paisa`` is the total the buyer saw and agreed to."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    plan_code: str | None = Field(default=None, pattern=r"^(starter|pro)$")
    period: Literal["MONTHLY", "YEARLY"] | None = None
    pack_code: str | None = Field(default=None, min_length=1, max_length=40)
    invoice_id: uuid.UUID | None = None
    #: Money for the shop's wallet for creators; the total is the same number.
    wallet_paisa: int | None = Field(default=None, gt=0, le=100_000_000_00)
    expected_total_paisa: int = Field(gt=0, le=100_000_000_00)
    request_key: str = Field(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9\-_]+$")
    #: The payment number of an earlier try to pay for the same thing.
    retry_of: str | None = Field(default=None, pattern=r"^[1-9][0-9]{19}$")
    buyer: BuyerPayload
    #: The Terms and the refund rule were ticked.
    consent: Literal[True]

    @model_validator(mode="after")
    def _one_purchase(self) -> StartPayload:
        chosen = (self.plan_code, self.pack_code, self.invoice_id, self.wallet_paisa)
        if sum(v is not None for v in chosen) != 1:
            raise ValueError("choose one plan, one pack, one invoice or one top-up")
        if (self.period is not None) != (self.plan_code is not None):
            raise ValueError("a period goes with a plan")
        return self

    def purchase(self) -> Purchase:
        purpose = (
            PaymentPurpose.PLAN
            if self.plan_code
            else PaymentPurpose.CREDIT_PACK
            if self.pack_code
            else PaymentPurpose.MARKET_WALLET
            if self.wallet_paisa
            else PaymentPurpose.MARKET_FEE
        )
        return Purchase(
            purpose,
            self.plan_code,
            self.period,
            self.pack_code,
            self.invoice_id,
            self.wallet_paisa,
        )


class OnlinePaymentView(BaseModel):
    """One payment as its shop sees it. Never EPS's page, a contact detail or a staff note."""

    merchant_txn_id: str
    state: OnlinePaymentState
    purpose: str
    plan_code: str | None
    months: int | None
    pack_code: str | None
    units: int | None
    invoice_id: uuid.UUID | None
    invoice_month: str | None
    name_en: str | None
    name_bn: str | None
    amount_paisa: int
    created_at: datetime
    #: EPS confirmed the money. Only then may a page say that it reached us.
    money_received: bool
    paid_at: datetime | None
    #: REVIEW only: ``PAID_TWICE``, ``INVOICE_CLAIM`` or ``CHECKING``.
    review: str | None
    valid_until: datetime | None
    #: We still ask EPS about it by ourselves.
    checking: bool
    last_checked_at: datetime | None
    refund_requested_at: datetime | None
    refunded_at: datetime | None


class StartResponse(BaseModel):
    payment: OnlinePaymentView
    action: Literal["REDIRECT", "WAIT", "RETRY", "DONE"]
    #: EPS's page, for this buyer's browser only. Not stored by the client.
    redirect_url: str | None


def online_view(
    row: OnlinePayment, submission: BillingPaymentSubmission | None = None
) -> OnlinePaymentView:
    review = None
    if row.state == OnlinePaymentState.REVIEW:
        review = {"PAID_TWICE": "PAID_TWICE", "MANUAL_CLAIM_WAITING": "INVOICE_CLAIM"}.get(
            row.reason or "", "CHECKING"
        )
    plan = row.purpose == PaymentPurpose.PLAN
    return OnlinePaymentView(
        merchant_txn_id=row.merchant_txn_id,
        state=OnlinePaymentState(row.state),
        purpose=row.purpose,
        plan_code=row.plan_code if plan else None,
        months=row.months if plan else None,
        pack_code=(row.pack or {}).get("code"),
        units=(row.pack or {}).get("units"),
        invoice_id=row.market_fee_invoice_id,
        invoice_month=row.snapshot.get("invoice_month"),
        name_en=row.snapshot.get("name_en"),
        name_bn=row.snapshot.get("name_bn"),
        amount_paisa=row.amount_paisa,
        created_at=row.created_at,
        money_received=row.paid_at is not None,
        paid_at=row.paid_at,
        review=review,
        valid_until=submission.period_end if submission is not None else None,
        checking=row.next_check_at is not None,
        last_checked_at=row.last_checked_at,
        refund_requested_at=row.refund_requested_at,
        refunded_at=row.refunded_at,
    )


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #


@router.post("/start", response_model=StartResponse, summary="Start an online payment")
async def start_online_payment(
    payload: StartPayload,
    response: Response,
    principal: TenantPrincipal,
    payable: Payable,
    web: WebSession,
    db: DbSession,
    settings: SettingsDep,
) -> StartResponse:
    """The same ``request_key`` for the same purchase returns the first payment (200) and never
    asks EPS for a second page. A new one answers 201."""
    purchase = payload.purchase()
    if purchase.purpose not in payable:
        raise ForbiddenError("Your role does not allow this payment")
    started = await OnlinePaymentService(db, settings).start(
        tenant_id=principal.require_tenant(),
        actor_id=principal.user_id,
        web=web,
        purchase=purchase,
        expected_total_paisa=payload.expected_total_paisa,
        request_key=payload.request_key,
        buyer=payload.buyer.buyer(),
        retry_of=payload.retry_of,
    )
    response.status_code = 201 if started.created else 200
    response.headers.update(_NO_STORE)
    return StartResponse.model_validate(
        {
            "payment": online_view(started.payment),
            "action": started.action,
            "redirect_url": started.redirect_url,
        }
    )


@router.get("", response_model=list[OnlinePaymentView], summary="This shop's online payments")
async def list_online_payments(
    response: Response,
    principal: TenantPrincipal,
    payable: Payable,
    db: DbSession,
    settings: SettingsDep,
) -> list[OnlinePaymentView]:
    """Works with the switch off: a payment that was made can always be looked up."""
    response.headers.update(_NO_STORE)
    rows = await OnlinePaymentService(db, settings).mine(principal.require_tenant(), payable)
    return [online_view(row, submission) for row, submission in rows]


@router.get("/buyer", summary="What the checkout form can be filled in with")
async def online_buyer(
    response: Response,
    principal: TenantPrincipal,
    _: Payable,
    db: DbSession,
) -> dict[str, str]:
    """The person's own name and e-mail, the shop's contact phone and pickup address.
    Every field can be changed; an unknown one is empty, never invented."""
    from app.auth.identities import AuthIdentity

    response.headers.update(_NO_STORE)
    shop = await db.get(Tenant, principal.require_tenant())
    email = await db.scalar(
        sa.select(AuthIdentity.normalized_email)
        .where(
            AuthIdentity.user_id == principal.user_id,
            AuthIdentity.normalized_email.is_not(None),
        )
        .order_by(AuthIdentity.email_verified.desc())
        .limit(1)
    )
    contact = shop_contact_of(shop)
    return {
        "name": principal.user.display_name or (shop.pickup_contact_name if shop else "") or "",
        "email": email or "",
        "phone": contact.phone.national if contact else "",
        "address": (shop.pickup_address_raw if shop else "") or "",
        "city": (shop.pickup_district if shop else "") or "",
        "state": (shop.pickup_district if shop else "") or "",
        "postcode": "",
    }


@router.get(
    "/{merchant_txn_id}", response_model=OnlinePaymentView, summary="One online payment, checked"
)
async def get_online_payment(
    merchant_txn_id: Annotated[str, Path(max_length=40)],
    response: Response,
    principal: TenantPrincipal,
    payable: Payable,
    db: DbSession,
    settings: SettingsDep,
) -> OnlinePaymentView:
    """While it is open, asks EPS again, at most once in ten seconds for all who look."""
    response.headers.update(_NO_STORE)
    service = OnlinePaymentService(db, settings)
    tenant_id = principal.require_tenant()
    if not _NUMBER.fullmatch(merchant_txn_id):
        raise NotFoundError("No such payment")
    row, submission = await service.one(tenant_id, payable, merchant_txn_id)
    if row.next_check_at is not None:
        payment_id = row.id
        # Our own read is over before EPS is asked.
        await db.commit()
        if await check_payment(payment_id, settings=settings):
            row, submission = await service.one(tenant_id, payable, merchant_txn_id)
    return online_view(row, submission)


# --------------------------------------------------------------------------- #
# Back from EPS
# --------------------------------------------------------------------------- #


def _our_number(pairs: list[tuple[str, str]]) -> str | None:
    found = {value for name, value in pairs if name.lower() in _NUMBER_FIELDS}
    number = found.pop() if len(found) == 1 else ""
    return number if _NUMBER.fullmatch(number) else None


@return_router.api_route(
    "/{result}",
    methods=["GET", "POST"],
    include_in_schema=False,
    summary="EPS sends the buyer's browser back here",
)
async def back_from_eps(result: str, request: Request, settings: SettingsDep) -> Response:
    """Reads one thing, our own number, and goes to one fixed page. What EPS or anybody else
    writes here about money, state or shop is not read, stored or logged."""
    if result not in ("success", "fail", "cancel"):
        raise NotFoundError("Not found")
    query = str(request.url.query)
    pairs: list[tuple[str, str]] = []
    if len(query) <= _MAX_RETURN:
        pairs = parse_qsl(query, keep_blank_values=True, max_num_fields=None)
    if request.method == "POST" and request.headers.get("content-type", "").startswith(
        "application/x-www-form-urlencoded"
    ):
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > _MAX_RETURN:
                raw = b""
                break
        pairs += parse_qsl(raw.decode("ascii", "replace"), keep_blank_values=True)
    number = _our_number(pairs)
    log.info("back from EPS", extra={"result": result, "has_number": number is not None})
    page = f"{(settings.public_web_url or _DEFAULT_WEB).rstrip('/')}{_RESULT_PAGE}"
    return RedirectResponse(
        f"{page}?payment={number}" if number else page, status_code=303, headers=_NO_STORE
    )
