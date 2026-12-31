# Runbook: `market_payout_watch` (Creator Studio final)

Hourly (minute 13), and only while `PAYMENT_RAIL=manual`: withdrawals are then sent
by a person from the staff panel (`/admin/withdrawals`). It tells staff, once a day
for each:

* a withdrawal that has waited more than a day (`STAFF_ALERT`, `WITHDRAWAL_LATE`);
* the account money is sent from holds less than creators have in their balances
  (`PAYOUT_FUNDS`), by the amount staff last wrote on the desk.

It moves no money and changes no withdrawal. With any other rail it answers
`{"skipped": "no_manual_rail"}`.

## Detection
The staff alert itself, or `GET /v1/admin/withdrawals/summary`: `waiting`,
`oldest_at`, and `partner.covers`.

## Containment
"Pause new withdrawals" on the desk stops new requests at once; those already
asked for stay in the list and can still be sent or sent back. Pausing keeps
every balance as it is.

## Flag
None of its own. `market_escrow_enabled` decides whether creators have a balance;
the manual rail is refused in production until `MARKET_PAYOUT_LEGAL_OK=true`.

## Recovery
Send the late withdrawal and write its TrxID, or send it back with a reason: the
whole amount returns to the balance and no fee is taken. One TrxID belongs to one
withdrawal, so writing it twice changes nothing. For the funds alert, add money to
the account and write the new amount on the desk. Running the job again sends no
second alert on the same day.

## Verification
No row in `market_rail_operations` with `rail = 'manual'`, `kind = 'PAYOUT'` and
`status in ('REQUESTED', 'PROCESSING')` older than one day.
