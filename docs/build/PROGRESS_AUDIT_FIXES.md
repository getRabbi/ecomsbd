# Production audit fixes: progress

Branch `fix/audit-p0`, from main `fe586f71`. No migration. **Not merged, not deployed, no production setting changed, no flag turned on.**

## Phase 1 (2 January 2027): done in code

| Item | What it does now | Main files |
| --- | --- | --- |
| P0-01 Creator payment protection | **Not received** works on a payment marked as sent even with `market_disputes_enabled` off, on the API, web and phone. Silence settles a payment only when the flag has been on for the full 7 days (installed phone apps hide the button while it is off) and no dispute is open or ended in those days. The others wait and show in admin: Market money, "No answer in 7 days", and on the admin Home queue. Two open disputes, or one about something else, no longer settle a payment | `backend/app/market_ledger/{statements,payments}.py`, `backend/app/disputes/service.py`, `backend/app/api/v1/{market_money,market_admin}.py`, `backend/app/admin/home.py`, web `MoneyViews.tsx`, `PayPanel.tsx`, `admin/market-money`, phone `creator_payments.dart`, `pay_screen.dart` |
| P0-02 Packs a shop cannot use | One check, `pack_blocker`, says if calls or SMS can run for this shop. Online payment, bKash/Nagad TrxID and the pack list use it before any money moves. A service the shop switched off itself can still be bought, and says so. Payments already sent, Google Play receipts and old credit still count | `backend/app/billing/{pack_use,manual_payments,online_payments}.py`, `backend/app/api/v1/billing.py`, web `PackShop.tsx`, `SellerPlan.tsx`, `lib/fees.ts`, phone `pack_shop.dart` |
| P0-03 COD from a pasted message | Total, paid and due lines in English, Bangla and Banglish are read as money, never as a product. A written due amount is the COD; without one it is total minus paid. Paid in full, or amounts that disagree, give a low confidence and a tick box: the order cannot go on until the seller says the COD is right. Chat drafts with such a doubt are not confirmed by autopilot | `backend/app/orders/parser/{payments,deterministic,charges,merge,base}.py`, `backend/app/chat_orders/service.py`, `backend/app/api/v1/orders.py`, web `PasteDetect.tsx`, `lib/orders.ts`, phone `order_compose_screen.dart` |

Tests added: `backend/tests/test_pack_use.py`, `test_paste_payments.py`, and cases in `test_market_money.py`, web `paste-money` and `fees`, phone `commerce_flows`, `fees_screens`, `market_money_screens`.

## Phase 2 (2 January 2027): done in code

| Item | What it does now | Main files |
| --- | --- | --- |
| 1 Homepage calculator | One order is counted by `lib/commission.ts` in whole paisa, the month is that times 4.3 weeks, and only the number on the screen is rounded. ৳300, 10% off, 5%, 100 a week is ৳5,805. All 241,500 slider places at five fee rates are in the web test; the 12,075 price, rate and fee combinations were also compared with the settlement engine (no difference) | `apps/web/lib/site-home.ts`, `components/site/HomeLive.tsx` |
| 2 Prices | The source is the Pricing Book: version 5 is in force, Free 15%, Growth 7%, Pro 5%, SMS and calls counted by month. "10%" was left only in the Terms, and so was "SMS and calls are free today". The Terms now name no rate and point to the Fees page. `pricing.effective_from` is new in the public config, so the Fees page and the seller's plan page say since when the prices count and that an older deal keeps a lower fee. The calculator and the plan cards show commission, fee, plan price and the total apart. Offers say they are once per person after a phone check | `backend/app/site/config.py`, `promotions/offers.py`, web `fee-words.ts`, `home-words.ts`, `FeeNumbers.tsx`, `SellerPlan.tsx`, `terms/content.ts` |
| 3 Payment timeline | `money.timeline` (new in the public config) gives the return time, the list day, the days to pay and, only while disputes are on, the days after which silence counts. One text module turns them into the six steps (five for protected payment); the homepage shows them and its FAQ uses the same days | `backend/app/site/config.py`, web `lib/money-timeline.ts`, `HomeLive.tsx` |
| 4 AI in the paste box | `GET /v1/orders/parse/reader` says if this shop's text may go to the AI service (platform flag, the shop's own switch and a provider). The box says on or off from that, and nothing when there is no answer. Consent and data handling did not change | `backend/app/api/v1/orders.py`, web `PasteDetect.tsx`, `workstation-strings.ts` |

