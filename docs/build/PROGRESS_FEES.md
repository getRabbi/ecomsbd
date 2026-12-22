# Fees, placements, Pricing Book and promotions: build ledger

Brief: `docs/build/FEES_PLACEMENTS_PROMPT.md` (Part 1 = the decisions, final) · Base: main `c3edbf3` · **One branch (`fees/p0`), one draft PR (#182), one merge, in P8**

## Now

**P0 to P8 done and released (2026-12-19, PR #182 and #183, main `3f3b6a9`).** Left: "Operator actions", part 2. Refund rule decided 2026-12-21 (D8).
Read "Process" and "Decisions" first; where they differ from the brief, they win. Read "P8: the only release step", "Operator actions" and the working notes before P8.

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| P0 | Map and ledger | done | `a9db961` |
| P1 | Ad placements for sellers (web + phone, UI only) | done | "fees: P1 placements" |
| P2 | Link signals first (D4), then Pricing Book (backend, migration) | done | "fees: P2 link signals (D4)", "fees: P2 pricing book" |
| P3 | Workstation, benefits, ad bonus, packs (backend, migration) | done | "fees: P3 workstation, SMS credit, ad bonus, packs" |
| P4 | Promotions engine (backend, migration) | done | "fees: P4 promotions engine" |
| P5 | Admin panel | done | "fees: P5 admin panel" |
| P6 | Seller UI, phone, public site | done | "fees: P6 seller screens" |
| P7 | Notices and docs | done | "fees: P7 notices and docs" |
| P8 | Full suites, the one merge and deploy, production checks | done | PR #182, #183 |

## Process: one branch, one merge (operator, 2026-12-18)

This replaces "one PR per phase, merge when CI is green" in the brief.

- PR #182 is not merged before P8. It is named "Fees, Pricing Book, promotions, placements (P0–P8)" and stays a **draft** until P8. All work goes on its branch.
- Each phase ends with one commit ("fees: P1 placements" …) and a push. The ledger checkpoint and "Checkpoint saved — start a new session with Prompt B" stay the same. No merge and no deploy before P8.
- Tests per phase: targeted only. CI runs on push: do not wait for it and do not fix unrelated CI noise mid-way. Look at CI only in P8.
- All migrations go in this branch as **one alembic chain**. None is deployed before the final merge.
- If main moves, rebase once only, at the start of P8.

### P8: the only release step
1. Rebase on main. Run each full suite once: backend pytest on PostgreSQL · alembic round trip · web typecheck, `npm test`, `next build` · OpenNext dry-run · `flutter analyze`, `flutter test`.
2. Fix only what fails, then wait for CI to be green on the PR.
3. The operator adds the link-signal pepper and the phone pepper. Check them as set/missing only; never print a value.
4. Mark the PR ready and merge it, once. Note the rollback point (the last main build before the merge). Watch for 10 minutes, then run the P8 production checks from the brief.
5. After the deploy: (a) send the in-app and push notice of the 10 % fee (admin console → Pricing → History → "Tell shops now", once); (b) schedule the SMS/call limits for the 1st of a month at least 7 days later (D1); (c) activate WELCOME_DEAL and REFERRAL (D2, D3).
6. Final report: the 6 lines, plus the operator actions.

## P0 production numbers

Read 2026-12-18 in READ ONLY transactions (aggregates only) and from the public `GET /v1/public/site-config`. Alembic `a72001`.

| Asked | Answer |
| --- | --- |
| Paid ACTIVE/GRACE subscriptions | **0**. Every subscription row is `free` / `manual_admin`. No billing transaction, TrxID payment or Play token exists. |
| Voice packs with credits left | **0** (no pack was ever created) |
| `FREE_LAUNCH_MODE` | **true** (`billing.free_launch`); purchases off |
| Settled creator-deal value per shop, last 3 months | **৳0 for every shop.** One OPEN statement of ৳100, in a test shop. |
| Median deal value per type (90 days) | **None.** 0 settled commissions, 0 sponsorships, 0 hires. |
| Pending referrals | **0** in both systems (`referrals`, `market_referrals`); 0 referral codes |
| Contracts to backfill | 1 ACTIVE, in a test shop |
| Rates live now (bps) | commission 2000 / 1500 / 1000 (free / starter / pro), creator 0 · hire seller 1000 / 800 / 500, creator 500 · no promo |
| Live surfaces | `hire.enabled` false, `escrow_live` false, so sponsored offers (ESCROW only) and hires are not reachable by real users yet |

## Seams

### Where a fee rate was picked (history: P2 replaced all of these)
- `commissions/service.py:152` `fee_bps_for`; used at `:272` (`_quote`, so today the rate is read again **per order**, not per contract) and `market/sponsorships.py:311`.
- `hires/fees.py:19,29,33`; used at `hires/service.py:248,306,324` and `hire_campaigns/swarm.py:145` (**not in the brief**).
- `market/advisor.py:143` `fee_bps_for_plan`: a second copy of the picker (**not in the brief**); also used by `discovery/features.py:256`.
- `market/sponsorships.py:116` `split` and `commissions/engine.py:209` round **down** (`//`). The brief wants half up. `hires/settlement.py` `fee_paisa` is the hire one.
- `site/config.py:109` `_fees`, and `:88` the plan list.
- Settings: `core/config.py:746-751` (`market_fee_bps_*`, `market_promo_fee_*`), `:843-847` (`hire_fee_*`), `:757` `market_terms_notice_days`.
- Snapshots today: `market_commissions.fee_bps`, `market_sponsorships.fee_bps`, `hires.seller_fee_bps` / `creator_fee_bps`, `hire_campaigns.swarm_fee_bps`. `market_contracts` has none.
- Tests that assert rates: `test_hire_foundations`, `test_hire_launch`, `test_hire_prices`, `test_hire_settlement`, `test_hire_value`, `test_market_foundations`, `test_site_public`, `test_product_events_emits`.

### Entitlement checks (P3)
- Catalogue `entitlements/catalog.py`; free-launch override `entitlements/service.py:193-216`; errors `_deny` `:275`, `ENTITLEMENT_REQUIRED` `core/errors.py:394`.
- Become unlimited: `api/v1/analytics.py:106,301,343` · `api/v1/crm.py:71` · `api/v1/insights.py:106,109` · `api/v1/explore.py:121,125` · `api/v1/reconciliation.py:110,144,167,196,217,338` · `autopilot/service.py:199,311` · `discovery/hire/match.py:689` · `discovery/recommend.py:599` · `exports/service.py:130` · `hire_campaigns/service.py:221,232` · `market/contracts.py:438` · `market/listings.py:701` · `orders/service.py:158` · `tenants/invitations.py:446`.
- Fair use: `api/v1/customers.py:250` (risk checks) · `orders/parser/enhanced.py:195` (AI parse) · `market/ai.py:465` (AI helpers; `hires/ai.py` goes through it).
- Metered: SMS `notifications/delivery.py:671`, taken before the send; check there how a certain non-send gives it back · calls `voice/credits.py:150-156` (free-launch path `:267`), `:369`, packs `:488`.
- Payments: `billing/manual_payments.py:92` `PaymentPurpose` (PLAN, MARKET_FEE; add CREDIT_PACK) · `billing/providers/google_play.py` knows **subscriptions only** and has no live API client, so P3 adds the consumable path.
- Tests: `test_entitlements`, `test_free_launch`, `test_billing`, `test_manual_payments`, `test_voice_credits`, `test_shop_switches`, `test_tenant_isolation`.

### Plan, price, upgrade and limit text
- **Web pages:** `(shared)/plans`, `pricing`, `subscription`, `upgrade` · `(seller)/home/page.tsx:226-305` (upsell) · `(seller)/creators/explore/page.tsx:189` · `components/AppSettings.tsx:116-123` · `components/current-access.tsx` · `components/ui.tsx:199` (402) · `components/ManualPayment.tsx` · `components/Referral.tsx`, `ShopSetup.tsx`.
- **Web copy:** `lib/access.ts` · `app-settings.ts` (`set.sec.plan`, `set.plan.*`) · `autopilot.ts` (`ap.l.PLAN`, `ap.r.NOT_IN_PLAN`) · `crm-strings.ts` (`crm.locked`) · `discovery.ts` (`disc.seller.needsPlan`) · `hire-explore.ts` (`hire.ex.upgrade`) · `home-strings.ts` (`home.upsell*`) · `i18n.ts` (`ins.planLocked`) · `integrations-strings.ts` (`ORDER_LIMIT_REACHED`) · `manual-payment.ts` (`mp.*`) · `network-strings.ts` (`acct.plan`) · `seller-home.ts:107` (`dealFeeSaving`) · `shop-switches.ts` (`AI_PARSE_LIMIT_REACHED`) · `words.ts:22`.
- **Web fee text:** `market-deals.ts` (`deal.sponsor.hint`, `deal.sponsor.sellerCost`, `earn.order.cost`) · `market-money.ts` (`money.fee`) · `components/hire/HireDetail.tsx:88` · `market/SponsoredCard.tsx`, `OrderCreatorLine.tsx`, `MoneyViews.tsx:227`.
- **Public site:** `components/site/FeeTable.tsx`, `FeesPage.tsx`, `SplitToggle.tsx`, `RolePages.tsx:107-152` (earn / sell FAQ), `SiteHome.tsx:305-312` (table, JSON-LD), `app/ecomsbd/home.tsx:557` (JSON-LD), `lib/site-config.ts:15-270`, `lib/site-copy.ts` (BN about `:258-480`, EN about `:833-1050`).
- **Flutter:** `features/billing/plans_screen.dart`, `free_launch_notice.dart`, `manual_payment_screen.dart` · opened from `app/router.dart:39,260`, `menu/menu_overlay.dart:147`, `menu/more_screen.dart:190`, `notifications/notification_centre_screen.dart:101`, `settings/settings_screen.dart:426-460`, `shared/data_state.dart:118,411,452-498` · `insights/insight_widgets.dart:418`, `profit_detail_screen.dart:96` · copy in `l10n/app_strings_data.dart` (`plan.*`, `plans.*`, `pl.*`, `settings.plan*`, `menu.subscriptionSub`, `bookable.notEnabled`), `autopilot_strings`, `crm_strings`, `integrations_strings`, `shop_switch_strings`.
- **Flutter fee text:** `l10n/deal_strings.dart:92-97` · `features/hire/campaign_screens.dart:654` · `deliverable_card.dart:174-181` · `data/hire/work.dart:153`.
- `formatDay` is imported from `plans_screen.dart` by two other screens: move it before deleting the file.
- **Legal lines for the operator (P7):** `app/terms/content.ts:35-43` (section 3, EN + BN) · `app/privacy-policy/content.ts:44` and its BN twin.

### Referrals (P4)
- Seller → seller: `app/referrals` (`CREDIT_DAYS` of plan credit after the first approved TrxID payment; started by `payment_approved` `service.py:462`). UI: `components/Referral.tsx`, `ShopSetup.tsx`, `lib/referral.ts`.
- Creator → creator: `app/creators/referrals.py` (a **visibility boost**, no money). UI: `market/ReferralCard.tsx`, `studio/level`, Flutter `market_trust/trust_views.dart`.

### Signals that can link a seller and a creator (P4)
| Signal | Where | Usable |
| --- | --- | --- |
| Same owner | `ReferralService._share_an_owner` (`referrals/service.py:437`); contracts already refuse it (`MARKET_SELF_DEAL`, `market/contracts.py:335`) | yes |
| Device | `devices.install_id` (unique per user, so one install can belong to two users) | yes |
| Owner phone | `users.phone_search_hmac` | only when the owner gave a phone |
| Payout number | `creator_profiles.receive_method_enc`: encrypted, not comparable | P4 adds a keyed hash column; a seller has no payout number |
| IP | `auth_sessions.client_ip_hash`: a keyed hash of the **whole** address | P4 adds a keyed /24 hash |
| Buyer is the creator | `commissions/integrity.py` `self_purchase` | yes, already voids the commission |

There is no `market_trust` backend module: that name exists only as a Flutter folder. The rows above are the signals.

### P1 targets
- `components/site/Placements.tsx` (255 lines), `PlacementStage.tsx`.
- Web: `creators/campaigns/new/page.tsx`, `market/SponsoredCard.tsx`, `hire/HireDetail.tsx`, `creators/explore/page.tsx`.
- Flutter: `hire/campaign_screens.dart`, `hire/hire_page.dart`, the sponsored card, `market_seller/creators_tab.dart`.
- `formats.yaml` has **14** codes, not 13: `LIVE_SHOUTOUT` and `LIVE_SELLING` share the `live` scene.

## Findings that shape the later phases
1. **Version 1 of the book.** It holds one seller rate, while production has several. v1 = seller 2000, creator 0: exactly what the only existing contract pays. No hire or sponsorship exists, so the hire rates need no backfill.
2. **No median exists.** The math must work with no data. **Settled by D7.** ৳2,000 stays a test fixture only.
3. **Ending free launch is a change for the worse.** Today SMS is unlimited and calls stop only at the daily cap; P3 makes them 50 / 20 a month plus packs. Part 1 §1.2 rule 3 then asks for 7 days' notice, but notices are built in P7. **Settled by D1.**
4. **A merge to main deploys the API and worker by itself.** So P2, P3 and P4 go live when merged, and each has a migration. **Settled by Process:** one merge, in P8, using the manual order (dump, pause auto deploy, migrate, deploy, watch).
5. **P4 before P6 would give discounts nobody sees.** **Settled by D2.**
6. **Creator → creator referrals.** Creators pay 0 %, so a 0 % deal gives them nothing. **Settled by D5.**

## Decisions

Operator, 2026-12-18. These are final.

- **D1 — SMS and call limits (P3).** P3 builds the metering but publishes it in a Pricing Book version whose `effective_from` is the 1st of a month, at least 7 days after the in-app and push notice. The notice goes out in P8, after the workstation screen exists. Until then today's behaviour stays: free, with the voice daily caps.
- **D2 — Promotions (P4).** Seed WELCOME_DEAL, REFERRAL and FEE_HOLIDAY as DRAFT. Activate WELCOME_DEAL and REFERRAL in P8, after the seller screens are live and D3 is in place. FEE_HOLIDAY stays DRAFT.
- **D3 — Who counts as one person (P4).** Email is not enough: emails cost nothing to make.
  - WELCOME_DEAL and FEE_HOLIDAY need a one-time phone verification by OTP, asked at the moment of claiming. The FeeBreakdown offer line says "Verify your phone to unlock".
  - `person_key` = HMAC(pepper, E.164 phone).
  - Secondary link signals: the verified email, payout numbers, bKash TrxID sender numbers from paid invoices, the device ID and the IP /24 hash.
  - The OTP is sent by the platform SMS provider and does not count against the shop's SMS benefit.
  - Limits: 3 OTP sends per phone per day, 10 per IP per day.
  - Store only hashes plus the last 2 digits for display. Add a line to PRIVACY.md.
- **D4 — Link signals (the first commit of P2, in this branch).** Record an IP /24 hash (HMAC with a pepper, rotated yearly) and the app device ID, on sign-in and on every money action. Keep them 90 days. Counts stay out of this public repo.
- **D5 — Creator referrals.** Creator refers a creator: today's visibility boost, unchanged. Creator refers a shop: the shop gets the REFERRAL fee credit (one 0 % deal, cap ৳300) and the creator gets the visibility boost. The linked-party rule still applies: a deal between the referring creator and the referred shop is allowed only if they are not linked.
- **D6 — Fee pickers.** `market/advisor.py` and `hire_campaigns/swarm.py` join P2's callers that switch to `app/fees/rates.py` and `quote.py`. The grep test for fee literals covers both.
- **D7 — No settled deals yet.** The promotion math uses each promotion's cap as C. The admin shows "estimate — no deals yet" until there are 30 settled deals.
- **D8 — No refund of unused packs (operator, 2026-12-21).** A pack lasts 90 days; SMS and calls left unused are not paid back. Said in the Terms (section 3, both languages, dated 21 December 2026), on the web packs page and in the phone strings. FEE_HOLIDAY stays off (DRAFT).
- **D9 — Free 15 %, Growth 7 %, Pro 5 %, plans and credit top-up (2026-12-22), see PROGRESS_PLANS.md.** Optional Growth (`starter`, ৳499 a month) and Pro (৳1,499) only lower the ad fee and add SMS, calls and AI; the workstation stays free. Free's fee goes to 15 % on a date published with the 7-day notice. SMS 1,000 and Calls 500 packs cost ৳450. This replaces the "no plans" line of P6.

Working notes:
- 2026-12-19 (P8): the seller routes of `/v1/promotions` were mounted without `SELLER_ONLY`; a creator workspace could call them. Fixed. Main had not moved, so no rebase.
- 2026-12-19 (P7): the price notice names the day in words and, when SMS and calls begin to count, the free month. `POST /v1/admin/pricing/announce` ("Tell shops now") sends the notice of the version in force once; needed because the migration that writes version 2 tells nobody.
- 2026-12-19 (P7): docs: `docs/PRICING_BOOK.md`, `docs/PROMOTIONS.md`, `docs/WORKSTATION.md` (was `FREE_LAUNCH_MODE.md`).
- 2026-12-19 (P6): web: `lib/fees.ts` (lines and copy), `components/fees/*`, `(shared)/workstation`. Phone: `lib/design/components/fee_breakdown.dart`, `lib/features/billing/*`, `lib/l10n/fees_strings.dart`. The copy of the two means the same; change both. `/plans`, `/pricing`, `/subscription` and `/upgrade` lead to `/workstation`, on the web and in the app.
- 2026-12-19 (P6): the code field, the phone check and the packs show only to who has `billing.manage` (the owner), as in the API. The packs stay hidden while SMS and calls are free (`FREE_NOW`); the page then says what will be free later and that we tell 7 days before.
- 2026-12-19 (P6): `GET /v1/promotions/mine` has `held` (deals whose discount is under review). While `PROMO_PHONE_PEPPER` is unset, an offer that needs a phone is not shown at all, so nobody meets a check that cannot work.
- 2026-12-19 (P6, Android): new package `in_app_purchase`. The app starts the purchase and sends the token; the server consumes it. Unfinished purchases are sent again when the Workstation page opens. **Not tried with a real purchase or a real Android build** (the Android SDK on this machine is broken): both are part of the Android release.
- 2026-12-19 (P6): the public site reads `pricing` and `offers` from site-config while it is built and again in the browser. A new price shows at once; the words in the static HTML follow at the next site build.
- 2026-12-19 (P5): `/admin/*` has one sign-in and one menu (`components/admin/AdminConsole.tsx`); the token stays in that component's memory, and the two older admin pages use it too. New pages: pricing, promotions (+ one promotion), coupons, review. English only.
- 2026-12-19 (P5): the math panel shows the answer of `POST /v1/admin/promotions/simulate`; the web computes only how long a budget lasts. `apps/web/tests/fixtures/promotion-math.json` is checked by a backend test and a web test, so the two cannot drift.
- 2026-12-19 (P5): added to the API: `GET /v1/admin/promotions/coupons?q=` (start of a code), `GET …/review/{use}/links` (what a shop and a creator share right now, by kind only), names in the lists of uses, and `POST /v1/admin/sms/credits/{shop}/packs` (SMS for one shop, audited; calls had one).
- 2026-12-19 (P4): the engine is `app/promotions`. `engine.py`: one deal, one promotion: `reserve` when it is made, `settle` when it is paid, `release` when it is called off, `take` / `give_back` per order of a commission contract. `offers.py`: what the seller sees and types. `service.py`: the admin's side. `stats.py`: the math. Migration `a76001`, the last link of the chain.
- 2026-12-19 (P4): a deal's fee column (`platform_fee_paisa`, `seller_fee_paisa`, `fee_paisa`) is **after** the discount, so wallets, statements and invoices needed no other change; `fee_discount_paisa` beside it says what was taken off, `promotion_id` which offer. Show full fee = the two added up.
- 2026-12-19 (P4): a HELD use charges the normal fee. Clearing it pays the difference into the wallet (ESCROW) or off the next fee invoice (`promo_credit_paisa`).
- 2026-12-19 (P4): **until `PROMO_PHONE_PEPPER` is set, nobody can prove a phone, so WELCOME_DEAL and FEE_HOLIDAY reach nobody**; `GET /v1/promotions/mine` says `phone.available: false`. Codes and referral rewards need no phone.
- 2026-12-19 (P4): a commission contract's value is unknown at the start, so `min_deal_paisa` is not checked there, and the offer lasts until its cap or its end. Two shops that invite each other are compared by owner, phone, email and device, not by network: a whole market may share one.
- 2026-12-19 (P4, **breaks old referral clients**): `GET /v1/referrals` answers `credit_days: 0` and a new `reward` (rule, cap, smallest deal, end). Error `REFERRAL_AFTER_FIRST_PAYMENT` is now `REFERRAL_AFTER_FIRST_DEAL`. A code may also be a creator's `@handle`. The old plan-credit code is gone; pending referrals earn the new reward. **P6 rewrites `components/Referral.tsx` and `lib/referral.ts`, which still promise free plan days.**
- 2026-12-19 (P4, for P6): `GET /v1/promotions/quote?type=&amount=&creator=` is the fee breakdown with the shop's own offer (`promotion`, `discount_paisa`, `locked` = waits for a proved phone); the public `GET /v1/fees/quote` knows no shop. Hire quotes carry the same fields. `code/check` and `code/apply` take `{code, context: {place: DEAL | WORKSTATION | PACK, deal_type, amount_paisa, pack_code}}` and answer with ready sentences in both languages.
- 2026-12-19 (P4, for P5): `/v1/admin/promotions`: list, create, read (with `stats` and `economics`), `PUT`, `POST {id}/activate|pause|resume|end`, `{id}/codes` (`?format=csv`), `{id}/codes/bulk`, `{id}/redemptions`, `review`, `review/{use}/clear|reject`, `simulate`. Reading needs BILLING_READ, writing PROMO_WRITE (OPS, SUPERADMIN).
- 2026-12-19 (P4): P3 counted a hire's kill fee twice in the settled deals behind the ad bonus; fixed in `fees/settled.py`.
- 2026-12-19 (P3): `entitlements/catalog.py` has one set, `workstation(body)`; the three plan codes all map to it at price 0. The entitlement checks listed under Seams still run and always pass. Only fair use (risk checks a day, AI reading and AI helpers a month) and, when metered, SMS and calls have a ceiling, all from the book.
- 2026-12-19 (P3): `FREE_LAUNCH_MODE` is ignored (one log line at boot when it is set). Gone: `RISK_CHECKS_DAILY_SAFETY_LIMIT`, `AI_PARSE_MONTHLY_SHOP_CAP`, `MARKET_AI_MONTHLY_SHOP_CAP`, `PLAN_PRICE_OVERRIDES`, `PLAN_ENTITLEMENT_OVERRIDES`. **A shop's AI month rises from 300 (reading) and 100 (helpers) to the book's 1,000 when this deploys**; the platform's daily AI caps stay.
- 2026-12-19 (P3, D1): metering follows `benefits.metered` and is off in both versions, so SMS and calls stay free. The shop and global daily call caps now always apply, metered or not. To test metering, use `meter(monkeypatch, ...)` from `tests/conftest_billing.py`.
- 2026-12-19 (P3): credit lives in `app/credits`. Order: month's benefit, ad bonus, promotion grants (`PackSource.PROMO`), oldest pack. One SMS may be paid from several of them, all or nothing. **P4 gives SMS and calls with `credits.packs.grant(source=PROMO, grant_key=...)` plus one `promotion_ledger` GRANT row.**
- 2026-12-19 (P3): `promotion_ledger` (migration `a75001`, the last link of the chain) is append-only in the ORM. P4 adds its campaign types to `PromotionType` and the foreign key of `promotion_id` with its own table.
- 2026-12-19 (P3): no shop can connect its own SMS gateway or voice provider: both are ecomsbd's. Only WhatsApp goes through the shop's own connection, and it is never metered. **P6 must not promise "connect your own SMS or voice provider".**
- 2026-12-19 (P3): packs: `GET /v1/billing/packs`, `POST /v1/billing/packs/pay` (TrxID, web and direct APK), `POST /v1/billing/packs/play-verify` (Play). **P6, Android: the app must not consume or acknowledge the purchase; the server does. When the answer says `consumed: false`, send the same token again later.** The Play product id is the pack code in lower case.
- 2026-12-19 (P3): nothing sells a plan. The old routes keep their shape and say no. Stored plan payments and Play subscriptions can still be read, verified and reviewed. With plans free, the old shop referral (credit after a plan payment) is closed for good; P4 replaces it.
- 2026-12-19 (P3): no code turns a paid subscription into wallet credit, because there are 0 paid ones. **P8 counts them again before the deploy.** If one exists by then, the operator decides by hand.
- 2026-12-19 (P3): not built: taking a pack back when Google refunds or voids a Play purchase, and an admin grant of SMS credit (calls have one). The second belongs to P5.
- 2026-12-18 (P2): the Pricing Book is `app/pricing` (table `pricing_versions`, migration `a74001`, the last link of the chain). Default numbers live only in `app/pricing/seed.py`. Read a price with `pricing.service.active(db)`, a new deal's rates with `fees.rates.current(db)`, a contract's with `contract_fee_bps`, and round every ecomsbd fee with `fees.quote.fee_of` (half up). Holdback, TDS and the kill fee are not ecomsbd fees: `hires.settlement.share_paisa`, rounded down as before. `test_pricing.py` fails on a fee number anywhere else in `app/`.
- 2026-12-18 (P2): version 1 (20 %) and version 2 (10 %, active from the moment the migration runs) are written by the migration. So the 10 % starts in P8 with the migrate step, a few minutes before the new build: a contract the old build makes in between has no stored rate and is priced by its start time.
- 2026-12-18 (P2, D1): `benefits.metered` is false in both versions: SMS and calls are free as today. **P3 reads this flag**, and the version that turns it on counts as worse, so the 7 days are enforced by the code.
- 2026-12-18 (P2): what state a version has is for people; which price applies follows `effective_from` alone. One version may be scheduled at a time; publishing another needs `replace_scheduled`. A rollback is a new version and obeys the same notice rule.
- 2026-12-18 (P2): every shop gets a notice when a version is published and again when a scheduled one begins. Creators get one only when the creator fee changes. **The migration itself sends no notice**: the 20 % to 10 % news is the P7/P8 notice.
- 2026-12-18 (P2): the creator fee applies to hires only. Commission and sponsored deals have no creator-fee line in the ledger; they store the rate and do not charge it. Creator fee on new hires falls from 5 % to 0 %.
- 2026-12-18 (P2): the settings `MARKET_FEE_BPS_*`, `MARKET_PROMO_FEE_*`, `HIRE_FEE_SELLER_BPS_*` and `HIRE_FEE_CREATOR_BPS` are gone; leftover values in production are ignored. Site-config keeps its old `fees` keys (every plan = the one fee) and has a new `pricing` key.
- 2026-12-18 (P2): the preview prices past deals at the draft's rates, although real deals keep theirs, so a real change arrives more slowly than it shows.
- 2026-12-18 (P2, D4): `link_signals` (migration `a73001`) holds one row per user, kind (NETWORK, DEVICE) and keyed hash. `app/auth/link_signals.py` is the only writer: new sign-ins (both auth paths) and the routes in `MONEY_ACTIONS`. **P3 and P4 must add their own money routes there** (credit packs, code apply, phone claim); a test fails if a listed route does not exist. P4 compares rows between the members of two workspaces on (`kind`, `value_hash`) with `last_seen_at` in the last 30 days.
- 2026-12-18 (P2, D4): the device signal comes from the phone app only (header `X-Install-Id`, from the next Android release on). The web has no installation id and none was added, so web users have the network signal only. An IPv6 address counts by its /56. Deleting an account deletes its signals. Env name: `LINK_SIGNAL_PEPPER` (32+ characters; unset = nothing recorded).
- 2026-12-18 (P1): the API stores no ad format for a sponsored offer and no position for a campaign or hire. The seller's choice therefore goes out as one readable line at the top of the brief ("Ad placement: Product segment inside a video · Middle"; EN or BN), and the frame is drawn by reading that line back (`readPlacement`, web and phone). It uses up to one of the ten key messages, or part of the 500-character offer brief. Older offers without the line show no frame. Changing the format names, position names or the line's prefix breaks the reading of old briefs.
- 2026-12-18 (P1): `/earn` and `/how-it-works` keep the six overlay scenes; `/sell` shows all 13. The 14 formats use 13 scenes (both live formats share one).
- 2026-12-18: the prompt is saved as `docs/build/FEES_PLACEMENTS_PROMPT.md`, the name the prompts use.

## Operator actions

**Part 1, before the merge: done 2026-12-19** (both secrets added; "10 %, VAT included" approved by the operator; go given). The legal wording (item 2) is live since the same day.
1. Add two secrets to production: `LINK_SIGNAL_PEPPER` (D4) and `PROMO_PHONE_PEPPER` (D3): two different random texts of 32 letters or more. Never change the second one later: every shop would have to prove its phone again.
2. Read the legal lines below and decide the new wording, or say that they may wait.
3. Ask the accountant whether "10 %, VAT included" (15 % VAT inside the fee) may be shown like this.
4. Say go for the one merge and deploy.

**Part 2, after the deploy:**
1. Google Play: create one-time products (consumable) `sms_200` ৳100, `sms_1000` ৳450, `calls_100` ৳100, `calls_500` ৳450 (lower case: Play allows no capitals). Deactivate the old subscriptions. Set `PLAY_SERVICE_ACCOUNT_JSON` for an account that may read and consume orders, then turn on `play_billing_enabled`. Nothing is sold before SMS and calls are metered (D1).
2. Build and publish the Android release. The fee lines, offers and the Workstation page reach phones only with it. `in_app_purchase` is new: make one real test purchase before packs go on sale.
3. Remove `FREE_LAUNCH_MODE` and the five retired settings from production.
4. Decide on FEE_HOLIDAY. **Operator 2026-12-21: stays off (DRAFT) for now.**

## Legal lines that name plans or fees (P7; nothing was rewritten)

Each has a Bangla twin beside it. New wording, written 2026-12-19: `docs/legal/TERMS_PRIVACY_FEES_DRAFT.md`. Live since 2026-12-19 (PR #183, the operator's yes). The old lines below are history.
- `apps/web/app/terms/content.ts:35-39`, section 3 "Free Launch Mode and pricing". Says that billing is switched off, that Free Launch Mode may end and that a "paid plan" may come. **No longer true after P8**: there are no plans, and there is a 10 % fee on creator deals.
- `apps/web/app/terms/content.ts:27`, section 2. Says ecomsbd is not a marketplace. Not a price, but it does not fit the creator deals.
- `apps/web/app/terms/page.tsx:7`, the page description: "Free Launch Mode". The Bangla page has its own.
- `apps/web/app/privacy-policy/content.ts:44`, section 4. Says "free launch mode with billing disabled" and that no bKash or Nagad payment details are collected. **When packs go on sale, we store the payer's number and TrxID.** The phone check of an offer (a hash and 2 digits) is in `docs/PRIVACY.md`, not yet in the public policy.
- `docs/legal/V6_SPONSORSHIP_TERMS_DRAFT.md:37-40` (Bangla `:126-128`), clause 4: "10 % on the Free plan, 8 % on Starter, 5 % on Pro. The creator pays 5 %". A draft, not published. Must become 10 % for every shop and nothing for creators before it is shown.

## Log
- 2026-12-18 · P0 · production numbers, seams and findings written. No code changed, so no tests were run. Checkpoint saved — start a new session with Prompt B.
- 2026-12-18 · P1 · placements on `/sell`, the campaign wizard, the sponsored offer and its card, the hire page and the Creators hub, web + phone. Targeted tests pass: web 101 (14 files), phone 82 (6 files), typecheck, lint and analyze clean. Screenshots in `qa-output/fees-p1/` (git-ignored). The workspace parts were checked on a local page with mocked API answers; the hub section was not opened inside the signed-in app, so that is on the P8 signed-in walk. Checkpoint saved — start a new session with Prompt B.
- 2026-12-18 · P2 · link signals (D4) and the Pricing Book: versions, notice rule, preview, admin API, `GET /v1/fees/quote`, site-config `pricing`, and the version stored on every deal. All fee pickers now read the book. Targeted tests pass (pricing, money, hire, market, site, admin, config, migrations); mypy and ruff clean. The backfill was checked on SQLite with one old row in each of the four tables, up, down and up again. Not run locally: PostgreSQL, because Docker keeps its data on the failing disk. CI runs the migrations and the suite on PostgreSQL on push; read that result in P8 at the latest. Checkpoint saved — start a new session with Prompt B.
- 2026-12-19 · P3 · one free workstation for every plan code, SMS and call credit (benefit, bonus, grants, packs), the monthly ad bonus, `promotion_ledger`, packs by TrxID and in Google Play, plans no longer sold. Targeted tests pass (48 files around credits, billing, entitlements, voice, messaging, hire, market, site, admin, config); mypy and ruff clean. Migration `a75001` checked on SQLite: up, down, up. Not checked: PostgreSQL (CI, read in P8), and Google Play with a real purchase (no service account or products yet; tests use a fake). Checkpoint saved — start a new session with Prompt B.
- 2026-12-19 · P4 · promotions: one best offer per deal, budgets and limits per person, codes, phone check by text, review queue, numbers (break-even, lift, payback), referral rewards, advertised offers in site-config, seller and admin API. Seeded offers are drafts (D2). Targeted tests pass (61 new, plus money, hires, referrals, payments, pricing, config, isolation); mypy and ruff clean; the migration goes up and down. Checkpoint saved — start a new session with Prompt B.
- 2026-12-19 · P5 · admin console: Pricing Book (draft, preview, publish, history, rollback), promotions (templates, live cost panel, payback chart, measured effect, export), codes and credit, review queue. Targeted tests pass (web 27, backend promotions 39); typecheck, lint, mypy and ruff clean. Looked at with mocked API answers at 1440 and 390; screenshots in `qa-output/fees-p5/` (git-ignored). Not walked against a real API: that is on the P8 signed-in walk. Checkpoint saved — start a new session with Prompt B.
- 2026-12-19 · P6 · seller screens on web and phone: fee breakdown with offer and code on every deal, offer banner, the Workstation page instead of plans, packs by TrxID and Google Play, `/fees` with a calculator, plan words gone (a test on each side checks). Targeted tests pass: web 87 (10 files) after one run of the whole web list, phone 284 (19 files), backend promotions 3; typecheck, lint, analyze and mypy clean. Screenshots at 360 and 1440, EN + BN, with mocked API answers in `qa-output/fees-p6/` (git-ignored); the seller Home banner was seen only on the Creators page there. Phone layout is checked by tests at 360×800, not on a device. Checkpoint saved — start a new session with Prompt B.
- 2026-12-19 · P7 · the price notice in clear words (day, fee, free month) and a button that sends it once for the version in force; `PRICING_BOOK.md`, `PROMOTIONS.md`, `WORKSTATION.md`, status table; the legal lines for the operator. Targeted tests pass (backend pricing 41 and alerts, web admin); typecheck, lint, mypy and ruff clean. Stopped here as asked: P8 waits for the operator. Checkpoint saved — start a new session with Prompt B.
- 2026-12-19 · P8 · released. CI green on `4c171b7` (16 jobs: backend on SQLite and PostgreSQL, Flutter, web), the same tree as main `ab14dff`. Order: auto deploy paused, merge, backup, migrations a73001-a76001 (34 s), API and worker (build `stable-oil-5474`, boot 72 s), web `187f06e0`, site `e7da6ac5`. Rollback: build `lavish-mailbox-3142`, web `15a335b2`, site `3f84804f`; the database stays. Checks: API 13/13, web 17/17, site 15/15, no error lines in the logs, a signed-in walk with the test shop (desktop and 390 px), admin Pricing and Promotions. WELCOME_DEAL and REFERRAL are running; FEE_HOLIDAY is a draft. The backup is a CSV export from one read-only snapshot, not a `pg_dump`: Docker's data is on the failing disk. A restore from it was not tried. Not tried either: the phone code with a real phone.
- 2026-12-19 · P8 · PR #183 merged on the operator's yes (main `3f3b6a9`; site `88a18c32`, web `c158c2c2`; rollback site `e7da6ac5`, web `187f06e0`). New Terms and Privacy pages live, EN + BN. "Tell shops now" sent once for version 2. Version 3 (only `benefits.metered` changes) is scheduled for 1 January 2027, 00:00 in Dhaka, and every shop was told. A third notice goes out by itself when it begins. To stop it, publish another version with `replace_scheduled` before that day, and tell shops.
