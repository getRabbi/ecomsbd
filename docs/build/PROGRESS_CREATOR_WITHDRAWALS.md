# Creator withdrawals: wallets that can be filled (2 January 2027)

The withdrawal side was built in the Creator Studio work (rules, desk, TrxID once, give back). Two
things were missing before it could be switched on:

1. **No shop could put money in.** The hand-sent rail has no deposits. Now a shop in ESCROW mode adds
   money on EPS's page (`PaymentPurpose.MARKET_WALLET`, `app/market_ledger/wallet.py`). It goes the
   one way of every online payment: started once per click, delivered once by EPS's answer, to a
   person when something does not fit. Recorded refunds take back only what is still free.
2. **Switching it on hid what shops owe.** Every creator became an "ESCROW" creator. Now
   `settlement_mode` is ESCROW only for a creator with money that went through a wallet, and the new
   `withdrawals_open` says that withdrawals exist. The web shows the balance and "Due from sellers"
   side by side.

Also in this release:

- Staff are told when an account closes with money in it.
- The pack list reads four tables in two questions instead of four.
- PRs #237 to #240 (last Home for Studio and phone, YouTube fixes).

- **Payments nobody answered.** Silence settles a payment after 7 days only when the shop gave a
  TrxID or a screenshot; "bKash" alone, or nothing, waits for the creator or for support (admin,
  "No answer in 7 days"). On day 5 the creator is asked once more (`STATEMENT_UNANSWERED`).
- **Pasted orders.** "Total bill 1200/-", "সর্বমোট ১২০০", "200 taka bkash korchi" and "advance disi
  200" are read as money, never as a product.

No migration. DIRECT stays the default, and no shop is moved by the release.

## Released, 2 January 2027

PR #242, main `8fc21f98`, migration head unchanged (`a94001`). API and worker 07:49 UTC, web and site
07:51 UTC. On since 07:58 UTC: `PAYMENT_RAIL=manual`, `market_escrow_enabled` and
`market_disputes_enabled` for everyone. Only the release test shop is in ESCROW mode. Pricing Book
version 6 starts the withdrawal fee of 2.5 % on 10 January 2027, after the 7 days of notice; the
least amount (৳1,000) and the 7 days between two withdrawals do not change.

Found while checking the live site: the Fees page announced "New prices from 10 January" with the
seller fees, which stay, and did not name the withdrawal fee. The notice now names only what changes.

## Not done here

- The phone app shows one of the two views; both side by side needs a store build.
- Words about hires with a wallet still name a "payment partner". Change them before hires and
  wallets are on together.
- LEGAL REVIEW REQUIRED: Terms, section 3, the paragraph on wallets.
