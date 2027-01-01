"""ARQ worker entry point.

Run with::

    arq app.worker.main.WorkerSettings

Master spec section 42 lists the full job schedule. Phase A registers the one
job whose machinery is real — the outbox dispatcher — and the cron entries for
later jobs arrive with the features that need them, so the schedule always
reflects what actually runs.
"""

from __future__ import annotations

from typing import Any, ClassVar

from arq import cron
from arq.connections import RedisSettings

import app.admin.jobs  # registers the staff alert handler
import app.billing.jobs  # registers the billing outbox handlers
import app.confirmations.jobs  # registers the confirmation outbox handlers
import app.discovery.jobs  # registers the discovery embed handler (V5 M5)
import app.feedback.jobs  # registers the feedback outbox handler (launch run 19)
import app.hires.jobs  # registers the hire outbox handlers (V6)
import app.market.jobs  # registers the market outbox handlers (V5)
import app.promotions.jobs  # registers the promotion notice handler
import app.voice.jobs  # noqa: F401  (registers the voice outbox handlers)
from app import __version__
from app.analytics.network import build_network_benchmarks
from app.auth.link_signals import link_signals_prune
from app.auth.supabase import legacy_keep_awake
from app.automation.jobs import dispatch_automation, scan_segment_entries
from app.billing.online_payments import online_payments_reconcile
from app.billing.plans import plans_hourly
from app.chat_orders.jobs import chat_order_housekeeping, process_chat_messages
from app.commissions.hold import market_hold_estimator
from app.commissions.integrity import market_integrity_scan
from app.commissions.service import commissions_release
from app.confirmations.jobs import dispatch_confirmation_calls, follow_up_confirmations
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.couriers.jobs import (
    poll_courier_statuses,
    recover_unknown_bookings,
    refresh_courier_credentials,
    sync_courier_payments,
    sync_courier_returns,
)
from app.couriers.live_verification import record_courier_live_verifications
from app.creator_profiles.growth import creator_growth_nightly
from app.creator_profiles.jobs import portfolio_sync, social_sync
from app.credits.jobs import ad_bonus_monthly
from app.db.session import dispose_engine, get_engine
from app.db.tenancy import install_tenancy_guards
from app.discovery.budget import market_db_size_guard
from app.discovery.hire.prices import price_benchmarks
from app.discovery.hire.viewmodels import creator_metric_models
from app.discovery.index import discovery_neighbors_nightly
from app.discovery.jobs import discovery_embed
from app.discovery.notify import discovery_new_matches, market_digest
from app.discovery.rollup import discovery_rollup
from app.discovery.stats import discovery_stats_nightly
from app.discovery.train import discovery_eval, discovery_train
from app.disputes.service import market_disputes_sla
from app.forecasting.jobs import snapshot_demand_forecasts
from app.hires.digest import campaign_digest
from app.hires.jobs import hires_settle, hires_sla
from app.imports.jobs import commit_import_job, sweep_stuck_imports
from app.intake.jobs import scan_device_health
from app.integrations.jobs import (
    process_integration_events,
    run_integration_syncs,
    schedule_integrations,
    sync_inventories,
)
from app.market.jobs import market_projection_sync, market_retention_prune
from app.market.sponsorships import market_sponsorships_due
from app.market.today import market_today_cleanup
from app.market.video import market_video_cleanup
from app.market_ledger.escrow import market_ledger_recon
from app.market_ledger.fees import market_fee_invoices_monthly
from app.market_ledger.payout_desk import market_payout_watch
from app.market_ledger.service import market_ledger_invariants
from app.market_ledger.statements import market_statements_daily, market_statements_weekly
from app.market_ledger.withdraw_again import market_withdraw_again
from app.messaging.campaign_jobs import run_campaigns
from app.messaging.jobs import dispatch_messages
from app.metrics.jobs import metrics_integrity, metrics_retention, metrics_snapshot
from app.metrics.tracking import tiktok_track
from app.notifications.jobs import scan_alerts, send_weekly_summaries
from app.pricing.jobs import pricing_activate, send_pricing_notices
from app.promotions.jobs import promotions_hourly
from app.public_api.webhooks import dispatch_webhooks
from app.reviews.notify import reviews_due
from app.risk_providers.service import prune_external_risk_lookups
from app.site.workers_budget import workers_budget_check
from app.social.connections import social_token_refresh
from app.worker.jobs import dispatch_outbox
from app.worker.maintenance import (
    dispatch_notifications,
    expire_exports,
    expire_subscriptions,
    reconcile_billing,
    run_account_deletions,
)

