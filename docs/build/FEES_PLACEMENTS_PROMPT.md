# ecomsbd — Ad placements · one clear fee · free workstation · Pricing Book + promotions (v2)

> **Superseded in part by PLANS_PROMPT.md (2026-12-22): Free 15 %, plans, credits.** The Part 1 numbers below are updated to it: Free 15 % (from the scheduled date; 10 % until then), optional Growth (code `starter`, ৳499 a month, 7 %) and Pro (৳1,499, 5 %), SMS 1,000 and Calls 500 packs at ৳450, credit top-up. The workstation stays free on every plan. The ledger is `docs/build/PROGRESS_PLANS.md`.

Checked on main `c3edbf3` (2026-12-18).

Put this file in the repo as `docs/build/FEES_PLACEMENTS_PROMPT.md`. Then paste **Prompt A** into Claude Code. After every "Checkpoint saved", start a new session and paste **Prompt B**.

---

## Part 1 — The decisions (final defaults; the admin can change every number later)

### 1.1 Where a seller's ad appears

The 16:9 placements frame (`components/site/Placements.tsx` and `PlacementStage.tsx`) is only on `/earn` and `/how-it-works` today. It will also appear in five places:
- `/sell` and `/bn/sell`;
- the campaign wizard, at the format step;
- the sponsored offer composer;
- the hire/deal detail page;
- a "Where your ad appears" section in the seller's Creators hub.

It covers all 13 formats in `hires/formats.yaml`, on web and phone.

### 1.2 Nothing about price is hard-coded: the Pricing Book

All money rules live in one versioned **Pricing Book**, stored in the database and edited from `/admin/pricing`. The code holds only the version-1 seed below and the safe bounds.

| Key | Default (v1) | Admin bounds |
| --- | --- | --- |
| `seller_fee_bps` (on top of the creator price, VAT included) — Free's fee | **1500** (15 %, scheduled with 7 days' notice; 1000 until then) | 0–2500 |
| `plans` (Free / Growth `starter` / Pro): price a month / a year, fee, SMS / calls, AI | Free ৳0, 15 %, 50 / 20, 1,000 · Growth ৳499 / ৳4,990, **7 %**, 200 / 50, 3,000, priority, 7-day trial · Pro ৳1,499 / ৳14,990, **5 %**, 600 / 200, 10,000, priority | fee 0–2500; yearly ≤ 12 × monthly |
| `creator_fee_bps` | **0** | 0–2000; rejected while settlement is DIRECT (it cannot be collected) |
| `vat_bps` (inside the fee, shown, never added) | 1500 | 0–2500 |
| Monthly benefit: SMS segments / auto-calls | **50 / 20** | 0–10,000 |
| Ad bonus per ৳1,000 settled last month: SMS / calls | **+50 / +10** | 0–1,000 |
| Ad bonus caps: SMS / calls | **1,000 / 200** | 0–100,000 |
| Packs (name, units, price in paisa) | SMS 200 = ৳100 · SMS 1,000 = **৳450** · Calls 100 = ৳100 · Calls 500 = **৳450**; credits last 90 days, no refunds | 1–20 packs; a price of 0 is rejected |
| Alerts: low balance / trial review | 20 % of the month · deals over ৳50,000 on a trial are flagged, never refused | 1–90 % |
| Fair use: risk checks a day / AI parse a month / AI helpers a month | 500 / 1,000 / 1,000 | 1–100,000 |
| Cost basis, used for reports only: SMS / call / collection | ৳0.35 / ৳0.55 / 1.5 % of the fee | — |

Rules for the Pricing Book:
1. **Versions are append-only.**
   - Every edit is a draft. A draft can be previewed, then published, either now or at a scheduled time. Publishing needs a reason and is audited.
   - Rollback means "publish the old version again as a new version".
2. **Every deal snapshots the version** it was created under: `pricing_version_id` and the bps. A later edit never changes an existing deal, statement or invoice.
3. **Rules that protect users.** Any change that makes things worse for sellers:
   - a higher fee, a smaller benefit, a higher pack price, or a smaller bonus;
   - must be scheduled at least **7 days** ahead (`market_terms_notice_days`, already 7);
   - every shop gets an in-app notice and a push on publish.
   Changes that make things better can start right away. The API enforces this rule; the UI does not decide it.
