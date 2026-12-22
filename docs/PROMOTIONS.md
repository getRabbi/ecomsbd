# Promotions

Code: `backend/app/promotions`. `engine.py` one deal and its offer · `offers.py` what a seller sees
and types · `service.py` the admin's side · `stats.py` the math. Admin console: Promotions, Codes,
Review. The first three offers are written by a migration as drafts; an admin switches them on.

## Types

| Type | What it gives | Who gets it |
| --- | --- | --- |
| `WELCOME_DEAL` | a lower fee on the first deal (seeded: 0 %, up to ৳500, deals from ৳300) | new shops, one per person |
| `FEE_HOLIDAY` | a lower fee for some days (seeded: 7 days after signup, ৳1,000 in all) | new shops, one per person |
| `REFERRAL` | one deal at a lower fee for both shops (seeded: up to ৳300 each) | after the invited shop settles a ৳1,000 deal; see `runbooks/REFERRALS.md` |
| `COUPON` | a lower fee, SMS and calls, or a cheaper pack | who types the code, once per shop |
| `AD_BONUS` | SMS and calls for last month's creator deals | every shop; set in the Pricing Book, not here |
| `PLAN_TRIAL` | Growth free for 7 days (its fee, SMS and calls), seeded ACTIVE by migration a77001 | a shop on Free, once per person, after a phone check; deals over ৳50,000 during the trial are flagged for review, never refused |

- The welcome offer and the holiday need a phone proved by text first ("Verify your phone to
  unlock"). Without `PROMO_PHONE_PEPPER` nobody can prove one, and those offers are not shown. We
  keep a keyed hash and the last 2 digits, never the number.
- A pack discount works on the web only: Google Play sets its own prices.
- `FEE_HOLIDAY` is still a DRAFT: nobody gets it until an admin switches it on.
- The trial's days and plan come from the Pricing Book (`plans.starter.trial_days`). Its numbers
  (started, running, converted, flagged) are on Promotions and on Plans in the admin.
- An offer runs at most 180 days. Once it has started, only its dates, budget and words can
  change. For anything else, end it and make a new one.

## Best of: one offer per deal

Offers never add up. A deal gets the one that leaves the lowest fee. On a tie it uses what costs
the seller least to spend: first an automatic offer, then a referral reward, then a code. No offer
applies when the shop and the creator are the same people.

A deal's fee column is what is paid **after** the discount. `fee_discount_paisa` says what was
taken off and `promotion_id` by which offer.

## Budget

- Making a deal **sets aside** the most it can save. The same step checks the budget and the number
  of uses, so two deals at once cannot pass the last taka.
- Settling it **consumes** what was really saved and frees the rest. Calling it off gives all of it
  back. A commission contract consumes order by order, until its cap or the offer's end.
- At the limit the offer becomes `EXHAUSTED` and the operator is told. Raise the budget, then
  resume. It can never go below what is already promised.
- Every movement is a row in `promotion_ledger`, which is never changed.
- **Pause** stops new uses; deals already made keep their discount. **End** is final.

## The math

Amounts are for one use. The admin shows all of it while you write the offer.

- **C**, the most one use costs us. A fee offer: the cap. After 30 settled deals in 90 days, a
  welcome offer or a code uses the discount on the typical (median) deal. Before that the panel
  says "estimate — no deals yet". A holiday: the cap per shop. A referral: twice the cap, because
  both shops get it. SMS and calls: units × our cost. A pack: the discount on the dearest pack.
- **τ**, what we keep of each taka of deal value: `τ = f × (1 − v / (1 + v)) − f × c`, with the
  seller fee `f`, VAT `v` (it is inside the fee) and the cost of collecting `c`.
- **X = C / τ**, the extra deal value one shop must bring before the offer has paid for itself.
- **Worst case** = the smaller of the budget and uses × C.

Worked example, the seeded welcome offer at Free's fee: f = 15 %, v = 15 %, c = 1.5 %.

- τ = 0.15 × (1 − 0.15 / 1.15) − 0.15 × 0.015 = **0.1282**. We keep about ৳12.82 of every ৳100.
- C = ৳500, so X = 500 / 0.1282 = **৳3,901** of later deals per shop.
- With a typical deal of ৳2,000 the waived fee is ৳300, so C = ৳300 and X = **৳2,340**.
- On Growth (7 %) τ = 0.0598 and on Pro (5 %) τ = 0.0427: an offer to a shop on a plan costs
  less and takes longer to pay back. Until the Free 15 % date, Free is 10 % (τ = 0.0855).
- Worst case: 1,000 uses × ৳500 is ৳500,000, but the budget stops it at **৳50,000**.

After the start the panel shows what really happened: the cost so far, the fees those shops
brought in the 90 days after their first use, and the day that paid the cost back.

## Did it work: comparison group or advertised

- **With a comparison group** (`holdout_bps`, up to 50 %): that share of shops does not get the
  offer and is not shown it. A shop always lands in the same group. The lift is the share of shops
  with a later deal, with the offer minus without it, with a 95 % interval. It stays "not enough
  data" until both groups have 100 shops. This is the only way to know that the offer caused it.
- **Advertised** (on the public site and in `offers` of site-config): everybody who reads it must
  get it, so there is no comparison group; the form refuses both at once. The panel compares the
  4 weeks before with the first 4 weeks of it. That shows a change, not its cause.
- New and unsure: run it quietly with a comparison group first, then advertise.

## Review queue

A use that looks like the same people on both sides, or like an offer taken twice, is **HELD**. The
deal goes on and pays the normal fee; the seller reads "Discount under review". In the console:

- **Clear** gives the discount after all. Money already paid goes back to the wallet, or comes off
  the next fee invoice. Later orders of a contract get it at once.
- **Reject** frees the budget. The deal keeps the normal fee.

Both need a reason, which is audited. The list shows what a shop and a creator share by kind only,
never the value. Decide within a few days: a seller is waiting.
