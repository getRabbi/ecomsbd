# Runbook: `price_benchmarks` (V6 WP-H5.2)

Nightly at 02:45 BDT (`cron(hour=20, minute=45)` UTC, timeout 10 min). Effective CPMs of
settled hires per (platform, format, tier, niche) with shrinkage; a cell answers from 30
settled hires, until then the operator's seed table `backend/app/hires/price_seeds.yaml`
(still `PLACEHOLDER` until real rates are entered). Admin view:
`GET /v1/admin/hire-campaigns/benchmarks`.

## Detection
Worker log `price benchmarks`; creators reporting fair ranges far from the market.

## Containment
Edit the seed table (a code change and deploy); nothing is stored by hand.

## Flag
None.

## Recovery
Idempotent: the cells are rebuilt nightly.

## Verification
The admin view shows `seeds.status` other than `PLACEHOLDER` before the pilot.
