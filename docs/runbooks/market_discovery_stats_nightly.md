# Runbook: `discovery_stats_nightly` (V5 WP-M5.3)

Daily at 02:00 BDT (`cron(hour=20)` UTC, timeout 20 min). Recomputes the
Stage A posteriors and priors (method of moments per category), creator
levels and badges, seller trust (Wilson lower bounds), trending z-scores, the
sales samples for the `sales` head, and the exposure Gini for listings and
creators (stored on the global stats row `exposure`). Keyset chunks of 5,000,
one short session per chunk, within the job budget.

## Detection
- Worker log `discovery stats` once a night.
- ERROR `discovery exposure Gini above 0.7` (Sentry): exposure is
  concentrating on a few deals or creators (§4.8).

## Containment
- A failed night leaves yesterday's stats in place; feeds keep working on them.
- A high Gini: check exploration is on (positions 3/6/10/15/20 carry
  `explore: true` in feed responses) and that new listings get their 150
  impressions (`live_impressions` in `mkt:f:l:{id}`).

## Flag
None.

## Recovery
Run by hand in a worker shell:
`python -c "import asyncio; from app.discovery.stats import discovery_stats_nightly as j; print(asyncio.run(j()))"`.

## Verification
`SELECT max(updated_at) FROM discovery_entity_stats` is within the last 24 hours;
the budgets endpoint's `exposure` shows today's Gini values.
