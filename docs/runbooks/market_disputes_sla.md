# Runbook: `market_disputes_sla` (V5 WP-M4.4)

Hourly (minute 53). A dispute still OPEN 72 hours after it was opened (no
answer), or RESPONDED with no next step 72 hours after the answer, goes to
IN_MEDIATION (`ESCALATED` event; both parties told). Mediation is support's:
`GET /v1/admin/market/disputes` (IN_MEDIATION by default) and
`POST /v1/admin/market/disputes/{id}/resolve` with UPHELD / REJECTED / PARTIAL,
an optional adjustment (`CREDIT_CREATOR` / `DEBIT_CREATOR` + amount), a
re-attribution contract, `void_commission`, `end_contract`. Outcomes are new
rows only (transitions, adjustments, ledger entries); linked commissions are
unfrozen unless another open dispute names them.

## Detection
Worker log `market disputes escalated`. A long IN_MEDIATION queue means
support is behind.

## Containment
Linked commissions stay frozen (no release, no statement) while a dispute is
open; a NON_PAYMENT dispute keeps its statement DISPUTED (no auto-confirm).

## Flag
`market_disputes_enabled` gates opening new disputes; running ones continue.
A party opens at most 3 disputes in 30 days; support can open one on its
behalf (`POST /v1/admin/market/disputes`).

## Recovery
Re-running escalates nothing twice (state check). A wrong outcome cannot be
edited: open a support dispute and resolve it the other way, which writes the
correcting adjustment.

## Verification
No OPEN dispute with `respond_by < now() - interval '2 hours'`.
