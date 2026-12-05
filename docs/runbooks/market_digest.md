# Runbook: `market_digest` (V5 WP-M5.7)

Daily at 10:00 BDT (`cron(hour=4)` UTC, timeout 20 min). Sends each creator
whose digest pool (`disc:dg:{tenant}`) has deals the top 3 (`MARKET_DIGEST`,
one per day), unless they turned the digest off
(`PATCH /v1/discovery/preferences {"digest_off": true}`), and each seller
their to-dos: pending applications, sample requests, unpaid statements.

## Detection
- Worker log `market digest` with `creators`, `sellers`.
- Creators saying the digest repeats: the 20-hour cooldown on
  `MARKET_DIGEST` should stop it; check `notifications` for duplicates.

## Containment
- Turn `market_digest_enabled` off: the job returns `skipped`.

## Flag
`market_digest_enabled` (default off), shared with `discovery_new_matches`.

## Recovery
Pools expire after 3 days; a missed morning sends the next day from the same
pool. Nothing to repair.

## Verification
`SELECT count(*) FROM notifications WHERE kind = 'MARKET_DIGEST' AND business_date = current_date`
roughly equals the creators with pooled deals.
