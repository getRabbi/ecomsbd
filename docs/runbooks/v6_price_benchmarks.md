# Runbook: `price_benchmarks` (V6 WP-H5.2)

Nightly at 02:45 BDT (`cron(hour=20, minute=45)` UTC, timeout 10 min). Rebuilds the benchmark
cells per (platform, format, tier, niche) from real market data only (no seed table since
2026-12-09): published rate-card packages (weight 1), accepted bids (weight 2) and settled
hires (weight 3), each as an effective CPM, weighted median and P25–P75 with shrinkage to the
platform-format median. A cell answers from 30 data points; below that the creator's fair range
and the seller's budget advisor say "not enough data yet". Admin view:
`GET /v1/admin/hire-campaigns/benchmarks` (`min_data_points`, `weights`, each cell's
`data_points` and `answers`).

## Detection
Worker log `price benchmarks` with `cells`, `answering`, `removed`, `rate_cards`,
`accepted_bids`, `settled_hires`; creators reporting fair ranges far from the market; a cell
whose `raw_median_paisa` jumps between nights.

## Containment
Nothing is entered by hand. A bad cell comes from its data: find the rate-card packages, bids
or hires behind it (a mistyped price on a published package is the usual cause) and have the
creator fix the package, or hide the creator; the next night rebuilds the cell.

## Flag
None (the advisors stay advice only; `hire_campaigns_enabled` closes them with the briefs).

## Recovery
Idempotent: the cells are rebuilt nightly; run the job by hand in a worker shell to rebuild now:
`python -c "import asyncio; from app.discovery.hire.prices import price_benchmarks as j; print(asyncio.run(j()))"`.

## Verification
The admin view lists the cells; before the pilot most show `answers: false` ("not enough data
yet" in the apps) until 30 rate cards, accepted bids or settled hires exist for them.
