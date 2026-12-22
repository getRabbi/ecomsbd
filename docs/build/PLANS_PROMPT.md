# ecomsbd — Optional plans + Free 15 % + SMS/call credits (one prompt, v2)

Checked on main `4166c00` (2026-12-21). The fees work (P0–P8) is live: a flat 10 % fee, a free workstation, the Pricing Book, promotions and SMS/call packs.

This prompt changes three things:
1. The Free fee becomes **15 % (VAT included)**.
2. Optional **Growth** and **Pro** plans lower the fee.
3. SMS and calls run on **credits that a seller can top up** when they run out.

It also updates every fees document so they say the same thing.

How to use it:
1. Put this file in the repo as `docs/build/PLANS_PROMPT.md`.
2. Paste **Prompt A** into Claude Code.
3. After every "Checkpoint saved", start a new session and paste **Prompt B**.

There is one branch and one merge, at the end.

---

## Part 1 — Decisions (defaults; every number lives in the Pricing Book, and the admin can change it from `/admin/pricing`)

### 1.1 What stays the same

- **The workstation stays free and unlimited for everyone**: orders, courier accounts, team, reconciliation, Autopilot and the rest. The P8 notice promised this.
- A plan buys only:
  - a lower ad fee;
  - more SMS and calls every month;
  - higher AI fair use;
  - priority support.
- The ad bonus and promotions work the same on every plan. The welcome offer's 0 % still beats every plan.

### 1.2 The plans

| | **Free** | **Growth** | **Pro** |
| --- | --- | --- | --- |
| Monthly price (VAT incl.) | ৳0 | **৳499** | **৳1,499** |
| Yearly price (2 months free) | — | ৳4,990 | ৳14,990 |
| **Ad fee** on top of the creator price, VAT incl. | **15 %** | **7 %** | **5 %** |
| SMS / calls included every month | 50 / 20 | 200 / 50 | 600 / 200 |
| AI parse and AI helpers a month (fair use) | 1,000 | 3,000 | 10,000 |
| Support | normal | priority (same day) | priority (same day) |
| Free trial | — | **7 days, once per person** (phone OTP) | — |

The plan codes in the database stay `free`, `starter` and `pro`. Growth is `starter`, shown as "Growth".

### 1.3 SMS and call credits

**What is spent, in order:**
1. the plan's monthly SMS/calls (reset on the 1st, 00:00 Asia/Dhaka, no carry-over);
2. the ad bonus (+50 SMS and +10 calls per ৳1,000 of deals settled last month; capped at 1,000 SMS and 200 calls);
3. credit grants (coupon or admin);
4. bought credits, oldest first.

A shop on its own SMS or voice provider is never metered.

**Top up when it runs out.** Credits are bought as packs; this is the pack system already live, kept and made easier to reach.

| Credit | Pack | Price (VAT incl.) | Per unit |
| --- | --- | --- | --- |
| SMS | 200 | ৳100 | ৳0.50 |
| SMS | 1,000 | ৳450 | ৳0.45 |
| Calls | 100 | ৳100 | ৳1.00 |
| Calls | 500 | ৳450 | ৳0.90 |

- The bigger packs are 10 % cheaper, so a busy seller buys once instead of five times.
- Credits last 90 days, and unused credits are not refunded (D8).
- Payment: web through bKash TrxID; Android through Google Play one-time products.
- The 1,000-SMS and 500-call packs drop from ৳500 to ৳450. That is better for sellers, so it can publish at once. Play prices must be changed to match.

**Make running out impossible to miss:**
- a warning when what is left of the month (all sources) falls to **20 %**, and again at **0**;
- in-app + push, once each per month;
- each warning has a "Top up" button;
- "about N days left at your usage" on the workstation page, from the last 7 days' average.

**When everything is used up:**
- SMS stop. A queued campaign pauses with "Out of SMS — top up to continue" and resumes after a top-up.
- Auto-calls fall back to the manual confirmation queue, as today when no credit is left.
- Nothing fails silently.
- Every limit error carries the Top up button.