log = get_logger("app.worker.main")

__all__ = ["WorkerSettings"]


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_output=settings.log_json)

    import app.models  # noqa: F401  (registers every mapper)

    install_tenancy_guards()
    # The process-wide engine is built here, first, so it takes the worker's
    # smaller pool; every job session in this process shares it.
    get_engine(
        settings.model_copy(update={"database_pool_size": settings.worker_database_pool_size})
    )
    if settings.push_transport == "fcm":
        from app.notifications.transport import FcmPushTransport

        ctx["push_transport"] = FcmPushTransport(settings)
    log.info("ecomsbd worker started", extra={"version": __version__})


async def shutdown(ctx: dict[str, Any]) -> None:
    from app.common.cache import close_cache

    await close_cache()
    await dispose_engine()
    log.info("ecomsbd worker stopped")


def _redis_settings() -> RedisSettings:
    settings = get_settings()
    if not settings.redis_url:
        raise RuntimeError(
            "REDIS_URL is required to run the worker. The in-process cache "
            "fallback exists for the API in local development only; a worker "
            "without Redis would silently process nothing."
        )
    return RedisSettings.from_dsn(settings.redis_url)


#: The daily smart-alert scan over every shop (launch run 13 D2 follow-up).
SCAN_ALERTS_TIMEOUT_S = 1800

#: The nightly projection rebuild walks every live deal and creator page one by one, a few
#: seconds each with the database an ocean away: near the 120 s default with 32 rows.
PROJECTION_SYNC_TIMEOUT_S = 1200


