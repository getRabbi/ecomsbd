# Runbook — Shop referrals (V4 WP7.4, reward since the fees program P4)

A shop shares its code. Another shop enters it before its first settled creator deal. When
that shop settles a deal of the promotion's minimum (seeded: ৳1,000) with a creator it is
not linked to, **both shops get one deal at the promotion's lower fee** (seeded: 0 %, at
most ৳300 each). A shop may also enter a creator's `@handle`: the shop gets the same deal,
the creator the usual 30-day visibility boost. No plan time and no money is given.

Code: `backend/app/referrals/` (`service.py` codes and joining, `rewards.py` the hourly
reward, called by `promotions_hourly` in `app/promotions/jobs.py`), routes
`app/api/v1/referrals.py` and `GET /v1/admin/referrals`. Web: `components/Referral.tsx`.
Tables `referral_codes`, `referrals`, `market_referrals` (a creator's), `promotion_claims`
(the reward a shop holds).

## Switches

| What | Where | Default |
|---|---|---|
| Feature + kill switch | flag `referrals_enabled` (global or per shop) | off |
| The offer: rule, cap, budget, dates | the REFERRAL promotion in the admin console (one runs at a time) | draft |

`GET /v1/referrals` says `available`, and when off `FEATURE_OFF` or `NO_OFFER`.

## How it works

1. **Code** — `POST /v1/referrals/code` (owner): 8 characters, no 0/O/1/I/L, one per shop.
2. **Join** — `POST /v1/referrals/apply {"code"}`. Refused with `details.code`:
   `REFERRAL_CODE_INVALID`, `REFERRAL_CODE_UNKNOWN` (also a shop that is not active),
   `REFERRAL_OWN_SHOP`, `REFERRAL_SAME_OWNER`, `REFERRAL_CYCLE` → 422;
   `REFERRAL_ALREADY_APPLIED`, `REFERRAL_AFTER_FIRST_DEAL` → 409. The same code again → 200.
   10 tries per shop per hour.
3. **Reward** — hourly. A PENDING referral whose new shop has settled a large enough deal:
   * the two shops are run by the same people (owner, phone, email, device) → `VOID` / `LINKED`;
   * otherwise both shops get a claim `referral:<id>:<shop>` (unique, good for 90 days), a
     notice, and the audit action `referral.rewarded`. The row becomes `REWARDED`;
   * the referrer's shop is not active → its credit is `HELD` / `SHOP_NOT_ACTIVE`; the new
     shop still gets its own;
   * the budget cannot pay for both, or the flag or the offer is off → it waits.
4. **Use** — the next deal where it is the best offer takes it (`docs/PROMOTIONS.md`).

The referrer sees states and dates only, never the other shop's name.

## Detection

* `GET /v1/admin/referrals?state=REWARDED` or `?referrer_credit=HELD` (`admin.billing_read`).
* Log lines `referral reward waits: no budget` and `referral reward failed` (ids only).
* Abuse: many referrals from one shop whose new shops make one deal and stop. Uses that look
  like it are held in the console's review queue.

## Containment

* Stop new rewards: pause the promotion, or turn `referrals_enabled` off. Pausing also stops
  the use of rewards already given; ending the promotion does not.
* One shop: a per-shop `referrals_enabled=false` row for the new shop.

## Verification (staging)

1. Turn `referrals_enabled` on and activate the REFERRAL promotion.
2. Shop A makes a code; shop B (another owner) enters it.
3. B settles a deal of ৳1,000 or more with a creator. Within the hour both shops get the
   notice, and `GET /v1/promotions/mine` lists a `REWARD` for each.
4. The next quote of either shop shows the lower fee.