**For the owner to read (legal):** Terms section 3, paragraphs 2 and 4 (marked `LEGAL REVIEW REQUIRED`; move `termsUpdated` to the release day). The Privacy Policy does not say that pasted order text can go to an outside AI service when a shop has AI reading on; it needs a sentence from the owner or a lawyer.

## Phase 3 (2 January 2027): done in code

| Item | What it does now | Main files |
| --- | --- | --- |
| 1 What can be sold now | A product that was posted keeps its step. Apart from that the Home answer has `selling` (live, paused, in review, drafts). With nothing live the first thing to do is to start, finish or post a product, and inviting creators comes after it | `backend/app/market/seller_home.py`, `api/v1/seller_home.py`, web `lib/seller-home.ts`, `components/seller/home/` |
| 2 Comparing creators | Platform, topics, checked followers, work samples, prices and "free for work" stand in every column. A measured row (delivery, rating) shows only when a creator has one, and a note says there is no record yet | `backend/app/creator_profiles/explore.py`, web `CompareBox.tsx`, `lib/market-v2.ts` |
| 3 Shop page percentage | One percentage, the shop page's. The ring on Home counts steps (n of 4) | web `NewShop.tsx`, `ShopSetup.tsx` |
| 4 Test workspaces | `/me` sends `is_test`; the menu shows "Test". A test creator is in no list, search, comparison or public page (tests) | `backend/app/api/v1/tenants.py`, web `shell.tsx` |
| 5 Four counters | One card on the Profile page, four answers: first questions (step of 4), profile (percent), shops can find you (yes or no), product suggestions (n of 6). One strong button, the next thing to do. `GET /v1/network/access` sends `visibility` and `matching` | `backend/app/network/service.py`, web `lib/standing.ts`, `components/studio/Standing.tsx` |
| 6 Empty Opportunities | The API reads on until a page has a deal; an empty feed has `empty_reason` (11 codes) and the page says it in words with one thing to do. "Load more" reads on until a filter keeps something, and is not there under an empty feed. Filters can be cleared in place | `backend/app/discovery/feed.py`, `api/v1/discovery.py`, web `lib/feed-empty.ts`, `StudioFeed.tsx` |
| 7 Earnings | While shops pay straight there are five steps: estimate, return time, ready for the next list, due from sellers, paid; and the day of the next list. Payments has help for a missing payment. With protected payment the view is as before. Withdrawals, their minimum, wait and fee were not touched | `backend/app/api/v1/market_earnings.py`, web `MoneySteps.tsx`, `MoneyCard.tsx`, `PaymentHelp.tsx` |
| 8 Blue tick and being found | A creator with the tick but without a photo or channel is told so on Home, Profile, Settings, Messages and Work, with the link | web `Standing.tsx` (`NotShown`), `GetVerified.tsx`, `SetupLine.tsx` |
| 9 Empty pages | Brands, Work (finished, invites), Messages, Reviews and Saved say when something comes and where to go | web, the same pages |

## Remaining

1. **Pending payments (read-only look, not run on production).** After the release, a payment that is past 7 days with no answer stays pending until the creator answers or support looks at it. To see them first:

   ```sql
   select count(*), min(marked_at), sum(amount_paisa)
   from market_statements
   where state = 'PAID_MARKED' and marked_at <= now() - interval '7 days';
   ```

   Payments that silence settled before this fix are not changed.
2. **The operator decides** about `market_disputes_enabled`. Off: nothing settles by silence. On: it starts again 7 days after the flag was turned on.
3. **Installed phone apps.** Not received, the pack texts and the COD tick box reach phones with the next store build. Until then the API protects them: no settling by silence, no pack that cannot be used in the list.
4. **Google Play.** Play takes the money before our API hears of it, so the block there is the pack list. A receipt that arrives anyway is still credited.
5. CI and the full suites have not run on this branch.
