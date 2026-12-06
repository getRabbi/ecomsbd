# Runbook: `discovery_new_matches` (V5 WP-M5.7)

Every 10 minutes (minutes 03/13/…/53, timeout 10 min). Pops up to 20 newly live
deals from `disc:nmq` (queued by the listing-changed handler), scores up to 200
creators each with Stage A `EV = p_take · s · e`, and per creator decides:
**PUSH** (`MARKET_NEW_MATCH`) when EV ≥ ৳15, outside quiet hours (21:00–09:00
BDT) and under 2 match pushes per person per day; **DIGEST** (pooled in
`disc:dg:{tenant}` for the 10:00 digest) when EV ≥ ৳0.50; otherwise **DROP**.
Creators who muted the category drop. Market pushes also obey
`MARKET_PUSH_DAILY_CAP` per person across workspaces in the dispatcher.

## Detection
- Worker log `discovery new matches` (`listings`, `push`, `digest`, `drop`).
- Creators complaining of too many pushes: check `disc:np:{user}:{day}` and
  the dispatcher's `MARKET_PUSH_DAILY_CAP` suppressions.

## Containment
- Turn `market_digest_enabled` off: the job returns `skipped` at once; queued
  deals wait (2-day TTL) and are scored when it is back on.

## Flag
`market_digest_enabled` (default off) gates both this job and `market_digest`.

## Recovery
Nothing to repair: a missed run only delays the scoring. Re-queue a deal with
`queue_new_match(listing_id)` if it must be re-scored.

## Verification
`SELECT kind, count(*) FROM notifications WHERE kind = 'MARKET_NEW_MATCH' AND created_at > now() - interval '1 day' GROUP BY kind`
and, per person, never more than 2 match pushes a day.
