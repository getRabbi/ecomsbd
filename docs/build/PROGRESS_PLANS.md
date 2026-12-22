# Plans, Free 15 %, SMS/call credits: build ledger

Brief: `docs/build/PLANS_PROMPT.md` (Part 1 = the decisions, final) · Base: main `4166c00` · **One branch (`plans/all`), one draft PR ("Plans, Free 15 %, SMS/call credits"), one merge, in Q5**

## Now

**Released (2026-12-22).** PR #188 merged (main `60fe268`); production at a77001; plans on sale (version 4); Free 15 % and the SMS/call limits scheduled for 1 January 2027, 00:00 BDT (version 5); the notice sent. Left: the operator actions below.

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| Q0 | Map (no code) | done | "plans: Q0 map" |
| Q1 | Backend: plans in the book, fee per plan, credits, trial, payments | done | "plans: Q1 backend" |
| Q2 | Admin: pricing plans + preview, subscriptions, grants, trial stats, CEO numbers | done | "plans: Q2 admin" |
| Q3 | Seller UI (web + phone), `/fees` | done | "plans: Q3 seller UI" |
| Q4 | Every fees document says the same thing | done | "plans: Q4 docs and Terms" |
| Q5 | Rebase, full suites, Play products, the one merge, production checks, notice | done (Play products: operator) | 2 fixes, merge `60fe268` |

## Process (from the brief's WORKING RULES)

- One branch `plans/all`, one DRAFT PR. Each phase: one commit + push, no merge, no deploy until Q5. CI runs on push; read it only in Q5.
- Targeted tests per phase. Each full suite once, in Q5. Long output through `tail -n 30`.
- Reuse P0–P8: `app/pricing`, `app/fees`, `app/promotions`, `app/credits` + `VoiceCreditPack`, `billing/providers`, `entitlements/catalog.py`. Never a second system.
- Money is integer paisa. Every number from the Pricing Book or a deal's snapshot; the fee-literal grep test also covers plan and pack prices.
- Compatibility: `/billing/plans`, `/billing/entitlements`, `/billing/packs` and the site-config keys keep their shape (fields are only added).
- Production is read-only until the Q5 merge. Shop counts stay out of this public repo (they go to the operator in chat).

## Q0 production numbers

Read 2026-12-22 in READ ONLY transactions (aggregates only) and, for the Play keys, as set/missing from the Northflank group. Alembic `a76001`.

| Asked | Answer |
| --- | --- |
| Active Pricing Book version | **2**, ACTIVE since 2026-12-19 13:12 BDT: Free fee 1000 bps, not metered, packs SMS_200 ৳100, SMS_1000 ৳500, CALLS_100 ৳100, CALLS_500 ৳500 |
| SCHEDULED version (D1) | **3**, from **2027-01-01 00:00 BDT**: the same as 2 with `benefits.metered = true` (50 SMS / 20 calls). Already announced to every shop. |
| Play API client live? | **No.** `PLAY_PACKAGE_NAME` is set (not the `com.example` default); `PLAY_SERVICE_ACCOUNT_JSON`, `PLAY_PRODUCT_PLAN_MAP` and `PLAY_RTDN_SHARED_SECRET` are **missing**; no `play_billing_enabled` flag row (default off). Subscriptions also have no transport in code (below). |
| Subscriptions not on free | **0.** Every row is `free` / ACTIVE / `manual_admin`. |
| Pack sales so far | **0.** No SMS or voice pack row of any source, no payment submission (sales start with version 3). |
| Shops' 30-day deal value (calculator default) | **0 settled creator deals** in the last 30 days, and also 0 in 90 days. So the default must fall back (decision Q-D3). |
| Promotions | WELCOME_DEAL ACTIVE, REFERRAL ACTIVE, FEE_HOLIDAY DRAFT |

## Seams (where Q1–Q3 plug in)

