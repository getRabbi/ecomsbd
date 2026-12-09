# Runbook: `creator_metric_models` (V6 WP-H5.1)

Nightly at 02:15 BDT (`cron(hour=20, minute=15)` UTC, timeout 15 min), after
`portfolio_sync` and V5's stats. The §4.1 view model of every creator per proven
platform from verified day-7 readings, the tier priors and the format factors
(`discovery_entity_stats` rows `hire_view_tiers`, `hire_view_factors`). Predictions rank
and advise only (V6 invariant 8).

## Detection
Worker log `creator metric models`; the bench (`v6_load_test.md`) for its memory.

## Containment
A bad model only misleads advice: tell sellers in the pilot; the job rewrites every row
nightly.

## Flag
None. Advice screens are behind `hire_campaigns_enabled`.

## Recovery
Re-run by hand; it is idempotent (one row per creator and platform).

## Verification
`SELECT count(*) FROM creator_metric_models` close to the number of proven channels
with at least one verified reading.
