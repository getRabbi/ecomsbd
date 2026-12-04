# Runbook: `commissions_release` (V5 WP-M3.4)

Every 15 minutes (minutes 02/17/32/47, `app/worker/main.py`). Moves EARNED
commissions whose hold is over (`hold_until <= now`), not frozen (dispute) and
not on an integrity hold to RELEASABLE, 500 a run, each with a transition row
(`HOLD_ENDED`) and a `market.commission.changed` event (the creator's
"released" push, the seller's `market.commission.released` webhook).

## Detection
- Worker log `market commissions released` with `releasable` each run.
- A creator says the countdown reached 0 but nothing moved: check the row's
  `frozen`, `integrity_hold` and `hold_until`.

## Containment
- Nothing moves money in DIRECT mode here: RELEASABLE only puts the commission
  on the next weekly statement (WP-M4.2). To stop releases, set
  `integrity_hold = true` on the rows (support queue) or pause the worker job.

## Flag
`market_enabled` per shop does not stop it (earned commissions of an attributed
order always complete, ledger decision WP-M0.4).

## Recovery
A run that died part-way is safe to repeat: each transition has a unique
business key and the selection skips locked rows.

## Verification
`SELECT count(*) FROM market_commissions WHERE state='EARNED' AND hold_until < now() - interval '1 hour' AND NOT frozen AND NOT integrity_hold` returns 0.