class WorkerSettings:
    """ARQ configuration."""

    functions: ClassVar[list[Any]] = [
        dispatch_messages,
        run_campaigns,
        dispatch_webhooks,
        build_network_benchmarks,
        dispatch_automation,
        scan_segment_entries,
        process_integration_events,
        run_integration_syncs,
        schedule_integrations,
        sync_inventories,
        process_chat_messages,
        chat_order_housekeeping,
        scan_device_health,
        dispatch_outbox,
        snapshot_demand_forecasts,
        prune_external_risk_lookups,
        scan_alerts,
        send_weekly_summaries,
        reconcile_billing,
        expire_subscriptions,
        dispatch_notifications,
        expire_exports,
        run_account_deletions,
        poll_courier_statuses,
        recover_unknown_bookings,
        sync_courier_returns,
        sync_courier_payments,
        refresh_courier_credentials,
        record_courier_live_verifications,
        # Imports large enough to outlast a request are committed here. The
        # job is enqueued by the request that marked the batch COMMITTING.
        commit_import_job,
        sweep_stuck_imports,
    ]

    cron_jobs: ClassVar[list[Any]] = [
        cron(dispatch_messages, second={5, 35}),
        # Campaigns: start scheduled sends, enrol flows and queue one minute's
        # worth of recipients; the dispatcher above does the sending (V3.3).
        cron(run_campaigns, second={20}),
        cron(dispatch_webhooks, second={10, 40}),
        cron(build_network_benchmarks, day=8, hour=3, minute=45, run_at_startup=True),
        # Workflow runs: new, retrying, woken by an event or at the end of a
        # delay. Waits are rows, so this one cron serves every workflow (V3.4).
        cron(dispatch_automation, second={12, 42}),
        # Customers who became inactive since yesterday (the one time-based
        # workflow trigger). 04:10 Dhaka.
        cron(scan_segment_entries, hour={22}, minute=10),
        # Integrations: queued webhook events every 15s, sync pages twice a
        # minute within a time budget, catch-up syncs and health every 5 min.
        cron(process_integration_events, second={3, 18, 33, 48}),
        # Chat-to-order: received Messenger/WhatsApp messages into drafts
        # every 15s; expiry and raw-message retention hourly.
        cron(process_chat_messages, second={8, 23, 38, 53}),
        cron(chat_order_housekeeping, minute={41}),
        # V4 WP1.3: linked phones silent for a day need the seller's attention.
        cron(scan_device_health, minute={47}),
        # V4 WP2.3: retry / SMS link / seller after no answer; expired links.
        cron(follow_up_confirmations, minute=set(range(4, 60, 5))),
        # V4 WP3.2: due IVR confirmation calls; CALLING rows past 10 minutes.
        cron(dispatch_confirmation_calls, second={14, 44}),
        cron(run_integration_syncs, second={25, 55}),
        # Launch run 19: a courier's first real polled status opens Autopilot
        # for it (recorded once, in the database). Cheap: one query per courier.
        cron(record_courier_live_verifications, minute=set(range(7, 60, 10))),
        cron(schedule_integrations, minute=set(range(0, 60, 5))),
        # Two-way stock: compare mapped items every 5 minutes (V3.2).
        cron(sync_inventories, minute=set(range(2, 60, 5))),
        # Frequent, cheap and idempotent: the dispatcher claims work with
        # SKIP LOCKED, so overlapping runs contend for nothing.
        cron(dispatch_outbox, second={0, 15, 30, 45}, run_at_startup=True),
        # Smart alerts, twice a day: 09:30 Dhaka so they are waiting when the
        # seller opens the app, and 15:30 so a courier account that broke in
        # the morning is not left until tomorrow. ARQ crons fire on host local
        # time (the deployment sets TZ=UTC). Extra runs cannot duplicate
        # anything: each alert identity is raised once and then held by its
        # cooldown (app.notifications.rules).
        # Demand forecasts, once a day just before the morning alert scan (08:50
        # Dhaka), so a predicted stock-out is on the snapshot the alert reads.
        # Idempotent per shop and day (V3.6).
        cron(snapshot_demand_forecasts, hour={2}, minute=50),
        # External risk lookups past retention (V3.7). Idempotent.
        cron(prune_external_risk_lookups, hour={4}, minute=20),
        # One job walks every active shop (each in its own transaction); with
        # the worker's 120 s default it timed out every run in production
        # (52 shops, launch run 13), so no smart alert was ever written.
        cron(scan_alerts, hour={3, 9}, minute=30, timeout=SCAN_ALERTS_TIMEOUT_S),
        # Hourly, because the job decides for itself whether the *tenant's*
        # clock has reached Friday 18:00 (master spec section 42). ARQ crons
        # fire on host local time, and pinning the weekly summary to one UTC
        # hour would make it depend on how the container was deployed.
        cron(send_weekly_summaries, minute=5),
        # Billing (master spec section 90). Reconciliation first, expiry
        # second and an hour later: provider truth must have had its chance to
        # arrive before local expiry acts on a period that looks lapsed.
        cron(reconcile_billing, hour={2, 14}, minute=10),
        cron(expire_subscriptions, hour={3, 15}, minute=10),
        # EPS: a buyer who closed the tab still gets what they paid for.
        cron(online_payments_reconcile, second={40}, timeout=170),
        # Notification delivery. Every two minutes: a money alert that arrives
        # an hour late is worse than useless, and the job is idle when there is
        # nothing undelivered.
        cron(dispatch_notifications, minute=set(range(0, 60, 2))),
        # Housekeeping. Exports hold a copy of a shop's data behind a token, so
        # expiry runs often; deletions run once a day because the cooling-off
        # window is measured in days.
        cron(expire_exports, minute={0, 30}),
        cron(run_account_deletions, hour=4, minute=0),
        # Courier synchronisation (phase C). Steadfast documents no webhook, so
        # polling is the production path rather than a safety net — the
        # cadences below are what keeps a seller's parcel status true.
        #
        # Recovery runs most often and is the reason the whole set exists: every
        # minute an ambiguous booking stays unresolved is an order the seller
        # cannot book and a parcel that may or may not be moving. It is cheap
        # when idle, because the query finds nothing.
        cron(recover_unknown_bookings, minute=set(range(0, 60, 5))),
        # Status polling decides per parcel how often to ask (fresh, active,
        # stale), so running the sweep every ten minutes costs one query per
        # shop when nothing is due.
        cron(poll_courier_statuses, minute=set(range(0, 60, 10))),
        # Returns move on a human timescale at the courier's end.
        cron(sync_courier_returns, minute={7, 37}),
        # Payments settle daily at most. Hourly is generous and keeps the
        # Money screen close to the courier's own portal.
        cron(sync_courier_payments, minute={12}),
        # Credential health: slow on purpose. Its job is to notice a revoked
        # key before a seller hits it mid-booking, not to poll a working one.
        cron(refresh_courier_credentials, hour={5, 17}, minute=25),
        # A commit killed part-way leaves its batch in COMMITTING. This only
        # reports them: re-running is deliberate, because one that keeps dying
        # halfway is a bug to look at rather than a thing to retry forever.
        cron(sweep_stuck_imports, minute={23}),
        # V5 WP-M1.4: public market projections rebuilt from source, 02:15 Dhaka.
        cron(market_projection_sync, hour={20}, minute=15, timeout=PROJECTION_SYNC_TIMEOUT_S),
        # V5 WP-M2.3: /go clicks older than 90 days, 04:45 Dhaka (spec §8).
        cron(market_retention_prune, hour={22}, minute=45),
        # Listing videos uploaded and never confirmed for a day, 04:55 Dhaka.
        cron(market_video_cleanup, hour={22}, minute=55),
        # Marketplace V2: Today cards and photos two days after they ended, 05:05 Dhaka.
        cron(market_today_cleanup, hour={23}, minute=5),
        # V5 WP-M3.4: EARNED -> RELEASABLE once the hold is over (spec §8).
        cron(commissions_release, minute={2, 17, 32, 47}),
        # Kaplan-Meier hold per segment, Sunday 04:15 Dhaka.
        cron(market_hold_estimator, weekday="sat", hour={22}, minute=15),
        # Review scores and RETURN_ANOMALY on new EARNED commissions, hourly.
        cron(market_integrity_scan, minute={41}),
        # V5 WP-M4.2: DIRECT weekly statements, Friday 10:00 Dhaka (spec §8).
        cron(market_statements_weekly, weekday="fri", hour={4}, minute=0),
        # Overdue marking, 7-day auto-confirm, fee invoices past due: 10:30 Dhaka.
        cron(market_statements_daily, hour={4}, minute=30),
        # Last month's platform fee invoices: the 1st, 10:15 Dhaka.
        cron(market_fee_invoices_monthly, day={1}, hour={4}, minute=15),
        # V5 WP-M4.1: every entry balanced, no account below zero, 04:30 Dhaka.
        cron(market_ledger_invariants, hour={22}, minute=30),
        # V5 WP-M4.3: rail statement vs ledger (ESCROW only), 06:00 Dhaka.
        cron(market_ledger_recon, hour={0}, minute=0),
        # Withdrawals sent by hand: one that waits over a day, an account too low. Hourly.
        cron(market_payout_watch, minute={13}),
        # "You can withdraw again": 10:05, 14:05 and 18:05 Dhaka, once per paid withdrawal.
        cron(market_withdraw_again, hour={4, 8, 12}, minute=5),
        # V5 WP-M4.4: disputes past their 72 h response window go to mediation.
        cron(market_disputes_sla, minute={53}),
        # V5 WP-M6.4: sponsored offers past 14 days, posts past due, posts the
        # seller did not answer in 3 days (ESCROW money moves only).
        cron(market_sponsorships_due, minute={9, 24, 39, 54}),
        # V5 Phase M5 (spec §8). Discovery jobs stop between chunks at
        # DISCOVERY_JOB_MAX_RSS_MB or 15 minutes, so their timeouts sit above that.
        # Redis buffer -> daily counters, interactions, samples: every 5 minutes.
        cron(discovery_rollup, minute=set(range(1, 60, 5)), timeout=900),
        # Queued embeddings within the neuron budget: every 2 minutes.
        cron(discovery_embed, minute=set(range(0, 60, 2)), second={50}, timeout=600),
        # Newly live deals scored for creators (push / digest): every 10 minutes.
        cron(discovery_new_matches, minute=set(range(3, 60, 10)), timeout=600),
        # Posteriors, seller trust, Gini, feature records: 02:00 Dhaka.
        cron(discovery_stats_nightly, hour={20}, minute=0, timeout=1200),
        # k-means clusters, sketch and co-take neighbours: 02:30 Dhaka.
        cron(discovery_neighbors_nightly, hour={20}, minute=30, timeout=1200),
        # Stage B heads (SHADOW until promoted): 03:00 Dhaka.
        cron(discovery_train, hour={21}, minute=0, timeout=1200),
        # Daily metrics, promotion and rollback checks: 04:00 Dhaka.
        cron(discovery_eval, hour={22}, minute=0, timeout=1200),
        # pg_database_size against the soft / cut / hard limits: hourly.
        cron(market_db_size_guard, minute={17}, timeout=120),
        # STEP 4: the Workers Free plan budget, read-only, 09:25 BDT (after the UTC day).
        cron(workers_budget_check, hour={3}, minute={25}, timeout=120),
        # Supabase bridge: keeps the previous (Free plan) project from being paused: hourly.
        cron(legacy_keep_awake, minute={36}, timeout=60),
        # Creator digest and seller to-dos: 10:00 Dhaka.
        cron(market_digest, hour={4}, minute=0, timeout=1200),
        # V6: hire offers, payments, counters and drafts that run out: every 15 minutes.
        cron(hires_sla, minute={4, 19, 34, 49}, timeout=300),
        # V6: settle days, UGC hand-overs and +30-day rechecks: every 30 minutes.
        cron(hires_settle, minute={7, 37}, timeout=600),
        # V6: new campaigns for creators, bids waiting for sellers: 10:00 Dhaka, after V5's.
        cron(campaign_digest, hour={4}, minute=10, timeout=1200),
        # Requests for the reviews of finished deals and hires: 11:00 Dhaka.
        cron(reviews_due, hour={5}, minute=0, timeout=1200),
        # V6: refresh or expire creators' social connections: hourly.
        cron(social_token_refresh, minute={41}, timeout=300),
        # V6: recent items and stats of proven channels: 01:30 Dhaka.
        cron(portfolio_sync, hour={19}, minute=30, timeout=1200),
        # Connected accounts: followers, likes and the newest posts: hourly, off the night's run.
        cron(social_sync, minute={13}, timeout=1200),
        # V6: API readings of published posts (live checks run in hires_sla): every 30 minutes.
        cron(metrics_snapshot, minute={11, 41}, timeout=600),
        # TikTok: the numbers of followed videos, for the screens only: every 5 minutes.
        cron(tiktok_track, minute=set(range(2, 60, 5)), second=20, timeout=280),
        # V6: view-integrity rules on posts with new readings: hourly.
        cron(metrics_integrity, minute={26}, timeout=300),
        # V6: snapshot thinning (dense 30 days, weekly, settle + 90 days): 03:15 Dhaka.
        cron(metrics_retention, hour={21}, minute=15, timeout=600),
        # Fees P2: a scheduled Pricing Book version that has begun: every 5 minutes.
        cron(pricing_activate, minute=set(range(4, 60, 5)), timeout=120),
        # A price notice to every shop, 50 at a time on one connection. Two minutes apart, so
        # a run (at most the outbox time budget) is over before the next one starts.
        cron(send_pricing_notices, minute=set(range(1, 60, 2)), second=50, timeout=110),
        # Fees P4: ended offers, contracts whose offer ended, referral rewards: hourly.
        cron(promotions_hourly, minute={16}, timeout=600),
        # Plans: renewal reminders, trials and web plans that ended: hourly.
        cron(plans_hourly, minute={22}, timeout=600),
        # 00:10 Asia/Dhaka; acts on the first three days of a month.
        cron(ad_bonus_monthly, hour={18}, minute=10, timeout=600),
        # Fees D4: network and device hashes unseen for 90 days: 03:20 Dhaka.
        cron(link_signals_prune, hour={21}, minute=20, timeout=300),
        # V6 H5: view models per creator and platform, tiers, format factors: 02:15 Dhaka.
        cron(creator_metric_models, hour={20}, minute=15, timeout=900),
        # V6 H5: CPM benchmarks per platform, format, tier and niche: 02:45 Dhaka.
        cron(price_benchmarks, hour={20}, minute=45, timeout=600),
        # V6 H4: badges and this month's niche leaderboards: 03:45 Dhaka.
        cron(creator_growth_nightly, hour={21}, minute=45, timeout=900),
    ]

    on_startup = startup
    on_shutdown = shutdown
    job_timeout = 120
    keep_result = 3600

    # ARQ reads vars(WorkerSettings), so descriptors are not evaluated.
    # This module is the worker entrypoint; validate its configuration at import.
    redis_settings = _redis_settings()
    max_jobs = get_settings().worker_max_jobs
    queue_name = get_settings().worker_queue_name