### Fee numbers
- `app/fees/rates.py:28` `current(db)` → one rate for every shop. Callers: `api/v1/pricing.py:45` (fee quote), `discovery/features.py:251`, `hire_campaigns/swarm.py:145`, `hires/service.py:323`, `market/advisor.py:192`, `market/contracts.py:469`, `market/sponsorships.py:314`, `promotions/offers.py:310` and `:460`. Q1 adds `seller_fee_bps(shop, at, deal_type)` and these pass the shop.
- `app/fees/rates.py:40` `contract_fee_bps(db, contract)` → the stored rate for life. Callers: `commissions/service.py:259`, `promotions/service.py:360`. Q1: lower of stored and the shop's plan rate that day (Part 1 §1.5 rule 2).
- `app/fees/quote.py` is pure (`quote(creator_paisa, rates, …)`); it needs only a `Rates` with the plan's bps. `pricing_version` is on the quote; the plan code must be stored on the deal next to `seller_fee_bps`.
- `app/pricing/schema.py`: `PriceBody` has one `seller_fee_bps`, `benefits` (metered, sms_segments, auto_calls), `fair_use`, `packs`, `cost_basis` (sms, call, collection_bps). `changes()` is the worse-for-users rule: extend to plans. `pricing/service.py` already has scheduling with `replace_scheduled` (used to replace version 3).
- Also read the book: `site/config.py:223` (site-config `pricing`), `api/v1/billing.py:168` `list_plans`, `:540` `list_packs`, `promotions/stats.py:96/:142`, `pricing/impact.py`, `credits/jobs.py:73` (ad bonus).

### Plans and entitlements
- `entitlements/catalog.py` `plan_catalog(body)`: all three codes map to the same `workstation(body)` values, price 0, name `code.title()`. Q1: per-plan SMS / calls / AI fair use from `body.plans`, the rest of the workstation unchanged (unlimited on every plan).
- `entitlements/service.py:210` `plan_for(tenant)` = subscription's plan code + the active book. Every enforcement path reads it, so plan-specific numbers land everywhere through this one function.
- `PlanCode` stays `free` / `starter` / `pro`; Growth is `starter`.

### Google Play (`billing/providers/google_play.py`)
- Subscriptions: `PlayApiClient` (`:92`, get_subscription / acknowledge / revoke) is a **port with no implementation**; `availability()` (`:127`) reports `TRANSPORT_NOT_IMPLEMENTED` even with keys. `verify_purchase`, `_interpret` (subscriptionsv2-style fields: `subscriptionState`, `lineItems[0].expiryTime`, `acknowledgementState`), `acknowledge`, `cancel_subscription`, `sync_subscription`, `refund` exist on top of the port.
- RTDN: `parse_webhook` (`:465`) maps types 1–13 to RECOVERED/RENEWED/CANCELLED/STARTED/ON_HOLD/GRACE/RESTARTED/PLAN_CHANGED/REVOKED/EXPIRED; product → plan via env `PLAY_PRODUCT_PLAN_MAP` (`_plan_for_product`, `:528`). No offers / free-trial / price-change handling exists.
- One-time products (packs): `play_products.py` `GooglePlayProducts` is a real client (products.get / consume, v3), wired by `registry.py:94` `_live_products` once a service account is set.
- Q1: implement the subscriptions transport next to `GooglePlayProducts` (same auth), map products from the book's plan codes (not only env), read the trial offer, keep everything behind `availability()`.

### SMS / call limits as the seller sees them today
- Meter order: `credits/packs.py:49` ranks AD_BONUS 0, PROMO 1, **everything else 2**, so an ADMIN_GRANT is spent with the bought packs, oldest first. Part 1 §1.3 puts grants (coupon or admin) before bought: Q1 moves ADMIN_GRANT to rank 1.
- `credits/sms.py` `reserve` (monthly benefit → packs). Callers: `messaging/jobs.py:72` (message → FAILED `NO_SMS_CREDIT`), `notifications/delivery.py:671` (`EntitlementRequiredError`, `details.reason = quota_exhausted`, text "buy a pack on the Workstation page"), `confirmations/links.py:351` (undelivered `NO_SMS_CREDIT`).
- **Campaigns do not pause on no credit**: each SMS fails on its own and the campaign keeps going. Pauses today only on `engine.ready` blockers (`messaging/campaigns.py:401`, `campaign_jobs.py:43`). Q1 adds `PAUSED_NO_CREDIT` + resume on top-up.
- Auto-calls: `confirmations/calls.py:403` → `Cause.NO_VOICE_CREDIT` → the seller's manual queue (`manual.py:461`). Keep it. Web text `lib/auto-call.ts:117/150`; phone maps `ENTITLEMENT_REQUIRED` in `core/api/api_error.dart:38`.
- No seller low-balance warning exists. The only "low balance" is the operator's provider-balance push (`voice/awaj_flow.py:410`).
- `credits/state.py` `credit_state` gives per kind: included, used, remaining, open packs. Q1 builds `balance(shop)` (per source, total, days left) on it.

