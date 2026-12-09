# Runbook: `campaign_digest` (V6 WP-H6.3, spec §6.5)

Daily at 10:10 BDT (`cron(hour=4, minute=10)` UTC, right after V5's `market_digest`,
timeout 20 min). Creators: the public campaigns published in the last 24 hours in their
niches that they may take (not the ones they bid on or were invited to): one
`HIRE_UPDATE` (`DIGEST_CAMPAIGNS`) with the count and the first title. Shops: bids that
have waited at least 12 hours (`DIGEST_BIDS`). One a day per workspace
(`hire-dg:{tenant}:{date}`), V5's quiet hours and daily push cap.

## Detection
Worker log `campaign digest` (`creators`, `sellers`, the job budget). Complaints of
repeats: check `notifications` for two `hire-dg` keys on one day (should be impossible).

## Containment
Turn `market_digest_enabled` off (shared with V5's digest) or `hire_campaigns_enabled`:
the job returns `skipped`. A workspace that turned its digest off is skipped.

## Flag
`market_digest_enabled` and `hire_campaigns_enabled` (global), `hire_enabled` per workspace.

## Recovery
A missed morning is not sent later (yesterday's campaigns are in Opportunities anyway).

## Verification
`SELECT count(*) FROM notifications WHERE kind = 'HIRE_UPDATE' AND payload->'params'->>'event' LIKE 'DIGEST_%' AND created_at::date = current_date`.
