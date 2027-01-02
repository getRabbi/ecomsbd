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

No migration. DIRECT stays the default, and no shop is moved by the release.

## Not done here

- The phone app shows one of the two views; both side by side needs a store build.
- Words about hires with a wallet still name a "payment partner". Change them before hires and
  wallets are on together.
- LEGAL REVIEW REQUIRED: Terms, section 3, the paragraph on wallets.
