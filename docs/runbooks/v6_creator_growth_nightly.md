# Runbook: `creator_growth_nightly` (V6 WP-H4, H6.1)

Nightly at 03:45 BDT (`cron(hour=21, minute=45)` UTC, timeout 15 min). Badges on the
public creator projection (VERIFIED_VIEWS, TOP_RATED from hire reviews when there are 5,
ON_TIME_PRO unless one hire review in five says "slow to post", RISING, LIVE_SELLER) and
this month's niche leaderboards (opt-in only).

## Detection
Worker log `creator growth` (`creators`, `badges_changed`, `boards`).

## Containment
A wrong badge disappears the next night once the facts change; no badge is ever set by
hand.

## Flag
None; the boards and badges show behind `creator_explore_enabled` and `hire_enabled`.

## Recovery
Idempotent.

## Verification
Spot-check one creator: `market_public_creators.badges` follows the rules above.