### Admin grants
- Backend: `POST /admin/sms/credits/{tenant}/packs` and `/admin/voice/credits/{tenant}/packs` exist (`api/v1/admin.py:732`, `:774`), permission BILLING_GRANT, audited. They do **not** write a `promotion_ledger` GRANT (`promotion_id` is nullable, so they can).
- Web: the grant form is on `/admin/coupons` (`app/admin/coupons/page.tsx:211`), not on the shop page. Q2 adds the shop page action with a required reason.

### Payments
- `billing_payment_submissions.purpose` already has `PLAN` (for `months`; "not sold since the fees program", `billing/models.py:501`), next to `CREDIT_PACK` and `MARKET_FEE`. Q1 reuses it for monthly / yearly.

## Decisions

From the brief (Part 1 is final). Defaults chosen in Q0, open to the operator:

- **Q-D1 — The 15 % date.** Version 3 (D1) starts 2027-01-01 00:00 BDT. The 7-day rule needs the Free 15 % notice by **2026-12-24 23:59 BDT** (= before 2026-12-25 00:00) for both to start on 1 January. If the Q5 notice goes later, **both move to the next 1st at least 7 days after the notice** (1 February 2027 if sent by 24 January), by publishing a replacement with `replace_scheduled`, and shops are told the new date. If Q5 happens after 1 January, version 3 is already live, and Free 15 % takes the next 1st at least 7 days after the notice. The service refuses any worse version under 7 days, so the date is computed at publish time, never hard-coded.
- **Q-D2 — Two versions.** (a) Published at once (better for users): plans on sale (Growth 7 %, Pro 5 %), SMS_1000 and CALLS_500 at ৳450; Free stays 1000 bps. (b) Scheduled: Free 1500 bps (top-level `seller_fee_bps` mirrors the free plan) + metering, on the Q-D1 date.
- **Q-D3 — Calculator default.** No shop has a settled deal in 30 (or 90) days. When a shop has none, the calculator starts at **৳10,000 a month** (between the two break-evens, so it shows what Growth saves) and says it is an example.
- **Q-D4 — Play.** The Play client is not live: build the subscriptions transport behind `availability()`; Android shows "Subscribe on web" until the key exists. Android never links to an outside payment.

- **Q-D5 — Free's numbers are the top-level ones.** A body without `plans` (v1, v2, D1) has a Free plan made from its top-level fee and benefits, so the two are never compared twice: `changes()` reports `seller_fee_bps`, not also `plans.free.seller_fee_bps`. A plan newly on sale is never "worse".
- **Q-D6 — Commission orders take the lower rate.** Each delivered order of an open contract pays `min(stored, plan rate that day)` (§1.5 rule 2): an upgrade lowers an open contract, a downgrade does not raise one. Sponsored posts and hires keep their stored rate. `test_a_deal_keeps_the_rate_it_was_made_under` now expects this.
- **Q-D7 — The trial review flag** is a `promotion_ledger` HOLD row (type PLAN_TRIAL, amount 0, the deal in `context`), over `alerts.trial_review_paisa` (৳50,000) while the shop is on TRIAL. Nothing is refused or held back.
- **Q-D8 — A shop with no allowance at all** (calls 0, no packs) still hears "0 left" once a month the first time a spend is refused.

- **Q-D9 — The admin form keeps what it does not show.** Before Q2 the draft form rebuilt the body from its fields, so saving a draft would have dropped `plans` (removing Growth and Pro). The form now carries plans, and the optional numbers (`cost_basis.play_fee_bps`, `alerts.*`) are sent only when the book had them or the admin changed them, so an old book round-trips unchanged.
- **Q-D10 — The CEO numbers, as counted.** Active seller = a settled creator deal in 30 days. Churn = paid plans running 30 days ago that have ended since. Ad value = settled deals 90 days before vs after the first verified plan payment, only for shops paid ≥ 90 days ago (at most 200). A trial converts when the shop pays for a plan after the trial began. The grant action is on each `/admin/subscriptions` row (the web admin has no shop page) and still on Codes and credit.