4. **Impact preview before publish.** The preview re-prices the last 90 days of settled deals and usage under the draft and shows:
   - net revenue then vs. now (ex-VAT, minus collection cost);
   - the number of shops affected;
   - the shops whose monthly cost rises;
   - the benefit cost at the cost basis.

**Unit economics, used in the admin preview and in every promotion screen.** Net take on deal value (GMV):

  τ = f·(1 − v/(1+v)) − f·c, where f = seller fee, v = VAT, c = collection cost

At Free 15 % this is 0.15 × (1 − 0.15/1.15) − 0.15 × 0.015 ≈ **0.1282**. So ecomsbd keeps about ৳128 of every ৳1,000 of a Free shop's deals. Growth (7 %): τ ≈ 0.0598; Pro (5 %): τ ≈ 0.0427, plus the plan price. A plan pays for itself for the seller from ৳6,238 of deals a month (Free → Growth) and ৳50,000 (Growth → Pro). (v1 at 10 %: τ ≈ 0.0855.)

### 1.3 Free workstation (plans only lower the ad fee)

The workstation is free for everyone. Since PLANS_PROMPT.md, the optional Growth and Pro plans only lower the ad fee and add SMS, calls and AI readings; every other entitlement is the same on every plan. The Pricing Book decides the numbers.

**Unlimited:** orders, courier accounts, team, reconciliation, profit history, CSV, web dashboard, bulk booking, Autopilot, listings, contracts, campaigns, Swarm and the Explore filters.

