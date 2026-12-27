# Marketplace V2: build ledger

Brief: `docs/build/MARKETPLACE_V2_PROMPT.md` (decisions D1-D13, final) · Design: `docs/design/marketplace-v2/` · Base: main `4102746` · **One branch (`market/v2`), one draft PR ("Marketplace V2"), one merge, in M5**

## Now

**M1 is done on the branch. Nothing is merged, deployed or switched on.**

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| M1 | Backend: Today cards, five a day, budget, price range, payment strip, profile views, D3 fields | done | "Marketplace V2: M1 backend" |
| M2-M5 | See Part 4 of the brief | next | |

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

## For the next phases

- **M2 and M4:** photos as in M-D3; events surfaces `today`, `matches`, `seller_today`, `seller_matches` exist; "seen" stays on the device.
- **M3:** add `photo` to the item lists and labels in `apps/web/lib/personas.ts`, and Today cards to the staff moderation page. The admin home and menu count them already and lead to that page, which has no section for them yet.

## Log

- 2026-12-27 M1. New tests: `test_market_today.py` (18), `test_marketplace_v2_reads.py` (14), three more in `test_perf_r3.py`. Changed on purpose: `test_network_access.py` (a creator submits with a photo), `test_reviews_counted.py` (the hiring switch is read next to the list), `test_market_foundations.py` (the new switch). Targeted files run and green: foundations, explore, channel profile, network (access, features), shop profile, seller feed, discovery API, hire match, hire prices, hire campaigns, reviews (counted, flow), trust, supply, listing video, promotions (three files), capacity, realtime, workers, admin desk, launch, tenant isolation, migrations. Ruff clean. Mypy: the same 9 findings in 3 files as on main, none in this work's lines. Not run here: PostgreSQL (CI runs it on push), the two PostgreSQL-only migration tests.
- 2026-12-27 First CI run of M1: PostgreSQL and SQLite green except one guard, `test_v6_naming.py`, which reads table names out of the migrations (they are written out now); Web wanted the new staff queue in `apps/web/lib/admin-menu.ts` (added); Flutter stopped because the CI machine had no disk space left, no test failed and this branch has no phone change.

## Operator actions

None now. For M5: the release order above, each step after a yes in chat.
