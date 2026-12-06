# Runbook: `market_db_size_guard` (V5 §1.7, WP-M7.1 follow-up D2)

Hourly at minute 17 (timeout 2 min). Measures the database size and stores the
state in Redis (`disc:db:state`, 3-hour TTL): **OK** below
`DISCOVERY_DB_SOFT_LIMIT_MB` (350), **SOFT** from it, **CUT** from 400 MB,
**HARD** from `DISCOVERY_DB_HARD_LIMIT_MB` (450). The rollup reads it: SOFT
keeps `w`, CUT halves it, HARD writes no sample rows at all.

D2 (operator decision 2026-12-06: no paid database now): the guard also keeps
one size reading per Dhaka day (`disc:db:sizes`, the last 30 days, 40-day
TTL) and fits the growth over the last 14 days (least squares; at least 3 days
of readings). It sends an **ops alert** (an ERROR log line, which reaches
Sentry), at most once a day each:
- `DB_SIZE_ABOVE_SOFT`: the database is at 350 MB or more;
- `DB_SIZE_HARD_LIMIT_NEAR`: at the measured growth, 450 MB is less than
  `DISCOVERY_DB_ALERT_HORIZON_DAYS` (90) days away.

Measured 2026-12-06 (read-only): **28 MB**; 24 MB on 2026-11-24 → about
0.33 MB/day before V5. Projection: `docs/build/PROGRESS_V5.md`, "Load and
budget results".

## Detection
- ERROR `ops alert: database size` with `alert`, `size_mb`, `state`,
  `growth_mb_per_day`, `days_to_hard`.
- Admin budgets endpoint (`/v1/admin/market/discovery/budgets`): `database.size_mb`,
  `state`, `growth_mb_per_day`, `days_to_hard`, `alert_horizon_days`.

## Containment
- Retention on: `MARKET_RETENTION_DRY_RUN=false` (see
  `market_retention_prune.md`); lower its periods within their limits.
- Lower `DISCOVERY_NEG_SAMPLE_RATE` to slow sample growth.
- The guard itself is the last line: at HARD training data stops growing.
- Plan the upgrade early: `SUPABASE_PRO_UPGRADE.md`. Above 500 MB Supabase Free
  turns the database read-only (every write fails).

## Flag
None.

## Recovery
Prune, or upgrade the plan (operator decision). The state recovers on the next
hourly run; a missing state counts as OK. Losing Redis loses the readings:
the projection comes back after 3 days of new readings.

## Verification
`database.state` is `OK` and `days_to_hard` is above the horizon (or null:
not growing) in the budgets endpoint after the next run.
