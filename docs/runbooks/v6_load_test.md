# Runbook: V6 quota and load checks (WP-H6.5)

Two tools, run by hand from the **repository root** with `PYTHONPATH=backend` (never by
the API or the worker).

## 1. Quota and growth projection (seconds, no database)

```bash
PYTHONPATH=backend python -m app.capacity.hires --live 1000 --channels 2000
PYTHONPATH=backend python -m app.capacity.hires --live 5000 --set settle_days=14
```

YouTube units a day for snapshots (against the 3,000 share) and how many live posts the
share can read; how many channels `portfolio_sync` refreshes a night (three units each,
500 a night: the 2,000 share less 500 kept for the day's channel adds) and every how
many nights a channel is refreshed; MB a day
of the V6 tables. Re-run monthly in the pilot with real numbers (`--set`).

## 2. Job bench (local database only)

```bash
APP_ENV=local PYTHONPATH=backend python -m app.capacity.bench \
  --database-url "sqlite+aiosqlite:///bench.db" --create-schema --seed --dac 1000 --live 1000 \
  --jobs hires_sla,hires_settle,campaign_digest,social_token_refresh,portfolio_sync,metrics_snapshot,metrics_integrity,metrics_retention,creator_metric_models,price_benchmarks,creator_growth_nightly
```

Seeds V5's synthetic market plus a proven YouTube channel with ten videos per creator and
`--live` published hires due for a reading, then runs each job in its own process: peak
memory ≤ `DISCOVERY_JOB_MAX_RSS_MB`, ≤ 15 min a run. YouTube is an in-process stand-in
(never the internet) behind the real quota bucket. It refuses any non-local database.

## Detection / containment / flag / recovery / verification
- **Detection:** a job over its memory or time, or the projection's snapshot units near
  3,000 or a portfolio refresh interval over 7 nights.
- **Containment:** raise `YOUTUBE_DAILY_UNIT_BUDGET` (Google allows 10,000 without a
  quota request), or ask Google for more quota; the jobs never exceed what they are given.
- **Flag:** none; the tools are not part of the running system.
- **Recovery:** delete the bench database.
- **Verification:** record the tables in `docs/build/PROGRESS_V6.md` with the date and commit.