**Admin can grant credits to a shop:**
- SMS (missing today: the P3 note said "not built") and calls;
- with a reason, audited, and written to the `promotion_ledger` as a GRANT.

### 1.4 The math (the admin preview and `/fees` show it)

**Seller, G = monthly creator-deal value.** A plan pays when the fee it saves beats its price:

- Growth vs Free: 499 / (0.15 − 0.07) = **৳6,238 a month**
- Pro vs Growth: (1,499 − 499) / (0.07 − 0.05) = **৳50,000 a month**

So:
- below ৳6,238, Free is cheapest;
- from ৳6,238 to ৳50,000, Growth;
- above ৳50,000, Pro.

The calculator recommends the plan with the lowest `price + fee × G`. It never recommends a plan that costs the seller more.

**ecomsbd, net per shop** = `subscription ÷ 1.15 − extra benefit cost + G × τ`, where τ = fee × (1 − 0.15/1.15) − fee × 0.015.

| Plan | Fixed net | τ |
| --- | --- | --- |
| Free | ৳0 | **0.1282** |
| Growth | ≈ ৳365 | **0.0598** |
| Pro | ≈ ৳1,011 | **0.0427** |

The extra benefit cost is 150 SMS × ৳0.35 + 30 calls × ৳0.55 for Growth, and 550 × 0.35 + 180 × 0.55 for Pro.

| G | Seller pays: Free / Growth / Pro | ecomsbd nets: Free / Growth / Pro |
| --- | --- | --- |
| ৳5,000 | 750 / 849 / 1,749 | 641 / 664 / 1,225 |
| ৳10,000 | 1,500 / 1,199 / 1,999 | 1,282 / 963 / 1,438 |
| ৳30,000 | 4,500 / 2,599 / 2,999 | 3,846 / 2,160 / 2,293 |
| ৳100,000 | 15,000 / 7,499 / 6,499 | 12,819 / 6,347 / 5,284 |

**What this means (the CEO view):**
- **Free at 15 % is the most profitable rate per taka of deals.** Casual sellers who stay Free pay for the free workstation.
- **Almost every active seller (≥ ৳6,238 a month) should take Growth.** In practice "৳499 + 7 %" becomes the real price of serious use. That gives ecomsbd money every month in advance and sellers who stay.
- A subscriber earns ecomsbd less per taka of deals than a Free seller. That is the price of keeping the seller and of bigger ad budgets coming here instead of to an agency.
- Watch 3 numbers in the admin:
  1. the share of active sellers on Growth or Pro;
  2. monthly churn per plan;
  3. ad value per shop before vs after subscribing.
- If ad value per shop does not rise at least 25 % after subscribing within 90 days, raise the Growth fee to 8 % through the Pricing Book (with notice).

### 1.5 Rules

1. **Free fee 10 → 15 % is worse for sellers,** so the 7-day rule applies.
   - It takes effect on the **same date as the SMS/call limits (D1)**: the 1st of a month at least 7 days after the notice, so sellers get one change date, not two.
   - The plans and the cheaper packs go on sale at once.
   - The notice says: "From {date} the Free fee is 15 %. Growth (৳499) brings it to 7 %, Pro (৳1,499) to 5 %. The workstation stays free."
2. **Which fee a deal gets.**
   - Sponsored and hire deals: the rate at creation (plan or Free), stored with the deal.
   - Commission contracts: each delivered order uses the **lower** of the contract's stored rate and the shop's plan rate that day. Open contracts made at 10 % keep 10 %, and an upgrade lowers them.
   - Promotions win when they are cheaper.
3. **Cancel anytime.**
   - The plan runs to the end of the paid period, then the shop is on Free.
   - No partial refunds (D8). Play refunds follow Play.
   - Web renewal: a reminder 3 days before, a 3-day grace, then Free.
