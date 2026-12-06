# Runbook: upgrading the database to Supabase Pro (written only; not done)

Operator decision 2026-12-06 (WP-M7.1 follow-up D2): **no paid database now.**
This is the procedure for when it is needed. Nothing here has been run.

## When
Any of these, whichever comes first:
- the size guard's `DB_SIZE_HARD_LIMIT_NEAR` alert (450 MB less than 90 days
  away at the measured growth) and retention cannot buy the time;
- `DB_SIZE_ABOVE_SOFT` (350 MB);
- the pilot's daily active creators head past what the projection says the
  free database carries (ledger table: with retention, about 300 daily creators
  reach 450 MB in ~73 days from today's 28 MB);
- the session pooler's 15-client cap blocks deploys or jobs.

Above 500 MB Supabase Free turns the database **read-only**: orders, sign-ins
and the outbox stop. Upgrade well before.

## Before
1. Check the current Pro price, included disk and compute on
   supabase.com/pricing and the organisation's billing page (do not rely on a
   number written here). At writing, Pro is a monthly per-organisation plan with
   several GB of disk included and usage-based extra disk; confirm.
2. Owner approval of the monthly cost (billing card on the Supabase
   organisation).
3. A fresh backup: `DATABASE_RESTORE.md` (a `pg_dump` of `public`), kept off
   the laptop's repo folder.
4. Note the current pooler connection settings in the Northflank secret group
   (`DATABASE_URL`, `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`,
   `WORKER_DATABASE_POOL_SIZE`).

## Upgrade (Supabase dashboard, about 5 minutes)
1. Organisation → Billing → change plan to **Pro**. The project stays in
   place: same host, same `DATABASE_URL`, no data move.
2. Project → Settings → Compute: keep the included size unless measured load
   needs more (each step up costs more).
3. Project → Settings → Database: check the disk size and that auto-scaling of
   disk is on (Pro grows disk with usage instead of turning read-only).
4. Check the pooler limits for the new compute size (Settings → Database →
   connection pooling). If the session pooler allows more clients, the pool
   settings above may grow; change them one at a time, restart api then worker.

## After
1. `GET https://api.ecomsbd.com/health/ready` → 200; worker log clean for 10 min.
2. Raise the size guard to the new plan: `DISCOVERY_DB_SOFT_LIMIT_MB` and
   `DISCOVERY_DB_HARD_LIMIT_MB` (code caps them at 500 today: raising them
   needs a small code change to the `le=500` bounds in `app/core/config.py`
   and the §1.7 table; do that change in a PR first).
3. Rerun the projection with the new limit and the measured size; record the
   date, plan and cost in the ledger.
4. Keep retention on: Pro disk is billed by size.

## Rollback
Downgrading to Free is possible only while the database is under the Free
limit; otherwise stay on Pro. Nothing in the application changes with the plan.
