# Runbook: the shop's balance and plans that renew from it

A shop on the web can pay money ahead into a balance and let its plan renew from it. A payment page or
a wallet cannot be charged again without the buyer, so this is how a plan renews by itself.

Code: `backend/app/billing/balance.py`. Tables: `shop_balances` (what is there now) and
`shop_balance_entries` (every movement, never changed). Switch: `shop_balance_enabled`, off by default.

## Before the switch goes on

1. A lawyer has answered whether ecomsbd may hold money ahead for its own services, and how unused
   money goes back. The questions stand in `apps/web/lib/online-payment-terms.ts`.
2. The reviewed wording is in `balanceTerms`, `BALANCE_TEXT_REVIEWED` is true and the Terms date moved.
3. Somebody sends money back when a shop asks. No code does that.

## How it works

- **Money in**: EPS, or a TrxID that staff approve as usual (Payments). ৳100 to ৳20,000 at a time,
  whole taka, up to ৳50,000 in the balance. Money that has already arrived is always added.
- **Renewing** is off until the owner turns it on for one plan, one length and one price. It works for
  a plan that was paid here, not for a trial or a Google Play plan. Cancelling the plan turns it off.
- **When**: the hourly plan job, in the last hour of the paid time, then every hour through the 3 days
  of grace. The new time starts at the old end.
- **What is taken**: the price of that day, never more than the owner agreed to. Another plan or a
  higher price takes nothing and asks the owner again.
- **What the shop hears**: 3 days before (the amount, or how much is missing), when it was renewed, and
  when it could not be renewed.
- **Books**: a top-up is not income. The renewal is a normal plan payment with the method `BALANCE`.

## Sending money back

Panel → Payments → **Shop balances**. The page shows the sum held for all shops; a shop that is closing
stands first, and staff get an alert when a shop with money asks to be closed.

1. Send the money by bKash, Nagad or bank. For a top-up made with EPS you can refund it in EPS instead:
   `EPS_PAYMENTS.md`, "Refunds".
2. Open the shop, choose "I sent it back to the shop", write the amount, the TrxID and a note, tick the
   box, press **Write it down**. One reference counts once; more than the balance is refused.

A TrxID that was approved by mistake: the same form, "It was added by mistake".

## Something looks wrong

| What | Look at |
|---|---|
| "I paid, the balance is the same" | EPS: Payments → Online. TrxID: is it still waiting in Payments? |
| "My plan did not renew" | The shop's page in Shop balances: was it on, for which plan and price, was there enough? The job log line `balance renewals` counts `renewed`, `not_renewed` and `failed` |
| `failed` is above 0 | One shop's renewal raised an error; nothing was taken from it and it is tried again in an hour. The error is in the worker log |
| The balance and its entries differ | They are written together, so this should not happen. Switch it off and compare the sum of the entries with the balance |

## Switching it off

`shop_balance_enabled` off: no new top-ups and nobody can turn renewing on. Shops still see their
balance and can turn renewing off. What was already agreed to goes on with the money that is there.
To stop that as well for one shop, ask the owner to turn it off, or pay the balance back.
