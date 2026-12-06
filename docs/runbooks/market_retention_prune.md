# Runbook: `market_retention_prune` (V5 WP-M2.3, WP-M5.1, WP-M7.1 follow-up D1)

Daily at 04:45 Dhaka (`cron(hour=22, minute=45)` UTC in `app/worker/main.py`);
code in `app/market/retention.py`. Retention approved by the operator on
2026-12-06 with the safeguards below. Every period is a setting:

| Table | Deleted after | Setting (default) | Never deleted |
|---|---|---|---|
| `outbox_events` | `DONE`, processed that long ago | `MARKET_RETENTION_OUTBOX_DAYS` (30) | `PENDING` (incl. retrying), `PROCESSING`, `FAILED`, `DEAD`; `DONE` rows of `integration.issue_opened` |
| `market_link_clicks` | clicked that long ago | `MARKET_RETENTION_CLICK_DAYS` (35, ≥ 31) | a click an attribution needs and does not hold yet |
| `discovery_item_daily` | days that old, after adding them into `discovery_item_monthly` | `MARKET_RETENTION_COUNTER_DAYS` (180, ≥ 91) | — (daily + monthly = the same totals) |
| `notifications` | created that long ago | `MARKET_RETENTION_NOTIFICATION_DAYS` (90) | smart alerts (`subject_key` set) |
| `discovery_samples` | served that long ago | `DISCOVERY_SAMPLE_RETENTION_DAYS` (45) | — |
| `discovery_interactions` | that old | `MARKET_RETENTION_INTERACTION_DAYS` (180) | — |

**Never deleted, by any job:** commissions, commission transitions and
adjustments, journal entries and lines, statements, attributions and claims,
disputes and their events, reviews, fee invoices (`PROTECTED_TABLES`, test
`test_market_retention.py`).

Safeguards in the code:
- **Batches and budget:** at most `MARKET_RETENTION_BATCH_ROWS` (≤ 5,000) ids
  per statement, each batch in its own short system session; the run stops
  between batches after `MARKET_RETENTION_TIME_BUDGET_SECONDS` (600) or once
  its own memory growth passes `DISCOVERY_JOB_MAX_RSS_MB` (or the worker passes
  440 MB) and reports `stopped_early`. The next night
  continues where it stopped.
- **Dry run:** `MARKET_RETENTION_DRY_RUN=true` (the default) counts what is due
  and logs it, deleting nothing.
- **Clicks:** a LANDING / REF_LINK attribution copies its click into
  `evidence.click` (`id`, `at`, `ip_hash`, `ua_family`, `is_bot`) when it is
  made. Before deleting, the job keeps any click that an attribution names
  without those fields, and, for attributions made before this change (no
  `click` key), the link's clicks in the 30 days before the order. It then
  raises each day's human-click counters (`LISTING` `all`/`other`, `CREATOR`
  `all`) to the row count if a lost event left them lower. The contract's
  click totals and the "first click" notice read
  `market_tracking_links.clicks_total` / `clicks_human` (migration `a57001`),
  not the rows.
- **Counters:** the rows past the period are added into one
  `discovery_item_monthly` row per (month, entity, surface) and deleted in the
  same transaction. Lifetime totals (`retention.counter_totals`), creator
  levels and the public storefront numbers do not change (test). Every reader
  of the daily counters looks back 90 days at most.
- **Outbox dedupe check (2026-12-06):** every producer that passes a
  `dedupe_key` was read. Only `integration.issue_opened` looks its row up again
  after 30 days (a seller can retry a problem months later), so its `DONE` rows
  are kept. The others repeat a key only within hours or days, or are guarded by
  their own row (draft `notified_at`, import status, payment state, transition
  business keys). `market.order_outcome` is re-announced only if a status
  repeats after 30 days, and the commission machine is state-driven with unique
  transition keys, so a repeat changes nothing. The full list is in the ledger.
- **Notifications:** smart alerts are kept because their lifecycle counts
  earlier rows (`raise_once`, the `#n` dedupe sequence, open-alert reminders).

## First production run
1. Deploy with `MARKET_RETENTION_DRY_RUN=true` (default). After 04:45 read the
   worker log line `market retention prune` (`mode` `DRY_RUN`): rows due per
   table, `clicks_kept`, `click_counter_top_ups`, `stopped_early`.
2. If the counts look right, set `MARKET_RETENTION_DRY_RUN=false` on the
   worker and restart it. A first real run with a large backlog may stop on the
   time budget; it finishes over the next nights.

## Detection
- Worker log `market retention prune` once a day, with `mode`, the counts and
  `stopped`. Missing for two days: the cron did not run (check the worker).
- `stopped_early=1` several nights in a row: the backlog is larger than the
  budget (raise `MARKET_RETENTION_TIME_BUDGET_SECONDS` up to 900) or the
  database is slow.
- `clicks_kept` growing: attributions made before the change hold clicks;
  they stop growing once those links' windows pass.

## Containment
- Something deleted looks wrong: set `MARKET_RETENTION_DRY_RUN=true` and restart
  the worker (kill switch list), then investigate.
- Run by hand in a worker shell (honours the dry-run setting; pass
  `dry_run=False` to delete):
  `python -c "import asyncio; from app.market.jobs import market_retention_prune as j; print(asyncio.run(j(None, dry_run=True)))"`.

## Flag
None (a setting: `MARKET_RETENTION_DRY_RUN`). Turning `market_public_enabled`
off stops new clicks.

## Recovery
Deleted rows are gone by design: processed outbox rows, clicks whose evidence
the attributions hold, daily counters whose totals are in the monthly rows,
old notifications. A database restore (`DATABASE_RESTORE.md`) is the only way
back.

## Verification
After a real run (PostgreSQL):
```sql
SELECT count(*) FROM outbox_events WHERE status = 'DONE' AND processed_at < now() - interval '30 days' AND topic <> 'integration.issue_opened';
SELECT count(*) FROM market_link_clicks WHERE clicked_at < now() - interval '35 days';  -- only kept clicks
SELECT count(*) FROM discovery_item_daily WHERE day < current_date - 180;               -- 0
SELECT count(*) FROM notifications WHERE created_at < now() - interval '90 days' AND subject_key = '';  -- 0
SELECT count(*) FROM outbox_events WHERE status IN ('PENDING','PROCESSING','FAILED','DEAD');  -- unchanged by the job
```
