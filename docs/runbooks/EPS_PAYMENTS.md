# Runbook: online payments with EPS

A shop pays on EPS's own page, in the web workspace only, for one of three things: a plan
(Growth or Pro, 1 or 12 months), an SMS or call pack, or an open marketplace fee invoice.
What EPS documents and what we have seen it do: `docs/providers/eps/CONTRACT.md`.

**Three rules that decide every question below**

1. Only EPS's answer to our own question (`CheckMerchantTransactionStatus`) proves a payment.
   A buyer coming back, a screenshot or a cancel page proves nothing.
2. ecomsbd never moves money. A refund is made by the operator in the EPS dashboard and only
   recorded here.
3. "Not found yet" is not "not paid". We keep asking; nobody has to pay again while we do.

Code: `backend/app/billing/online_payments.py` (start, check, deliver), `online_staff.py` (staff),
`providers/eps.py` (client). Table `online_payments`. Delivery goes through the same
`ManualPaymentReview.approve` as a TrxID payment.

## Who can do what

| Permission | Can |
|---|---|
| `admin.billing_read` | See the list, one payment, the days |
| `admin.billing_grant` | Check again, note a refund request, record a refund, close a review |

Admin → Payments → Online (EPS), or the queue "Online payments to look at" on the staff home.
Every action is in the audit as `billing.online_payment_*`, without buyer details.

## Setup

| What | Where |
|---|---|
| Six values, all or none: `EPS_BASE_URL`, `EPS_USERNAME`, `EPS_PASSWORD`, `EPS_HASH_KEY`, `EPS_MERCHANT_ID`, `EPS_STORE_ID` | the API **and** the worker, the same values |
| `EPS_MERCHANT_NAME` | the same two places; buyers see it before they pay |
| Switch | flag `eps_payments_enabled`, off by default, per shop or for all |

- Production takes only `https://pgapi.eps.com.bd`. A local computer takes only the sandbox.
  With part of the group set, or the wrong address, the API refuses to start and names the
  setting, never its value.
- The operator types the values into Northflank. Nobody sends them in a chat, a ticket or a pull
  request. Check them by name only: the shop page and the start answer say `NOT_CONFIGURED`
  while something is missing.
- The page EPS sends the buyer to must be on the exact host list `CHECKOUT_HOSTS` in
  `providers/eps.py`. A new host is a code change with a review, never a setting.
- Try it on a local computer: `cd backend`, then
  `python -m app.billing.providers.eps_smoke config`, `probe`, `run`, `recheck`. It works with the
  sandbox only and prints names and types, no values.
- Keep the bKash and Nagad receiving numbers in place. TrxID is the way to pay when EPS is not
  (`MANUAL_PAYMENTS.md`).

## What the states mean

| State | Meaning | What to do |
|---|---|---|
| CREATED | We wrote it down. Whether EPS has it is not known | Nothing; the worker asks |
| PENDING | The buyer got the payment page | Nothing; the worker asks |
| PAID | EPS confirmed the exact amount and the purchase was delivered | Nothing |
| EXPIRED | No payment seen in 48 hours. Still asked about daily for 7 days, or 14 if EPS never answered | Nothing. If money comes, it is delivered |
| REVIEW | A person must decide; the reason is written on it | See below |
| REFUNDED | The operator returned the money and it was recorded. Never delivered again | Nothing |

The worker looks each minute (`online_payments_reconcile`) and asks about a payment at the ages of
2, 5, 15 and 60 minutes, then every 3 hours up to 48 hours. Asking by hand never moves these times.

## "I paid but nothing came"

1. Ask for the 20-digit payment number (it is on the result page and in the payment history),
   or open the shop in the panel. Never ask for a card number, PIN or OTP.
2. Open the payment. PAID: say what was delivered and until when. REVIEW: go to the next section.
3. CREATED, PENDING or EXPIRED: press **Check again**. One payment is asked about at most once in
   10 seconds.
4. Still open: look for our number in the EPS dashboard.
   - Paid there, open here: note the last answer shown on the payment and see "EPS does not answer".
   - Not there: no payment was made with this number. Do not tell the buyer that nothing was
     charged; ask them to check their own statement and send EPS's transaction number.
5. Never grant a plan or a pack by hand for a payment that is still open. When EPS confirms it
   later, it is delivered a second time.

## REVIEW

Nothing was delivered. The amounts EPS reported are shown under "EPS said".

| Reason | What happened | What to do |
|---|---|---|
| `PAID_TWICE` | The same purchase was already paid, by another try or by TrxID | Refund this one in full |
| `MANUAL_CLAIM_WAITING` | The seller also sent a TrxID for this invoice and nobody decided it yet | Decide the TrxID first (see below), then Check again |
| `GRANT_FAILED` | The money came, the delivery failed and was undone | Check again. Twice without result: tell the developer the payment number; refund if it cannot be fixed the same day |
| `INVOICE_CHANGED` | The invoice is for another amount now, or not this shop's | Refund in full |
| `SHOP_GONE` | The shop was closed before the money came | Refund in full |
| `OTHER_AMOUNT`, `AMOUNT_UNREADABLE`, `OTHER_CURRENCY` | EPS reports other money than we asked for | Compare with the dashboard. Refund what came in; the buyer can pay again |
| `OTHER_PAYMENT`, `OTHER_ORDER`, `OTHER_TRANSACTION`, `OTHER_MERCHANT`, `OTHER_STORE`, `EPS_ID_REUSED`, `EPS_ID_UNREADABLE` | The answer is not clearly about this payment | Do not refund from this alone. Find our number in the dashboard. Money there: refund. None: Close with a note |
| `NOT_A_PURCHASE`, `SUCCESS_WITH_ERROR`, `CONTRADICTORY_ANSWER` | The answer contradicts itself | The same as the line above |

