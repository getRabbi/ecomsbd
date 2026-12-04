# Runbook: `market_ledger_recon` (V5 WP-M4.3)

Daily 06:00 Dhaka (`hour=0` UTC), ESCROW only: does nothing without a rail
(`PAYMENT_RAIL=none`) or with `market_escrow_enabled` off. Compares the rail's
statement of yesterday (succeeded deposits, payouts, refunds) with our
`market_rail_operations` that completed that day, by provider reference and
amount, and stores one `market_recon_runs` row (`OK` / `MISMATCH`, up to 200
mismatches). A mismatch logs `market rail recon mismatch` at ERROR.

## Detection
The ERROR log; `GET /v1/admin/market/recon-runs`.

## Containment
Turn `market_escrow_enabled` off (deposits, payouts and refunds stop; DIRECT
continues). Do not change ledger rows.

## Flag
`market_escrow_enabled`. The real partner is
`BLOCKED: PAYMENT_PARTNER_CONTRACT_REQUIRED` until
`docs/providers/payment_rails/<partner>/CONTRACT.md` exists.

## Recovery
A rail operation we never heard about: apply the rail's signed notice again
(`POST /v1/webhooks/payment-rails/{rail}/{token}`; it finishes an operation
once). An operation we recorded that the rail does not show: ask the partner;
correct with a new balanced ledger entry, never an edit. Re-running a day
returns the stored run (`(rail, day)` is unique): delete that run row only
after the cause is fixed.

## Verification
Yesterday's run is `OK`.
