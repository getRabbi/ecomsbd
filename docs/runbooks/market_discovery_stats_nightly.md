# Runbook: `discovery_stats_nightly` (V5 WP-M5.3)

Daily at 02:00 BDT (`cron(hour=20)` UTC, timeout 20 min). Recomputes the
Stage A posteriors and priors (method of moments per category), creator
levels and badges, seller trust (Wilson lower bounds), trending z-scores, the
sales samples for the `sales` head, and the exposure Gini for listings and
creators (stored on the global stats row `exposure`). Keyset chunks of 5,000,
one short session per chunk, within the job budget.

WP-M6.3: the same run settles creator referrals (`market_referrals`): a
PENDING referral whose referred creator has a commission past its hold
(RELEASABLE or later) becomes REWARDED with a 30-day `reward_until` (× 1.05 on
the referrer's recommended-creator score); PENDING older than 180 days becomes
VOID `EXPIRED`. The report's `referrals` gives `{rewarded, expired}`. No money
moves (the reward is visibility only).

## Detection
- Worker log `discovery stats` once a night.
- ERROR `discovery exposure Gini above 0.7` (Sentry): exposure is
  concentrating on a few deals or creators (§4.8).

## Containment
- A failed night leaves yesterday's stats in place; feeds keep working on them.
- A high Gini: check exploration is on (positions 3/6/10/15/20 carry
  `explore: true` in feed responses) and that new listings get their 150
  impressions (`live_impressions` in `mkt:f:l:{id}`).

## Flag
None. (A referral exists only through creator sign-up, `market_creator_signup_enabled`.
To stop boosts at once: `UPDATE market_referrals SET reward_until = now() WHERE state = 'REWARDED'`;
the recommendations stop boosting on the next request.)

## Recovery
Run by hand in a worker shell:
`python -c "import asyncio; from app.discovery.stats import discovery_stats_nightly as j; print(asyncio.run(j()))"`.

## Verification
`SELECT max(updated_at) FROM discovery_entity_stats` is within the last 24 hours;
the budgets endpoint's `exposure` shows today's Gini values.
