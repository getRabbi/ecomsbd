# Runbook: `market_retention_prune` (V5 WP-M2.3, WP-M5.1)

Daily at 04:45 Dhaka (`cron(hour=22, minute=45)` UTC in `app/worker/main.py`).
Deletes, 5,000 rows per statement in its own short system session and at
most 200 chunks a table per run (spec §1.7 budgets: bounded memory, no
long-held connection):
- `/go` click rows (`market_link_clicks`) older than 90 days;
- discovery training samples (`discovery_samples`) older than
  `DISCOVERY_SAMPLE_RETENTION_DAYS` (45);
- discovery interactions (`discovery_interactions`: saves, hides, shares)
  older than 180 days.

## Detection
- Worker log `market retention prune` with `clicks`, `samples`, `interactions` once a day. Missing for two
  days: the cron did not run (check the worker is up).
- Supabase database size creeping up with `market_link_clicks` the largest
  market table: the job is failing or a click flood is being recorded.

## Containment
- A flood of clicks (one link, one hashed address) is already flagged
  `CLICK_FLOOD` and never counted; it only costs rows. The API rate-limits
  `/go` to 60 calls a minute per visitor hash.
- If the table must shrink now, run the job by hand in a worker shell:
  `python -c "import asyncio; from app.market.jobs import market_retention_prune as j; print(asyncio.run(j()))"`.

## Flag
None: pruning is not a feature. Turning `market_public_enabled` off stops new
clicks (the `/go` endpoint answers 404).

## Recovery
Deleted clicks are gone by design (they are only evidence for attribution
windows of at most 30 days). Nothing to restore.

## Verification
`SELECT count(*) FROM market_link_clicks WHERE clicked_at < now() - interval '90 days'`
and `SELECT count(*) FROM discovery_samples WHERE served_at < now() - interval '45 days'`
return 0 after a run.
