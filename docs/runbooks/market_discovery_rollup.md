# Runbook: `discovery_rollup` (V5 WP-M5.1)

Every 5 minutes (minutes 01/06/…/56, `app/worker/main.py`, timeout 15 min).
Pops the Redis events buffer (`disc:ev`) in chunks of 2,000 and folds each
chunk in its own short system session into `discovery_item_daily` counters
(per BDT day, listing and surface, plus `all`), `discovery_interactions`
(shares, copies), `discovery_samples` (every positive; negatives kept at
rate `w` with weight `1/w`, a deterministic hash so a replay keeps the same
rows), the creator's interest vector and the feed fatigue counts. Takes on an
interleaved feed are credited to their team (`disc:il:{version}:{team}`).
Stops between chunks when the job budget (RSS 200 MB, 15 min) runs out.

## Detection
- Worker log `discovery rollup` with `events`, `positives`, `negatives`,
  `peak_rss_mb` each run that had events.
- Admin `GET /v1/admin/market/discovery/budgets` → `events_buffer` growing run
  after run: the job is failing or stopping on its budget every time.
- `discovery job stopped by its budget` warnings in a row.

## Containment
- The buffer is capped (`MAX_BUFFER` 200,000 lines, 2-day TTL): a dead job loses
  counters, never memory. Feeds keep serving from the last counters.
- The DB size guard lowers `w` (halved at CUT) and writes **no sample rows at
  all** at HARD; counters keep being written.

## Flag
None: counters are not a feature. Creator surfaces stop producing events when
the market is off for them.

## Recovery
Run it by hand in a worker shell until the buffer drains:
`python -c "import asyncio; from app.discovery.rollup import discovery_rollup as j; print(asyncio.run(j()))"`.
A chunk that failed mid-way was already popped: its counters are lost (a few
minutes of impressions), never doubled.

## Verification
`events_buffer` in the budgets endpoint falls below 2,000 within two runs;
`SELECT max(day) FROM discovery_item_daily` is today (BDT).
