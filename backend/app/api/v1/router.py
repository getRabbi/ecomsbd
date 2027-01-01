"""The /v1 router.

Modules for risk, money, analytics, exports and admin are registered here as
they ship, in the phase that owns them (master spec section 139). They are
deliberately absent rather than stubbed: an endpoint that exists and returns
nothing is indistinguishable, from the client's side, from one that works and
has no data.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import CREATOR_ONLY, MARKET_KINDS, SELLER_ONLY, commit_before_answering
from app.api.v1 import (
    access_requests_admin,
    account,
    admin,
    analytics,
    app_bootstrap,
    auth,
    automation,
    autopilot,
    billing,
    billing_online,
    campaigns,
    channel_profile,
    chat_orders,
    confirmations,
    confirmations_public,
    consignments,
    courier_webhooks,
    couriers,
    creators,
    crm,
    customers,
    delivery_rules,
    desk_admin,
    developers,
    devices,
    discovery,
    discovery_seller,
    documents,
    early_access_admin,
    explore,
    external_risk,
    feedback,
    forecasting,
    hire_ai,
    hire_campaigns,
    hire_signals,
    hires,
    imports,
    insights,
    intake,
    integration_webhooks,
    integrations,
    integrations_sync,
    market,
    market_admin,
    market_analytics,
    market_deals,
    market_earnings,
    market_money,
    market_overview,
    market_public,
    market_today,
    market_trust,
    messaging,
    messaging_public,
    metrics_admin,
    money,
    network,
    network_access,
    online_admin,
    order_sources,
    orders,
    overlays,
    payment_rail_webhooks,
    payouts,
    payouts_admin,
    people_admin,
    plans_admin,
    pricing,
    procurement,
    products,
    promotions,
    providers,
    realtime,
    reconciliation,
    referrals,
    rto,
    seller_home,
    seller_orders,
    seller_payments,
    shop_switches,
    site_account,
    site_public,
    sms_settings,
    social,
    social_accounts,
    social_tiktok,
    sync,
    team,
    tenants,
    voice,
    voice_awaj,
    voice_twilio,
    voice_webhooks,
    whatsapp_signup,
    workstation,
)

api_router = APIRouter(dependencies=[Depends(commit_before_answering, scope="function")])
# V5 (ADR 0006): routers mounted with ``SELLER_ONLY`` refuse a creator or
# platform workspace with 403 MARKET_WRONG_WORKSPACE. Unmounted ones serve
# every kind (sign-in, the workspace itself, team, account, feedback) or take
# no session at all (public links, provider webhooks, admin token).
api_router.include_router(auth.router)
api_router.include_router(delivery_rules.router, dependencies=SELLER_ONLY)
api_router.include_router(sms_settings.router, dependencies=SELLER_ONLY)
# Launch run 19: the shop's own opt-in switches (Settings -> Features).
api_router.include_router(shop_switches.router, dependencies=SELLER_ONLY)
# Launch run 19: "Feedback pathan" (any member of the shop).
api_router.include_router(feedback.router)
api_router.include_router(autopilot.router, dependencies=SELLER_ONLY)
api_router.include_router(devices.router, dependencies=SELLER_ONLY)
api_router.include_router(intake.router, dependencies=SELLER_ONLY)
api_router.include_router(confirmations.router, dependencies=SELLER_ONLY)
api_router.include_router(confirmations.queue_router, dependencies=SELLER_ONLY)
# Unauthenticated: the customer's SMS confirm link (GET reads only).
api_router.include_router(confirmations_public.router)
api_router.include_router(documents.router, dependencies=SELLER_ONLY)
api_router.include_router(messaging.router, dependencies=SELLER_ONLY)
# Unauthenticated: one-click unsubscribe links and signed provider receipts.
api_router.include_router(messaging_public.public)
api_router.include_router(messaging_public.webhooks)
api_router.include_router(campaigns.router, dependencies=SELLER_ONLY)
api_router.include_router(order_sources.router, dependencies=SELLER_ONLY)
api_router.include_router(developers.router, dependencies=SELLER_ONLY)
# Before integrations.router: /integrations/conflicts must not read as an id.
api_router.include_router(integrations_sync.router, dependencies=SELLER_ONLY)
api_router.include_router(integrations.router, dependencies=SELLER_ONLY)
# Unauthenticated: provider OAuth callbacks and signed webhooks. Each resolves
# a connection by an unguessable token and verifies the provider's signature.
api_router.include_router(integration_webhooks.callbacks)
api_router.include_router(whatsapp_signup.router, dependencies=SELLER_ONLY)
api_router.include_router(integration_webhooks.webhooks)
api_router.include_router(external_risk.router, dependencies=SELLER_ONLY)
api_router.include_router(network.router, dependencies=SELLER_ONLY)
api_router.include_router(automation.router, dependencies=SELLER_ONLY)
api_router.include_router(tenants.router)
# Speed run 2: the shell's first reads and a page's GETs in one call each.
api_router.include_router(app_bootstrap.router)
api_router.include_router(products.router, dependencies=SELLER_ONLY)
api_router.include_router(procurement.router, dependencies=SELLER_ONLY)
api_router.include_router(forecasting.router, dependencies=SELLER_ONLY)
api_router.include_router(crm.router, dependencies=SELLER_ONLY)
api_router.include_router(customers.router, dependencies=SELLER_ONLY)
api_router.include_router(orders.router, dependencies=SELLER_ONLY)
# Drafts read from Messenger and WhatsApp messages; confirmed into orders.
api_router.include_router(chat_orders.router, dependencies=SELLER_ONLY)
api_router.include_router(imports.router, dependencies=SELLER_ONLY)
api_router.include_router(sync.router, dependencies=SELLER_ONLY)
# Authenticated by the first message, not a header: browsers cannot set one
# on a socket, and a token in the URL would land in access logs.
api_router.include_router(realtime.router)
api_router.include_router(consignments.router, dependencies=SELLER_ONLY)
api_router.include_router(money.router, dependencies=SELLER_ONLY)
api_router.include_router(payouts.router, dependencies=SELLER_ONLY)
api_router.include_router(reconciliation.router, dependencies=SELLER_ONLY)
api_router.include_router(providers.router, dependencies=SELLER_ONLY)
api_router.include_router(couriers.router, dependencies=SELLER_ONLY)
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
api_router.include_router(voice.router, dependencies=SELLER_ONLY)
# Unauthenticated: EPS sends the buyer's browser back here. It changes nothing.
api_router.include_router(billing_online.return_router)
api_router.include_router(billing_online.router, dependencies=SELLER_ONLY)
api_router.include_router(billing.router, dependencies=SELLER_ONLY)
# WP "Two personas" follow-up: a Creator Studio reads its entitlements too.
api_router.include_router(billing.entitlements_router, dependencies=MARKET_KINDS)
# V4 WP7.4: shop referral code + 30-day credit after the first TrxID payment.
api_router.include_router(referrals.router, dependencies=SELLER_ONLY)
api_router.include_router(analytics.router, dependencies=SELLER_ONLY)
api_router.include_router(analytics.notifications_router, dependencies=MARKET_KINDS)
api_router.include_router(rto.router, dependencies=SELLER_ONLY)
api_router.include_router(insights.router, dependencies=SELLER_ONLY)
api_router.include_router(team.router)
api_router.include_router(account.account_router)
api_router.include_router(account.export_router)
# V5 Creator Marketplace (Phase M1). ``POST /creators`` serves any session;
# the seller and creator sides each take their own kind; listings, categories
# and content kits serve both. The public network takes no session at all.
api_router.include_router(creators.router)
api_router.include_router(market.seller_router, dependencies=SELLER_ONLY)
api_router.include_router(market.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(market.shared_router, dependencies=MARKET_KINDS)
# Phase M2: contracts, applications, invites, deal chat, links, samples.
api_router.include_router(market_deals.seller_router, dependencies=SELLER_ONLY)
api_router.include_router(market_deals.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(market_deals.shared_router, dependencies=MARKET_KINDS)
# Phase M3: attributions, claims, commissions and earnings.
api_router.include_router(market_earnings.seller_router, dependencies=SELLER_ONLY)
api_router.include_router(market_earnings.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(market_earnings.shared_router, dependencies=MARKET_KINDS)
# Phase M4: statements, fee invoices, wallet, payouts, disputes; the rail webhook.
api_router.include_router(market_money.seller_router, dependencies=SELLER_ONLY)
api_router.include_router(market_overview.seller_router, dependencies=SELLER_ONLY)
api_router.include_router(market_overview.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(market_analytics.router, dependencies=SELLER_ONLY)
api_router.include_router(seller_home.router, dependencies=SELLER_ONLY)
api_router.include_router(seller_orders.router, dependencies=SELLER_ONLY)
api_router.include_router(seller_payments.router, dependencies=SELLER_ONLY)
api_router.include_router(workstation.router, dependencies=SELLER_ONLY)
api_router.include_router(market_money.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(market_money.shared_router, dependencies=MARKET_KINDS)
# Phase M6: reviews, levels, badges, the leaderboard.
api_router.include_router(market_trust.seller_router, dependencies=SELLER_ONLY)
api_router.include_router(market_trust.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(market_trust.shared_router, dependencies=MARKET_KINDS)
# Phase M5: discovery feeds, search, similar, events, save/hide/follow; the
# seller's recommended creators; anonymous public counters.
api_router.include_router(discovery.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(discovery.creator_market_router, dependencies=CREATOR_ONLY)
api_router.include_router(discovery.seller_router, dependencies=SELLER_ONLY)
# Analytics M3-M8: the seller feed (creators matched to what a shop sells).
api_router.include_router(discovery_seller.router, dependencies=SELLER_ONLY)
api_router.include_router(discovery.public_router)
api_router.include_router(payment_rail_webhooks.router)
api_router.include_router(market_public.router)
# WP-S2: the public site's config and first-party funnel beacon (no session).
api_router.include_router(site_public.router)
# WP-S4/S5: sign-up intent, early access and the workspace mode (signed in).
api_router.include_router(site_account.router)
# Platform administration. Authenticated by X-Admin-Token, never by a
# seller session, and excluded from the public schema.
api_router.include_router(admin.router)
# Staff panel: its first page, answers on cases, blocking.
api_router.include_router(desk_admin.router)
api_router.include_router(market_admin.router)
# Who may enter the staff panel (SUPERADMIN).
api_router.include_router(people_admin.router)
# Pilot prep: the early-access queue and test workspaces (X-Admin-Token).
api_router.include_router(early_access_admin.router)
# WP "Two personas": network access for shops and creators, and support's queue.
api_router.include_router(network_access.router, dependencies=MARKET_KINDS)
# Marketplace V2: Today cards, the picks of the day and what sold.
api_router.include_router(market_today.router, dependencies=MARKET_KINDS)
api_router.include_router(access_requests_admin.router)
# Fees P2: the public fee quote and the operator's Pricing Book.
api_router.include_router(pricing.router)
api_router.include_router(pricing.admin_router)
# Plans (PLANS_PROMPT.md Q2): subscriptions, the trial, the CEO numbers.
api_router.include_router(plans_admin.admin_router)
api_router.include_router(online_admin.router)
api_router.include_router(payouts_admin.router)
api_router.include_router(promotions.router, dependencies=SELLER_ONLY)
api_router.include_router(promotions.admin_router)
# V6 (spec §6.4).
api_router.include_router(social.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(social_accounts.router, dependencies=CREATOR_ONLY)
api_router.include_router(social_tiktok.router, dependencies=CREATOR_ONLY)
api_router.include_router(social.admin_router)
api_router.include_router(channel_profile.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(channel_profile.public_router)
api_router.include_router(explore.router, dependencies=SELLER_ONLY)
api_router.include_router(explore.boards_router, dependencies=MARKET_KINDS)
api_router.include_router(hire_campaigns.seller_router, dependencies=SELLER_ONLY)
api_router.include_router(hire_campaigns.seller_bids, dependencies=SELLER_ONLY)
api_router.include_router(hire_campaigns.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(hire_campaigns.admin_router)
api_router.include_router(hires.seller_router, dependencies=SELLER_ONLY)
api_router.include_router(hire_ai.seller_router, dependencies=SELLER_ONLY)
api_router.include_router(hire_ai.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(hires.creator_router, dependencies=CREATOR_ONLY)
api_router.include_router(hires.shared_router, dependencies=MARKET_KINDS)
api_router.include_router(hire_signals.router, dependencies=MARKET_KINDS)
api_router.include_router(overlays.router, dependencies=MARKET_KINDS)
api_router.include_router(metrics_admin.admin_router)
api_router.include_router(metrics_admin.disputes_router)
api_router.include_router(
    channel_profile.public_parts, prefix="/public/market/creators", include_in_schema=False
)
api_router.include_router(social.oauth_router)
api_router.include_router(discovery.admin_router)

__all__ = ["api_router"]
