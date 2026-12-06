# Runbook: `market_statements_weekly` (V5 WP-M4.2)

Friday 10:00 Dhaka (`cron(weekday="fri", hour=4)` UTC, `app/worker/main.py`).
For every (seller, creator) pair with RELEASABLE DIRECT commissions that are not
frozen, or with an open dispute credit, writes one `market_statements` row for
the week ending at the run (`period_end`): gross = Σ net to the creator, open
credits added, open clawbacks taken off oldest first (never below 0; what does
not fit stays open). The commissions become STATEMENTED, the ledger gets a
`STATEMENT` entry (`SELLER_PAYABLE` / `CREATOR_DUE`), and a statement with
nothing left to pay is SETTLED at once (`NOTHING_DUE`). One transaction per
pair; a pair that fails is logged and the others continue.

## Detection
- Worker log `market statements issued` (`issued`, `failed`); any
  `market statement failed` line is an ERROR with the pair.
- A creator says a released commission did not reach a statement: check its
  `frozen` (dispute), `settlement_mode` (ESCROW commissions never statement) and
  `releasable_at` (after the period end → next Friday).

## Containment
Stop the cron or flip the shop's market off for new deals; existing statements
keep their state. Nothing here moves money: the seller pays outside ecomsbd.

## Flag
None of its own. DIRECT is the default; a seller set to ESCROW
(`PUT /v1/admin/market/sellers/{id}/settlement-mode`) stops getting statements
for commissions released after the switch.

## Recovery
Safe to re-run: `(seller, creator, period_end)` is unique and an existing
statement is returned. To issue a missed week by hand, call
`StatementService.issue_for_pair(seller, creator, period_end)` in a system
session with that week's Friday 04:00 UTC.

## Verification
`SELECT count(*) FROM market_commissions WHERE state='RELEASABLE' AND NOT frozen
AND (settlement_mode IS NULL OR settlement_mode='DIRECT') AND releasable_at <
now() - interval '8 days'` returns 0; `POST /v1/admin/market/ledger/invariants`
answers `ok: true`.
