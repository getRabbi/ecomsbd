# Runbook: `market_statements_daily` (V5 WP-M4.2)

Daily 10:30 Dhaka (`hour=4, minute=30` UTC). Three steps in one run:

1. OPEN statements past `due_at` (`MARKET_STATEMENT_DUE_DAYS`, 7) → OVERDUE,
   both parties told (`STATEMENT_OVERDUE` / `STATEMENT_LATE`). From then on the
   seller's listings take no new contracts (`seller_overdue`, installed as
   `contracts.set_overdue_check`; 409 `MARKET_LISTING_NOT_ACTIVE`, reason
   `seller_overdue`).
2. PAID_MARKED statements marked 7+ days ago and not disputed → SETTLED
   (`AUTO_CONFIRMED`), commissions SETTLED, `STATEMENT_SETTLED` ledger entry.
3. Fee invoices that passed their due date unpaid today → the seller is told
   (`FEE_OVERDUE`); an OPEN invoice past due also counts as overdue.

## Detection
Worker log `market statements daily` (`overdue`, `auto_confirmed`,
`fees_overdue`). Sellers asking why creators cannot take their deals: check
`GET /v1/admin/market/statements?state=OVERDUE` and
`GET /v1/admin/market/fee-invoices?state=OPEN`.

## Containment
A wrong OVERDUE is lifted by the seller marking it paid (the creator then
confirms or the 7-day auto-confirm settles it). Support can also resolve a
NON_PAYMENT dispute as REJECTED (settles it).

## Flag
None. A DISPUTED statement is never auto-confirmed or marked overdue.

## Recovery
Every step selects by state with `SKIP LOCKED`; re-running repeats nothing
(settling twice is refused by state, ledger keys are unique).

## Verification
No OPEN statement with `due_at < now() - interval '1 day'`; no PAID_MARKED
statement with `marked_at < now() - interval '8 days'`.
