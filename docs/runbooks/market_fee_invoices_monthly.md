# Runbook: `market_fee_invoices_monthly` (V5 WP-M4.2)

The 1st of each month, 10:15 Dhaka (`day=1, hour=4, minute=15` UTC). For every
seller whose statements carried platform fees last month, one
`market_fee_invoices` row: amount = max(0, fees so far − fee credits from
clawbacks so far − earlier invoices), due in 15 days, a `FEE_INVOICE` ledger
entry and a `FEE_INVOICE` notice. Paid through the manual TrxID flow
(`POST /v1/market/fee-invoices/{id}/pay`, purpose `MARKET_FEE`); the operator
approves it in the usual payments queue (`/v1/admin/payments`), which marks the
invoice PAID and posts `FEE_PAID`. An invoice still OPEN after 15 days makes the
seller overdue (no new contracts).

## Detection
Worker log `market fee invoices` (`month`, `issued`, `failed`).
`GET /v1/admin/market/fee-invoices?state=SUBMITTED` lists TrxIDs to check.

## Containment
A disputed fee: reject the TrxID with a reason (the invoice goes back to OPEN)
or approve it. With `MARKET_PROMO_FEE_BPS=0` (launch promo) fees are 0 and no
invoice is issued.

## Flag
`manual_payments_enabled` must be on for sellers to submit a TrxID (Free Launch
Mode does not hide the fee form: the fee is a price, not a limit).

## Recovery
`(tenant_id, month)` is unique; a re-run returns the existing invoice. A missed
month: `FeeInvoiceService.issue(seller, "YYYY-MM")` in a system session.

## Verification
`SELECT tenant_id, month FROM market_fee_invoices WHERE state='OPEN' AND due_at < now()`
matches the sellers told `FEE_OVERDUE`; ledger invariants `ok`.