## Operator actions

1. (Q5) Play Console: subscriptions `growth_monthly`, `growth_yearly`, `pro_monthly`, `pro_yearly` at the Pricing Book prices, and the Growth 7-day free-trial offer; change `sms_1000` and `calls_500` to ৳450.
2. (Q5) Play service account key into `PLAY_SERVICE_ACCOUNT_JSON`, the RTDN secret and topic. Until then Android shows "Subscribe on web".
3. (Q4) The Terms fee lines, EN + BN, changed in `apps/web/app/terms/content.ts` §3 (date now 22 December 2026). Please read them before Q5:
   - EN ¶1 "There is no monthly plan." → "Optional Growth and Pro plans, paid monthly or yearly, only lower the fee and add SMS, calls and AI order readings; a plan does not renew by itself."
   - EN ¶2 "pays ecomsbd 10% of that amount on top. VAT is included in the 10%." → "pays ecomsbd a fee on top of that amount: 15% on Free (10% until the date we announce in the app at least 7 days before), 7% on Growth and 5% on Pro. VAT is included in the fee."
   - EN ¶4 "Later, each month may include a free amount, and you may buy a pack if you need more." → "Later, each month includes an amount that depends on your plan, and you may buy a pack (top up) if you need more."
   - EN ¶5 adds "; later orders of a commission deal pay the lower of that fee and your plan’s fee on the day."
   - BN: the same four lines (¶1 "কোনো মাসিক প্ল্যান নেই।" → the optional plans sentence; ¶2 "১০%" → "ফ্রি প্ল্যানে ১৫% (… তারিখ পর্যন্ত ১০%), গ্রোথে ৭% আর প্রো-তে ৫%"; ¶4 the plan amount and top-up; ¶5 the lower-fee clause).
4. (Q5) Done: the notice went with version 5's publish on 2026-12-22, so Q-D1 holds (1 January 2027).
5. (after Q5) Plans cannot be bought on web yet: the flag `MANUAL_PAYMENTS_ENABLED` is off and `MANUAL_PAYMENT_ACCOUNTS` (the bKash/Nagad numbers that receive money) is not set on production. Shops see the plans with Upgrade greyed out. The same two settings open the ৳450 packs once SMS/calls are counted (1 January).
6. (after Q5) The Growth trial needs a phone proved by SMS code; try it once with a real phone on a test shop (start, then end after 7 days or by the admin list).

## Log

