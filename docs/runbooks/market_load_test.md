# Runbook: marketplace load and budget checks (V5 WP-M7.1)

Three tools in `backend/app/capacity/`, run by hand (never by the API or the
worker). Run them from the **repository root** with `PYTHONPATH=backend` so
`backend/.env` is not loaded.

## 1. Projection (no database, seconds)

```bash
PYTHONPATH=backend python -m app.capacity.projection --current-mb <today's DB size> \
  --measured-on <date> --baseline-mb-per-day <growth without the market> --dac 50,83,300,1000
# measured bytes per row instead of the estimate (staging or a restored copy):
PYTHONPATH=backend python -m app.capacity.projection --measure "postgresql+asyncpg://..." --current-mb 180
# replace an assumption with what the pilot measured:
PYTHONPATH=backend python -m app.capacity.projection --set clicks=8 --set open_rate=0.03
```

Prints database growth per day for 1k / 5k / 10k daily active creators
(market + discovery, and the sellers' own order rows creators bring), the
§1.7 verdict (≤ 2 MB/day at 1,000), the D1 retention part by part, days to the
size guard limits, a limits table for `--dac` with D1 retention and with
nothing deleted (dry run), and Worker requests per day against the free plan's
100,000. `--baseline-mb-per-day`: the growth of everything else, from two size
readings (24 MB on 2026-11-24 → 28 MB on 2026-12-06 ≈ 0.33).
Today's DB size: Supabase dashboard → Database → size, or
`SELECT pg_database_size(current_database())/1048576`.

Re-run it monthly during the pilot with `--set` values from real numbers:
clicks per creator (`market_link_clicks` / active creators / days), opens per
impression (`discovery_item_daily`), orders per click.

## 2. Job bench (local database only)

```bash
APP_ENV=local PYTHONPATH=backend python -m app.capacity.bench \
  --database-url "sqlite+aiosqlite:///bench.db" --create-schema --seed --dac 1000 --days 30 --out bench.json
# PostgreSQL in docker: alembic upgrade head on an empty local database first, then
APP_ENV=local PYTHONPATH=backend python -m app.capacity.bench \
  --database-url "postgresql+asyncpg://ecomsbd:ecomsbd@localhost:5432/ecomsbd_bench" --seed
```

Seeds a synthetic market, runs every V5 cron job in its own process and checks
peak memory ≤ `DISCOVERY_JOB_MAX_RSS_MB`, ≤ 15 min per run, and the nightly
discovery jobs inside 02:00–05:00. It refuses any non-local database host and
`APP_ENV=staging|production` (the jobs move commissions and delete rows).
Market money jobs run on an empty ledger here: their numbers are overhead only.

## 3. Staged load (staging or a local API; production refused)

```bash
export LOADTEST_CREATOR_TOKENS="<access token of test creator 1>,<token 2>"
export LOADTEST_LINK_HMAC_KEY="<staging MARKET_LINK_HMAC_KEY>"   # landing and go need it
PYTHONPATH=backend python -m app.capacity.load \
  --api https://<staging api> --web https://<staging web> \
  --scenarios feed,public_api,public_pages,landing \
  --listing <live deal slug> --handle <creator handle> \
  --stages 2:30,5:60,10:60 --out load.json
# /go records a click per request: a test contract only
PYTHONPATH=backend python -m app.capacity.load --api https://<staging api> \
  --scenarios go --listing <slug> --code <link code> --allow-writes --stages 2:30
```

- Any `*.ecomsbd.com` host is refused: production traffic and the Worker's
  free-plan requests are shared with real users.
- `landing` posts the honeypot by default, signed like the web Worker's post
  (the API refuses unsigned landing posts since WP-M7.1 follow-up D3): guard,
  rate limit and validation are measured, nothing is written. `--allow-writes` places real orders with
  `017000000xx` phones in the listing's shop (a test shop only).
- One machine is one visitor: without `LOADTEST_LINK_HMAC_KEY` the per-visitor
  limits (120/min reads, 60/min `/go`, 5/hour landing) show up as 429 counts.
  With it, each request carries a signed address from 203.0.113.0/24, the way
  the web Worker forwards a visitor, so the server path is measured. Never put
  that key in a file in the repository.
- Targets (last stage, p95): feed miss ≤ 400 ms, feed hit ≤ 80 ms, `/go` ≤ 400
  ms, public API ≤ 400 ms, public pages ≤ 1,200 ms, landing ≤ 1,000 ms.
  The `feed` scenario splits hits and misses by the response's `cached` field.

## Detection / containment / flag / recovery / verification

- **Detection:** a target fails, error rate > 1 %, or the projection says a
  limit is less than 90 days away.
- **Containment:** stop the run (Ctrl-C); the load generator holds no state.
  Landing orders from `--allow-writes` are drafts in the test shop: discard them.
- **Flag:** none; the tools are not part of the running system.
- **Recovery:** clicks from a `go` run stay in `market_link_clicks` (35-day
  retention once `MARKET_RETENTION_DRY_RUN=false`) and may raise `CLICK_FLOOD` on the test contract: expected.
- **Verification:** record the tables in the ledger ("Load and budget
  results") with the date, environment and commit.
