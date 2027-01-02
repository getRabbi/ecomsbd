"""Billing request and response schemas.

Kept out of :mod:`app.api.v1.schemas` because Phase F adds enough of them to
make that module hard to read, and because the billing wire contract is the one
a Play release review will be read against.

Two rules hold throughout:

*   **No secret crosses the wire outward.** A purchase token is accepted on the
    way in and never returned; provider references leave as hashes or last-four
    suffixes.
*   **Money is integer paisa** (section 32), never a formatted string.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.schemas import MoneyAmount

__all__ = [
    "BillingChannelResponse",
    "BillingProviderStateResponse",
    "BillingTransactionResponse",
    "CancelSubscriptionPayload",
    "CheckoutPayload",
    "CheckoutResponse",
    "ConfirmCheckoutPayload",
    "CreditPackView",
    "CreditView",
    "ManualPaymentAccountResponse",
    "ManualPaymentOptionsResponse",
    "ManualPaymentPlanResponse",
    "ManualPaymentQuoteResponse",
    "ManualPaymentSubmissionResponse",
    "ManualPaymentSubmitPayload",
    "PackOnSale",
    "PackPayPayload",
    "PacksResponse",
    "PlayPackResponse",
    "PlayVerifyPayload",
    "PurchaseResultResponse",
    "RestorePurchase",
    "RestorePurchasesPayload",
    "RestorePurchasesResponse",
    "SubscriptionEventResponse",
    "SubscriptionResponse",
    "UsageResponse",
    "UsageView",
]


class UsageView(BaseModel):
    """One metered entitlement's spend this period."""

    entitlement: str
    period: str
    period_key: str
    used: int
    limit: int
    remaining: int | None
    unlimited: bool


class UsageResponse(BaseModel):
    plan: str
    usage: list[UsageView]


class SubscriptionResponse(BaseModel):
    """The shop's subscription, as the app renders it.

    ``status_reason`` is deliberately included: a seller looking at "Payment
    failed; retrying until 14 March" understands their situation, and a seller
    looking at "PAST_DUE" does not.
    """

    id: uuid.UUID
    plan: str
    status: str
    provider: str
    distribution_channel: str
    current_period_start: datetime | None
    current_period_end: datetime | None
    trial_end: datetime | None
    grace_until: datetime | None
    cancel_at_period_end: bool
    in_grace: bool
    status_reason: str | None
    verified_at: datetime | None
    last_synced_at: datetime | None
    #: Last four characters of the provider reference, for support. Never the
    #: reference itself.
    provider_reference_suffix: str | None = None
    #: A manual grant the seller did not pay for. ``False`` for any provider
    #: purchase and for an approved bKash / Nagad TrxID payment (V4 WP2.5),
    #: which is also ``manual_admin`` but was paid.
    support_credit: bool = False


class BillingProviderStateResponse(BaseModel):
    provider: str
    available: bool
    blocker: str
    allowed_in_channel: bool
    #: Operator-facing. Present only for platform admins; ``None`` for sellers,
    #: because "PLAY_SERVICE_ACCOUNT_JSON is missing" is not seller-facing copy.
    detail: str | None = None


class BillingChannelResponse(BaseModel):
    """What this build may offer (master spec section 27.1).

    The client renders its billing call-to-action from this and nothing else.
    No platform check belongs in a widget.
    """

    channel: str
    can_purchase: bool
    allows_external_payment_link: bool
    providers: list[BillingProviderStateResponse]
    #: Seller-facing sentence for the case where nothing can be purchased,
    #: already written so the app does not have to compose one.
    unavailable_message_bn: str | None = None


class PlayVerifyPayload(BaseModel):
    """A Play purchase the client is asking us to verify.

    The token is a bearer credential: it is accepted here, hashed immediately,
    and never stored, logged or returned.
    """

    purchase_token: str = Field(min_length=8, max_length=4000)
    product_id: str = Field(min_length=1, max_length=200)
    package_name: str | None = Field(default=None, max_length=200)


class RestorePurchase(BaseModel):
    purchase_token: str = Field(min_length=8, max_length=4000)
    product_id: str = Field(min_length=1, max_length=200)
    package_name: str | None = Field(default=None, max_length=200)


class RestorePurchasesPayload(BaseModel):
    purchases: list[RestorePurchase] = Field(default_factory=list, max_length=20)


class PurchaseResultResponse(BaseModel):
    granted: bool
    result: str
    detail: str | None = None
    subscription: SubscriptionResponse | None = None


class RestorePurchasesResponse(BaseModel):
    restored: int
    results: list[PurchaseResultResponse]
    subscription: SubscriptionResponse | None = None


class CheckoutPayload(BaseModel):
    plan: str = Field(min_length=1, max_length=32)
    provider: str | None = Field(default=None, max_length=32)


class CheckoutResponse(BaseModel):
    provider: str
    checkout_reference: str
    plan: str
    amount: MoneyAmount
    redirect_url: str | None
    expires_at: datetime | None
    client_payload: dict[str, Any]


class ConfirmCheckoutPayload(BaseModel):
    reference: str = Field(min_length=1, max_length=200)
    provider: str | None = Field(default=None, max_length=32)


class CancelSubscriptionPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=400)
    #: Immediate cancellation is not offered to sellers: they keep what they
    #: paid for. The field exists so an admin path can pass ``False``.
    at_period_end: bool = True


class BillingTransactionResponse(BaseModel):
    id: uuid.UUID
    provider: str
    plan: str
    kind: str
    state: str
    amount: MoneyAmount
    verification_result: str
    detail: str | None
    occurred_at: datetime


