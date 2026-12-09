# Runbook: `metrics_retention` (V6 WP-H3.3, spec §1.4)

Nightly at 03:15 BDT (`cron(hour=21, minute=15)` UTC, timeout 10 min). Thins
`metric_snapshots`: everything from the last 30 days stays; older readings keep the last
of each week until the settle day + 90 days; after that only the settle-day and recheck
readings and their neighbours. The only deletion these append-only rows allow; 500 posts
a run.

## Detection
Worker log with rows removed. Database size: `market_db_size_guard` (V5) covers the
whole database.

## Containment
Not urgent to stop; if a bug removed too much, stop the worker job (comment the cron and
deploy) before the next night.

## Flag
None.

## Recovery
Deleted readings cannot be restored except from the daily database backup
(`DATABASE_RESTORE.md`). The readings settlement used are never deleted.

## Verification
For a settled hire older than 120 days: exactly its settle and recheck readings (and
their neighbours) remain.