4. **The 7-day Growth trial.**
   - Once per `person_key` (phone OTP, D3), as promotion type PLAN_TRIAL. FEE_HOLIDAY stays DRAFT.
   - Android: a Play free-trial offer. Web: no payment taken; it goes back to Free after 7 days unless paid.
   - Deals created in the trial keep 7 %.
   - Trial deals worth more than ৳50,000 go to the review queue. They are checked, not refused.
5. **Any later change that is worse** (a higher plan price, a higher fee, fewer benefits, pricier packs) needs the 7-day notice.
   - Subscribers keep their price until the first renewal at least 7 days after the notice.
   - Play: use Play's price-change flow.
6. **History is never locked** when a plan ends.

---

## Prompt A — first session

```text
GOAL
Read docs/build/PLANS_PROMPT.md Part 1 first: those decisions and defaults are final.
Build:
(1) Free fee 15 % VAT included (scheduled with notice);
(2) optional Growth / Pro plans, monthly and yearly, with the 7-day Growth trial;
(3) SMS and call credits with top-up, low-balance warnings, the out-of-credit
    behaviour and admin grants;
(4) the admin and seller UI for all of it;
(5) update every fees document so the repo says one thing.
Every number lives in the Pricing Book, so the admin can change it.

WORKING RULES (credit-safe, one branch, one merge)
- One branch, plans/all, with one DRAFT PR, "Plans, Free 15 %, SMS/call credits".
  - Each phase ends with one commit and a push. No merge and no deploy until Q5.
  - CI runs on push; look at it only in Q5.
- Ledger: docs/build/PROGRESS_PLANS.md (Now line, decisions, operator actions, one log
  line per session). After each phase: update the ledger, write "Checkpoint saved —
  start a new session with Prompt B", and stop.
- Read narrowly: grep and line ranges. REUSE what P0–P8 built, never a second system:
  - app/pricing (versions, preview, the worse-for-users rule, scheduling);
  - app/fees (rates.py, quote.py);
  - app/promotions (engine, people.py, phones.py, promotion_ledger);
  - SMS/call credits (VoiceCreditPack, SmsCreditPack, the meter order);
  - billing/providers (google_play.py, play_products.py, manual_payments);
  - entitlements/catalog.py.
- Tests:
  - targeted only, per phase;
  - each full suite ONCE, in Q5: backend pytest on PostgreSQL + the alembic round
    trip, web typecheck + npm test + next build + OpenNext dry-run, flutter analyze +
    flutter test;
  - pipe long output through tail -n 30.
- Money is integer paisa. Every number comes from the Pricing Book or a deal's
  snapshot. The grep test for fee literals also covers plan and pack prices.
- UI:
  - web: the glass wrappers and the L1 classes;
  - phone: GlassSurface;
  - EN + BN together; 360×800.
- Never print secrets. Production is read-only until the Q5 merge.
- Keep compatibility: /billing/plans, /billing/entitlements, /billing/packs and the
  site-config keys keep their shape (add fields only).

PHASE Q0 — Map (no code)
- Production, read-only:
  - the active Pricing Book version and any SCHEDULED one (the D1 limits date);
  - whether the Play API client is live;
  - any subscription not on free;
  - pack sales so far;
  - the shops' 30-day deal value distribution, as the calculator's default.
- Code:
  - where plan, fee and entitlement numbers are read;
  - what google_play.py can do (subscriptions, offers / trials, price change, RTDN);
  - where SMS / call limits surface to the seller today (errors, campaign pause,
    auto-call fallback);
  - whether an admin SMS grant exists.
- Commit the ledger. Checkpoint.

PHASE Q1 — Backend
1. pricing/schema.py:
   - add `plans: tuple[PlanTerms, ...]`. PlanTerms holds: code (free|starter|pro),
     name_en, name_bn, price_monthly_paisa, price_yearly_paisa, seller_fee_bps,
     sms_segments, auto_calls, ai_parse_monthly, ai_helpers_monthly,
     priority_support, trial_days, on_sale.
   - Validation:
     - free price is 0;
     - fees fall as prices rise;
     - benefits never fall as prices rise;
     - a yearly price is at most 12 × the monthly price.
   - Add cost_basis.play_fee_bps.
   - Add alerts: low_balance_pct = 20.
   - The top-level seller_fee_bps now mirrors the free plan.
   - Worse-for-users rule: extend it to plan prices, plan fees, plan benefits and pack
     prices.
2. Two new versions, through the service:
   a. Published now (better for users): the plans on sale (Growth 7 %, Pro 5 %) and
      the cheaper big packs (SMS_1000 ৳450, CALLS_500 ৳450). The Free fee stays
      10 % in this version.
   b. Combined with the already SCHEDULED D1 version, or scheduled on the same
      effective_from: Free fee 15 %. If D1's date is under 7 days after the notice
      this release sends, move BOTH to the next 1st that satisfies the rule.
3. fees/rates.py: seller_fee_bps(shop, at, deal_type) follows Part 1 §1.5 rule 2.
   quote() and the promotions best-of use it. Deals store the plan code.
4. entitlements: the monthly SMS / calls and fair use come from the shop's plan. The
   workstation stays unlimited on every plan.
5. Credits:
   - the meter order from Part 1 §1.3;
   - balance(shop) → per source + total + days-left estimate (7-day average);
   - low-balance events at 20 % and 0 (outbox topic + handler, once each per month);
   - out of SMS: a campaign is PAUSED_NO_CREDIT and resumes on top-up;
   - out of calls: the auto-call goes to the manual queue (keep today's path);
   - every limit error carries `top_up: true` and the pack list;
   - admin grants for SMS and calls (reason, audit, promotion_ledger GRANT).
6. Trial: promotion type PLAN_TRIAL, seeded ACTIVE (Growth, 7 days, once per
   person_key, phone OTP required), plus the review flag for > ৳50,000.
7. Payments:
   - web: manual_payments purpose PLAN (monthly / yearly), the 3-day reminder, a 3-day
     grace, then Free;
   - Android: Play subscriptions growth_monthly, growth_yearly, pro_monthly and
     pro_yearly, with the Growth free-trial offer. Verify and acknowledge on the
     server; map RTDN (renew, cancel, grace, hold, revoke).
   - If the Play API client is not live, build it behind the availability check;
     Android shows "Subscribe on web" until the key exists.
8. Tests:
   - schema rules;
   - the two versions and the 7-day rule (Free 15 % refused if under 7 days);
   - fee resolution per deal type, upgrade and downgrade (commission takes the lower);
   - best-of with the welcome offer;
   - the meter order across all 4 sources;
   - the 20 % / 0 events fire once a month;
   - campaign pause and resume;
   - the auto-call fallback;
   - an admin SMS grant;
   - the trial once per person and its flag;
   - web renewal / grace / Free;
   - the Play mapping with a fake client;
   - old endpoint shapes.
   Alembic round trip once.
9. Commit. Checkpoint.

PHASE Q2 — Admin
- /admin/pricing:
  - a Plans section and the pack list, with bounds and the monotonic rules shown;
  - the preview adds, per plan, the seller break-even G and ecomsbd's net at
    G = 5k / 10k / 30k / 100k (web and Play separately), plus from real data how many
    shops would save by switching.
- /admin/subscriptions: shop, plan, channel, period end, state.
- A shop page action: grant SMS / calls (reason required).
- Promotions: PLAN_TRIAL stats (started, converted, conversion %, flagged).
- The 3 CEO numbers from Part 1 §1.4: the plan share of active sellers, monthly churn
  per plan, and ad value per shop 90 days before vs after subscribing.
- Tests: the preview at G = 30,000 gives 3,846 / 2,160 / 2,293 (within ৳2); grant
  audit. Screenshots at 1440. Commit. Checkpoint.

PHASE Q3 — Seller UI (web and phone) and the public site
- Workstation page and screen:
  - Plans (3 cards, the current plan, period end, Upgrade / Change / Cancel, the
    yearly toggle, the trial button with the OTP sheet);
  - the plan calculator (default = the shop's last 30 days);
  - Credits: per-source bars (plan, ad bonus, grants, bought), "about N days left",
    Top up (pack list; Play on Android, TrxID on web).
- A Top up button on every limit error, on the SMS campaign composer, in the
  auto-call settings and in the low-balance notification. A paused campaign shows
  "Out of SMS — top up to continue".
- FeeBreakdown: when a plan makes THIS deal cheaper, add one line, "On Growth this
  deal's fee would be ৳X (save ৳Y)". Show it only when it saves.
- Before the 15 % date: a banner on seller home and in FeeBreakdown, "From {date} the
  Free fee is 15 % — Growth keeps it at 7 %".
- /fees and /bn/fees:
  - the plans table, the calculator and the credits table;
  - the line "The workstation is free for everyone. Plans only lower your ad fee and
    add SMS and calls";
  - every number from site-config.
- On Android, never link to an outside payment for a plan or credits.
- Tests:
  - the calculator picks Free / Growth / Pro at G = 5k / 20k / 60k;
  - the save line appears only when it saves;
  - the banner appears only before the date;
  - the credit bars and days-left;
  - the Top up entry points;
  - Flutter screens at 360×800 in EN + BN.
  Screenshots at 360 and 1440. Commit. Checkpoint.

PHASE Q4 — Make every fees document say the same thing
Update these to the Part 1 decisions (Free 15 %, Growth 7 %, Pro 5 %, plan prices,
credits and packs, the shared change date):
- docs/build/FEES_PLACEMENTS_PROMPT.md: Part 1 §1.2–1.4 numbers and the τ example.
  Add a dated note at the top: "Superseded in part by PLANS_PROMPT.md (2026-12-22):
  Free 15 %, plans, credits".
- docs/build/PROGRESS_FEES.md: add D9 — "Free 15 %, Growth 7 %, Pro 5 %, plans and
  credit top-up (2026-12-22), see PROGRESS_PLANS.md".
- docs/PRICING_BOOK.md, docs/PROMOTIONS.md (PLAN_TRIAL; FEE_HOLIDAY still DRAFT; the
  break-even X now uses τ = 0.1282 for Free) and docs/WORKSTATION.md (plans and
  credits).
- The Terms fee section (EN + BN): change only the numbers and the plan / credit
  sentences; list each changed line in the ledger for the operator.
- The site copy and JSON-LD: no "10 %" left where it means the Free fee. A grep test
  enforces this.
Commit. Checkpoint.

PHASE Q5 — Release (the only merge)
1. Rebase on main once. Run each full suite once. Fix only what fails. Wait for CI to
   be green.
2. The operator, in Play Console:
   - the 4 subscriptions and the Growth 7-day trial offer at the Pricing Book prices;
   - change sms_1000 and calls_500 to ৳450.
   Check the products as present/missing through the API; never print keys.
3. Mark the PR ready and merge it, once. Note the rollback point and watch for 10
   minutes.
4. Production checks:
   - a Free shop quotes 10 % today and the SCHEDULED version shows 15 % on the right
     date;
   - a Growth shop quotes 7 %;
   - site-config shows the plans and the new packs;
   - /fees shows the calculator;
   - the trial starts and ends on a test shop (web);
   - a 0-credit test shop gets the Top up path.
5. Send the in-app and push notice from Part 1 §1.5 rule 1, with the real date.
6. Final report: 6 lines, plus the operator actions (Play products, Play key if not
   live, the Terms lines).

REPORT per phase, 6 lines at most: the commit; what changed; the targeted tests;
production numbers (Q0, Q5); operator actions; next.
Start with Q0.
```

---

## Prompt B — every next session

```text
Continue the plans / Free 15 % / credits work on branch plans/all (one branch, one
merge in Q5). Read docs/build/PROGRESS_PLANS.md (Now line, decisions), then only the
current phase in docs/build/PLANS_PROMPT.md, plus its WORKING RULES and Part 1. End the
phase with one commit and a push, with no merge. Checkpoint. Report in 6 lines.
```
