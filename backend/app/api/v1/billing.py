"""Billing endpoints.

Master spec section 39's billing routes, completed in Phase F::

    GET  /v1/billing/entitlements
    GET  /v1/billing/plans
    GET  /v1/billing/subscription
    GET  /v1/billing/usage
    GET  /v1/billing/channel
    GET  /v1/billing/history
    POST /v1/billing/play/verify
    POST /v1/billing/restore
    POST /v1/billing/web/checkout
    POST /v1/billing/web/confirm
    POST /v1/billing/cancel
    POST /v1/billing/webhooks/{provider}
    GET  /v1/billing/manual-payments/options   (V4 WP2.5)
    GET  /v1/billing/manual-payments
    POST /v1/billing/manual-payments
    GET  /v1/billing/packs                     (fees P3)
    POST /v1/billing/packs/pay
    POST /v1/billing/packs/play-verify

Three rules are visible in the routing itself:

*   every purchase route requires :attr:`~app.tenants.roles.Permission.BILLING_MANAGE`,
    which only an Owner holds (section 88);
*   the webhook route is **unauthenticated by necessity** and therefore verifies
    a provider signature before it reads the body, and returns success on a
    replay so a provider does not retry forever;
*   what the client may *offer* comes from ``GET /billing/packs``, not from a
    platform check in the app (section 27.1). Plans are not sold any more.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Path, Request, Response, status
from pydantic import BaseModel, Field

from app.api.deps import (
    BillingServiceDep,
    DbSession,
    DistributionChannelDep,
    EntitlementsDep,
    FeatureFlagsDep,
    ProviderRegistryDep,
    SettingsDep,
    TenantPrincipal,
    require_permission,
)
from app.api.v1.billing_online import WebSession
from app.api.v1.billing_schemas import (
    BillingChannelResponse,
    BillingTransactionResponse,
    CancelSubscriptionPayload,
    CheckoutPayload,
    CheckoutResponse,
    ConfirmCheckoutPayload,
    CreditPackView,
    CreditView,
    ManualPaymentAccountResponse,
    ManualPaymentOptionsResponse,
    ManualPaymentSubmissionResponse,
    ManualPaymentSubmitPayload,
    OnlineOffer,
    PackOnSale,
    PackPayPayload,
    PacksResponse,
    PlayPackResponse,
    PlayVerifyPayload,
    PurchaseResultResponse,
    RestorePurchasesPayload,
    RestorePurchasesResponse,
    SubscriptionEventResponse,
    SubscriptionResponse,
    UsageResponse,
    UsageView,
)
from app.api.v1.schemas import EntitlementsResponse, MoneyAmount, PlanResponse
from app.billing.manual_payments import (
    MAX_MONTHS,
    MIN_MONTHS,
    ManualPaymentService,
    PaymentPurpose,
    Unavailable,
    payment_unavailable,
    time_left_on,
)
from app.billing.models import (
    BillingPaymentSubmission,
    BillingProviderKind,
    BillingTransaction,
    DistributionChannel,
    ManualPaymentState,
    SubscriptionEvent,
    TransactionKind,
)
from app.billing.online_payments import OnlinePaymentService
from app.billing.pack_use import pack_blocker, switched_off
from app.billing.providers.registry import PROVIDER_FLAGS
from app.billing.service import PurchaseOutcome
from app.core.clock import utc_now
from app.core.errors import ValidationError
from app.credits.state import credit_state
from app.entitlements.catalog import CREATOR_ENTITLEMENTS, plan_catalog
from app.entitlements.models import Subscription
from app.pricing.service import active, metered_from
from app.promotions.offers import OfferService
from app.tenants.models import TenantKind
from app.tenants.roles import Permission

router = APIRouter(prefix="/billing", tags=["billing"])
#: Routes both personas read (mounted for sellers and creators): a Creator Studio's
#: shell reads its entitlements like a shop's does.
entitlements_router = APIRouter(prefix="/billing", tags=["billing"])

BillingManager = Annotated[object, Depends(require_permission(Permission.BILLING_MANAGE))]


# --------------------------------------------------------------------------- #
# Read
# --------------------------------------------------------------------------- #


@entitlements_router.get(
    "/entitlements",
    response_model=EntitlementsResponse,
    summary="The active workspace's plan and entitlements",
)
async def get_entitlements(
    principal: TenantPrincipal,
    entitlements: EntitlementsDep,
) -> EntitlementsResponse:
    """Server-authoritative entitlement state.

    The client uses this to shape its UI. It is never the basis of an
    authorisation decision: every paid operation re-checks server-side
    (master spec section 27.3).

    A Creator Studio gets the same answer with only the entitlements a creator
    spends (team seats, AI helpers): the shop's order, courier and listing limits
    mean nothing in a Studio.
    """
    snapshot = await entitlements.snapshot(principal.require_tenant())
    values = snapshot.entitlements
    if principal.tenant_kind == str(TenantKind.CREATOR):
        allowed = {str(key) for key in CREATOR_ENTITLEMENTS}
        values = {key: value for key, value in values.items() if key in allowed}
    return EntitlementsResponse(
        free_launch_mode=snapshot.free_launch_mode,
        billing_enabled=snapshot.billing_enabled,
        effective_access=snapshot.effective_access,
        plan=str(snapshot.plan),
        status=snapshot.status,
        source=snapshot.source,
        valid_until=snapshot.valid_until,
        entitlements=values,
    )


@router.get("/plans", response_model=list[PlanResponse], summary="Available plans")
async def list_plans(principal: TenantPrincipal, db: DbSession) -> list[PlanResponse]:
    """The three codes with their monthly price and their own SMS, calls and AI use."""
    return [
        PlanResponse(
            code=str(plan.code),
            name=plan.name,
            price=MoneyAmount(amount_paisa=plan.price_paisa),
            entitlements={str(k): v for k, v in plan.entitlements.items()},
        )
        for plan in plan_catalog((await active(db)).body).values()
    ]


@router.get("/usage", response_model=UsageResponse, summary="Metered usage this period")
async def get_usage(principal: TenantPrincipal, entitlements: EntitlementsDep) -> UsageResponse:
    """Server-authoritative usage counters (master spec section 43).

    The client never counts. It displays what this returns, so an app that was
    offline for a day cannot believe it has quota it has already spent.
    """
    tenant_id = principal.require_tenant()
    plan = await entitlements.plan_for(tenant_id)
    views = await entitlements.usage(tenant_id)
    return UsageResponse(
        plan=str(plan.code),
        usage=[UsageView.model_validate(view.as_dict()) for view in views],
    )


@router.get(
    "/subscription", response_model=SubscriptionResponse | None, summary="Current subscription"
)
async def get_subscription(
    principal: TenantPrincipal,
    db: DbSession,
    billing: BillingServiceDep,
    entitlements: EntitlementsDep,
) -> SubscriptionResponse | None:
    tenant_id = principal.require_tenant()
    subscription = await billing.current_subscription(tenant_id)
    if subscription is None:
        return None
    snapshot = await entitlements.snapshot(tenant_id)
    return _subscription_response(
        subscription,
        in_grace=snapshot.in_grace,
        support_credit=await _is_support_credit(db, subscription),
    )


async def _is_support_credit(db: DbSession, subscription: Subscription) -> bool:
    """A manual grant is support credit unless its latest grant was paid for."""
    if subscription.source != str(BillingProviderKind.MANUAL_ADMIN):
        return False
    latest = await db.scalar(
        sa.select(BillingTransaction.kind)
        .where(
            BillingTransaction.tenant_id == subscription.tenant_id,
            BillingTransaction.provider == str(BillingProviderKind.MANUAL_ADMIN),
        )
        .order_by(BillingTransaction.occurred_at.desc())
        .limit(1)
    )
    return latest != str(TransactionKind.PURCHASE)


@router.get(
    "/channel",
    response_model=BillingChannelResponse,
    summary="What this build may offer for purchase",
)
async def get_channel(
    principal: TenantPrincipal,
    channel: DistributionChannelDep,
) -> BillingChannelResponse:
    """Kept for installed apps, which ask here whether to offer a plan. They never should:
    everything is free. Credit packs have their own list (``GET /billing/packs``)."""
    return BillingChannelResponse(
        channel=str(channel),
        can_purchase=False,
        allows_external_payment_link=False,
        providers=[],
        unavailable_message_bn="ecomsbd-এর সব ফিচার ফ্রি। কোনো প্ল্যান কিনতে হবে না।",
    )


@router.get(
    "/history",
    response_model=list[BillingTransactionResponse],
    summary="Billing transaction history",
)
async def billing_history(
    principal: TenantPrincipal,
    db: DbSession,
    _: BillingManager,
    limit: int = 50,
) -> list[BillingTransactionResponse]:
    """Every billing change this shop has had (Phase F brief, section 5).

    Includes refusals. A seller whose payment did not verify should be able to
    see that it was attempted and why it failed, rather than seeing nothing and
    concluding the money vanished.
    """
    rows = (
        (
            await db.execute(
                sa.select(BillingTransaction)
                .where(BillingTransaction.tenant_id == principal.require_tenant())
                .order_by(BillingTransaction.occurred_at.desc())
                .limit(min(limit, 200))
            )
        )
        .scalars()
        .all()
    )
    return [
        BillingTransactionResponse(
            id=row.id,
            provider=row.provider,
            plan=row.plan_code,
            kind=row.kind,
            state=row.state,
            amount=MoneyAmount(amount_paisa=row.amount_paisa, currency=row.currency),
            verification_result=row.verification_result,
            detail=row.verification_detail,
            occurred_at=row.occurred_at,
        )
        for row in rows
    ]


@router.get(
    "/events",
    response_model=list[SubscriptionEventResponse],
    summary="Subscription state history",
)
async def subscription_events(
    principal: TenantPrincipal,
    db: DbSession,
    _: BillingManager,
    limit: int = 50,
) -> list[SubscriptionEventResponse]:
    rows = (
        (
            await db.execute(
                sa.select(SubscriptionEvent)
                .where(SubscriptionEvent.tenant_id == principal.require_tenant())
                .order_by(SubscriptionEvent.created_at.desc())
                .limit(min(limit, 200))
            )
        )
        .scalars()
        .all()
    )
    return [
        SubscriptionEventResponse(
            id=row.id,
            event_type=row.event_type,
            from_status=row.from_status,
            to_status=row.to_status,
            provider=row.provider,
            reason=row.reason,
            occurred_at=row.occurred_at,
        )
        for row in rows
    ]


# --------------------------------------------------------------------------- #
# Purchase
# --------------------------------------------------------------------------- #


@router.post(
    "/play/verify",
    response_model=PurchaseResultResponse,
    summary="Verify a Google Play purchase server-side",
)
async def verify_play_purchase(
    payload: PlayVerifyPayload,
    principal: TenantPrincipal,
    billing: BillingServiceDep,
    entitlements: EntitlementsDep,
    channel: DistributionChannelDep,
    _: BillingManager,
) -> PurchaseResultResponse:
    """Master spec section 90.

    This endpoint does **not** grant anything by itself. It hands the token to
    the provider and grants only on the provider's answer. A token already bound
    to a different shop is refused with ``BILLING_VERIFICATION_FAILED`` and
    audited.
    """
    tenant_id = principal.require_tenant()
    outcome = await billing.verify_play_purchase(
        tenant_id=tenant_id,
        user_id=principal.user_id,
        purchase_token=payload.purchase_token,
        product_id=payload.product_id,
        package_name=payload.package_name,
        channel=channel,
    )
    entitlements.invalidate(tenant_id)
    return _purchase_response(outcome, in_grace=False)


@router.post(
    "/restore",
    response_model=RestorePurchasesResponse,
    summary="Re-verify purchases the device still holds",
)
async def restore_purchases(
    payload: RestorePurchasesPayload,
    principal: TenantPrincipal,
    billing: BillingServiceDep,
    entitlements: EntitlementsDep,
    channel: DistributionChannelDep,
    _: BillingManager,
) -> RestorePurchasesResponse:
    """Section 90's restore path, for a reinstall or a new device.

    Each purchase runs the full verification, so restore can never grant more
    than a fresh purchase would — including the wrong-tenant refusal.
    """
    tenant_id = principal.require_tenant()
    outcomes = await billing.restore_purchases(
        tenant_id=tenant_id,
        user_id=principal.user_id,
        purchases=[p.model_dump(exclude_none=True) for p in payload.purchases],
        channel=channel,
    )
    entitlements.invalidate(tenant_id)
    subscription = await billing.current_subscription(tenant_id)
    return RestorePurchasesResponse(
        restored=sum(1 for outcome in outcomes if outcome.granted),
        results=[_purchase_response(outcome, in_grace=False) for outcome in outcomes],
        subscription=_subscription_response(subscription) if subscription else None,
    )


@router.post(
    "/web/checkout", response_model=CheckoutResponse, summary="Start a web/direct checkout"
)
async def start_checkout(
    payload: CheckoutPayload, principal: TenantPrincipal, _: BillingManager
) -> CheckoutResponse:
    """Kept for installed apps. There is no plan to buy any more."""
    raise ValidationError(
        "Everything in ecomsbd is free; there is no plan to buy",
        message_bn="ecomsbd-এর সব ফিচার ফ্রি। কোনো প্ল্যান কিনতে হবে না।",
        details={"reason": "plans_not_sold"},
    )


@router.post("/web/confirm", response_model=PurchaseResultResponse, summary="Confirm a web payment")
async def confirm_checkout(
    payload: ConfirmCheckoutPayload,
    principal: TenantPrincipal,
    billing: BillingServiceDep,
    entitlements: EntitlementsDep,
    channel: DistributionChannelDep,
    _: BillingManager,
) -> PurchaseResultResponse:
    """Ask the provider about our own reference, never trusting the callback."""
    tenant_id = principal.require_tenant()
    outcome = await billing.confirm_checkout(
        tenant_id=tenant_id,
        provider_kind=_provider_or_400(payload.provider, default=BillingProviderKind.BKASH_WEB),
        reference=payload.reference,
        channel=channel,
    )
    entitlements.invalidate(tenant_id)
    return _purchase_response(outcome, in_grace=False)


@router.post("/cancel", response_model=SubscriptionResponse, summary="Cancel the subscription")
async def cancel_subscription(
    payload: CancelSubscriptionPayload,
    principal: TenantPrincipal,
    billing: BillingServiceDep,
    entitlements: EntitlementsDep,
    _: BillingManager,
) -> SubscriptionResponse:
    """Stop renewing. Access continues to the end of the paid period.

    A seller-facing cancel is always ``at_period_end``: they have paid for the
    period and keep it. Only an admin path may end one immediately.
    """
    tenant_id = principal.require_tenant()
    subscription = await billing.cancel_subscription(
        tenant_id=tenant_id, at_period_end=True, reason=payload.reason
    )
    entitlements.invalidate(tenant_id)
    return _subscription_response(subscription)


# --------------------------------------------------------------------------- #
# Manual bKash / Nagad payment (V4 WP2.5)
# --------------------------------------------------------------------------- #


def _manual_payments(db: DbSession, settings: SettingsDep) -> ManualPaymentService:
    return ManualPaymentService(db, settings=settings)


ManualPaymentsDep = Annotated[ManualPaymentService, Depends(_manual_payments)]


@router.get(
    "/manual-payments/options",
    response_model=ManualPaymentOptionsResponse,
    summary="Where to send a bKash / Nagad payment, and how much",
)
async def manual_payment_options(
    principal: TenantPrincipal,
    _: BillingManager,
    service: ManualPaymentsDep,
    channel: DistributionChannelDep,
) -> ManualPaymentOptionsResponse:
    """Kept for installed apps: how to pay for a plan. Never available, as plans are not
    sold; packs are at ``GET /billing/packs``."""
    availability = await service.availability(principal.require_tenant(), channel)
    return ManualPaymentOptionsResponse(
        available=False,
        unavailable_reason=str(availability.reason),
        min_months=MIN_MONTHS,
        max_months=MAX_MONTHS,
    )


@router.get(
    "/manual-payments",
    response_model=list[ManualPaymentSubmissionResponse],
    summary="This shop's payments: bKash / Nagad submissions and delivered online payments",
)
async def list_manual_payments(
    principal: TenantPrincipal, _: BillingManager, service: ManualPaymentsDep
) -> list[ManualPaymentSubmissionResponse]:
    rows = await service.list_mine(principal.require_tenant())
    refunded = await service.refunded([row.id for row in rows])
    return [manual_payment_response(row, refunded.get(row.id)) for row in rows]


@router.post(
    "/manual-payments",
    response_model=ManualPaymentSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a bKash / Nagad TrxID",
)
async def submit_manual_payment(
    payload: ManualPaymentSubmitPayload,
    principal: TenantPrincipal,
    _: BillingManager,
    service: ManualPaymentsDep,
    channel: DistributionChannelDep,
) -> ManualPaymentSubmissionResponse:
    """Kept for installed apps: a TrxID for a plan, always refused as plans are not sold."""
    availability = await service.availability(principal.require_tenant(), channel)
    raise payment_unavailable(availability.reason)


# --------------------------------------------------------------------------- #
# Credit packs (fees P3)
# --------------------------------------------------------------------------- #


@router.get(
    "/packs", response_model=PacksResponse, summary="SMS and call credit, and the packs on sale"
)
async def list_packs(
    principal: TenantPrincipal,
    _: BillingManager,
    db: DbSession,
    service: ManualPaymentsDep,
    registry: ProviderRegistryDep,
    flags: FeatureFlagsDep,
    channel: DistributionChannelDep,
    settings: SettingsDep,
    web: WebSession,
) -> PacksResponse:
    """What the shop has left this month, and how this build may buy more: a bKash / Nagad
    TrxID on the web, Google Play in the Play build."""
    tenant_id = principal.require_tenant()
    body = (await active(db)).body
    # E8: while SMS and calls are free, packs may be bought ahead of a scheduled day.
    starts = await metered_from(db)
    reason: str | None = None
    accounts: list[ManualPaymentAccountResponse] = []
    if channel is DistributionChannel.PLAY:
        play = registry.get(BillingProviderKind.PLAY)
        if starts is None:
            reason = str(Unavailable.FREE_NOW)
        elif not await flags.is_enabled(
            PROVIDER_FLAGS[BillingProviderKind.PLAY], tenant_id=tenant_id
        ):
            reason = str(Unavailable.FEATURE_OFF)
        elif not getattr(play, "sells_packs", False):
            reason = "NOT_CONFIGURED"
    else:
        found = await service.availability(tenant_id, channel, purpose=PaymentPurpose.CREDIT_PACK)
        reason = str(found.reason) if found.reason else None
        accounts = [ManualPaymentAccountResponse(**a.as_dict()) for a in found.accounts]
    kinds = {str(pack.kind) for pack in body.packs}
    blocked = {kind: await pack_blocker(db, tenant_id, kind) for kind in sorted(kinds)}
    off = {
        kind: why is None and await switched_off(db, tenant_id, kind)
        for kind, why in blocked.items()
    }
    usable = [pack for pack in body.packs if blocked[str(pack.kind)] is None]
    offers = OfferService(db, settings)
    discounts = {}
    if channel is not DistributionChannel.PLAY and usable:
        best = await offers.pack_offers(tenant_id, [pack.price_paisa for pack in usable])
        for pack, offer in zip(usable, best, strict=True):
            discounts[pack.code] = offer.discount_paisa if offer is not None else 0

    def shown(pack: Any) -> PackOnSale:
        return PackOnSale(
            code=pack.code,
            kind=str(pack.kind),
            name_en=pack.name_en,
            name_bn=pack.name_bn,
            units=pack.units,
            price=MoneyAmount(amount_paisa=pack.price_paisa),
            play_product_id=pack.play_product_id,
            discount_paisa=discounts.get(pack.code, 0),
            switched_off=off[str(pack.kind)],
            unavailable_reason=blocked[str(pack.kind)],
        )

    return PacksResponse(
        available=reason is None,
        unavailable_reason=reason,
        free_until=None if body.benefits.metered else starts,
        pay_with="PLAY" if channel is DistributionChannel.PLAY else "TRX_ID",
        accounts=accounts,
        packs=[shown(pack) for pack in usable],
        not_usable=[shown(pack) for pack in body.packs if pack not in usable],
        credit=[
            CreditView(
                kind=str(state.kind),
                metered=state.metered,
                included=state.included,
                used=state.used,
                remaining=state.remaining,
                extra_remaining=sum(pack.remaining for pack in state.packs),
                packs=[CreditPackView.model_validate(pack) for pack in state.packs],
            )
            for state in await credit_state(db, tenant_id, now=utc_now())
        ],
        online=OnlineOffer(
            **await OnlinePaymentService(db, settings).offer(
                tenant_id, PaymentPurpose.CREDIT_PACK, web=web
            )
        ),
    )


@router.post(
    "/packs/pay",
    response_model=ManualPaymentSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a bKash / Nagad TrxID for a credit pack",
)
async def pay_for_pack(
    payload: PackPayPayload,
    response: Response,
    principal: TenantPrincipal,
    _: BillingManager,
    service: ManualPaymentsDep,
    channel: DistributionChannelDep,
) -> ManualPaymentSubmissionResponse:
    """Nothing is granted here: an operator checks the TrxID first.

    The same TrxID sent again for the same pack returns the first submission
    (200); a TrxID used before for anything else is refused (409
    ``TRX_ID_ALREADY_USED``).
    """
    row, created = await service.submit_pack(
        tenant_id=principal.require_tenant(),
        actor_id=principal.user_id,
        channel=channel,
        pack_code=payload.pack_code,
        method=payload.method,
        payer_number=payload.payer_number,
        trx_id=payload.trx_id,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return manual_payment_response(row)


@router.post(
    "/packs/play-verify",
    response_model=PlayPackResponse,
    summary="Turn a Google Play pack purchase into credit",
)
async def verify_play_pack(
    payload: PlayVerifyPayload,
    principal: TenantPrincipal,
    billing: BillingServiceDep,
    _: BillingManager,
) -> PlayPackResponse:
    """The server asks Google and consumes the purchase itself; the app must not. When
    ``consumed`` is false the app sends the same token again later: it adds nothing twice."""
    outcome = await billing.verify_play_pack(
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        purchase_token=payload.purchase_token,
        product_id=payload.product_id,
        package_name=payload.package_name,
    )
    return PlayPackResponse(
        pack_code=outcome.sold.code,
        kind=str(outcome.sold.kind),
        credit=CreditPackView.model_validate(outcome.credit),
        replayed=outcome.replayed,
        consumed=outcome.consumed,
    )


def manual_payment_response(
    row: BillingPaymentSubmission, refunded_at: datetime | None = None
) -> ManualPaymentSubmissionResponse:
    return ManualPaymentSubmissionResponse(
        id=row.id,
        plan=row.plan_code,
        purpose=row.purpose,
        market_fee_invoice_id=row.market_fee_invoice_id,
        pack_code=(row.pack or {}).get("code"),
        months=row.months,
        amount=MoneyAmount(amount_paisa=row.amount_paisa),
        method=row.method,
        payer_number_masked=row.payer_number_masked,
        trx_id=row.trx_id,
        state=row.state,
        reason=row.reason if row.state == ManualPaymentState.REJECTED else None,
        period_end=row.period_end,
        reviewed_at=row.reviewed_at,
        refunded_at=refunded_at,
        created_at=row.created_at,
    )


# --------------------------------------------------------------------------- #
# Webhooks
# --------------------------------------------------------------------------- #


@router.post(
    "/webhooks/{provider}",
    status_code=status.HTTP_200_OK,
    summary="Provider billing notification",
    include_in_schema=False,
)
async def billing_webhook(
    request: Request,
    response: Response,
    billing: BillingServiceDep,
    provider: Annotated[str, Path(max_length=32)],
) -> dict[str, object]:
    """Ingest a provider notification.

    Unauthenticated by necessity, so:

    *   the signature is verified **before** the body is interpreted;
    *   an unverifiable signature returns 401 and the attempt is recorded;
    *   a replay returns 200 with ``duplicate`` counted, because a provider that
        gets an error will retry the same event forever.
    """
    try:
        provider_kind = BillingProviderKind(provider)
    except ValueError:
        response.status_code = status.HTTP_404_NOT_FOUND
        return {"accepted": False, "reason": "unknown_provider"}

    body = await request.body()
    headers = {key.lower(): value for key, value in request.headers.items()}
    result = await billing.handle_webhook(provider_kind=provider_kind, headers=headers, body=body)
    if not result.get("accepted"):
        response.status_code = status.HTTP_401_UNAUTHORIZED
    return result


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _provider_or_400(value: str | None, *, default: BillingProviderKind) -> BillingProviderKind:
    if value is None:
        return default
    try:
        kind = BillingProviderKind(value)
    except ValueError as exc:
        raise ValidationError(f"'{value}' is not a billing provider") from exc
    if kind is BillingProviderKind.MANUAL_ADMIN:
        # Section 92: manual billing is support-controlled. Naming it from a
        # seller-facing route must not reach the provider at all.
        raise ValidationError("That billing provider is not available")
    return kind


def _subscription_response(
    subscription: Subscription,
    *,
    in_grace: bool | None = None,
    support_credit: bool | None = None,
) -> SubscriptionResponse:
    grace = (
        in_grace
        if in_grace is not None
        else bool(subscription.grace_until and subscription.grace_until > utc_now())
    )
    reference = subscription.provider_reference
    return SubscriptionResponse(
        id=subscription.id,
        plan=subscription.plan_code,
        status=subscription.status,
        provider=subscription.source,
        distribution_channel=subscription.distribution_channel,
        current_period_start=subscription.current_period_start,
        current_period_end=subscription.current_period_end,
        trial_end=subscription.trial_end,
        grace_until=subscription.grace_until,
        cancel_at_period_end=subscription.cancel_at_period_end,
        in_grace=grace,
        status_reason=subscription.status_reason,
        verified_at=subscription.verified_at,
        last_synced_at=subscription.last_synced_at,
        provider_reference_suffix=reference[-4:] if reference else None,
        support_credit=(
            support_credit
            if support_credit is not None
            else subscription.source == str(BillingProviderKind.MANUAL_ADMIN)
        ),
    )


def _purchase_response(outcome: PurchaseOutcome, *, in_grace: bool) -> PurchaseResultResponse:
    return PurchaseResultResponse(
        granted=outcome.granted,
        result=str(outcome.result),
        detail=outcome.detail,
        subscription=(
            _subscription_response(outcome.subscription, in_grace=in_grace)
            if outcome.subscription is not None
            else None
        ),
    )


__all__ = ["entitlements_router", "router"]


# --------------------------------------------------------------------------- #
# Plans: Growth and Pro, the trial, credits (PLANS_PROMPT.md)
# --------------------------------------------------------------------------- #


class PlanPayPayload(BaseModel):
    plan_code: str = Field(pattern=r"^(starter|pro)$")
    #: ``MONTHLY`` or ``YEARLY``.
    period: str = Field(pattern=r"^(MONTHLY|YEARLY)$")
    method: str = Field(min_length=1, max_length=16)
    #: The number the money was sent from. Stored masked, and as a keyed hash.
    payer_number: str = Field(min_length=6, max_length=20)
    trx_id: str = Field(min_length=1, max_length=40)


@router.get("/plan-options", summary="The plans, this shop's plan, the trial and how to pay")
async def plan_options(
    principal: TenantPrincipal,
    _: BillingManager,
    db: DbSession,
    service: ManualPaymentsDep,
    registry: ProviderRegistryDep,
    flags: FeatureFlagsDep,
    channel: DistributionChannelDep,
    settings: SettingsDep,
    web: WebSession,
) -> dict[str, Any]:
    """Everything the Plans screen shows. ``pay_with``: ``TRX_ID`` on the web, ``PLAY`` in
    the Play build when Google Play subscriptions work, else ``WEB_ONLY`` ("Subscribe on
    web"; the Play build never links to an outside payment)."""
    from datetime import timedelta

    from app.billing.plans import trial_state
    from app.billing.providers.google_play import PLAN_PRODUCTS
    from app.entitlements.models import SubscriptionStatus
    from app.fees.settled import settled_paisa
    from app.pricing.service import upcoming
    from app.tenants.switches import ShopSwitch, runs_for_shop

    tenant_id = principal.require_tenant()
    now = utc_now()
    version = await active(db, now)
    subscription = await db.scalar(
        sa.select(Subscription)
        .where(Subscription.tenant_id == tenant_id)
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )
    current_plan = "free"
    current: dict[str, Any] = {"plan": "free", "status": "none"}
    if subscription is not None:
        on = subscription.is_current(at=now)
        current_plan = subscription.plan_code if on else "free"
        current = {
            "plan": current_plan,
            "status": subscription.status if on else str(SubscriptionStatus.EXPIRED),
            "source": subscription.source,
            "trial": subscription.status == SubscriptionStatus.TRIAL and on,
            "period_end": subscription.trial_end
            if subscription.status == SubscriptionStatus.TRIAL
            else subscription.current_period_end,
            "grace_until": subscription.grace_until,
            "cancel_at_period_end": subscription.cancel_at_period_end,
            # The days left, as days on each paid plan: what a change of plan does to them.
            "left_days": {
                plan.code: math.ceil(
                    time_left_on(version.body, subscription, plan.code, now) / timedelta(days=1)
                )
                for plan in version.body.plans
                if plan.paid
            },
        }
    accounts: list[dict[str, Any]] = []
    reason: str | None = None
    if channel is DistributionChannel.PLAY:
        play = registry.get(BillingProviderKind.PLAY)
        on_play = await flags.is_enabled(
            PROVIDER_FLAGS[BillingProviderKind.PLAY], tenant_id=tenant_id
        )
        pay_with = "PLAY" if on_play and play.availability().available else "WEB_ONLY"
    else:
        found = await service.availability(tenant_id, channel, purpose=PaymentPurpose.PLAN)
        pay_with = "TRX_ID"
        reason = str(found.reason) if found.reason else None
        accounts = [a.as_dict() for a in found.accounts]
    later = await upcoming(db, now)
    return {
        "plans": [plan.model_dump(mode="json") for plan in version.body.all_plans()],
        "current": current,
        "trial": await trial_state(db, tenant_id, now=now, current=subscription),
        "pay_with": pay_with,
        "available": reason is None,
        "unavailable_reason": reason,
        "accounts": accounts,
        "online": await OnlinePaymentService(db, settings).offer(
            tenant_id, PaymentPurpose.PLAN, web=web
        ),
        "play_products": {
            product: {"plan": plan, "months": months}
            for product, (plan, months) in PLAN_PRODUCTS.items()
        },
        "deal_value_30d_paisa": await settled_paisa(db, tenant_id, now - timedelta(days=30), now),
        # What a plan's line may promise this shop: false is shown as "Soon".
        "features": {
            "auto_calls": await runs_for_shop(db, tenant_id, ShopSwitch.VOICE_CALLS),
            "ai_parse": await runs_for_shop(db, tenant_id, ShopSwitch.AI_PARSE),
        },
        "next": None
        if later is None
        else {
            "effective_from": later.effective_from,
            "seller_fee_bps": later.body.seller_fee_bps,
            "plans": [plan.model_dump(mode="json") for plan in later.body.all_plans()],
        },
    }


@router.post(
    "/plans/pay",
    response_model=ManualPaymentSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a bKash / Nagad TrxID for Growth or Pro, monthly or yearly",
)
async def pay_for_plan(
    payload: PlanPayPayload,
    response: Response,
    principal: TenantPrincipal,
    _: BillingManager,
    service: ManualPaymentsDep,
    channel: DistributionChannelDep,
) -> ManualPaymentSubmissionResponse:
    """Nothing is granted here: an operator checks the TrxID, then the plan runs to the paid
    end, with 3 days of grace."""
    row, created = await service.submit_plan(
        tenant_id=principal.require_tenant(),
        actor_id=principal.user_id,
        channel=channel,
        plan_code=payload.plan_code,
        period=payload.period,
        method=payload.method,
        payer_number=payload.payer_number,
        trx_id=payload.trx_id,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return manual_payment_response(row)


@router.post("/plans/trial", summary="Start the free Growth trial (phone proved first)")
async def start_plan_trial(
    principal: TenantPrincipal, _: BillingManager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    from app.billing.plans import start_trial

    row = await start_trial(db, settings, principal.require_tenant(), actor_id=principal.user_id)
    return {"plan": row.plan_code, "status": row.status, "trial_end": row.trial_end}


@router.get("/credits", summary="SMS and calls left, by source, and about how many days")
async def credits_balance(
    principal: TenantPrincipal, _: BillingManager, db: DbSession
) -> dict[str, Any]:
    from app.credits.balance import balances

    tenant_id = principal.require_tenant()
    rows = await balances(db, tenant_id, now=utc_now())
    low = (await active(db)).body.alerts.low_balance_pct
    return {"low_balance_pct": low, "credits": [row.as_dict() for row in rows]}