class SubscriptionEventResponse(BaseModel):
    id: uuid.UUID
    event_type: str
    from_status: str | None
    to_status: str | None
    provider: str
    reason: str | None
    occurred_at: datetime


# --------------------------------------------------------------------------- #
# Manual bKash / Nagad payment (V4 WP2.5)
# --------------------------------------------------------------------------- #


class ManualPaymentAccountResponse(BaseModel):
    """One of the operator's receiving wallets. Shown to the seller on purpose."""

    method: str
    number: str
    label: str


class ManualPaymentQuoteResponse(BaseModel):
    months: int
    #: Exactly what to send: catalogue price × months.
    amount: MoneyAmount


class ManualPaymentPlanResponse(BaseModel):
    code: str
    name: str
    monthly_price: MoneyAmount
    amounts: list[ManualPaymentQuoteResponse] = Field(default_factory=list)


class ManualPaymentOptionsResponse(BaseModel):
    available: bool
    #: FEATURE_OFF, FREE_LAUNCH, CHANNEL or NO_ACCOUNTS when not available.
    unavailable_reason: str | None = None
    accounts: list[ManualPaymentAccountResponse] = Field(default_factory=list)
    plans: list[ManualPaymentPlanResponse] = Field(default_factory=list)
    min_months: int
    max_months: int


class ManualPaymentSubmitPayload(BaseModel):
    plan_code: str = Field(min_length=1, max_length=32)
    months: int = Field(ge=1, le=12)
    method: str = Field(min_length=1, max_length=16)
    #: The number the money was sent from. Stored masked, and as a keyed hash.
    payer_number: str = Field(min_length=6, max_length=20)
    trx_id: str = Field(min_length=1, max_length=40)


class PackPayPayload(BaseModel):
    pack_code: str = Field(min_length=1, max_length=40)
    method: str = Field(min_length=1, max_length=16)
    #: The number the money was sent from. Stored masked, and as a keyed hash.
    payer_number: str = Field(min_length=6, max_length=20)
    trx_id: str = Field(min_length=1, max_length=40)


class PackOnSale(BaseModel):
    code: str
    #: ``SMS`` (segments) or ``CALLS``.
    kind: str
    name_en: str
    name_bn: str
    units: int
    price: MoneyAmount
    play_product_id: str
    #: Web only: what a saved code takes off this pack. Pay ``price`` less this.
    discount_paisa: int = 0
    #: The shop turned automatic calls off itself: it can buy, and use them once they are on.
    switched_off: bool = False
    #: Only in ``not_usable``: CALLS_NOT_AVAILABLE or SMS_NOT_AVAILABLE.
    unavailable_reason: str | None = None


class CreditPackView(BaseModel):
    """Units on top of the month's free ones. ``source``: AD_BONUS, PROMO,
    PAYMENT_SUBMISSION, PLAY or ADMIN_GRANT."""

    model_config = ConfigDict(from_attributes=True)

    source: str
    units: int
    remaining: int
    expires_at: datetime


class CreditView(BaseModel):
    kind: str
    #: False while SMS and calls are free without a limit; ``included`` and ``remaining``
    #: are then null.
    metered: bool
    included: int | None
    used: int
    remaining: int | None
    extra_remaining: int
    #: In the order they are spent.
    packs: list[CreditPackView]


class OnlineOffer(BaseModel):
    """Whether this can be paid on the hosted page, for the caller and from where it calls."""

    available: bool
    #: FEATURE_OFF, NOT_CONFIGURED, CHANNEL (not our web), FREE_LAUNCH or FREE_NOW.
    reason: str | None = None
    #: The business name the hosted page may show.
    merchant_name: str | None = None


class PacksResponse(BaseModel):
    available: bool
    #: FREE_NOW (nothing is metered yet), FEATURE_OFF, NO_ACCOUNTS or NOT_CONFIGURED.
    unavailable_reason: str | None = None
    #: SMS and calls are free until this day; a pack bought before it lasts from it.
    free_until: datetime | None = None
    #: ``TRX_ID`` or ``PLAY``.
    pay_with: str
    accounts: list[ManualPaymentAccountResponse] = Field(default_factory=list)
    #: What this shop can buy. An installed app sells everything it finds here.
    packs: list[PackOnSale]
    #: Packs of a service that does not run for this shop: shown with the reason, never sold.
    not_usable: list[PackOnSale] = Field(default_factory=list)
    credit: list[CreditView]
    #: Paying online, apart from ``available``: it needs no receiving number.
    online: OnlineOffer | None = None


class PlayPackResponse(BaseModel):
    pack_code: str
    kind: str
    credit: CreditPackView
    replayed: bool
    consumed: bool


class ManualPaymentSubmissionResponse(BaseModel):
    id: uuid.UUID
    plan: str
    #: ``CREDIT_PACK``, ``MARKET_FEE`` (a marketplace fee invoice) or an old ``PLAN``.
    purpose: str = "PLAN"
    market_fee_invoice_id: uuid.UUID | None = None
    #: ``CREDIT_PACK`` only.
    pack_code: str | None = None
    months: int
    amount: MoneyAmount
    method: str
    payer_number_masked: str
    trx_id: str
    state: str
    #: The rejection reason, when rejected.
    reason: str | None = None
    period_end: datetime | None = None
    reviewed_at: datetime | None = None
    #: An online payment whose money went back.
    refunded_at: datetime | None = None
    created_at: datetime