Only `GRANT_FAILED` and `MANUAL_CLAIM_WAITING` can turn into PAID by checking again. The others never
do, on purpose. **Close** is for a review without money; one with confirmed money is refunded.

### A TrxID and an EPS payment for the same invoice

Both references stay. Look for the TrxID in the receiving wallet.

- It is there: approve it. The invoice is paid by it, and the EPS payment becomes `PAID_TWICE` at
  the next check: refund the EPS payment.
- It is not there: reject it with a reason. Then press Check again on the EPS payment; it is delivered.

An EPS payment that settled first makes the later approval of the TrxID fail. Reject that TrxID and
return the wallet money by hand.

## Refunds

Only for money taken twice or a purchase we did not deliver, always the full amount.

1. In the EPS dashboard, ask for the full refund of EPS's transaction number.
2. In the panel press **I asked for a refund** and write a note. Nothing else changes.
3. Wait until EPS **confirms** it. "Requested" and "processing" are not confirmed.
4. Press **Mark refunded** with EPS's refund reference, the full amount and the reason. One
   reference belongs to one payment; pressing twice does nothing twice.

What recording a refund does:

| Paid for | Effect |
|---|---|
| Pack | The units that are left in **this** pack are taken back; used units are written down as used |
| Plan | The plan ends, but only when this payment alone holds it up. With a newer payment, earlier time or a trial left, the plan stays and the panel says why. Change it on the shop's page if needed. When this payment had changed the plan, see below |
| Invoice | The refund is recorded. The invoice is **not** opened again |
| Money for the shop's balance | What is left of it is taken out of the balance; what a renewal used is written down as used (`SHOP_BALANCE.md`) |
| A payment in REVIEW | The refund is recorded; nothing was delivered, so nothing is taken |

A payment for another plan turned the days left into days on the new plan, by price. A refund
does not turn them back while such days are left. To put the old plan back by hand: note the end
date on the shop's earlier payment, stop the plan on the shop's page, then give the old plan as
support credit for the days from today to that date.

The day totals keep the payment on the day it came in. The refund counts on its own day.

## EPS does not answer

Signs: many payments stay open, the last answer is `CHECK_HTTP_5xx`, `TIMEOUT` or `CHECK_UNREADABLE`,
or the start button says the payment page cannot be opened now.

1. Turn the switch off (next section). Sellers then see the TrxID way only.
2. Do nothing to the open payments. They are asked about on the timetable when EPS is back, and
   a payment EPS never answered about is kept for 14 days instead of 7.
3. Turn the switch on again after one Check again has brought a normal answer.

`CHECK_HTTP_401` on every payment means the credentials: see "New credentials".
`CHECKOUT_PAGE_NOT_ALLOWED` means EPS opened a page on a new host. Keep the switch off and confirm
the host with EPS before a developer adds it.

## Turning it off

**Use the panel (Admin → Flags → `eps_payments_enabled` → off), for one shop or for all.** The panel also
sets the rollout share to 0. Do not edit the row by hand: `enabled = false` with a share of 100 still
means on.

Off stops new payments and new visits to the payment page. Everything else goes on: open payments
are asked about, delivered, reviewed and refunded, and the history stays. A buyer who is already on
EPS's page can still pay, and gets what was bought.

Leave the seven values in place while any payment is open. With them gone the worker cannot ask, and
staff get the alert "Online payments cannot be checked", once a day.

## Asking has stopped

Signs: "Checks" does not grow, or payments older than 5 minutes have no check.

1. Is the worker running? Its log has the job `online_payments_reconcile` each minute, and "online
   payments reconciled" when it asked about something.
2. Does the **worker** have the seven values? The API having them is not enough.
3. Were payments started in another EPS system (sandbox or live)? They are never asked about with
   the values of the other one. They wait, and staff get the alert.
4. After the repair nothing has to be restarted by hand: due payments are taken in small groups,
   the oldest first. A payment whose timetable has ended is asked about with Check again.

## New credentials

1. Switch off for all.
2. Wait 20 minutes, so that no payment page of the old values is offered again.
3. The operator changes the values in Northflank for the API **and** the worker, and restarts both.
4. Press Check again on one open payment. A normal answer: switch on again.

Never delete open payments because of new credentials. If a value leaked, change it first and follow
`CREDENTIAL_LEAK.md`; the steps above come second.

## Diagnostics without secrets

- Safe to share: our 20-digit number, the state, the reason, the last answer code, the trace id.
- Never share or store: the six values, a token, `x-hash`, a payment page address, the full return
  address, a raw EPS answer, a buyer's details.
- Logs show the return address without its query. If a log ever shows one, treat it as a leak.

## Comparing with the EPS dashboard

Each day, take "Per day" in the panel (Bangladesh days, before EPS's charges) and compare paid count and
gross amount with the dashboard, then the refunds. Differences:

- In EPS, not here: search our number. An open payment: Check again. No payment: write down EPS's
  number and ask EPS what it belongs to.
- Here, not in EPS: turn the switch off and call the developer. This must not happen.

The money that reaches the bank is the gross amount less EPS's charges and refunds, on EPS's
timetable. ecomsbd does not work that out: compare it in the dashboard and the bank statement.

## First use in production

Only after a release decision by the operator, and after the legal text has been reviewed
(`apps/web/lib/online-payment-terms.ts`). Release with the switch off, following `RELEASE_ORDER.md`.
Then one test shop: the operator buys the smallest pack with their own money, everything above is
checked once, and the operator refunds it. Only then the switch for all.
