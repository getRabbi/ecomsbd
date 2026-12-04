# Runbook: `market_ledger_invariants` (V5 WP-M4.1)

Daily 04:30 Dhaka (`hour=22, minute=30` UTC, previous day). Two grouped
queries over the market ledger return only failures: an entry whose debits do
not equal its credits, an entry with no lines, an account below zero on its
normal side (wallet, reserve, available, payout in flight, receivable,
payables). Any failure logs `market ledger invariant failed` at ERROR (Sentry).

## Detection
The ERROR log; `POST /v1/admin/market/ledger/invariants` runs the same check
on demand and lists the entry and account ids.

## Containment
The posting service refuses an unbalanced entry or a reused key with other
lines before it is written (`MARKET_LEDGER_UNBALANCED`,
`MARKET_LEDGER_KEY_REUSED`), so a failure here means a manual database edit or
a bug. Stop ESCROW payouts (flag `market_escrow_enabled` off) until it is
understood; DIRECT statements are memo entries and can continue.

## Flag
`market_escrow_enabled` (stops deposits, payouts, refunds and releases).

## Recovery
Never edit or delete journal rows (append-only, refused by the ORM). Correct
with a new balanced entry through `LedgerService.post` with a new business key
and a memo naming the incident.

## Verification
The admin endpoint answers `ok: true`.
