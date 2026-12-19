# Pricing Book

Every price ecomsbd charges or gives away is one row in `pricing_versions`: the seller and creator
fee, the VAT rate, free SMS and calls, the ad bonus, the packs, fair use and our own costs. Code:
`backend/app/pricing`. The numbers are written in code only once, in `seed.py` (versions 1 and 2);
a test fails on a fee number anywhere else.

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
- **A deal keeps the fee it was made with**, also a commission contract with orders still to come.

## The 7-day rule

A change that costs a shop or a creator more needs 7 days' notice (`MARKET_TERMS_NOTICE_DAYS`).
The API refuses an earlier start and says the first possible day. These count as worse: a higher
fee, fewer free SMS or calls or a lower bonus, lower fair use, turning metering on, and a pack
that is dearer, smaller or gone. A change that is better for everyone may start at once. VAT and
our cost numbers are not compared: they change nothing anybody pays.

## The notice

- Every active shop gets an in-app notice and a push, in its own language, when a version is
  published and again on the day a scheduled one begins. It goes to who has `billing.manage`.
  Creators hear only about a change of the creator fee.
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