**Metered** (only when ecomsbd's own provider sends), in this order:
1. the plan's monthly SMS / calls;
2. the ad bonus;
3. admin grants and promotion credit;
4. bought packs, oldest first.

A shop that connects its own SMS or voice provider is never metered.

How packs are paid:
- **Android:** Google Play one-time (consumable) products, because SMS and call credits are digital and used inside the app. Plans are Play subscriptions; until they are live Android says "Subscribe on web" with no link.
- **Web:** the existing bKash / manual TrxID flow.
- The ad-fee invoice pays for creators' real-world services. It keeps the manual flow everywhere.

### 1.4 Promotions — the engine (designed as CEO + mathematician)

**Goal.** The moment that matters is a seller's **first settled creator deal**. Every promotion either brings a seller to that moment or rewards the next one. Each promotion has a known cost ceiling and a break-even number the admin sees before switching it on.

**Five promotion types.** One engine, one table, one admin screen.

| Type | What it does | Default |
| --- | --- | --- |
| `WELCOME_DEAL` | A shop's first **N** deals at a reduced fee | **ON**: N = 1, fee 0 %, waived-fee cap ৳500 per deal, deal ≥ ৳300, deal created within 30 days of signup |
| `FEE_HOLIDAY` ("7 days free") | Fee reduced for deals created inside a window. The window is either the first **D** days after signup or set calendar dates (Eid week, launch week) for chosen audiences | **OFF**, ready to turn on: D = 7, fee 0 %, total waived cap ৳1,000 per shop |
| `COUPON` | A code the seller types: fee discount, free SMS/calls, or pack discount (web only) | none created; templates in the admin |
| `REFERRAL` | Replaces today's "30 days of plan credit", which means nothing without plans | **ON**: both shops get 1 deal at 0 % fee (cap ৳300) after the new shop's first deal of ≥ ৳1,000 settles with an unlinked creator |
| `AD_BONUS` | The monthly SMS/call bonus from §1.2, shown in the same list | ON |

**Rules for using promotions together** (deterministic, so the math stays bounded):
- **One fee promotion per deal, best-of, never stacked.**
  - The engine works out the fee under each eligible candidate: the welcome offer, a fee holiday, a fee holiday's leftover cap, the seller's coupon, and a referral credit. It picks the lowest fee.
  - On a tie, it uses the candidate that spends the least limited resource. The order is automatic → referral → coupon, so a seller's code is not wasted.
- Credit promotions (SMS/call grants) add up with each other, but each promotion has its own cap.
- **The fee is final at settlement, not at the offer.**
  - At the offer the engine *reserves* the waiver against the promotion's budget. Settlement *consumes* it.
  - A cancel or refund *releases* it.
  - The reservation counts against the budget, so the budget can never be overspent.
- **Commission (per delivered order) contracts.** A fee promotion covers that contract's statements until the per-deal cap or the promotion window ends, whichever comes first.
- What the seller sees in the fee breakdown:
  `ecomsbd fee 10 % ৳200 → Welcome offer −৳200 → you pay ৳2,000`

**Required on every promotion; the admin cannot save without them:**
- valid from / to (at most 180 days);
- max redemptions;
- per-shop limit;
- **budget cap in ৳**, which auto-pauses the promotion when reached;
- the audience:
  - new shops (signup ≤ X days);
  - all shops;
  - shops with no deal yet;
  - a list of shop IDs;
  - districts;
  - categories.
- an `advertised` flag. When it is on, the promotion shows on the site and in the app, and its holdout must be 0.

**Coupon codes.**
- Codes are 6–12 characters, case-insensitive. Bangla digits are normalised (reuse `referrals.normalise`). The alphabet leaves out 0/O and 1/I/L.
- Either a single shared code (`EID10`), or bulk-generated unique codes (CSV export) for influencer or partner channels.
  - Each code has a `channel` tag for attribution.
  - Each code has a per-shop limit of 1.
- Benefit, one of:
  - `FEE_PERCENT_OFF` (x % off the fee, max ৳ per deal);
  - `FEE_SET_BPS` (fee becomes y %);
  - `CREDIT_GRANT` (n SMS and/or m calls; the grant expires);
  - `PACK_PERCENT_OFF` (web only; Play prices are fixed by Play, so the admin creates Play promo codes separately).
- Optional conditions: a minimum deal value, first deal only, and the deal types it covers (commission, sponsored, hire).
- The seller enters a code:
  - in the fee breakdown, for a fee code;
  - on the workstation page, for a credit code;
  - at pack checkout on web.
- The reply is always specific. Shown, not hidden: "Code ends 31 Dec", "Only for new shops", "Saved ৳150 on this deal", or "Already used".
- Brute-force guard: 10 wrong codes an hour per shop and 50 per IP.

**Anti-abuse.** Money promotions attract self-dealing (a seller and "their" creator faking deals to farm 0 % fees).
- **Linked parties never get a promotion.** Seller and creator are linked when they share any of: the owner phone, the payout number, a device ID, the same IP /24 within 30 days, or an existing market-trust link. Reuse market_trust signals.
- **One welcome offer and one fee holiday per person,** not per shop. The key is a hash of the verified owner phone plus the payout number. A second shop of the same owner gets none.
- A creator who receives more than **K = 5** promoted deals from shops younger than 30 days in 30 days is flagged.
- **Flagged waivers are *held*, not refused.** The deal is charged normally, and the waiver is credited back when an admin clears the flag, from the `/admin/promotions/review` queue. A false alarm costs the seller only a few days.

**The math the admin sees on every promotion.** It is computed live as the form is filled.
- Cost per redemption at the ceiling:
  - for a fee promotion: C = min(cap, f × typical deal), where the typical deal is the median of the last 90 days;
  - for a credit promotion: C = n × SMS cost + m × call cost.
- **Break-even future GMV per redeemer:** X = C / τ.
  - Welcome at the defaults (Free 15 %): C ≈ min(500, 0.15 × median deal). With a median deal of ৳2,000, C = ৳300 and X = 300 / 0.1282 ≈ **৳2,340**. The offer pays back if a new seller does about one more such deal within 90 days.
  - Fee holiday cap ৳1,000: X ≈ ৳7,800.
  - Referral (two × ৳300): X ≈ ৳4,680.
  - Growth trial (`PLAN_TRIAL`, 7 days at 7 % instead of 15 %): C = 0.08 × the trial's deals; flagged for review over ৳50,000.
- Worst-case total cost = min(budget cap, max redemptions × C).
- **ROI after launch,** one row per promotion:
  - redemptions, waived ৳, credit cost ৳;
  - the redeemers' **90-day net fee after the promoted deal** (R₉₀);
  - ROI₉₀ = (R₉₀ − cost) / cost;
  - payback day (the first day cumulative R ≥ cost);
  - the activation rate (the share of redeemers with ≥ 1 more deal in 90 days).
- **Measuring real lift.**
  - Promotions that are *not advertised* may use a random **holdout** (default 10 % of eligible shops, assigned with a hash so it is stable).
  - The admin then sees the activation lift, treated minus holdout, with a 95 % Wilson interval. It is shown only when each arm has n ≥ 100; below that it says "not enough data yet".
  - Advertised promotions never have a holdout, because that would be unfair to people who saw the ad. They are compared with the 4 weeks before launch and labelled "before/after, not causal".

**Accounting.**
- A waived fee is not revenue.
- Statements and invoices store the gross fee, the `discount_paisa` and the `promotion_id`. VAT is due on the fee actually charged.
- Every reserve, consume, release and grant writes one append-only `promotion_ledger` row. Budgets, ROI and the monthly report all read that table.

---

## Prompt A — first session

```text
GOAL
Read docs/build/FEES_PLACEMENTS_PROMPT.md Part 1 first. Those decisions and defaults
are final; do not re-open them. Build:
(1) the ad placements sellers see, on web and phone;
(2) one fee: the seller pays 10 % on top, VAT included; creators pay 0 %;
(3) a free workstation with benefits, an ad bonus and packs;
(4) a versioned Pricing Book the admin edits;
(5) a promotions engine: welcome deal, fee holiday, coupons, referral, ad bonus;
    with admin screens and the math.

WORKING RULES (credit-safe)
- Ledger: docs/build/PROGRESS_FEES.md. It holds the Now line, the phase table, the
  decisions, the operator actions and one log line per session.
- One branch and one PR per phase (fees/p0 …). Merge when CI is green. After each
  phase: update the ledger, write "Checkpoint saved — start a new session with
  Prompt B", and stop.
- Read narrowly: use grep and line ranges.
- Tests:
  - run only the targeted tests of the files you touch;
  - run each full suite ONCE, in P8: backend pytest on PostgreSQL, web npm test,
    flutter test;
  - run the alembic round trip once, in the phase that adds migrations;
  - pipe long output through tail -n 30.
- UI:
  - web: the glass wrappers in apps/web/components/glass and the L1 classes; never
    import components/liquid-glass directly;
  - phone: GlassSurface / GlassCard;
  - copy in EN and BN together; Bangla labels go to kit components as elements;
  - screens must work at 360×800.
- Money is integer paisa. Ledgers are append-only. Every money rule reads the Pricing
  Book or a deal's snapshot, never a constant. A grep test fails on a fee/benefit/pack
  number literal outside app/pricing/seed.py and the tests.
- Production:
  - read-only queries only, except the deploys at the end of a phase (rollback id
    noted, 10-minute watch);
  - no load tests against production;
  - never print secrets.
- Backward compatibility: installed phones still call /billing/plans,
  /billing/entitlements and the site-config fees payload. Keep those shapes valid
  this release: add fields, never remove or rename one.
- Admin: the existing X-Admin-Token console (/v1/admin, apps/web/app/admin).
  - New permissions: admin.pricing_write (SUPERADMIN only) and admin.promo_write
    (OPS + SUPERADMIN). Reading uses admin.billing_read.
  - Every write calls record_audit with a reason.

PHASE P0 — Map and ledger (no code)
1. Read-only, production:
   - paid ACTIVE/GRACE subscriptions;
   - voice packs with credits left;
   - FREE_LAUNCH_MODE;
   - settled creator-deal value per shop for the last 3 months;
   - the median deal value per deal type;
   - pending referrals.
   Write them in the ledger. The medians feed the promotion math.
2. List:
   - every plan, price, upgrade prompt or limit error (about 23 web files, 6 Flutter
     files, 14 backend entitlement checks);
   - every place a fee rate is picked (commissions.service.fee_bps_for, hires/fees.py,
     sponsorships.split, site/config._fees, FeeTable / SplitToggle / earn FAQ, the
     Flutter fee texts);
   - both referral systems (app/referrals, app/creators/referrals);
   - the market_trust signals that can link a seller and a creator.
3. Checkpoint.

PHASE P1 — Ad placements for sellers (UI only)
1. web lib/placements.ts maps every format code in formats.yaml to a scene.
   - Today's scenes: midroll, lowerThird, corner, topBanner, endCard, short.
   - New scenes: dedicated, pinned, story, live, ugc, giveaway, bundle.
   - Each entry also holds the platform chips, the position options (FIRST_THIRD /
     MIDDLE / END) and the on-screen seconds.
   - Copy: EN + BN, one line each, written for a seller ("what your buyer sees").
2. Placements.tsx takes a `scene` list and an optional `selected` format.
   - The scroll-driven mode is used on the site only; the workspace uses tabs.
   - Flat CSS, no WebGL, reduced-motion safe.
3. Show it:
   a. /sell and /bn/sell: after the Bento section.
   b. Campaign wizard, format step: the chosen format, plus the exposure line ("{pct}%
      of the video's viewers see this placement") and P10–P90 views when hire-intel
      has them.
   c. Sponsored offer composer and the deal/hire detail: a compact, read-only frame of
      the agreed format and position.
   d. Creators hub: a collapsible "Where your ad appears" section on
      (seller)/creators/explore.
4. Flutter: lib/design/components/placement_frame.dart (CustomPainter, flat shapes,
   same scenes and copy keys, no BackdropFilter). Use it in the campaign format step,
   sponsored_card / deal detail and the market_seller creators hub.
5. Tests:
   - web placements.test.mjs: every format has a scene and EN + BN copy; /sell renders
     the stage;
   - Flutter placement_frame_test: every format renders at 360×800, EN + BN, no
     overflow.
   Screenshots into qa-output/fees-p1/.
6. Checkpoint.

PHASE P2 — Pricing Book (backend)
1. app/pricing/:
   - models: pricing_versions (id, number, state DRAFT|SCHEDULED|ACTIVE|RETIRED,
     effective_from, body JSON, reason, created_by, published_by, published_at);
   - seed.py: the v1 values from Part 1 §1.2, the ONLY place defaults live;
   - schema.py: a pydantic schema for `body`, with every bound from the table;
   - service.py:
     - active(at): cached 60 s, and the cache is dropped on publish through the
       outbox topic pricing.published (with a handler);
     - draft, validate, preview(draft), publish(draft, effective_from, reason),
       rollback(to_version, reason).
2. The worse-for-users rule (Part 1 §1.2 rule 3) is enforced in publish(). On publish
   (immediate) or on activation (scheduled), the outbox notifies every shop.
3. preview(draft) re-prices the last 90 days of settled deals and usage and returns:
   - net revenue old vs new, using τ;
   - the shops affected;
   - the shops whose monthly cost rises;
   - the benefit cost at the cost basis;
   - τ itself.
   It reads statements, sponsorship releases, hire settlements and usage counters; it
   runs as a read-only query.
4. Deals snapshot pricing_version_id + seller_fee_bps + creator_fee_bps at creation.
   - Sponsorships and hires already store fee bps: add the version id.
   - Commission contracts: store the version id on the contract; statements use the
     contract's snapshot.
   - Migration: backfill existing rows with version 1, which the seed creates as
     ACTIVE with the CURRENT production rates. Old deals keep their old rates; the
     10 % applies to new deals.
   - Then publish v2 = the Part 1 defaults through the service (a lower fee, so
     immediate).
5. app/fees/rates.py and app/fees/quote.py read the Pricing Book or the snapshot only.
   - quote(creator_paisa, shop, deal_type) returns {creator, fee_gross, discount,
     fee, fee_vat_part, seller_total, promotion}; P4 fills the promotion part.
   - Rounding: half up to the paisa.
   - Callers switched to it: commissions.service.fee_bps_for, hires/fees.py,
     sponsorships offer and split, site/config._fees.
   - Site-config: add "pricing": {"version", "seller_fee_bps", "creator_fee_bps",
     "vat_included": true, "benefits", "packs"}. Old keys are kept and filled from the
     active version.
   - Public GET /v1/fees/quote?amount=&type= (cached).
6. Admin API under /v1/admin/pricing:
   - GET active, GET versions, POST draft, PUT draft, POST draft/preview,
     POST draft/publish, POST rollback;
   - the permissions from WORKING RULES; audit on every write.
7. Tests:
   - bounds;
   - the worse-for-users rule (raise → must be ≥ 7 days ahead; lower → may be
     immediate);
   - snapshots never change after an edit;
   - quote at 10 %; creator fee rejected while DIRECT;
   - preview math against a hand-computed fixture;
   - cache drop on publish;
   - old site-config keys still valid.
   - Update the sponsorship / hire / commission tests that assert the old plan rates.
   Alembic round trip once.
8. Checkpoint.

PHASE P3 — Workstation, benefits, ad bonus, packs (backend)
1. entitlements/catalog.py: every PlanCode → the same WORKSTATION set.
   - The numeric values (benefits, fair use) come from the active Pricing Book.
   - price_paisa is 0 everywhere.
   - Section 51 (history is never locked) stays.
2. FREE_LAUNCH_MODE: its meaning is retired. Keep the setting readable (log once at
   boot that it is ignored). Remove the unlimited free-launch path in voice/credits.py;
   VOICE_DAILY_SHOP_CAP and VOICE_DAILY_GLOBAL_CAP stay.
3. Ad bonus job on the 1st at 00:10 Asia/Dhaka, idempotent per (shop, month):
   - value = settled creator deals last month (commission statements + sponsorship
     releases + hire settlements − clawbacks);
   - bonus = min(cap, per_1000 × floor(value / ৳1,000)), using the Pricing Book of
     that day;
   - stored as an allowance; it writes a promotion_ledger GRANT row (P4 creates the
     table: create the table in this phase if P4 has not, it is shared);
   - notification: "Your ads earned you +X SMS and +Y calls".
4. Packs:
   - SmsCreditPack mirrors VoiceCreditPack (migration; atomic spend; given back on a
     certain non-send);
   - meter order: benefit → bonus → coupon grants → oldest pack;
   - a shop on its OWN provider is never metered;
   - the product list comes from the Pricing Book;
   - web: manual_payments purpose CREDIT_PACK;
   - Android: google_play.py one-time consumable purchase (verify + acknowledge on the
     server; add the path if only subscriptions exist).
5. Subscriptions: use the P0 numbers. Paid ones stop renewing and their unused days
   become wallet credit, with an operator report. Play subscription products go to
   the ledger as an operator action; do not touch Play from code.
6. Tests:
   - identical catalogue;
   - meter order;
   - own provider never metered;
   - bonus math, caps, idempotency;
   - pack purchase on both paths;
   - old /billing/plans shape.
7. Checkpoint.

PHASE P4 — Promotions engine (backend)
1. app/promotions/:
   - promotions (type, status DRAFT|ACTIVE|PAUSED|ENDED|EXHAUSTED, audience JSON,
     benefit JSON, conditions JSON, valid_from/to, max_redemptions, per_shop_limit,
     budget_paisa, advertised, holdout_bps, channel);
   - coupon_codes (code_normalised UNIQUE, promotion_id, single or bulk, used_count);
   - promotion_redemptions (promotion_id, shop, person_key, deal ref, state
     RESERVED|CONSUMED|RELEASED|HELD, reserved_paisa, consumed_paisa);
   - promotion_ledger (append-only: RESERVE, CONSUME, RELEASE, GRANT, HOLD, CLEAR).
   Validation: every "required" field from Part 1 §1.4; ≤ 180 days; a budget is
   required; advertised ⇒ holdout 0.
2. eligibility(shop, deal_ctx) returns the candidates. The checks:
   - audience;
   - window;
   - per-shop and per-person limits (person_key = hash of the verified owner phone +
     payout number);
   - remaining budget (reservations included);
   - holdout (a stable hash of the shop ID against holdout_bps);
   - linked parties (a P0 market_trust signal, or any shared phone / payout / device /
     IP /24 in 30 days) → no candidate.
3. apply_best(candidates) is best-of, never stacked; ties go automatic → referral →
   coupon. quote() returns the applied promotion and the discount.
4. Lifecycle hooks:
   - offer or deal created → RESERVE;
   - settlement / statement → CONSUME (the actual waiver, ≤ the reserved amount; for a
     commission contract, until its cap or window ends);
   - cancel / refund / clawback → RELEASE.
   When the budget reaches 0 the promotion becomes EXHAUSTED and an outbox topic
   notifies the admin. Each new outbox topic gets a handler.
5. Risk:
   - a creator with > 5 promoted deals from shops < 30 days old in 30 days → the new
     redemptions are HELD; the deal is charged the normal fee;
   - an admin clears the hold → the waiver is credited to the seller's next invoice
     (or wallet), with ledger CLEAR;
   - code brute-force: 10 wrong codes per shop per hour, 50 per IP per hour → 429 with
     a Bangla / English message.
6. Seed promotions as data (P4 migration or seed, never code constants):
   - WELCOME_DEAL ACTIVE (Part 1 defaults), budget ৳50,000 / 90 days;
   - FEE_HOLIDAY DRAFT (7 days, 0 %, cap ৳1,000 per shop), budget ৳30,000;
   - REFERRAL ACTIVE (one 0 % deal each, cap ৳300; trigger = referee's first deal
     ≥ ৳1,000 settled with an unlinked creator), budget ৳30,000;
   - AD_BONUS (reads the Pricing Book).
   Move both referral systems onto REFERRAL. Pending plan-credit referrals become this
   reward.
7. Public / seller API:
   - POST /v1/promotions/code/check {code, context} returns a precise result: valid,
     expired, wrong audience, used, or minimum not met;
   - POST /v1/promotions/code/apply;
   - GET /v1/promotions/mine: active offers and how much is left.
   - Site-config gets "offers": advertised + ACTIVE promotions only (title EN/BN,
     short rule, ends_at).
8. Admin API /v1/admin/promotions:
   - CRUD, pause, resume, end;
   - bulk-generate codes (count, prefix, CSV);
   - redemptions list;
   - review queue (HELD) with clear / reject;
   - stats per promotion (Part 1 §1.4 "ROI after launch" + "Measuring real lift": a
     Wilson interval, shown only when n ≥ 100 per arm);
   - POST simulate (the live math: cost per redemption C, break-even X = C/τ,
     worst-case total).
9. Tests:
   - best-of and no stacking; tie order;
   - reserve / consume / release including refunds and partial CPM settlement;
   - budget exhaustion under two concurrent reservations (atomic UPDATE, as in
     voice/credits.py);
   - per-person limit across two shops of one owner;
   - linked parties get nothing;
   - HELD → CLEAR credits back;
   - code normalisation (Bangla digits, case, 0/O);
   - brute-force limit;
   - holdout assignment is stable;
   - the Wilson interval against a known value;
   - simulate against a hand fixture (median ৳2,000 → C 200, X ≈ 2,340).
10. Checkpoint.

PHASE P5 — Admin panel (web, apps/web/app/admin)
Shared: an admin token sign-in (reuse the existing pages' pattern), a left nav, and
every money input in taka (converted to paisa).
1. /admin/pricing:
   - the active version card;
   - an editable draft form grouped as Fees · Benefits · Ad bonus · Packs · Fair use ·
     Cost basis, with the bounds shown;
   - "Preview impact" shows the P2 preview numbers, side by side;
   - Publish: now, or a date-time; reason required; the 7-day rule is explained
     inline when the API refuses;
   - history with diffs and Rollback.
2. /admin/promotions:
   - list (status, spent / budget bar, redemptions, ROI₉₀, ends);
   - create / edit by type with templates:
     - "First deal 0 %";
     - "7 days free";
     - "Eid week 50 % off fee";
     - "Influencer code";
     - "100 free SMS";
   - a live math panel that recomputes on each change: C, X, worst-case cost, budget
     runway at the current redemption rate;
   - pause / resume / end.
3. /admin/promotions/[id]: stats (Part 1 §1.4), redemptions table, a cohort chart of
   cumulative net fee vs cost (payback day marked), the lift with its interval or "not
   enough data", and CSV export.
4. /admin/coupons: create a shared code or bulk codes, search by code, see a code's
   redemptions, export.
5. /admin/promotions/review: the HELD queue, each row with the link signals that
   fired, and Clear / Keep charged (with a reason).
6. Tests: the admin pages render with fixture data; the money inputs convert taka ↔
   paisa; the math panel matches the simulate API for 3 fixtures.
   Screenshots at 1440 into qa-output/fees-p5/.
7. Checkpoint.

PHASE P6 — Seller UI on web and phone, plus the public site
1. FeeBreakdown (web components/fees/FeeBreakdown.tsx; Flutter
   lib/design/components/fee_breakdown.dart):
   - lines: Creator gets ৳X · ecomsbd fee 10 % ৳Y (VAT incl.) · offer line
     (−৳D, name) · You pay ৳Z · "Creators pay nothing";
   - a "Have a code?" field (check → apply, the precise messages from P4);
   - a held waiver shows "Discount under review — you'll get it back if all is fine".
   Used in: the sponsored offer, hire checkout, the listing commission setup (per
   delivered order), deal and hire detail, and the monthly invoice.
2. Offers:
   - a small banner for an active offer ("Your first deal is free of fees — until
     {date}"), on the seller home and the creators hub, web + phone;
   - a promotions list on the workstation page.
3. Workstation page, replacing plans: (shared)/workstation on web, workstation_screen
   on Flutter. (shared)/plans and /pricing redirect to it; plans_screen and
   FreeLaunchNotice are removed. It shows:
   - what is unlimited;
   - this month's SMS / calls used and left (benefit, bonus, grants, packs);
   - how the ad bonus is earned;
   - packs and Buy (Play on Android, manual / bKash on web);
   - a credit code field;
   - "Connect your own SMS / voice provider to send without limits".
   Delete every upgrade prompt from the P0 list. A limit error says what is left and
   offers a pack (SMS and calls only).
4. Public site:
   - /fees and /bn/fees: one table (Seller 10 % on top · Creator 0 % · workstation
     free), a calculator, the benefit table and the advertised offers;
   - every number comes from site-config "pricing" / "offers";
   - update FeeTable, SplitToggle, the earn / sell / home FAQ and the pricing JSON-LD;
   - "Starter", "Pro" or a monthly price appears nowhere.
5. Tests:
   - FeeBreakdown math: ৳2,000 → fee ৳200 → welcome −৳200 → ৳2,000; ৳10,000 →
     waiver capped at ৳500 → ৳10,500;
   - the code field states;
   - a grep test: no "Starter" / "Pro" / "upgrade" in user copy;
   - the site fees page reads the config;
   - Flutter: fee_breakdown, workstation_screen, the offer banner, EN + BN, 360×800.
   Screenshots into qa-output/fees-p6/ (360 and 1440, EN + BN).
6. Checkpoint.

PHASE P7 — Notices and docs
- The in-app + push notice on a published pricing change (wording EN + BN, with the
  effective date).
- docs/PRICING_BOOK.md: how to change a number, the 7-day rule, rollback.
- docs/PROMOTIONS.md:
  - the types;
  - best-of;
  - the budget rules;
  - the math, with the τ, C and X formulas and a worked example;
  - holdout vs advertised;
  - the review queue.
- docs/FREE_LAUNCH_MODE.md is replaced by docs/WORKSTATION.md; add a row in
  IMPLEMENTATION_STATUS.md.
- List the exact terms / privacy lines that name plan prices or fees, for the
  operator. Do not rewrite legal text beyond the numbers.
- Checkpoint.

PHASE P8 — Finish
- Run each full suite once; fix only what fails.
- Deploy: api + worker (migrations through the pipeline), then web, then the static
  site. Note the rollback id and watch for 10 minutes.
- Production checks:
  - GET /v1/fees/quote?amount=200000 → fee 20000;
  - site-config pricing.version = 2;
  - /fees shows 10 %;
  - the welcome offer is ACTIVE with budget ৳50,000;
  - /admin/pricing loads with the admin token.
- Operator actions in the ledger:
  - create the Play one-time products (SMS_200, SMS_1000, CALLS_100, CALLS_500) at
    the Pricing Book prices; when a pack price changes in the admin, change it in Play
    too (the admin shows this reminder);
  - deactivate the old Play subscriptions;
  - confirm the VAT-inclusive display (15 %) with the accountant;
  - build the Android release;
  - decide whether to switch FEE_HOLIDAY on.

REPORT per phase, 6 lines at most: the PR; what changed; the targeted tests; any
production numbers (P0, P8); the operator actions; next.
Start with P0.
```

---

## Prompt B — every next session

```text
Continue the ecomsbd fees, pricing book and promotions work. Read
docs/build/PROGRESS_FEES.md (Now line, decisions), then only the current phase in
docs/build/FEES_PLACEMENTS_PROMPT.md, plus its WORKING RULES and Part 1 where the
phase points to it. Checkpoint after the phase. Report in 6 lines.
```