- 2026-12-22 · Q5 · Release. Rebase: none needed (main `4166c00` already in the branch). Full suites once, in CI on `745b3ed`: backend SQLite + PostgreSQL (4 shards each), web, Flutter (format, analyze, test), secret scan, backup drill: all green after two fixes (`7b300bc` the hire tests' fee stub takes the shop; `745b3ed` phone copy passes the no-upsell guard, paid-plan test is ON_PLAN). Rollback point: main `4166c00`, Northflank build `able-soap-9549`, web `ee6c6cc8`, site `3425b253`. Backup (CSV, public schema, revision a76001) before the migration; a76001 → a77001 in 8 s; API + worker build `chilly-writer-2944` (`60fe268`) ready in 63 s, no rollback; web `a0cf7a23`, site `ba67aded`; Northflank CI/CD back on. Pricing through the admin API, the same steps as `publish_plans`: version 4 ACTIVE now (plans on sale, `SMS_1000`/`CALLS_500` ৳450, Free 10 %; it replaced the scheduled version 3), version 5 SCHEDULED 2027-01-01 00:00 BDT (Free 1500 bps + metered); each publish queued the in-app/push notice to every shop. Checks: public quote 10 % on version 4; site-config has the plans, ৳450 packs and `next` = 15 % on 1 January; `/fees` and `/bn/fees` show the plans and the calculator; the release test shop's workstation (1440 and 390) shows the banner, the plans, the trial's phone step and the credits, with no API errors. Not checked on production: a Growth shop's 7 % quote and the trial start/end (no shop is on Growth; the trial needs a real phone), the 0-credit Top up path (nothing is counted before 1 January); covered by the tests. 10-minute watch: 76/76 requests 200 (health, app, site, `/fees`, `/bn/fees`, site-config, quote).
- 2026-12-22 · Q4 · Docs: `FEES_PLACEMENTS_PROMPT.md` (dated "superseded in part" note; §1.2 Free 15 %, plans, ৳450 packs, alerts; τ 0.1282 / 0.0598 / 0.0427 and break-evens; §1.3 plans only lower the fee; meter order; §1.4 X at τ 0.1282 = ৳2,340 / ৳7,800 / ৳4,680 and PLAN_TRIAL), `PROGRESS_FEES.md` D9, `PRICING_BOOK.md` (Plans section, lower-rate rule, plan changes count as worse), `PROMOTIONS.md` (PLAN_TRIAL row, FEE_HOLIDAY still DRAFT, worked example at τ 0.1282), `WORKSTATION.md` (plans, credits, Top up). Terms §3 EN + BN (lines in Operator actions 3). Grep test `no copy says 10 % where it means the Free fee` (web `fees.test.mjs`; buyer "10% off" and the Terms' "10% until" are allowed). Tests: `fees.test.mjs` 13/13.
- 2026-12-22 · Q3 · Seller UI. Web: `/workstation` Plans card (3 plans, current plan and end, monthly/yearly, Growth trial with the phone check, TrxID pay on web, "Subscribe on web" with no link on Play), the calculator (shop's last 30 days, else ৳10,000 as an example), credit bars per source with days left, `#top-up`; Top up on every limit error, the SMS composer and settings, auto-call settings, campaigns paused `PAUSED_NO_CREDIT`, the order panel's call, the low-balance notice; FeeBreakdown save line and the "From {date}" banner (also seller home); `/fees` + `/bn/fees` plans table, calculator, credits table and the "workstation is free" line, all from site-config. Phone: `data/billing/plans.dart` (same math as `lib/plans.ts`), `PlansCard`, `PlanCalc`, `CreditBars`, `TopUpButton`, `FeeChangeBanner`, `PlanSaveLine`; `openTopUp` opens Workstation on the packs from the limit error, the low-balance notice, campaigns and the auto-call switch. Tests: web `plans.test.mjs` 7, `fees`, `notification-labels`, `admin-promos` and 17 related suites (143 pass), tsc and eslint clean; Flutter `plans_screens_test.dart` (calculator at ৳5k/20k/60k, save line only when it saves, banner only before the date, credit bars and days left, Top up paths, trial, TrxID, Play has no link; 360×800 EN + BN).

- 2026-12-22 · Q2 · `/admin/pricing`: plans table with the rules in words, Alerts and Play-fee fields, the plan preview (break-evens, seller pays / we keep at ৳5k–100k, web and Play, shops cheapest per plan, shops that would save). `/admin/subscriptions` (new, menu "Plans"): the 3 CEO numbers, the trial card (also on Promotions), the list with "Give SMS or calls" per row. API `/admin/plans/{subscriptions,trial,numbers}`; the draft preview gains `plans`. Tests: backend `test_plans.py` (preview at G=30,000 = 3,846 / 2,160 / 2,294, within ৳2; grant audited; fixture in sync), `test_pricing.py`; web `admin-promos.test.mjs` 10/10; tsc and eslint clean. Screenshots: taken with Q3's batch.
- 2026-12-22 · Q1 · Plans in the Pricing Book (`PlanTerms`, `plans_now`/`plans_later`, `publish_plans` with the 7-day `change_date`), fee per plan (`fees/rates.py`, deals store `seller_plan_code`), entitlements from the plan, credits (`credits/balance.py`: four sources, days left, 20 %/0 warnings; campaigns `PAUSED_NO_CREDIT`; `top_up` on every limit error; admin grants in the ledger), PLAN_TRIAL (migration a77001 seeds it), web plan payments with 3-day grace + reminders (`billing/plans.py`, hourly cron), Play subscriptions transport + the four products. Targeted tests: pricing, credits, entitlements, voice credits, billing, manual payments, promotions (+api), smart alerts, site public, campaigns, messaging (+sms), hires, sponsored, swarm, promotion deals, market deals, referrals, migrations (round trip), new `test_plans.py` (20). mypy: only the 9 errors already on base.
- 2026-12-22 · Q0 · production map (read-only) and the code seams written; branch `plans/all` from main `4166c00`; brief copied to `docs/build/PLANS_PROMPT.md`. No code changed, so no tests were run. Checkpoint saved — start a new session with Prompt B.
