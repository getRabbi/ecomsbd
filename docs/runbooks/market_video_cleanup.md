# Runbook: `market_video_cleanup`

**Purpose:** delete listing videos that were uploaded and never confirmed. A shop's browser sends
its video straight to the bucket under `market-uploads/`; confirming copies it to `market/` and
drops the upload. What is still under `market-uploads/` after 24 hours belongs to nobody.
**Schedule:** nightly, 22:55 UTC (04:55 Dhaka). Without R2 settings it does nothing.

## What failure looks like
- `market-uploads/` grows: files older than two days are still there.
- The job logs an error from the bucket (credentials or a network fault). No `unconfirmed listing
  videos deleted` line appears that night.

## Diagnose
1. Find the log line `unconfirmed listing videos deleted` and its `deleted` count.
2. List `market-uploads/` in the bucket and look at the dates.
3. No line at all: check that the worker runs its other nightly jobs.

## Fix
- It is safe to run again at any time: it only touches `market-uploads/` files older than a day.
- Never point it at `market/`: those are the photos and videos people see.

Re-run by hand: `python -c "import asyncio; from app.market.video import market_video_cleanup as j; print(asyncio.run(j()))"`.
