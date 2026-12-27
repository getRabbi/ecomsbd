# Runbook: `market_today_cleanup`

**Purpose:** delete Today cards and their photos 48 hours after they ended. A card ends after 24
hours, when its workspace takes it down, or when staff remove it. A card that somebody reported
stays until staff decide on it.
**Schedule:** nightly, 23:05 UTC (05:05 Dhaka). It also runs while `market_today_enabled` is off.

## What failure looks like
- `market_today_cards` keeps rows whose `coalesce(ended_at, expires_at)` is more than three days
  old, with `report_count = 0` or `decided_at` set.
- No `ended today cards deleted` line appears that night.

## Diagnose
1. Find the log line `ended today cards deleted` and its `deleted` count.
2. `a market file could not be deleted`: the bucket refused (credentials or a network fault). The
   card stays, so the next night tries again.
3. Old cards with `report_count > 0` and no `decided_at` wait for staff: admin, Moderation, Today
   cards. This is not a fault of the job.
4. No line at all: check that the worker runs its other nightly jobs.

## Fix
- It is safe to run again at any time: it only touches cards that ended two days ago.
- Never delete the rows by hand first: the photo's key is on the row, so the photo would stay.

Re-run by hand: `python -c "import asyncio; from app.market.today import market_today_cleanup as j; print(asyncio.run(j()))"`.
