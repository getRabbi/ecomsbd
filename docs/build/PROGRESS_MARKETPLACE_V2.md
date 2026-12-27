# Marketplace V2: build ledger

Brief: `docs/build/MARKETPLACE_V2_PROMPT.md` (decisions D1-D13, final) · Design: `docs/design/marketplace-v2/` · Base: main `4102746` · **One branch (`market/v2`), one draft PR ("Marketplace V2"), one merge, in M5**

## Now

**M1 and M2 are done on the branch. Nothing is merged, deployed or switched on. Next: M3 (creator web, shop profile, staff page for Today cards).**

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| M1 | Backend: Today cards, five a day, budget, price range, payment strip, profile views, D3 fields | done | "Marketplace V2: M1 backend" |
| M2 | Seller web: shared pieces, Home, Creators, compare, creator profile, Today viewer and composer | done | "Marketplace V2: M2 seller web" |
| M3-M5 | See Part 4 of the brief | next | |

**Release order (M5):** `a82001` by hand first (it only adds: two tables and `creator_profiles.open_since`), then the new web (the admin home on the web that is live now does not know the queue `today_cards`; this branch does), then the merge, which deploys API + worker, then the switch for test shops first.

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

## For the next phases

- **M4:** photos as in M-D3; events surfaces `today`, `matches`, `seller_today`, `seller_matches` exist; "seen" stays on the device; the new fields and sorts of M2 are there for the phone too.
- **M3:** add `photo` to the item lists and labels in `apps/web/lib/personas.ts`, and Today cards to the staff moderation page. The admin home and menu count them already and lead to that page, which has no section for them yet.

## Log

- 2026-12-27 M1. New tests: `test_market_today.py` (18), `test_marketplace_v2_reads.py` (14), three more in `test_perf_r3.py`. Changed on purpose: `test_network_access.py` (a creator submits with a photo), `test_reviews_counted.py` (the hiring switch is read next to the list), `test_market_foundations.py` (the new switch). Targeted files run and green: foundations, explore, channel profile, network (access, features), shop profile, seller feed, discovery API, hire match, hire prices, hire campaigns, reviews (counted, flow), trust, supply, listing video, promotions (three files), capacity, realtime, workers, admin desk, launch, tenant isolation, migrations. Ruff clean. Mypy: the same 9 findings in 3 files as on main, none in this work's lines. Not run here: PostgreSQL (CI runs it on push), the two PostgreSQL-only migration tests.
- 2026-12-27 First CI run of M1: PostgreSQL and SQLite green except one guard, `test_v6_naming.py`, which reads table names out of the migrations (they are written out now); Web wanted the new staff queue in `apps/web/lib/admin-menu.ts` (added); Flutter stopped because the CI machine had no disk space left, no test failed and this branch has no phone change.
- 2026-12-28 M2. Seen in a real browser on a local copy with sample data, English and Bangla, 390, 820, 1100 and 1366 wide, beside the pictures: skip, save, invite, "Which listing?", no live listing, posting a card, a card held for a phone number, reporting, compare, lowest price per format, filters, all tabs, hiring open and closed, an unverified shop. Found and fixed there: pages wider than the screen, the category row on phones, Bangla numbers touching, the message on a held card, the focus in the viewer. Text contrast is 4.5 or more, the new buttons are 44 px high on phones. New: `tests/market-v2.test.mjs` (18). Ten web guard tests changed on purpose, because they name the old blocks. Run and green: 31 web test files that touch these parts, type check, lint; backend explore (23), V2 reads (14), Home reads (6); ruff clean, mypy the known 8 findings. Not run here: the full suites (M5) and PostgreSQL (CI).
- 2026-12-28 First CI run of M2: web green; one backend guard red on both databases, `test_perf_r3` ("/creators/explore" at most 4 reads). The review line on each card was a fifth read. The process now keeps those lines for 30 seconds, so the limit stays 4; a review that staff hide leaves the cards within that time. The guard only bites when creators exist, which they do not when the file runs alone, so a new test there always has one. **For M3-M5: run `test_perf_r3.py`, `test_perf_home.py` and the other `test_perf_*` files after every change to a read.** Flutter red again: the CI machine has no disk space left while it builds the test app; no phone file is changed.

## Operator actions

None now. For M5: the release order above, each step after a yes in chat.
