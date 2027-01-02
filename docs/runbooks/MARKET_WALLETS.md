# Wallets for creators, and withdrawals sent by hand

A shop normally pays its creators itself (**DIRECT**, the default; nothing here changes it). A shop
set to **ESCROW** pays them from a wallet on ecomsbd. What a creator can withdraw was always paid in
by a shop first: nothing a shop still owes ever becomes a balance.

## What has to be on

| Setting | Where | Without it |
|---|---|---|
| `MARKET_PAYOUT_LEGAL_OK=true` | server settings | `PAYMENT_RAIL=manual` is refused at start |
| `PAYMENT_RAIL=manual` | server settings | no wallets, no withdrawals |
| `market_escrow_enabled` | panel, Switches | same, for everyone |
| shop mode `ESCROW` | panel, Shops, one shop | that shop pays straight |
| `eps_payments_enabled` | panel, Switches | no money can be added |

`MARKET_SETTLEMENT_MODE` stays unset (DIRECT). Setting it to ESCROW moves **every** shop.

## The way of the money

1. The shop adds money on Payments (web only), on EPS's page: ৳100 to ৳50,000, whole taka.
   EPS's own answer adds it, once; coming back from the page adds nothing.
2. An order with a creator: commission and fee are set aside. Too little in the wallet pauses the
   shop's listings until money comes in.
3. The return time is over: the commission goes to the creator's balance, the fee to ecomsbd.
4. The creator asks for a withdrawal (the least amount, days and fee are in the Pricing Book).
5. A person with a named sign-in and the right `admin.payout_send` sends it and writes the TrxID
   down: panel, Withdrawals. See `market_payout_watch.md` for the checks.

## A shop wants its free money back

1. Panel, the shop: how much is free (not set aside).
2. Refund a payment of at most that sum **in EPS**, then record it on Online payments. The free part
   leaves the wallet; the answer says how much was not free any more. EPS takes whole payments only.

## The switch goes off

Payments that were already made are still added. Balances stay and are shown. New withdrawals are
refused. Withdrawals that wait can still be sent or given back.

## An account that closes

Staff with `admin.payout_send` get the alert "An account with money is closing". Pay the money back
within the waiting time; the books keep the sum until then.
