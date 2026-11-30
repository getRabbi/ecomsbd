"""The /v1 router.

Modules for risk, money, analytics, exports and admin are registered here as
they ship, in the phase that owns them (master spec section 139). They are
deliberately absent rather than stubbed: an endpoint that exists and returns
nothing is indistinguishable, from the client's side, from one that works and
has no data.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    account,
    admin,
    analytics,
    auth,
    automation,
    autopilot,
    billing,
    campaigns,
    chat_orders,
    confirmations,
    confirmations_public,
    consignments,
    courier_webhooks,
    couriers,
    crm,
    customers,
    delivery_rules,
    developers,
    devices,
    documents,
    external_risk,
    feedback,
    forecasting,
    imports,
    insights,
    intake,
    integration_webhooks,
    integrations,
    integrations_sync,
    messaging,
    messaging_public,
    money,
    network,
    order_sources,
    orders,
    payouts,
    procurement,
    products,
    providers,
    realtime,
    reconciliation,
    referrals,
    rto,
    shop_switches,
    sms_settings,
    sync,
    team,
    tenants,
    voice,
    voice_awaj,
    voice_twilio,
    voice_webhooks,
    whatsapp_signup,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(delivery_rules.router)
api_router.include_router(sms_settings.router)
# Launch run 19: the shop's own opt-in switches (Settings -> Features).
api_router.include_router(shop_switches.router)
# Launch run 19: "Feedback pathan" (any member of the shop).
api_router.include_router(feedback.router)
api_router.include_router(autopilot.router)
api_router.include_router(devices.router)
api_router.include_router(intake.router)
api_router.include_router(confirmations.router)
api_router.include_router(confirmations.queue_router)
# Unauthenticated: the customer's SMS confirm link (GET reads only).
api_router.include_router(confirmations_public.router)
api_router.include_router(documents.router)
api_router.include_router(messaging.router)
# Unauthenticated: one-click unsubscribe links and signed provider receipts.
api_router.include_router(messaging_public.public)
api_router.include_router(messaging_public.webhooks)
api_router.include_router(campaigns.router)
api_router.include_router(order_sources.router)
api_router.include_router(developers.router)
# Before integrations.router: /integrations/conflicts must not read as an id.
api_router.include_router(integrations_sync.router)
api_router.include_router(integrations.router)
# Unauthenticated: provider OAuth callbacks and signed webhooks. Each resolves
# a connection by an unguessable token and verifies the provider's signature.
api_router.include_router(integration_webhooks.callbacks)
api_router.include_router(whatsapp_signup.router)
api_router.include_router(integration_webhooks.webhooks)
api_router.include_router(external_risk.router)
api_router.include_router(network.router)
api_router.include_router(automation.router)
api_router.include_router(tenants.router)
api_router.include_router(products.router)
api_router.include_router(procurement.router)
api_router.include_router(forecasting.router)
api_router.include_router(crm.router)
api_router.include_router(customers.router)
api_router.include_router(orders.router)
# Drafts read from Messenger and WhatsApp messages; confirmed into orders.
api_router.include_router(chat_orders.router)
api_router.include_router(imports.router)
api_router.include_router(sync.router)
# Authenticated by the first message, not a header: browsers cannot set one
# on a socket, and a token in the URL would land in access logs.
api_router.include_router(realtime.router)
api_router.include_router(consignments.router)
api_router.include_router(money.router)
api_router.include_router(payouts.router)
api_router.include_router(reconciliation.router)
api_router.include_router(providers.router)
api_router.include_router(couriers.router)
# Unauthenticated by necessity: a provider callback carries no session. The
# Steadfast route stores what it receives and processes nothing, because no
# verified signature contract exists (STEADFAST_WEBHOOK_CONTRACT_REQUIRED).
api_router.include_router(courier_webhooks.router)
# Unauthenticated: voice provider callbacks, stored, then verified by the
# transport's signature check before anything is applied (V4 WP3.2).
# Launch run 19: Twilio's TwiML, key-press and status webhooks (signed by
# X-Twilio-Signature). Before the generic route, which has one path segment.
api_router.include_router(voice_twilio.router)
# Launch run 19: AwajDigital's survey webhook (no signature: a hint to fetch
# the result with our own token; a secret path token keeps strangers out).
api_router.include_router(voice_awaj.router)
api_router.include_router(voice_webhooks.router)
# V4 WP3.3: the shop's confirmation-call intro (settings.manage).
api_router.include_router(voice.router)
api_router.include_router(billing.router)
# V4 WP7.4: shop referral code + 30-day credit after the first TrxID payment.
api_router.include_router(referrals.router)
api_router.include_router(analytics.router)
api_router.include_router(rto.router)
api_router.include_router(insights.router)
api_router.include_router(team.router)
api_router.include_router(account.account_router)
api_router.include_router(account.export_router)
# Platform administration. Authenticated by X-Admin-Token, never by a
# seller session, and excluded from the public schema.
api_router.include_router(admin.router)

__all__ = ["api_router"]
