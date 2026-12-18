# Fees, placements, Pricing Book and promotions: build ledger

Brief: `docs/build/FEES_PLACEMENTS_PROMPT.md` (Part 1 = the decisions, final) · Base: main `c3edbf3` · One branch and one PR per phase (`fees/pN`)

## Now

**P0 done (2026-12-18). Next: P1, ad placements for sellers (UI only), branch `fees/p1`.**
Read "Seams" and "Findings" below before P2, P3 and P4.

| Phase | What | State | PR |
| --- | --- | --- | --- |
| P0 | Map and ledger | done | this PR |
| P1 | Ad placements for sellers (web + phone, UI only) | next | |
| P2 | Pricing Book (backend, migration) | | |
| P3 | Workstation, benefits, ad bonus, packs (backend, migration) | | |
| P4 | Promotions engine (backend, migration) | | |
| P5 | Admin panel | | |
| P6 | Seller UI, phone, public site | | |
| P7 | Notices and docs | | |
| P8 | Full suites, deploy, production checks | | |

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

### Where a fee rate is picked (P2 switches all of these)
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
2. **No median exists.** The math must work with no data. Proposed: C = the promotion's cap, marked "no settled deals yet". ৳2,000 stays a test fixture only.
3. **Ending free launch is a change for the worse.** Today SMS is unlimited and calls stop only at the daily cap; P3 makes them 50 / 20 a month plus packs. Part 1 §1.2 rule 3 then asks for 7 days' notice, but notices are built in P7. See operator decision 1.
4. **A merge to main deploys the API and worker by itself.** So P2, P3 and P4 go live when merged, and each has a migration. Each needs the manual order (dump, pause auto deploy, migrate, deploy, watch) at its own phase end, not only in P8.
5. **P4 before P6 would give discounts nobody sees.** Proposed: seed WELCOME_DEAL and REFERRAL as DRAFT in P4 and switch them on in P8, where the brief checks that the welcome offer is ACTIVE.
6. **Creator → creator referrals.** Creators pay 0 %, so a 0 % deal gives them nothing. Proposed: keep the visibility boost as that referral's benefit.

## Decisions
- 2026-12-18: the prompt is saved as `docs/build/FEES_PLACEMENTS_PROMPT.md`, the name the prompts use.

## Operator actions
1. **Decide before P3:** when does metering start? Proposed: a published date at least 7 days after the in-app notice.
2. Confirm findings 5 and 6, or say otherwise, before P4.
3. At the end (from the brief): Play one-time products SMS_200, SMS_1000, CALLS_100, CALLS_500 · deactivate the old Play subscriptions · confirm the VAT-inclusive display with the accountant · Android release · decide on FEE_HOLIDAY.

## Log
- 2026-12-18 · P0 · production numbers, seams and findings written. No code changed, so no tests were run. Checkpoint saved — start a new session with Prompt B.
