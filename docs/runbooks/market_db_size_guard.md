# Runbook: `market_db_size_guard` (V5 §1.7)

Hourly at minute 17 (timeout 2 min). Measures the database size and stores the
state in Redis (`disc:db:state`, 3-hour TTL): **OK** below
`DISCOVERY_DB_SOFT_LIMIT_MB` (350), **SOFT** from it, **CUT** from 400 MB,
**HARD** from `DISCOVERY_DB_HARD_LIMIT_MB` (450). The rollup reads it: SOFT
keeps `w`, CUT halves it, HARD writes no sample rows at all. Anything above OK
logs an ERROR.

## Detection
- ERROR `database above the discovery size limit` with `size_mb`, `state`.
- Admin budgets endpoint: `database.size_mb`, `database.state`.

## Containment
- Run `market_retention_prune` by hand (samples older than
  `DISCOVERY_SAMPLE_RETENTION_DAYS` go first), then lower the retention days.
- The guard itself is the containment: at HARD training data stops growing.

## Flag
None.

## Recovery
Prune or upgrade the database plan (operator decision, free-tier limit 500 MB).
The state recovers on the next hourly run; a missing state counts as OK.

## Verification
`database.state` is `OK` in the budgets endpoint after the next run.
