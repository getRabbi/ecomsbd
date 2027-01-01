# Seller app final UI: build ledger

Brief: `docs/build/SELLER_FINAL_PROMPT.md`, design: `docs/design/seller-final/` (both local files on the operator's machine, see L1) · Base: `creator/studio-final` (`0e3ffee`), which stands on main `b796bae` (L2) · **One branch (`seller/final`), one draft PR, one merge, in S8**

## Now

S0 to S8 are built and proven on a local stack. **Stopped: waits for the operator's yes for the release** (see "Release note"). PR #231 (Creator Studio) goes first. Nothing was merged, deployed or switched, and production was not touched.

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| S0 | Map, no code | done | "seller-final: S0 map" |
| S1 | Tokens, menu, shared parts | done | "seller-final: S1 menu, tokens, shared parts" |
| S2 | Data the screens need (backend) | done | "seller-final: S2 data for the screens" |
| S3 | Home and shop page | done | "seller-final: S3 Home and the shop page" |
| S4 | Find creators, creator page, hire | done | "seller-final: S4 Find creators and the offer" |
| S5 | Work, review, post a product | done | "seller-final: S5 Work, the draft and posting a product" |
| S6 | Orders, Payments, plan, messages | done | "seller-final: S6 Payments, orders, plan and messages" |
| S7 | Analytics, Settings, Workstation, speed, Flutter | done; speed partly (L43) | "seller-final: S7 Analytics, Settings, the Workstation, speed and the phone app" |
| S8 | Proof, then stop | done, stopped for the release yes | "seller-final: S8 proof" and the commits before it |

**Migrations:** the head on this branch is `a91001` (Creator Studio). Open PRs with one of their own: #227 (`a87001`), #229 (`a89001`), #231 (`a90001`, `a91001`). This branch: `a92001` on `a91001` (one empty column, one new table), `a93001` on it (one empty column).

## S0: what the code already has, checked

Paths are under `backend/app/` unless they start with `apps/`.

| Line of the brief | Result |
| --- | --- |
| Menu | Confirmed. `NETWORK_NAV`, `NAV` and `STUDIO_NAV` in `apps/web/lib/nav.ts`; the frame is `apps/web/components/shell.tsx`, the phone's bar is `BOTTOM_TABS` in it |
| Home | Confirmed. `SellerHome.tsx`, `lib/seller-overview.ts` `needsToday`, counts from `GET /market/seller/counts` (`api/v1/market_overview.py`). Home sends 3 calls at first and up to 9 more lower down |
| Analytics | Confirmed. `GET /market/analytics` answers the page in one read, `/export.csv` the file |
| Listing wizard | Confirmed, 1,058 lines, seven steps, `POST /market/listings/from-product` and `/with-product`, `PATCH`, `PUT …/terms`, `POST …/publish` |
| Hires | Confirmed. `POST /hires/quote` returns `funding_paisa`, `fee_paisa`, `fee_vat_paisa`, `total_paisa`, `max_advance_paisa`, `protection`, `problem`. Review window 72 hours (`hire_review_hours`), two revisions, 30% (`hire_kill_fee_bps`) |
| Payments | Confirmed, `api/v1/market_money.py`. `mark-paid` takes `trx_ref` up to 40 characters. **Corrected:** a payment that is marked cannot be marked again, so "Change the TrxID" (PayStates) does not exist yet (S2) |
| Order and creator | **Corrected.** There is a filtered list: `GET /orders?via_creator=true`, used by `components/network/CreatorOrders.tsx` (tab Orders of Deals). It has no counts for each state: the page counts the first 100 rows |
| Prices | Confirmed. `docs/PRICING_BOOK.md`, `GET /v1/billing/plan-options`, `GET /v1/public/site-config`, `GET /v1/fees/quote` |
| Compare, shortlists, invite link, bulk invites, samples, smart replies, counter-offers, result cards, reviews | All there, each has its place below |

**D18, the block.** `overdue_clause` counts a payment that is OVERDUE, or OPEN past its due date, and an ecomsbd bill past its due date. `mark_paid` moves the payment to PAID_MARKED, which neither half counts: **the block is gone at once.** "She says it did not come" (DISPUTED) does not bring it back either; only when support finds that nothing was paid does the payment become late again.

**Where the design says something the code does not do** (the code wins):

| Design | Code | What the screen says |
| --- | --- | --- |
| "The due date waits until she adds one" (no payout number) | The due date runs on | That she has no number yet and we ask her; no word about waiting |
| "If you cannot agree in 3 days, our team looks" | The answer time is in the dispute (`respond_by`) | The date from the dispute |
| Two-step sign-in, "Close the shop" (Settings) | Neither exists for a shop; there is account deletion | Not shown; account deletion keeps its place |
| Alerts by SMS | Notices go to the app and by push; SMS is for buyers | The channels that exist |
| Phone: "Checked on 14 October" (shop page) | The number is not checked, only kept | "We have your number. Creators do not see it" |
| Facts under the shop's name: "Answers in 2 hours", "Creators selling 4" | The public page of a shop has neither | The real public card as it is, with its product rows |
| "She has 48 hours to answer" | `respond_by` of the offer | The date from the offer |
| "Her draft is ready. … 0:18 / 0:52", a player | A draft is a link or up to three pictures, never a file with us | The player when the link can be embedded, else a button that opens it |

### Design blocks without a data source yet

| Block | What we do |
| --- | --- |
| Setup percent and steps of a shop, one sorted "needs you" list, one call for the first screen | S2, `GET /market/seller-home` |
| Orders: a count for each state, filter by creator, period and text | S2, `GET /market/seller-orders` |
| Total owed, late, due, twelve weeks of payments, unpaid bill | S2, `GET /market/money/summary` |
| A screenshot as proof of a payment; changing a TrxID | S2 |
| Notes with a time on a draft | S2 |
| "Seen" on an invite | Only sent, accepted, declined, expired exist. Not shown |
| "Answers in 25 minutes" of a creator | Exists for a profile when measured (S4 decides); never a guess |
| "Who watches" (women, age, districts) | The creator's own `about` and connected numbers; empty when there are none |
| Usual commission of a category (D15) | S2, from live products, only with 20 or more |
| Best time to post, insights, districts | In the analytics report already |
| Cash with each courier, "pays tomorrow" | `GET /money/receivables` has the sums per courier; no day of payment, so none is shown |

### Every feature of today's screens and its place

| Today | New place |
| --- | --- |
| Home: greeting, first need, needs list | `Main`, "Needs you today" |
| Home: verification card, access status | The setup line and `NewShop` step 2; what staff ask for stays on top until it is done |
| Home: setup steps, results | `NewShop`, then the setup line |
| Home: Today rail (creators' cards of the day, own card) | Find creators, under the list; the shop's own card is made there |
| Home: matches of the day, budget finder, more creators, sold videos | Find creators ("For you", budget under the paid goals, sold videos) |
| Home: creators for you | `Main`, three cards |
| Home: brought you, team, activity | The navy card on `Main`; the team and each creator in Analytics |
| Home: your listings, Workstation strip | `Main`, "Products creators sell" and the last line |
| Home: "Know a good creator?" | "Invite someone you know" on Find creators; the referral block stays in the account menu's page |
| Home: offers and fee change banners, founding creators | Banners stay where a shop decides about money (Payments, Plan); founding creators are a badge on the card |
| Creators: tabs For you, Following, New, Saved, Shortlists, Search | For you, Working with you, Saved (lists inside), New here; Following is a filter; search is on top |
| Creators: format tiles, chips, order, filters, compare, leaderboard, spotlight | The goal, chips, order, filters, compare; boards under "More ways to find" |
| Deals: list, pause, resume, end, edit | Work, Products |
| Deals: Requests (applications, invite by handle, invites sent, samples, attribution claims) | Work, Requests; claims under it |
| Deals: Creators (contracts: terms, clicks, posts, pause, end, review) | Work, Products, "Creators who sell for you" |
| Deals: Orders | `/creators/orders` |
| Campaigns: list, new, detail, bids, budget advice, team suggestion, recommended, invite top, results | Same pages, reached from Work, Jobs ("Many creators at once"); only where the shop has them open |
| Hires: list, detail, dispute, result card, review, AI notes, script | Work, Jobs and Finished; the job's page |
| Overlays | From the job and from Work, Jobs, "More" |
| Messages | Same page, new look, the work beside the chat |
| Payments: due, history, fees, disputes, wallet | To pay, Paid, ecomsbd bills, Problems; the wallet only while ecomsbd holds the money |
| Shop profile, network settings, reviews | Shop page with reviews below; public page address and where links go in Settings, Order page |
| Settings (network) and Settings (Workstation) | One page, six groups; the Workstation's own tools stay under "More tools" |
| Workstation menu, 26 items | Nine items, the rest on "More tools" |

## Decisions made while building

- **L1.** The brief and the design folder stay out of the commits: the repo is public. Same as for the Creator Studio.
- **L2.** PR #231 (Creator Studio) is built and green but not merged: that needs the operator's yes. So this branch stands on `creator/studio-final` and its PR points at that branch. When #231 is merged, GitHub points this one at main. Nothing here can be released before #231.
- **L3.** Test shops go on seeing test creators (D7): that is how staff try things. Every real shop never sees one, on any list or in search.
- **L4.** The phone's header also has the bell, beside messages and the shop: the design shows no other way to the notices. The shop's icon opens the shop's menu (shop page, settings, analytics, Workstation, other shops, account, sign out), because the bottom bar has room for five.
- **L5.** An old address keeps its query on the new page (`apps/web/old-routes.mjs`, used by the redirects and by links made in the browser). One product, one job and one brief keep their own addresses.
- **L6.** The seller's screens use the product typeface of the public site (Reddit Sans and its taka sign, 50 KB) under a family name of their own, so the Studio and the Workstation load nothing new. Bangla letters stay the device's own.
- **L7.** The Studio's parts (`sf-*`) read colour tokens; inside the seller's frame those tokens are orange. One set of parts, two looks, no rule of the Studio changed.
- **L8.** D2 (one word for each thing) is checked by `tests/seller-words.test.mjs`: it finds every string key a seller screen uses and reads the words in both languages. Its list of finished screens grows with each phase and is all of them at the end.

- **L9.** D4: a shop that already has a contract, a job or an order with a creator sees the full Home, whatever first step it skipped. Else an old shop that never sent three invites would lose the list of what waits for it.
- **L10.** The first call of Home (`GET /market/seller-home`) is the first screen: setup, first steps, "Needs you today", 30 days, three creators. What is lower down stays with the calls that exist: products creators sell (`/market/seller/analytics`), all orders today (`/analytics/today`). A second new call would only repeat them.
- **L11.** The API sends facts, not sentences and not addresses: `kind`, `count`, `amount_paisa`, `due_at`, `days_late`, `name`. The web and the phone write the words in both languages.
- **L12.** "Hide unfinished creators" is one rule in `market/visibility.py`: a photo, a channel and the blue tick. It holds for every list and search (Find creators, similar, budget, For you, matches, Today, boards, recommended, founding). A creator the shop already works with, and a page opened by its link, stay as they are.
- **L13.** What a shop owes is read in one place (`market_ledger/owed.py`): weekly payments and the parts of paid jobs. Home, Payments and the number in the menu agree because they all ask there. A "return" part of a job is money the creator sends back and is not in it.
- **L14.** The payment weeks of the chart start on Friday, Dhaka time: the day the payment lists close.
- **L15.** The full payout number is written to the audit log each time it is opened (`market.payout_number_viewed`), for payments and for jobs. A page that only shows the orders of a payment asks with `number=false` and opens nothing. Installed apps go on getting it as before.
- **L16.** The running bill of the month comes from the same sum as the real bill (`FeeInvoiceService.running`), so the two can never differ.
- **L17.** On a phone Home follows `PhoneHome`: no table of products and no "All orders today"; they are on Work and in the Workstation, and the phone never asks for them.
- **L18.** The shop page is one page with a panel per line (`?edit=<part>`); a save sends only the fields of that line. The full page as a creator sees it stays at `?preview=1`. It opens also while browsing creators is turned off: it is the shop's own page.
- **L19.** Reviews live on the shop page (`/creators/reviews` redirects there): to write, received with one answer, written, badges. A shop that has no market yet sees no empty review block. On a phone they are under the links, so there is no extra link to them.
- **L20.** Left Home, still to place: Today's cards, matches, budget, videos that sold, founding creators and "Know a good creator?" on Find creators (S4); the offer and fee notices on Payments and Plan (S6). The activity feed is the bell.
- **L21.** The operator asked on 2027-01-01 to build every phase first and test afterwards. From S4 on a phase is committed when it compiles; its tests and pictures run once, after S7. The list of what is owed is under "Tests still to run".
- **L22.** The goal is the API's format filter; "Working with you", "Saved" and "New here" (joined in the last 14 days) are lists of the same page. Without a filter the matching decides the order, with one it is the search.
- **L23.** "Orders arrive" and "On time" come from the nightly read of finished work (`market_public_creators.proof`, `a93001`): a share, and a rounded count ("40+"), so no single shop's numbers can be worked out. Under 10 orders or 3 jobs: "New". Right after the release the column is empty until the first night, so everybody says "New" for a day.
- **L24.** Saving puts a creator into a list. Taking them out of the last list also ends the save the matching knew, so they do not come back.
- **L25.** Other ways to find somebody are closed rows under the list: today's cards, five matches, videos that sold, rising, first creators, boards; with a paid goal also budget, a brief to many, where an ad appears. The five matches and "People also look at" hide prices while jobs are off.
- **L26.** The offer says what it costs before it is sent, and sends that sum along; if the price changed the API sends nothing and answers with the new one. `/creators/hire` opens the creator's page with the package chosen.
- **L27.** Left out for want of data: "answers in about 40 minutes" and "Who watches" (women, age).

- **L28.** A job's step comes from its real state in one place (`lib/seller-jobs.ts`); money the shop owes the creator goes before everything else, also on a job that was called off. The numbers on Work's tabs come with `/market/seller/counts` (`jobs`, `live`, `asked`), so the page does not read four lists to count them.
- **L29.** "Seen" on an invite does not exist in the data: an invite waits, was answered, was taken back or ran out. A sample asked for together with a product stands on that request's card; alone it has a card of its own.
- **L30.** The shop's job page is its own component now; the Studio keeps `HireDetail` unchanged. The ticks of "What you asked for" stay on the device and are not sent. A YouTube or TikTok link plays in the page, a direct video file too; any other link opens in a new tab.
- **L31.** "Post a product" is one page over the same draft and the same three calls as the seven steps. The first step ("a brief instead") is gone: it stands under the paid goals of Find creators and at the end of Work. "What should they say?" fills the API's three points.
- **L32.** `GET /market/seller-payments` is the first screen of Payments in one call. A week's commission and a part of a paid job are rows of one list with the same four states (due, sent, got, refused); the screen makes the design's nine states out of them in one place (`lib/seller-pay.ts`).
- **L33.** The design says "She has it" and "Her number". We do not know anybody's pronouns, so the screens use the creator's name.
- **L34.** The pink notice names what blocks new creators and what lifts it. Only a late weekly payment or a late ecomsbd bill does that in the code; a late job payment is shown as late, without that sentence. A creator without a payout number does not stop the due date (see the table above).
- **L35.** "Orders" shows only orders a creator brought. Confirm, cancel and "send with a courier" are the Workstation's own calls and its own booking form in a side panel, so no rule exists twice. `?order=<id>` opens one order from a link or the search.
- **L36.** The list of orders goes on with "Back" and "Next": the API pages by cursor and has no page numbers.
- **L37.** The plan page moved from `/workstation` to `/creators/plan`; the old address sends a shop there with its `#top-up` and `#plans`, because e-mails, notices and installed apps link to it. The slider starts at the last 30 days, or at ৳10,000 marked as an example for a shop without payments.
- **L38.** Left out of Messages for want of data or an API: "Usually answers in …" and "Report or block". The short answers are fixed sentences chosen by the state of the work; "Suggest" (the existing smart replies) is there only where the server offers it. An answer only fills the box.
- **L39.** On a phone the chart and "Paid lately" are under "Paid", so the list to pay comes first.


- **L40.** Analytics keeps the existing report and gets two more lists from the API: `daily` and `daily_before`. The four-field picture of creators is gone; what it said is now one word beside each creator. Splits by app and method, the products and the feedback stand under "More numbers". The filter "Listing" is now a choice of product.
- **L41.** Settings (D22) shows only what an API can save. Left out of the design for that reason: "Free samples", "Show my sales numbers", "Advance on big orders", the e-mail column of the notices, two-step sign-in and "Close the shop". Links to an own website cannot be the shop's default, because the API asks for an address per product.
- **L42.** The Workstation (D21): "to pack" means packed or not booked yet, a booked parcel is on the way. "Call first" is the longest wait of the last 7 days. The design's "comes at 5 PM" and "pays on Sunday" have no data. "More tools" is a page of its own (`/dashboard/tools`); on a phone the Workstation keeps its drawer. The old first page's numbers are one tap away under "Today's money"; its recent orders, notices and 30 day chart are in Orders, the bell and Reports.
- **L43. Speed**, Chrome at 390 px, 1.6 Mbps, 150 ms, CPU 4x slower, local stack, seconds until the first real content, middle of three:

  | Page | main, first visit / again | branch, first visit / again |
  | --- | --- | --- |
  | Home | 5.79 / 2.21 | 4.68 / 1.69 |
  | Find creators | 5.17 / 2.46 | 4.56 / 1.76 |
  | Work | 4.76 / 1.96 | 4.35 / 1.54 |
  | Payments | 4.28 / 1.40 | 4.46 / 1.55 |

  First paint is 0.8 s on a first visit and 0.4 s later, on both. **Partly reached:** every return visit is under 2.5 s, a first visit with an empty cache is not. What is left there is React, the sign-in library, Next itself and the shared words, about 285 KB packed. What helped: the Workstation's words load only there (Home 501 KB to 427 KB of script), and the first calls start before the page's own code runs.
- **L44.** The phone app has the web's five tabs. It keeps the bell in the header. The job page (`HireScreen`) stays as the full page of a job behind the new review page. Orders has "Add an order", which the phone design does not show. The seller's accent colour of the shared parts (`MvSide.seller`) is now the design's orange, so older seller pages follow; the Studio's is unchanged.
- **L45.** Not on the phone, still on the web: levels, cap, bonus, lowest creator level and end date of a product (kept as they are when a product is edited on the phone), the download of the report as a file (the app has no file sharing), "the first creators who joined". Bills and plans are paid there with a TrxID only. At most three creators are compared. Call and SMS packs stay on the app's older billing page.
- **L46.** The phone's words are written by `apps/mobile_flutter/tool/seller_strings.mjs` from the web's own dictionaries, so the two cannot drift.
- **L47.** The phone pass (part 5) measured every seller page at 360, 390 and 412 px and with 130% text: none scrolls sideways. The older Workstation tables become lists on a phone through one helper (`components/PhoneTables.tsx`, which writes each column's name on its values) and one block of styles, not page by page. Found on the way and mended: the phone header's search button sat inside the messages link.
- **L48.** The layout guard of the creator pages compared addresses with `?tab=jobs`, which a path never has, so a job's own page asked for the wrong feature. It asks for hires and campaigns by their paths again.

- **L49.** D2 on shared screens: `lib/seller-words.ts` says some shared sentences again for a shop only ("You pay", "Ask for changes", "Report a problem"). The Studio keeps its own. Codes and TrxIDs stay in Latin digits in Bangla too: they are typed into another app.
- **L50.** "It did not come" is answered on the payment itself and waits on Home until it is answered, with the date from the dispute. After the answer the line says that our team looks at both sides. The API gives `answer_by` only while an answer is possible.
- **L51.** A job says until when its numbers are counted before the last payment (`settles_at`, 7 days after the post), and a new draft shows what the shop asked for last time.
- **L52.** Orders on their way show what the creator will earn if the parcel arrives. Before, they showed nothing, which looked like no commission.
- **L53.** Every price of a creator has the fee in it, also under "People also look at", in the five matches and in "Rising". The sum comes from the API (`/creators/totals`), never from the app.
- **L54.** On a phone a payment is one line: name, method and state, sum, button. "New product" asks for photos after the blue tick, because the API keeps none before it, and says so.

## S8: the walks

Local stack, test shops and test creators only, web in EN and BN at 1440, 820 and 360. No page error in any of them.

| Walk | Result |
| --- | --- |
| A new shop from zero to its first product and three invites | passed |
| A creator's order from "call first" to delivered | passed |
| Payment on time | passed: a TrxID that is too short is refused, the creator confirms, the shop sees it |
| Payment late | passed: the pink notice names the creator and the sum, and is gone at once after paying |
| "It did not come" | passed after L50: Home, the answer, then "our team looks at both sides" |
| A job from offer to paid, one round of changes | passed: offer with an advance, draft, a note at 0:12, second draft, post, last payment, review |
| Hires off | passed, 14 pages: no price of a job and no "Hire"; only Work and the page for a brief name paid jobs, as early access, opened shop by shop |
| Every page of the menu and of "More tools" | 60 pages at 360 and 1440: none missing, none scrolls sideways |

**Nothing lost (point 3).** The table "Every feature of today's screens" was checked against the built app, and every API path the old web app used is still used by the new one. Old addresses lead to their new place. Removed on purpose: 28 files of the web app that the new pages replace.

**Suites, once.** Web 809, backend on SQLite and PostgreSQL, Flutter, types, lint and analyzer in the CI of the last commit. Found there: five billing tests used a subscription that ran out on 1 January 2027 (main has the same fault; mended here).

**Found in the walks and mended:** commission of open orders, L50, L51, L53, the payment line on a phone, "Bkash" for "bKash", a job page that spoke to the creator, rude verbs in a few Bangla sentences, a photo button 21 px high.

### Differences from the design that stay

- Everything in "Where the design says something the code does not do" and "Design blocks without a data source yet", and what L27, L29, L38, L41, L42 and L45 leave out.
- **Find creators:** a "Filters" button, and the chips wrap onto a second line. "New" or "Not known" where a creator has no numbers yet.
- **Creator page:** one more column, "Engagement".
- **Work:** the brief button reads "Write a brief" only where briefs are open.
- **Post a product:** a panel that says what is missing before the button works.
- **Orders:** times in 24 hours in EN; "Back" and "Next" (L36).
- **Payments, Problems:** the shared list and form of disputes, with dates as 01/01/2027.
- **Job page:** the example of an ad placement stays (it exists today).
- **Analytics:** a choice of product.

## Release note

**What it is.** One merge of PR #232 after PR #231. Two migrations that only add: `a92001` (one empty column, one small table), `a93001` (one empty column). API, worker, web. The public site is not touched. The phone app gets its part with the next store release; the apps in use keep working, no field was removed or renamed. No new setting, no switch to change.

**Order** (`docs/runbooks/RELEASE_ORDER.md`)

1. Pause the automatic build and deploy of the API. Merge #231, then point #232 at main (GitHub does it when the branch of #231 is deleted), CI green, merge.
2. Backup of the public schema, with the revision and the time in its name.
3. `alembic upgrade head`: `a88001` to `a93001` (both PRs, four steps). The running build stays ready (`ahead`).
4. API, then worker. `/health/ready` is 200 with `at_head`. Check `MARKET_MIN_PAYOUT_PAISA` first (release note of #231).
5. Web, from the merged main. Only after the API: the new Home, Orders and Payments ask for calls the old API does not have.
6. Two minutes later a light look: sign-in, `/home`, `/creators/explore`, `/creators/work`, `/creators/orders`, `/creators/money`, `/analytics`, `/dashboard`, one Studio page; ten minutes on the logs. Then the automatic build on again.

One release for both PRs is the shorter way: one backup, one migration, one downtime risk. They can also go one after the other, #231 first.

**Rollback.** Web back to its version from before, then API and worker back to the build of `b796bae`. The database stays at `a93001`: the old build runs on it. Web first, because the new web does not work with the old API; the old web works with both.

**What sellers see on the first day**

- A new menu of nine lines and the Workstation apart; on a phone five tabs at the bottom. Old links and bookmarks lead to the new place.
- Home says what needs them today. A shop that has nothing yet sees three first steps.
- Find creators shows "New" for "Orders arrive" and "On time" for everybody until the first night, when the worker fills them (L23). Creators without a photo, a channel or the blue tick are no longer in the lists.
- Payments in one list, with what is late on top; a screenshot can go with a payment and a TrxID can be changed.
- Orders from creators have a page of their own.
- The plan page is under Settings; the Workstation opens on "Today".
- Hires stay as they are for each shop.
- No notice and no message goes out because of this release. Creators see no new page from #232: a shop's notes on a draft can now carry a time, and a creator without a photo, a channel or the blue tick is no longer shown to shops (L12). Staff see nothing new.

**Other open PRs.** #227 (`a87001`) and #229 (`a89001`) have migrations of their own: whichever comes after this release moves its migration onto `a93001`. #218 changes six files that this branch changed too, one of them a page that is gone here (`/creators/applications`): merge main into it first.

## Blockers

None that stop the work. PARTIAL: a first visit with an empty cache takes 4.4 to 4.7 s on a slow phone, not 2.5 s (L43).

**One question about money for the operator.** The design says that the due date waits while a creator has no payout number. The code does not do that: the date runs on and the shop can be blocked although the creator has not said where to send the money. The screens promise nothing. Should the date wait? It is a small change in the API, not part of this release.

## Operator actions

- [ ] Say yes to the Creator Studio release (#231) first; this branch stands on it.
- [ ] Say yes to the release of this branch ("Release note"), and answer the question about the due date under "Blockers".
- [ ] Say which creator accounts are tests, so they can be hidden.
- [ ] Decide if and for which shops hires open (`hire_enabled` per shop). The design works with it on and off.
- [ ] Check that every live text says the fee that is really charged from 1 January 2027.
- [ ] A Bangla reader outside the team reads the phone screens once.

## Log

- 2027-01-01, session 9: S8: four walks, hires off, every page at two widths, feature list, release note. Stopped for the operator's yes.
- 2027-01-01, session 8: test pass, first half. Real faults found and fixed: an order handed to a courier without being confirmed stayed in "call first"; the link to a free sample's order had no page; the plan page had no way back; a job without a posting day said "by" and nothing. The shop side left in the Studio's chat, job page and statements is gone, with the slider nobody used.
- 2027-01-01, session 6 and 7: S7 built: Analytics, Settings, the Workstation, speed, the phone app, the phone pass (types, lint, analyzer clean; not tested, L21).
- 2027-01-01, session 5: S6 built and compiled, not tested (L21).
- 2027-01-01, session 4: S5 built and compiled, not tested (L21).
- 2027-01-01, session 3: S4 built and compiled, not tested (L21). The CI of S3 is green on both databases.
- 2027-01-01, session 2: S3 Home, first steps, shop page with reviews; two CI failures of S2 fixed: one more read in the creator search (now one statement), and a Today test that had no room beside other tests' creators.
- 2027-01-01, session 2: S2 backend: seller-home, seller-orders, usual-commission, money summary, proof and TrxID change, draft notes, one rule for shown creators (targeted tests, types and lint green).
- 2027-01-01, session 1: S0 map; S1 menu of nine, phone frame, redirects, tokens, shared parts (762 web tests, types, lint).
