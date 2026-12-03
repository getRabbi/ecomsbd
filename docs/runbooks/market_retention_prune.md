# Runbook: `market_retention_prune` (V5 WP-M2.3)

Daily at 04:45 Dhaka (`cron(hour=22, minute=45)` UTC in `app/worker/main.py`).
Deletes `/go` click rows (`market_link_clicks`) older than 90 days, 5,000 rows
per statement in its own short system session, at most 200 chunks a run (spec
§1.7 budgets: bounded memory, no long-held connection). Later phases add
discovery samples (45 days) and interactions (180 days) to the same job.

## Detection
- Worker log `market clicks pruned` with `removed` once a day. Missing for two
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
returns 0 after a run.
