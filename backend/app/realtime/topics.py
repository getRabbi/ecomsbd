"""Which committed table changes tell signed-in clients to refetch what.

A realtime event names a *topic*, never a record's contents. Clients map a
topic to the screens that show it and ask the API again, so the API's
permissions, tenant scoping and shapes stay the only way data reaches a screen.

Every mapped table is listed exactly once, either under a topic or as silent.
``tests/test_realtime.py`` fails when a new table is in neither, so adding a
model forces a decision about whether a client should hear about it.
"""

from __future__ import annotations

from enum import StrEnum

__all__ = [
    "PRIMARY_TABLES",
    "SILENT_TABLES",
    "TABLE_TOPICS",
    "RealtimeTopic",
]


class RealtimeTopic(StrEnum):
    ORDERS = "orders"
    CUSTOMERS = "customers"
    PRODUCTS = "products"
    INVENTORY = "inventory"
    #: Courier accounts, consignments and their tracking.
    COURIERS = "couriers"
    #: COD receivables and the ledger behind every money figure.
    MONEY = "money"
    #: Courier payouts and their reconciliation.
    PAYOUTS = "payouts"
    EXPENSES = "expenses"
    NOTIFICATIONS = "notifications"
    #: Members, roles and invitations.
    TEAM = "team"
    #: The shop's own settings and plan.
    SHOP = "shop"
    #: V5 marketplace rows (listings, contracts, commissions...). A party-owned
    #: change reaches both the seller's and the creator's channel (ADR 0007).
    MARKET = "market"
    #: V6 hires, campaigns, bids, deliverables. Party-owned rows reach both
    #: the seller's and the creator's channel, as MARKET does.
    HIRE = "hire"


T = RealtimeTopic

