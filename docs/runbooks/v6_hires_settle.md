# Runbook: `hires_settle` (V6 WP-H3.4)

Every 30 minutes (minutes 7/37, timeout 10 min). `HireMoney.run_due`: hires at their
settle day (with an API reading, or the seller's confirmation where due), UGC hand-overs,
and the +30-day rechecks. Amounts come only from `settlement.settle()` / `recheck()`
(V6 invariant 5); money moves through the V5 market ledger (`HIRE_RELEASE`,
`HIRE_HOLDBACK`, `HIRE_REFUND`, `HIRE_KILL_FEE`) with one business key per hire and
step, and the hire's own V5 contract (CPA part) ends at the recheck.

## Detection
Worker log `hires settle`. Ledger trouble shows in the nightly
`market_ledger_invariants` (V5 runbook). A hire stuck in MEASURING after its settle day
usually waits for a reading: check `metric_snapshots` for it and `v6_metrics_snapshot.md`.

## Containment
Never edit an amount. A wrong settlement is corrected by support through a hire dispute
(`/v1/admin/hire-disputes`), which writes new entries.

## Flag
None: settlement runs whatever the flags say. ESCROW money also needs
`market_escrow_enabled` and the rail (fake until the payment partner, BLOCKED:
PAYMENT_PARTNER_REQUIRED).

## Recovery
Safe to re-run: a hire settles once (`uq_hire_settlements_hire`), ledger posts are keyed.

## Verification
`market_ledger_invariants` clean; no MEASURING hire whose settle day is more than a day
past without an `AWAITING_READING` reason in the log.
