# Marketplace V2: build ledger

Brief: `docs/build/MARKETPLACE_V2_PROMPT.md` (decisions D1-D13, final) · Design: `docs/design/marketplace-v2/` · Base: main `4102746` · **One branch (`market/v2`), one draft PR ("Marketplace V2"), one merge, in M5**

## Now

**RELEASED 2026-12-28 (PR #212, main `c40941c`, database `a82001`): API, worker and web. Today cards are still off (`market_today_enabled`). Open: the switch, first for test shops, then for everyone, each after its own yes; the phone app.**

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| M1 | Backend: Today cards, five a day, budget, price range, payment strip, profile views, D3 fields | done | "Marketplace V2: M1 backend" |
| M2 | Seller web: shared pieces, Home, Creators, compare, creator profile, Today viewer and composer | done | "Marketplace V2: M2 seller web" |
| M3 | Creator web: Home, shop profile, composer, photo card; the shop's own preview; staff page for Today cards | done | "Marketplace V2: M3 creator web and staff" |
| M4 | Phone app: both Homes, Creators, compare, creator profile, shop page, Today viewer and composer | done | "Marketplace V2: M4 phone app" |
| M5 | Full suites in CI, the walk on a local copy, pictures in the PR | done, released | "Marketplace V2: M5 ..." |

**Release order (M5):** `a82001` by hand first (it only adds: two tables and `creator_profiles.open_since`), then the new web (the admin home on the web that is live now does not know the queue `today_cards`; this branch does), then the merge, which deploys API + worker, then the switch for test shops first. The phone app comes last: it needs this API.

## Process

- One commit + push per phase. No merge, deploy, migration or switch without a clear yes in chat, one at a time. Production is read-only.
- Targeted tests per phase, in parallel parts. Long output through `tail -n 30`.
- Old phone apps stay installed: only add fields. Public repo: no secrets, emails, phone numbers, shop names or counts here.

## What M1 gives

| Route | Answer |
| --- | --- |
| `GET /market/today` | `{enabled, can_post, kinds, max_live, cards, matches {next_at, event_surface, items}, sold}`. A shop's match: `creator, invite_listing_id, kind, params, chips, why, request_id, following, saved, passed, invited`. A creator's: `deal, reason_chips, request_id, saved, passed, taken` |
| a card | `id, source POST or AUTO, kind, line, text, params, image_url, at, expires_at, by {side, id, handle, name, image_url, category, hire_open}, attachment, mine, state` (`state` only on one's own) |
| `POST /market/today` (multipart: `image, kind, line, text?, package_id? or listing_id?`) | the card, 201; `MARKET_TODAY_LIMIT` 409 at the fourth |
| `POST /market/today/{id}/end`, `POST /market/today/{id}/report` `{reason}` | 204; reasons `ABUSE, PRIVATE_INFO, FAKE` |
| `GET /admin/market/today`, `POST /admin/market/today/{id}/decide` `{decision KEEP or REMOVE, reason}` | `{items, decided, shops}`; the card |
| `GET /creators/budget?amount_paisa=` | `{budget_paisa, items [{creator, package, median_views, quote}]}`; `quote` is the answer of `/promotions/quote` |
| `GET /creators/price-range?format=&platform=&handle=&niche=` | `{status OK or NOT_ENOUGH_DATA, basis VIEWS or PRICES, niche, low_paisa, mid_paisa, high_paisa}` |
| `GET /network/profile-views` | `{days, shops, suggested}`; `shops` is null under five, then `suggested` has shops |
| `GET /network/creators/{handle}` | + `profile` (always), `hire_open`; `channel` as before |
| Explore, compare, similar, spotlight, shortlists, founding | + `prices {format: lowest flat price}`, `hire_open` |
| seller feed: `creator` | + `listed, stats, median_views, rate_from_paisa, prices, availability, hire_open, delivered_band, badges, rating_avg, reviews, review` |
| seller feed: a post that sold, `params` | + `band`, `posted_at`; `delivered` stays for installed apps |
| `GET /network/brands`, `/network/brands/{id}` | + `badges, payment_strip`; `deals` + `category, image_url, display_price_paisa, per_delivered_paisa, commission, deal_mode` |
| `GET /network/access` for a creator | the checklist has `photo` (D11) |

Automatic card kinds: `SOLD, AVAILABLE, NEW_CREATOR` (to shops), `NEW_LISTING` (to creators). They have facts and no words: the app writes the EN and BN line.

Code: cards `app/market/today.py`, tables `today_models.py`, routes `app/api/v1/market_today.py`, five a day `app/discovery/daily.py`, creator cards `app/discovery/creator_cards.py`, budget and usual prices `app/creator_profiles/budget.py`, strip `app/reviews/nightly.py`. Nightly job `market_today_cleanup` (23:05 UTC), runbook `docs/runbooks/market_today_cleanup.md`. Switch `market_today_enabled`, off.

## What M2 added

**API (only added fields and sorts):**

| Route | New |
| --- | --- |
| `GET /creators/explore` | sorts `lowest_price` (with `price_format=`) and `most_delivered`; the answer has `format_prices {format: lowest price}`; each item has `review`; each card `districts, on_time_bps` |
| `GET /creators/compare` | per creator `median_views` and `deals {format: {price_paisa, total_paisa, per_1000_views_paisa}}`: the price with this shop's fee, from the quote |
| `GET /market/seller/counts` | `listings`, `invites` |
| seller feed: `creator` | `on_time_bps` |

**Web:** everything new is in `apps/web/components/market-v2/` (one stylesheet, all names start with `mv-`), with `lib/market-v2.ts` (types and helpers), `lib/market-v2-strings.ts` (EN and BN) and `tests/market-v2.test.mjs`. For M3 to reuse: `TodayRail` (takes `renderAction`, and `Attach` with `field: 'package_id'`), `TodayViewer`, `TodayComposer`, `MatchDeck`, `ReviewBlock`, `SoldVideos`, `Modal`, `Face`, `Photo`, `RateList`. The colours are the shell's own, so the creator side turns purple by itself.

Removed: `components/network/WorkstationStrip.tsx` and the old blocks of Home and of the feed that the new ones replace.

## What M3 added

**API (only added):**

| Route | New |
| --- | --- |
| `GET /market/creator/counts` | everything Creator Home counts, in one read: `orders_week, unread, unread_from, invites, contracts, hires, offers, drafts, draft_title, draft_due_at, statements, milestones` |
| `GET /network/my-shop` | a shop's own page exactly as creators get it, before it is verified too |
| `GET /network/brands`, `/network/brands/{id}` | `since` (a month, never the day) |
| `GET /discovery/feed` items, the creator's matches in `GET /market/today` | `shop {id, city, category, rating_avg, reviews}`; null where the shop's profile is closed to creators |
| `GET /market/contracts` for a creator | `orders`, `delivered`: what their own link and code brought |
| `POST /market/listings/{id}/hide` | `reason` may be left out ("Skip") |
| `GET /network/profile-views` | `suggested` has only shops whose page opens |

**Web:** `StudioHome`, `StudioToday`, `DealCards`, `DealDeck`, `ShopProfile`, `Deck` (the frame of both "five a day") and `SectionNav` in `components/market-v2/`; `openJobs` and `draftDue` in `lib/studio-home.ts`. The deal page opens at its confirm step when it comes from "Take this deal" or "Apply". Staff: section "Today cards" on `/admin/moderation`, first on the page.

Removed, because the new blocks replace them: the money, level, share, brands and review cards of the old Creator Home, `StudioFeedTop`, the old `ReviewsBlock` of the shop page, their styles, and `components/glass/ActionButton.tsx` (M-D25: nothing used it).

## What M4 added

**No API or web change.** The app uses the same routes as the web.

**Code, all under `apps/mobile_flutter/lib/`:** `features/market_v2/` (`mv_ui` shared pieces, `today` rail + viewer + composer, `match_deck`, `deal_cards`, `creators_page`, `compare`, `creator_profile_screen`, `shop_page_screen`, `seller_home`, `studio_home`), `data/market/market_v2.dart` (types and rules), `data/market/market_v2_api.dart`, `l10n/market_v2_strings.dart` (EN and BN), `core/photo.dart` (pick and redraw a photo). One new direct package, `image`, which was already in the lock file.

**Reads:** Home reads `GET /market/today` first; the lower blocks read when they are near the screen. A block whose route the API does not have (404) is left out, so the app also works with an API without V2.

Removed, because the new screens replace them: `features/hire/explore_screen.dart`, `features/market_seller/seller_feed_screen.dart`, their tests, and the old job list of seller Home.

## What was different from Part 1

- **D3: the rates were not stored at all while hiring was off.** `sync_creator` wrote empty columns. Now it always writes them, and every public page still asks `hires_on` first. A creator with hiring off gets the columns at the next nightly `market_projection_sync` (or `rebuild_all`).
- **Matching for briefs relied on those empty columns** to leave out creators who cannot be hired. It now asks for `hire_open`.
- **"A post that sold" carried the exact number** in the feed. New screens get the band; the number stays in the old field only because installed apps read it. The M2 and M3 screens must use `band`.
- **The profile-view event drops some handles** from its props (a dot, a number). Its key always has the handle, so the count reads the key.
- **The statement states:** a statement with nothing to pay settles by itself, so it says nothing about paying on time and is left out of the strip.
- **There is no image library on the server.** See M-D3.

## Decisions

The brief's D1-D13 are final. Working decisions, made where the brief leaves a gap:

- **M-D1 More columns than the brief lists**, so staff decisions are on the row: `user_id, hold_reason, ended_at, decided_at, decided_by, decision_note`; and `creator_profiles.open_since`, because nothing said when a creator became available.
- **M-D2 The switch closes the cards only.** `GET /market/today` still answers with the matches and the sold videos (`enabled: false`), since the brief says the redesign works without the rail. Post, end and report answer `FEATURE_DISABLED`.
- **M-D3 The server refuses a photo larger than 1080 × 1920 instead of resizing it.** It reads the size from the file's header. The web and the phone make it smaller and encode it again (which also drops the place data in the photo) before they send it: M2 and M4.
- **M-D4 A typed sales claim ("18 sold") holds the card**, like a prohibited word: D8 lets only the system say what sold.
- **M-D5 A card held for its words gets its 24 hours when staff keep it.** One hidden by reports keeps its own end. After a staff decision, a new report hides the card for that reporter only.
- **M-D6 A creator needs a shown profile to post**: a card leads there.
- **M-D7 A held card counts as one of the three**, until it ends or staff remove it.
- **M-D8 The five of the day are kept in the cache**, one small key per workspace and day, nine days. An emptied cache makes the day's list again; the last week is then forgotten. No table for it.
- **M-D9 When nobody new is left, the feed's best come back**, rather than an empty list. One or more new ones: only those.
- **M-D10 "Videos that sold" looks at posts of the last 30 days**, at most 12; the automatic card at the last 7. Both are rebuilt every 10 minutes and are the same for every reader of that side.
- **M-D11 The budget uses the shop's real quote for every price it tries**, offers included. The question "are shop and creator the same people" waits for the real hire, which asks again.
- **M-D12 Usual prices need 30 creators** (the number the price benchmarks already use): in the niche, else all niches, else `NOT_ENOUGH_DATA`.
- **M-D13 The strip:** paid within `ON_TIME_DAYS` = on time, later = late, unpaid past those days = late. Still inside them, disputed, waiting for the creator's "Received", or nothing to pay = not in the strip. 180 days, as the badge.
- **M-D14 Reads:** a warm `GET /market/today` is 4 reads for a shop and 4 for a creator, `/creators/budget` at most 6; `test_perf_r3` guards both.
- **M-D15 Explore also lists creators whose hiring is off**, with `hire_open: false` (D3). The screens show "Invite" there, never "Hire" (D4).

Made in M2:

- **M-D16 Money in the compare table comes from the server** (`deals`): price with fee and cost per 1,000 views. Green only when the numbers differ. An unknown number says "Not known" and is never the best one.
- **M-D17 The district on a card is the audience's** ("audience in Dhaka"), because that is what creators tell us; nobody's home is shown.
- **M-D18 "Videos that sold" does not say "this week"**: it covers 30 days (M-D10). A third word for prices, "Higher than most", when a price is over the usual range.
- **M-D19 How Invite works:** a match goes to the listing it was matched with. Otherwise one live listing is used directly, several ask "Which listing?", none leads to "Post a listing". A shop that is not verified sees "Verify to invite".
- **M-D20 "Hire" shows only when all three are true:** the creator's `hire_open`, the shop's `direct_hire` feature and the member's `hire.manage` (D4). The payment steps are built and closed (`PAYMENT_STEPS_OPEN = false`, D5).
- **M-D21 "Seen" Today cards** are kept in the browser for 14 days.
- **M-D22 Home:** "Creators brought you" covers 7 days, the rest is in Analytics. The line under the greeting is the first open job. Money, listings and the overview are read only when their card comes near. What the design does not show (team, deal activity, profile, setup, founding creators, offers) stays, at the end. A new shop gets its setup steps right after the greeting.
- **M-D23 Creators:** a category, a filter or another order on "For you" changes from the matches to the search. The format tiles do not filter; they choose which price the cards show and what "Lowest price" compares. Filters are behind a button. Compare takes 3 on a phone and 4 on a wide screen. "Why this, and more" on a match keeps the reasons, Follow, Message and "Not interested".
- **M-D24 Creator profile is one page** with a menu that stays in sight. On a phone the price panel comes after the rates and the price stays above the tab bar. Priced by views: the cap is shown as "at most". A creator without prices gets a panel to ask instead.
- **M-D25 Plain buttons in the content.** Home's glass button is an ordinary one now, as in the pictures and D12. The wrapper `components/glass/ActionButton.tsx` has no user left; M3 decides whether it goes.
- **M-D26 Own cards say their state**: "Being checked" or "Taken down". A card held on posting says so instead of "is up".
- **M-D27 Review lines on cards may be 30 seconds old** (`creator_lines`), the same as the other short reads the process keeps.
- **M-D28 Creator Home reads four things before the first scroll**: profile, verification, Today and the counts (ten before). Money, deals, share, level and views wait until they come near. Whether a review waits is asked only of a creator with a deal or a job.
- **M-D29 Money:** the big sum is the step nearest to the creator that has money: due, then on hold, on the way, paid. It says "Due to you" and not "Coming to you on Thursday", because no payment day is stored. A step without orders is left out. No money yet: "Your first money shows here".
- **M-D30 Waiting for you** has what a shop waits for first: draft, paid job offered, message, payment to confirm, deal offered, review. The words of the message and "They already rated you" are not in the API, so they are left out.
- **M-D31 No match % on a creator's deal.** The feed has reasons for creators, no percentage. Pay is always "per delivery": a feed deal is a commission deal.
- **M-D32 "Take this deal" opens the deal page at its confirm step**, a card never takes a deal by itself. A deal that needs the shop's yes says "Apply". A creator who is not verified sees "Verify to take it".
- **M-D33 Skip asks no reason** and hides the deal from the feed; the day's list keeps its place and is marked seen.
- **M-D34 Share numbers** (clicks, orders, delivered) are of the whole deal and say so; "this week" is not stored per link.
- **M-D35 Rank** shows only to a creator who joined the monthly list, and only this month's.
- **M-D36 Shop profile:** the panel says "Best paying deal here", because the API does not say which is best for this creator. Left out as D2 and D5 ask: sums paid, the top creator's earnings, creators they work with, days to ship, reply minutes ("Replies fast" is the badge), payment steps. Delivery is the band.
- **M-D37 "See it as a creator"** is `/creators/shop-profile?preview=1`: the same component, buttons off, reviews as a number with a link to the shop's own Reviews page. "See my profile as a shop" opens the creator's public page.
- **M-D38 The photo card uploads right there** and goes away by itself. It shows to verified creators; before that, the photo is the first line of the checklist.
- **M-D39 Staff:** "Keep it" on a card held for its words starts its 24 hours then, on a reported card the old end stays (M1's rule); the page says which.
- **M-D40 Look on the phone:** Material icons and small coloured platform squares, not the web's drawings. With large text the buttons stack and the photo cards grow. A placeholder holds Today's place while it loads, so nothing jumps and the lower blocks do not read early.
- **M-D41 One Creators page** replaces the old feed, Explore and Compare screens. A shop that has not joined still sees only the Join card. Filters are a sheet, results load more under each other, compare is a sheet for up to three with a table that goes sideways.
- **M-D42 "Hire" opens the web page**, because paid hires have no payment step in the app; "Invite" is a quiet second button beside it, as on the web. "Message" opens the thread with that creator if there is one, else the inbox. "Share" copies the link.
- **M-D43 Creator Home** becomes the new page once the profile is done; before that the old steps stay. Seller Home names the first need from the counts; the setup checklist stays on the web.
- **M-D44 Photos** are redrawn on the phone as a JPEG of at most 1 MB, which also drops the place data. On an iPhone the photo comes from the Files browser: the photo-library picker is left out of that build on purpose (`ios/Podfile`), so no photo permission is needed.
- **M-D45 A card that gets short** (hidden creator, end of the five) comes back into sight just below the top bar, so "Undo" and the end card are seen. A hidden creator stays hidden while the page is open.
- **M-D46 Five a day only from creators with a public page.** The feed also has creators who closed their page or are blocked. They took a place of the five and were left out later, so a shop could get fewer, or none. They are skipped while the five are picked: one more read, once a day per shop. The feed itself is unchanged.
- **M-D47 Touch size:** the page menu and the sort box are 44 px high; a name that is a link keeps its look and takes 44 px of touch.
- **M-D48 The switch works per workspace.** `market_today_enabled` was read for everyone only, so "on for test shops first" was not possible: a row for one shop did nothing. Found on 2026-12-28 before any row was written. The routes ask with the workspace now, its own row wins over the global one (as `market_enabled`). A stop for everyone means the global row and the single rows, see `MARKET_KILL_SWITCHES.md`.

## For the next phases

- **M4:** photos as in M-D3; events surfaces `today`, `matches`, `seller_today`, `seller_matches` exist; "seen" stays on the device; the new fields and sorts of M2 are there for the phone too.
- **M4:** Creator Home needs only `GET /market/creator/counts` for its line and its jobs; the order of the jobs is in `openJobs`. The shop page is one answer, `GET /network/brands/{id}`. "Skip" sends `hide` without a reason; only this API version takes that, so the app must be released after the merge.
- **M5:** the local walk needs test shops with a cover, twelve statements and reviews; the nightly job writes a shop's numbers again, so add them after it.
- **M5, phone:** no app was built or run on a real phone here, only drawn in tests. Before the app goes out: one walk on an Android phone against the new API (photo upload, viewer, take a deal, invite), then the store build. The app must come after the API, see "Skip" above.
- **M5, CI:** the Flutter job ran out of disk space while it built the debug APK, after all its tests had passed. The step "Free disk space for the build" in `.github/workflows/ci.yml` was added on 2026-12-28 with the operator's yes. That job is also the only place where the new app is built, so it must be green before the release.

## Log

- 2026-12-27 M1. New tests: `test_market_today.py` (18), `test_marketplace_v2_reads.py` (14), three more in `test_perf_r3.py`. Changed on purpose: `test_network_access.py` (a creator submits with a photo), `test_reviews_counted.py` (the hiring switch is read next to the list), `test_market_foundations.py` (the new switch). Targeted files run and green: foundations, explore, channel profile, network (access, features), shop profile, seller feed, discovery API, hire match, hire prices, hire campaigns, reviews (counted, flow), trust, supply, listing video, promotions (three files), capacity, realtime, workers, admin desk, launch, tenant isolation, migrations. Ruff clean. Mypy: the same 9 findings in 3 files as on main, none in this work's lines. Not run here: PostgreSQL (CI runs it on push), the two PostgreSQL-only migration tests.
- 2026-12-27 First CI run of M1: PostgreSQL and SQLite green except one guard, `test_v6_naming.py`, which reads table names out of the migrations (they are written out now); Web wanted the new staff queue in `apps/web/lib/admin-menu.ts` (added); Flutter stopped because the CI machine had no disk space left, no test failed and this branch has no phone change.
- 2026-12-28 M2. Seen in a real browser on a local copy with sample data, English and Bangla, 390, 820, 1100 and 1366 wide, beside the pictures: skip, save, invite, "Which listing?", no live listing, posting a card, a card held for a phone number, reporting, compare, lowest price per format, filters, all tabs, hiring open and closed, an unverified shop. Found and fixed there: pages wider than the screen, the category row on phones, Bangla numbers touching, the message on a held card, the focus in the viewer. Text contrast is 4.5 or more, the new buttons are 44 px high on phones. New: `tests/market-v2.test.mjs` (18). Ten web guard tests changed on purpose, because they name the old blocks. Run and green: 31 web test files that touch these parts, type check, lint; backend explore (23), V2 reads (14), Home reads (6); ruff clean, mypy the known 8 findings. Not run here: the full suites (M5) and PostgreSQL (CI).
- 2026-12-28 First CI run of M2: web green; one backend guard red on both databases, `test_perf_r3` ("/creators/explore" at most 4 reads). The review line on each card was a fifth read. The process now keeps those lines for 30 seconds, so the limit stays 4; a review that staff hide leaves the cards within that time. The guard only bites when creators exist, which they do not when the file runs alone, so a new test there always has one. **For M3-M5: run `test_perf_r3.py`, `test_perf_home.py` and the other `test_perf_*` files after every change to a read.** Flutter red again: the CI machine has no disk space left while it builds the test app; no phone file is changed.
- 2026-12-28 M3. Seen in a real browser on a local copy with sample data, English and Bangla, 390, 820 and 1366 wide, beside the pictures: a busy creator, a creator with no money yet, one without a photo, one not verified; the photo upload, a Today card with a package, a shop's card and its page, five deals to the end and again after a reload, taking a deal and the apply form, following a shop, the shop's own preview, seller Home and creator profile after the shared parts moved, and the staff page (keep a reported card). No page wider than the screen. Found and fixed there: the badge beside a two-line name, buttons touching the cover on phones, "New" as a reason, the confirm step below the fold. New tests: `test_marketplace_v2_creator.py` (5), seven in `tests/market-v2.test.mjs`. Eight web guard tests changed on purpose, because they name the old blocks. Run and green: 32 web test files that touch these parts, type check, lint; backend creator counts, V2 reads, Today, network access, shop profile, discovery (API, units), deals, overview, reviews counted, all four `test_perf_*` files; ruff clean, mypy the known 8 findings. Not run here: the full suites (M5) and PostgreSQL (CI).
- 2026-12-28 M4. Each screen drawn by the tests at 360 × 800 with the real fonts, in English and Bangla, normal and large text (1.35, the app's limit), and compared with the pictures: both Homes, Creators, compare, creator profile, shop page, viewer, composer. Found and fixed: a zero shown as pay, chips and the sort box too wide, "Undo" above the screen after hiding a creator, an error when the page closed while deals were counted as seen, Home reading a lower block too early, the page menu one step behind the scroll, the photo picker on iPhones. New tests: `market_v2_seller_test` (37), `market_v2_creator_test` and `market_v2_test` (36). The checks for the removed screens moved there from `market_shell_test`, `seller_analytics_feed_test` and `hire_explore_test`. Run and green: the 15 test files that import changed code (276 tests), analyzer clean over the whole app. Not run here: the full suites (M5), an app build, a real phone.
- 2026-12-28 M5. CI on `b5a5101`: the disk step freed 19 GB (10 to 29 GB free), 996 phone tests passed and **the new app was built for the first time** (debug APK); everything else green but one: `test_a_shop_gets_the_same_creators_all_day...` found no matches. That was a real fault, see M-D46; its test now fails without the fix. The walk: a production build of the web on a local copy with sample data, 1366, 768, 390 and 360 wide, English and Bangla, as a new shop before verification, a verified shop with nothing, a busy shop (hiring off), a shop with hiring on, a new creator, a creator without a photo, a busy creator: about 170 pages, each checked for width, errors, untranslated or broken text, contrast, touch size and rows of zeros, and compared with the pictures. Fixed: touch size (M-D47). Results: `docs/design/marketplace-v2/result/`. Not done: a walk on a real phone (needs the new API, so after the merge).
- 2026-12-28 **Release** (UTC). CI on `99ed87e`: 16 of 16 green. 08:02 ids noted, no hire switch on for everyone. 08:03 backup, read back completely (225 of 225 tables). 08:05 `a82001`, the old API stayed ready (`ahead`). 08:07 web `38c01589`, smoke 33 of 33 against the old API. 08:09 merge, 08:12 API and worker on `c40941c`, `at_head`; one of ten health checks had no answer while the pods changed. 08:14 smoke 50 of 50, with the new routes. Watch of ten minutes: 74 of 74, no errors in the logs of API and worker. All live checks were without signing in.
- **Rollback:** web `77d2b83c-a3f8-4aa7-88f0-53cd4968f42a`, then API and worker build `lovely-pillar-1426` (`4102746`). The new tables stay. The site was not changed (`bf3ee18d`).

## Operator actions

1. Today cards: the merge of the per-workspace switch (M-D48, API and worker deploy again), then `market_today_enabled` on for the approved test shops and test creators (yes given 2026-12-28), a look at it, then a second yes for everyone.
2. The phone app: the Android upload key (it is missing on this computer), and one walk on a real phone against the live API.
