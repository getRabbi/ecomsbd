# Pricing Book

Every price ecomsbd charges or gives away is one row in `pricing_versions`: the seller and creator
fee, the VAT rate, free SMS and calls, the plans, the ad bonus, the packs, the alerts, fair use and
our own costs. Code: `backend/app/pricing`. The numbers are written in code only once, in
`seed.py` (versions 1 and 2, and `plans_now` / `plans_later`); a test fails on a fee, plan or pack
price anywhere else.

## Plans

`plans` holds Free, Growth (code `starter`) and Pro: the price a month and a year (VAT included),
the fee on creator deals, SMS and calls a month, AI readings, priority support, the trial days and
whether it is on sale. Free's fee and benefits are also the top-level `seller_fee_bps` and
`benefits`, and the admin form keeps the two the same. Plans only lower the ad fee and add SMS,
calls and AI: the workstation is free on every plan.

| Plan | Month | Year | Fee | SMS / calls | AI |
| --- | --- | --- | --- | --- | --- |
| Free | ৳0 | — | 15 % (10 % until the scheduled date) | 50 / 20 | 1,000 |
| Growth | ৳499 | ৳4,990 | 7 % | 200 / 50 | 3,000 |
| Pro | ৳1,499 | ৳14,990 | 5 % | 600 / 200 | 10,000 |

Growth has a 7-day trial, once per person, after a phone check. SMS and calls are used in this
order: the plan's, the ad bonus, grants, then bought packs (oldest first). Packs: SMS 200 ৳100,
SMS 1,000 ৳450, Calls 100 ৳100, Calls 500 ৳450; they last 90 days and are not refunded.
`alerts.low_balance_pct` (20) warns a shop when it is low; `alerts.trial_review_paisa` (৳50,000)
flags big deals made on a trial for review. The admin preview shows, per plan, what a seller pays
and what we keep at ৳5,000–৳100,000 of deals, on the web and after Google's fee on Play, and the
break-even (Free → Growth ৳6,238, Growth → Pro ৳50,000).

## Change a number

Admin console → Pricing. You need the `admin.pricing_write` permission to change anything.

1. **Start a draft.** It copies the prices in force. There is one draft at a time.
2. Edit it. The preview shows the last 90 days at both prices: revenue, what benefits cost, how
   many shops would pay more, and which changes count as worse for somebody.
3. **Publish** with a reason (it is audited): now, or on a day you choose. One version may wait for
   its day. Publishing another asks you to withdraw the waiting one.
4. A pack price changed? Change it in Google Play too. Play has its own prices.

What happens next, without a deploy:

- New deals use the new numbers from the start time on. The public site, the calculator and the
  apps read them from `GET /v1/public/site-config`. The words in the site's static HTML follow at
  the next site build.
- **A deal keeps the fee it was made with.** A commission contract's later orders pay the lower of
  that fee and the shop's plan fee on the day of the order: an upgrade lowers it, a downgrade
  never raises it.

## The withdrawal fee

`payout_fee_bps` (0 to 1000, default 0) is what ecomsbd keeps when a creator withdraws from their
ecomsbd balance, VAT included: 250 is 2.5 %. Nothing is taken from a deposit, from a shop's refund,
or when a shop pays the creator directly, so it has no effect while shops pay directly.

- A withdrawal keeps the fee of the moment it was asked for (`fee_bps`, `fee_paisa` on
  `market_rail_operations`). It is taken only when the money is sent; a failed one gives all of it
  back. The minimum is checked before the fee.
- While it is 0 the key is left out of the stored body, and every text stays as it is. Above 0 the
  app, the phone and the site write the live rate. The site's search descriptions follow at the next
  site build: run one on the day the fee begins.
- Once a version with this fee is published, the API cannot go back to a build from before the key:
  the old code refuses a body it does not know.

## The 7-day rule

A change that costs a shop or a creator more needs 7 days' notice (`MARKET_TERMS_NOTICE_DAYS`).
The API refuses an earlier start and says the first possible day. These count as worse: a higher
fee, fewer free SMS or calls or a lower bonus, lower fair use, turning metering on, a pack
that is dearer, smaller or gone, and a plan that is dearer, has a higher fee or gives less. A plan
newly on sale is never worse. A change that is better for everyone may start at once. VAT and
our cost numbers are not compared: they change nothing anybody pays.

## The notice

- Every active shop gets an in-app notice and a push, in its own language, when a version is
  published and again on the day a scheduled one begins. It goes to who has `billing.manage`.
  Creators hear only about a change of the creator fee or the withdrawal fee, and shops never
  about those two alone.
- It says the day, the old and new fee, and the free SMS and calls when those begin to count or
  change. Wording: `_pricing_changed` in `backend/app/notifications/templates.py`.
- Versions 1 and 2 were written by the migration, which tells nobody. **Tell shops now**, beside
  the version in force, sends that notice once.

## Roll back

History → **Roll back to this** publishes the old numbers as a new version. Versions are never
edited or deleted. The 7-day rule holds here too: going back to a higher fee needs notice. To undo
a version that is still waiting for its day, publish the prices in force again and choose to
withdraw the waiting one.

## Check it

- `GET /v1/fees/quote?amount=200000` → the fee on a ৳2,000 deal, in paisa.
- `GET /v1/public/site-config` → `pricing.version`.
- The worker marks a scheduled version every five minutes; the prices themselves apply from the
  start time even when the worker is late.