TABLE_TOPICS: dict[str, RealtimeTopic] = {
    # orders
    "orders": T.ORDERS,
    "order_items": T.ORDERS,
    "external_orders": T.ORDERS,
    "chat_order_drafts": T.ORDERS,
    "order_confirmations": T.ORDERS,
    "confirmation_attempts": T.ORDERS,
    # V4 Autopilot decisions: the Home "Autopilot today" card counts them
    "autopilot_decisions": T.ORDERS,
    # customers
    "customers": T.CUSTOMERS,
    "customer_addresses": T.CUSTOMERS,
    "customer_activities": T.CUSTOMERS,
    "customer_followups": T.CUSTOMERS,
    "customer_tags": T.CUSTOMERS,
    "customer_tag_links": T.CUSTOMERS,
    # products
    "products": T.PRODUCTS,
    "product_variants": T.PRODUCTS,
    "suppliers": T.PRODUCTS,
    "supplier_items": T.PRODUCTS,
    # inventory
    "stock_movements": T.INVENTORY,
    "warehouses": T.INVENTORY,
    "warehouse_stock": T.INVENTORY,
    "purchase_orders": T.INVENTORY,
    "purchase_order_lines": T.INVENTORY,
    "goods_receipts": T.INVENTORY,
    "goods_receipt_lines": T.INVENTORY,
    "stock_transfers": T.INVENTORY,
    "stock_transfer_lines": T.INVENTORY,
    "supplier_payments": T.INVENTORY,
    "demand_forecasts": T.INVENTORY,
    # couriers
    "courier_accounts": T.COURIERS,
    "consignments": T.COURIERS,
    "consignment_items": T.COURIERS,
    "consignment_charges": T.COURIERS,
    "courier_events": T.COURIERS,
    "courier_return_requests": T.COURIERS,
    "courier_booking_attempts": T.COURIERS,
    # money
    "cod_receivables": T.MONEY,
    "financial_ledger_entries": T.MONEY,
    "profit_snapshots": T.MONEY,
    # payouts and reconciliation
    "payouts": T.PAYOUTS,
    "payout_lines": T.PAYOUTS,
    "payout_adjustments": T.PAYOUTS,
    "payout_source_files": T.PAYOUTS,
    "courier_provider_payments": T.PAYOUTS,
    "reconciliation_cases": T.PAYOUTS,
    "reconciliation_items": T.PAYOUTS,
    "reconciliation_case_events": T.PAYOUTS,
    # expenses
    "expenses": T.EXPENSES,
    "expense_allocations": T.EXPENSES,
    # notifications
    "notifications": T.NOTIFICATIONS,
    "notification_preferences": T.NOTIFICATIONS,
    # team
    "tenant_users": T.TEAM,
    "tenant_invitations": T.TEAM,
    # shop
    "tenants": T.SHOP,
    "subscriptions": T.SHOP,
    "network_preferences": T.SHOP,
    "shop_delivery_rules": T.SHOP,
    "shop_intake_settings": T.SHOP,
    # V4 manual TrxID payments: the Plans card lists the shop's submissions
    "billing_payment_submissions": T.SHOP,
    "online_payments": T.SHOP,
    "shop_balances": T.SHOP,
    "shop_balance_entries": T.SHOP,
    # V4 referrals: the Plans card shows the shop's code and its referrals
    "referral_codes": T.SHOP,
    "referrals": T.SHOP,
    # V5 marketplace (WP-M1.x): the seller's listings and settings, the
    # creator's profile, channels and follows
    "market_listings": T.MARKET,
    "market_listing_terms": T.MARKET,
    "seller_market_settings": T.MARKET,
    "creator_profiles": T.MARKET,
    "creator_channels": T.MARKET,
    "market_follows": T.MARKET,
    # V5 WP-M2.x: party rows publish to the seller's and the creator's
    # channels (ADR 0007).
    "market_contracts": T.MARKET,
    "market_applications": T.MARKET,
    "market_invites": T.MARKET,
    "market_threads": T.MARKET,
    "market_messages": T.MARKET,
    "market_tracking_links": T.MARKET,
    "market_promo_codes": T.MARKET,
    "market_contract_posts": T.MARKET,
    "market_sample_requests": T.MARKET,
    # V5 WP-M3.x: attributions, claims, commissions and their adjustments.
    "market_order_attributions": T.MARKET,
    "market_attribution_claims": T.MARKET,
    "market_commissions": T.MARKET,
    "market_commission_adjustments": T.MARKET,
    # V5 WP-M4.x: statements, fee invoices, wallet lines and rail operations,
    # disputes and their events.
    "market_statements": T.MARKET,
    "market_fee_invoices": T.MARKET,
    "market_journal_lines": T.MARKET,
    "market_rail_operations": T.MARKET,
    "market_disputes": T.MARKET,
    "market_dispute_events": T.MARKET,
    # V5 WP-M6.1: reviews (both parties), the creator's level history and
    # referrals (the referrer's).
    "market_reviews": T.MARKET,
    "creator_level_history": T.MARKET,
    "market_referrals": T.MARKET,
    # V5 WP-M6.4: sponsored deals (both parties).
    "market_sponsorships": T.MARKET,
    # Marketplace V2: the Today cards of one workspace.
    "market_today_cards": T.MARKET,
    # The creator's intro video.
    "creator_intro_videos": T.MARKET,
    # V6 (spec §6.3): social channels, hires, campaigns.
    "social_channels": T.HIRE,
    "social_connections": T.HIRE,
    "portfolio_items": T.HIRE,
    "rate_cards": T.HIRE,
    "rate_card_packages": T.HIRE,
    "media_kits": T.HIRE,
    "seller_shortlists": T.HIRE,
    "seller_shortlist_items": T.HIRE,
    "hire_campaigns": T.HIRE,
    "hire_campaign_items": T.HIRE,
    # Party rows: only the seller and the one creator are told (sealed bids, H2).
    "hire_campaign_bids": T.HIRE,
    "hire_campaign_counters": T.HIRE,
    "hire_campaign_invites": T.HIRE,
    "hires": T.HIRE,
    "hire_events": T.HIRE,
    "hire_milestones": T.HIRE,
    "hire_orders": T.HIRE,
    # V6 H3: what the creator hands in (both parties).
    "hire_deliverables": T.HIRE,
    "overlay_assets": T.HIRE,
    "hire_settlements": T.HIRE,
    # V6 H4: a swarm's slots (both parties).
    "swarm_slots": T.HIRE,
}

#: The table whose row *is* the topic's entity. A commit that changed exactly
#: one such row names it as ``entity_id``; child rows never do, so an order
#: with three lines is still one order.
PRIMARY_TABLES: dict[RealtimeTopic, str] = {
    T.ORDERS: "orders",
    T.CUSTOMERS: "customers",
    T.PRODUCTS: "products",
    T.COURIERS: "consignments",
    T.MONEY: "cod_receivables",
    T.PAYOUTS: "payouts",
    T.EXPENSES: "expenses",
    T.NOTIFICATIONS: "notifications",
}

