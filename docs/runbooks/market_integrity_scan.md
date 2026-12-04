# Runbook: `market_integrity_scan` (V5 WP-M3.4)

Hourly (minute 41). Two bounded passes: commissions EARNED in the last two
hours are checked for `RETURN_ANOMALY` (Beta-Binomial, Appendix A.6) and put on
an integrity hold when it fires; every held commission gets its review score
(Appendix A.7, stored ×10,000 in `review_score_bp`). The score only orders the
support queue (`GET /v1/admin/market/integrity`); it changes no state.

## Detection
- Worker log of the job's counts (`scored`, `flagged`).
- The queue grows: support clears (`POST /v1/admin/market/commissions/{id}/integrity`
  `{"decision": "CLEAR"}`) or voids (`"VOID"`), both audited.

## Containment
- A held commission is never released. Clearing it lets the next release run
  move it; voiding writes a VOID transition (or a clawback row once released).

## Flag
None. The rules are deterministic and explainable (reason codes
`CUSTOMER_BURST`, `RETURN_ANOMALY`, `SELF_PURCHASE`); no model decides money.

## Recovery
Safe to re-run at any time.

## Verification
No commission is on an integrity hold without `integrity_reason`.
