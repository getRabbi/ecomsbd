# Runbook — Seller payment by bKash / Nagad TrxID (V4 WP2.5)

A seller sends the price of a credit pack, or of a marketplace fee invoice, or of a plan, to the
operator's own bKash or Nagad number and types the TrxID. Nothing is granted until an operator finds that TrxID in the
receiving wallet and approves it in the admin console. No bKash or Nagad API is
called: none is contracted, so the check is a person reading the wallet.

Code: `backend/app/billing/manual_payments.py` (service), `app/billing/jobs.py`
(seller notification), routes in `app/api/v1/billing.py` and `app/api/v1/admin.py`.
Table: `billing_payment_submissions` (migration `a42001`).

## Beside EPS

On the web a shop can also pay on EPS's page (`EPS_PAYMENTS.md`). Where both are on, EPS comes
first and TrxID is folded below it. TrxID is the fallback, and the only way in a directly
distributed APK:

- **Keep the receiving numbers saved the whole time**, also while EPS works. When EPS is down, switch
  `eps_payments_enabled` off and the TrxID form is the only one shown.
- A payment with method `EPS` in the list was approved by the system after EPS confirmed it. There
  is nothing to approve, and nobody can type an EPS number as a TrxID.
- One invoice can get a TrxID and an EPS payment. Decide the TrxID first; the steps are in
  `EPS_PAYMENTS.md`, "A TrxID and an EPS payment for the same invoice".
- A seller who already paid with EPS must not pay again by TrxID while that payment is being checked.

## Switches

| What | Where | Default |
|---|---|---|
| Feature | flag `manual_payments_enabled` (global or per shop) | off |
| Receiving numbers | Admin > Payments (`/admin/payments`, super admin only, audited); sellers see a change at once, no restart. Until a list is saved there once, `MANUAL_PAYMENT_ACCOUNTS` (JSON list, see `.env.production.example`) counts | empty |
| Packs | on sale only while the Pricing Book meters SMS and calls (`benefits.metered`) | off |
| Hidden anyway | any Play build (`X-Distribution-Channel: PLAY` or `DISTRIBUTION_CHANNEL=PLAY`, master spec §27.1) | — |
| Mobile builds | Every Flutter build sends `X-Distribution-Channel: PLAY` (Play, App Store) unless built with `--dart-define=ECOMSBD_DIRECT_BUILD=true` (a directly distributed APK) | store build |

So with `DISTRIBUTION_CHANNEL=DIRECT` on the server, the web Billing page and a
direct APK show the form, while Play / App Store builds never do. Setting the
server to `PLAY` hides it everywhere, the web included.

`GET /v1/billing/packs` returns the packs, the shop's credit, `available` and, when off,
`unavailable_reason`: `FEATURE_OFF`, `FREE_NOW` (nothing is metered yet) or `NO_ACCOUNTS`.
The seller pays with `POST /v1/billing/packs/pay`. The older
`/v1/billing/manual-payments/options` only tells installed apps that no plan is for sale.

## Daily review (the work queue)

1. `GET /v1/admin/payments?state=SUBMITTED` with an admin token holding
   `admin.billing_read` — oldest first. Each row: shop id, `purpose`,
   `pack` (as it was sold), `amount_paisa`, method, masked payer number, TrxID.
2. Open the receiving wallet (bKash / Nagad merchant or personal app) and find
   the TrxID. Check the amount equals `amount_paisa / 100` taka and the sender
   ends with the masked digits.
3. Found and matching → `POST /v1/admin/payments/{id}/approve` with
   `{"note": "seen in bKash app"}` (needs `admin.billing_grant`). A
   `CREDIT_PACK` is granted at once and lasts 90 days (`period_end`); a `MARKET_FEE`
   marks the invoice paid. Approving again returns the same row and grants nothing.
   A `PLAN` for the plan the shop has now adds its months to the paid end. A `PLAN` for another
   plan first turns the days left into days of the same worth, by the two monthly prices in the
   Pricing Book on the day of approval, rounded up to a whole day: a year of Growth is 120 days
   of Pro. The seller sees this before paying. It counts from the approval, so do not let a plan
   payment wait.
4. Not found, wrong amount or wrong sender → `POST /v1/admin/payments/{id}/reject`
   with `{"reason": "..."}`. **The seller sees the reason** — write it for them,
   in plain words, no internal detail.
5. The seller gets a `BILLING_PAYMENT_REVIEWED` notification (EN + BN; no TrxID,
   number or reason on the lock screen) once the worker delivers the
   `billing.manual_payment_reviewed` outbox event.

## Detection

- Queue growing: count of `state=SUBMITTED` older than 24 h.
- Duplicates: a seller reporting `TRX_ID_ALREADY_USED` (409). The TrxID is
  unique per method across every shop — look it up with
  `GET /v1/admin/payments?tenant_id=` for both shops before answering. A TrxID
  used by two shops is a fraud signal; do not approve the second.
- Audit trail: `billing.manual_payment_submitted / _approved / _rejected`
  (`GET /v1/admin/ops/audit?action=billing.manual_payment_approved`).

## Containment

- Stop new submissions: turn `manual_payments_enabled` off (repair
  `disable_provider_capability`, global or per shop). Existing rows can still
  be reviewed.
- Wrong receiving number published: correct or remove it on Admin > Payments. An empty list
  saved there stops payments even when `MANUAL_PAYMENT_ACCOUNTS` is set. Every change is in the
  audit as `admin.payment_accounts_set` (numbers masked).

## Recovery

- Approved by mistake: there is no "un-approve". Refund the seller
  from the wallet and record a support case; the pack stays until it ends.
- Rejected by mistake: the TrxID cannot be resubmitted (it stays used). Ask for
  the pack to be granted from the console with a reason that names the TrxID (calls:
  `POST /v1/admin/voice/credits/{tenant_id}/packs`).
- Notification missing: check the outbox event for the submission
  (`dedupe_key manual_payment:<id>:<state>`); re-delivery is safe (deduplicated).

## Verification (staging, gate G2)

1. Set a number on Admin > Payments, publish a metered Pricing Book version, flag on for a test shop.
2. From the web Billing page (or a non-Play Android build) send a small real
   payment, submit the TrxID; the row appears in `state=SUBMITTED`.
3. Approve it; `GET /v1/billing/packs` shows the pack under `credit`, and the notification
   arrives.
4. Write "manual payment approved end to end <date>" in the ledger Gates table.