#: Tables no client screen is refreshed for. Bookkeeping that changes on every
#: request (sessions, idempotency, usage counters), worker cursors and raw
#: provider traffic would otherwise refresh every open screen for nothing, and
#: auth and platform tables are never shop data at all.
SILENT_TABLES: frozenset[str] = frozenset(
    {
        # V5 system tables: public projections (no tenant) and handle redirects
        "market_public_listings",
        "market_public_creators",
        "market_public_sellers",
        "market_handle_redirects",
        # one row per /go click: far too frequent to refresh a screen for
        "market_link_clicks",
        # who reported a Today card or an intro video: only staff read it
        "market_today_reports",
        "creator_intro_reports",
        # V6 H3.3: API readings are written by the scheduler many times a day (the
        # deliverable row refreshes both sides); flags are support's queue (the
        # hire's UNDER_REVIEW event refreshes the hire)
        "metric_snapshots",
        "metric_flags",
        # TikTok growth readings: the portfolio row changes with each new number
        "video_readings",
        # V6 H5: nightly system rows (view models per creator, price benchmarks);
        # screens read them on load
        "creator_metric_models",
        "price_benchmarks",
        # every commission move also changes market_commissions (which refreshes);
        # hold segments are a system table
        "market_commission_transitions",
        "market_hold_segments",
        # V5 WP-M4.1: accounts are opened once; journal entries and recon runs
        # are system tables (the lines refresh the owner's screens)
        "market_accounts",
        "market_journal_entries",
        "market_recon_runs",
        # V5 Phase M5: discovery tables are system rows (counters, samples,
        # stats, embeddings, neighbours, clusters, models, experiments) or a
        # viewer's own events that change on every save/hide (the client that
        # acted updates itself)
        "discovery_item_daily",
        "discovery_item_monthly",
        "discovery_samples",
        "discovery_interactions",
        "discovery_entity_stats",
        "discovery_embeddings",
        "discovery_neighbors",
        "discovery_clusters",
        "discovery_models",
        "discovery_experiments",
        # auth, users and platform administration
        "users",
        "auth_identities",
        "auth_sessions",
        "auth_tokens",
        "refresh_tokens",
        "otp_challenges",
        "devices",
        "link_signals",
        "platform_admins",
        "pricing_versions",
        "promotions",
        "coupon_codes",
        "promotion_claims",
        "promotion_redemptions",
        "promotion_phones",
        "admin_repair_actions",
        "support_cases",
        "support_case_messages",
        "deletion_requests",
        "feature_flags",
        "provider_health",
        "network_benchmarks",
        "network_benchmark_cells",
        # infrastructure
        "audit_logs",
        "outbox_events",
        "idempotency_keys",
        "sync_mutations",
        "usage_counters",
        "export_jobs",
        # V4 funnel events: admin-only, no seller screen shows them
        "product_events",
        # Site WP-S4: a user's early-access requests; read on request, never pushed
        "early_access_requests",
        # V4 model-call accounting: admin/ops only, no seller screen
        "ai_usage",
        # V4 linked-device credentials: never shown in a seller list
        "device_ingest_keys",
        "device_pairing_codes",
        # V4 global device rules: admin-managed, devices poll them with an ETag
        "intake_rule_sets",
        # imports: committed rows arrive as orders, products or customers
        "imports",
        "import_rows",
        "import_mappings",
        # billing records behind the plan; the plan itself is `subscriptions`
        "billing_attempts",
        "billing_provider_customers",
        "billing_transactions",
        "billing_webhook_events",
        "subscription_events",
        "play_purchase_tokens",
        # courier transport bookkeeping
        "courier_raw_payloads",
        "courier_sync_cursors",
        "courier_webhook_deliveries",
        # notifications delivery attempts; the notification itself is mapped
        "notification_deliveries",
        # automation engine internals
        "automation_rules",
        "automation_workflow_versions",
        "automation_executions",
        "automation_step_runs",
        "automation_attempts",
        "automation_tasks",
        # chat capture; a confirmed draft becomes an order
        "chat_messages",
        "chat_identities",
        "chat_attention_items",
        # V4 SMS confirm-link tokens (hashed); the confirmation row is mapped
        "confirmation_links",
        # messaging and campaigns
        "messaging_channels",
        "messaging_templates",
        "messaging_conversations",
        "messaging_messages",
        "messaging_attempts",
        "messaging_consents",
        "messaging_campaigns",
        "messaging_campaign_recipients",
        # integrations and the public API
        "integration_connections",
        "integration_events",
        "integration_sync_runs",
        "integration_links",
        "integration_conflicts",
        "integration_order_states",
        "external_order_sources",
        "public_api_keys",
        "public_api_write_receipts",
        "outbound_webhook_endpoints",
        "outbound_webhook_deliveries",
        "outbound_webhook_attempts",
        # risk lookups are metered and audited reads, not shop data
        "external_risk_lookups",
        "risk_provider_connections",
        # V4 voice: provider traffic, metering and admin-managed audio; the
        # confirmation and its attempts (mapped above) are what screens show
        "voice_provider_connections",
        "voice_call_events",
        "voice_callback_deliveries",
        "voice_call_charges",
        "voice_credit_packs",
        # Fees P3: credits are read with the billing screen
        "sms_credit_packs",
        "promotion_ledger",
        "voice_daily_usage",
        "voice_intro_audio",
        # V4 WP7.1: the platform SMS gateway account (admin console only)
        "sms_provider_connections",
    }
)
