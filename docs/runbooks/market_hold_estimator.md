# Runbook: `market_hold_estimator` (V5 WP-M3.4)

Sundays 04:15 Dhaka (`weekday="sat", hour=22, minute=15` UTC). For each
(category, delivery zone) it reads delivered parcels of listed products from
the last 365 days in chunks of 5,000 and writes `market_hold_segments`: the
Kaplan-Meier 95th percentile of post-delivery return time, clamped to
`MARKET_HOLD_MIN_DAYS`..`MARKET_HOLD_MAX_DAYS`, or `MARKET_HOLD_DEFAULT_DAYS`
(method `DEFAULT`) until a segment has ≥ 200 deliveries and ≥ 30 returns.

## Detection
- Worker log `market hold segments written`.
- Holds look wrong: `SELECT * FROM market_hold_segments ORDER BY computed_at DESC`.

## Containment
- New EARNED commissions read the segment at earn time; existing holds never
  change. To force the default everywhere, delete the segment rows.

## Recovery
Re-run by hand: `python -c "import asyncio; from app.commissions.hold import market_hold_estimator as j; print(asyncio.run(j()))"`.

## Verification
Every segment's `hold_days` is inside [MIN, MAX]; `method='KM'` only with
`delivered >= 200 AND returns >= 30`.
