# Ratings and reviews: build ledger

Brief: `docs/build/REVIEWS_PROMPT.md` (Parts 1-3 = the decisions, final) · Base: main `0cfa399` · **One branch (`reviews/all`), one draft PR ("Ratings and reviews"), one merge, in S4**

## Now

**Done and released on 2026-12-25; `market_reviews_enabled` is on for everyone.**

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| S0 | Map (no code) | done (the production reading is an operator action) | "reviews: S0 map" |
| S1 | Backend: migration, the counted rule, summary, reading, reply, report, admin, notices | done | "reviews: S1 backend" |
| S2 | Web | done | "reviews: S2 web" |
| S3 | Phone | done | "reviews: S3 phone" |
| S4 | Full suites, walk, docs | done | "reviews: S4 …" |
| S4 | The one merge and release (PR #208) | done; no review was written on production as a test, see the log | `0f8b092` |
| S4 | The switch `market_reviews_enabled` | on for everyone, set by the operator in the staff panel | |

**Release order:** `a80001` by hand first (the image runs no migration; it only adds columns, so today's API keeps working), then the new web (the admin home on today's web does not know the queue `reviews`), then the merge, which deploys API + worker. Rollback: the previous web version; the API can go back with the new columns in place.

## Process (from the brief's WORKING RULES)

- One branch, one DRAFT PR. Each phase: one commit + push, no merge, no deploy until S4. CI runs on push; read it only in S4.
- Targeted tests per phase. Each full suite once, in S4. Long output through `tail -n 30`.
- Old phone apps stay installed: only add fields. Hires go in `hire_items`, never in `items`.
- Public repo: no secrets, shop names or shop counts here. Production is read-only until the S4 merge.

## Decisions

The brief's D1-D9 are final. Working decisions, made where the brief leaves a gap:

- **R-D1 The cap of 3 per pair is ranked after the other rules.** Rank only reviews that are revealed and not removed. If a review that is still hidden took a place, an older one would vanish from the average and give the hidden one away. If staff remove one, the next older review of that pair counts again.
- **R-D2 One rank over deals and hires together**, then `hire_record` and `hire_ratings` keep the hire rows. So the hire numbers are never larger than the overall ones.
- **R-D3 Test readers.** D3 leaves test workspaces out of every number, while S1.6 and S4.7 need a test user to see test reviews. The counted subquery takes `include_test` (default off). Only a live `summary()` or list asked for by a test reader turns it on. Nightly stats, projections, badges and analytics never do.
- **R-D4 `rating` keeps its present gate** (5 reviews on cards and public pages). The new `rating_avg` + `reviews` carry the signed-in number from the first review.

- **R-D5 "The other side reviewed" is the second request.** Today's hire notice of that kind is a fourth request next to D8's three. It now uses day 3's key: whichever comes first is sent, the other is not. So at most three, always.
- **R-D6 The steps are Dhaka calendar days** (day 0, 3, 11), sent on that day or the day after, only the newest. One missed run is made up for; turning the switch on starts no backlog. "3 days left" is then true, and says 2 after a missed run.
- **R-D7 A settled hire gets no separate first request**, also when a dispute opens its window again: its settled notice was the first. Kill fees, called-off hires and disputes decided without a settlement get the job's first request.
- **R-D8 Staff can decide about any review that is shown**, reported or not (support may hear of one by mail). A review its two sides cannot read yet answers 404 to staff too.
- **R-D9 No ids in what others read.** Our ids carry the moment they were made, so an item has none and the cursor is a hash.
- **R-D10 Explore's numbers come in the list's own statement**, not in one more read per page: `test_perf_r3` guards the number of reads, and the API is far from its database.

## What S1 gives

| Route | Answer |
| --- | --- |
| `GET /market/reviews/pending` | as before + `hire_items` [{hire_id, title, deal, counterpart, opens_at, closes_at, tags}]; `items` stay deals only |
| `GET /market/reviews/count` | `{pending}`; 0 while the switch is off |
| `GET /network/creators/{handle}/reviews`, `GET /network/brands/{shop_id}/reviews` (`?cursor=`) | `{summary: {rating_avg, count, bars {"5".."1"}, top_tags [{tag, count}], is_new}, items, next_cursor}`; an item: `stars, tags, text, text_hidden, month, author_kind {side, category}, work, reply` |
| `POST /market/reviews/{id}/reply` `{text}`, `/report` `{reason, note?}` | the review, 201; deals and hires alike |
| every review of the two sides (`/market/reviews`, contract and hire views) | + `moderation`, `reply {text, text_masked, at}`, `can_reply`, `can_report`, `reported` (the reviewed side only); `text` is null when hidden or removed |
| cards: Explore, compare, similar, spotlight, shortlists, bids, matches, founding, creator profile, brands, `/market/trust` | + `rating_avg`, `reviews`, from the first review; "New" = 1 to 4 |
| `GET /market/deals/{slug}` (signed in) | + `seller_rating {rating_avg, reviews}`, null without a review |
| public creator, media kit, public deal, hire record | + `rating_avg`, only from 5 |
| `GET /admin/market/reviews/reported`, `POST /admin/market/reviews/{id}/decide` `{decision, reason}` (8 to 400 characters) | `{items, decided, shops}`; the review |

Error codes: `MARKET_REVIEW_NOT_ABOUT_YOU` 403, `MARKET_REVIEW_REPLY_EXISTS`, `MARKET_REVIEW_REPLY_CLOSED`, `MARKET_REVIEW_REPORTED` 409.
Code: the rule `app/reviews/counted.py`, readers `summary.py`, staff `moderation.py`, notices and job `notify.py`, words `app/notifications/review_templates.py`. Migration `a80001`, only adds.

## Findings checked (S0)

F1, F2, F3, F4, F5, F6, F7, F9, F10 and F12 are as the brief says. Differences:

- **F8 is narrower.** A draft rejected after the last round (kill fee) also ends `CANCELLED`, but it has a settlement row (`hires/money.py:539`), so it can already be reviewed. Missing: a plain cancel before the draft and `LATE_CANCELLED` (`hires/service.py:877`), which write no settlement row. D2's condition fits exactly.
- **F8, meaning of "started".** `started_at` is set when the money is secured (`hires/service.py:838`), not when the creator begins. A hire cancelled a minute after it was funded therefore opens for reviews too. D2 as written; kept.
- **F11 is 8 places, not 6**, and one reader has no rule at all: `reviews/service.py:41, :334, :358`, `reviews/nightly.py:105, :117, :159`, `hires/reviews.py:188`, `creator_profiles/growth.py:131`. The analytics average (`market/analytics_report.py:850`) checks nothing. It averages the shop's own reviews of that creator, so nothing leaks, but it will change when it moves to the counted rule.
- **F5: the shop's number is in two places**, the Brands card and the deal page (`seller_rating`), both from 5 reviews.
- **F12 is wider.** The phone reads a creator's `rating` (`data/hire/explore.dart:44`) but shows it nowhere, so the creator card has none either.
- **S2.2: the web has no detail page for one V5 deal.** A deal is a `ContractCard` in a list (`/creators/contracts`, `/studio/deals`) and on the Studio listing page (`/studio/deals/[slug]`). The review card goes inside `ContractCard`, both sides.
- **D8, "opens the exact deal": not possible today.** On the web `market_seller` and `market_studio` open the list (`lib/notifications.ts`, no `RECORD_ROUTES` entry). The phone maps no hire or market route at all (`notification_centre_screen.dart:82`), so a tap does nothing. Old apps ignore an unknown route, so new targets are safe.

## Seams

### Every read of `market_reviews`
| Where | What | S1 |
| --- | --- | --- |
| `reviews/nightly.py` `reveal_due` | the nightly reveal | stays; tells the owner once |
| `reviews/nightly.py` `ratings` | Bayesian rating per workspace → `discovery_entity_stats` | counted + `rating_avg` |
| `reviews/nightly.py` `hire_ratings` | `TOP_RATED` badge, `hire_record` | counted |
| `reviews/service.py` `listed`, `contract_view`, `pending` | the owner's own lists | reveal rule |
| `reviews/service.py` `about_creator` | `GET /market/creators/{handle}/reviews` | counted, shared with the new routes |
| `hires/reviews.py` `view`, `submit` | one hire | reveal rule; write path |
| `hires/reviews.py` `hire_record` | public hire record (tags, 10 newest) | counted + `rating_avg` |
| `creator_profiles/growth.py` `_said_late` | `ON_TIME_PRO` badge | counted |
| `market/analytics_report.py:850` `your_rating` | the shop's own rating of a creator | counted |
| `privacy/market.py:157` | clears `text` on account deletion | + `reply_text`, `report_note` |

Not readers: `market/retention.py` (keep list), `realtime/topics.py`, `models.py`.

### Every place that shows a rating
| Surface | Source of the number |
| --- | --- |
| Web, creator cards (`components/network/CreatorCards.tsx:91`), Explore and compare (`creators/explore/page.tsx:295`), creator profile (`creators/profile/page.tsx:252`) | `market_public_creators.rating` / `hire_record` |
| API only: bids (`hire_campaigns.py:387`), matches (`discovery/hire/match.py:401`), channel profile (`channel_profile.py:312`) | `market_public_creators.rating` |
| Web, shop card (`studio/brands/page.tsx:81`) | `network_access.py:352`, nightly stats, from 5 |
| Web, deal page (`studio/deals/[slug]/page.tsx:188`) | public route, `market_public.py:247`, from 5 |
| Web, own rating (`TrustViews.tsx:49` on `/creators/reviews`, `/studio/level`) | `/market/trust`, nightly stats |
| Web, analytics (`SellerAnalytics.tsx:460, :620`) | `analytics_report.py:430, :850` |
| Public pages (`(network)/channel-views.tsx:69`), directory and storefront (`market_public.py:428`) | public projection, from 5 |
| Phone | own rating (`trust_views.dart:26`) and analytics only |
| Admin | none |

Used but not shown: `min_rating` and "top rated" in `creator_profiles/explore.py:240, :277`.

### For S1
- **Migration:** head `a79001`; no other remote branch adds one. Next: `a80001`.
- **Cards:** `market_public_creators.rating` is already cut at 5, so the signed-in number cannot come from it. Read `discovery_entity_stats` (`CREATOR`, by tenant id) in one query per page. The public row's `id` is the profile's, so it goes through `creator_profiles.tenant_id`.
- **Brands list:** `network_access.py:388` calls `_brand_card` once per shop, and each call reads the stats on its own. Load the stats for the page first.
- **Gates:** `SellerBrowse` / `CreatorBrowse` and `viewer_is_test` (`network_access.py:70-119`); rate limit as in `creator_profile` (`:245`, 60 a minute).
- **Hire notices:** `hires/notify.py` `RECIPIENTS`, words in `notifications/hire_templates.py` (EN `:81, :92`, BN `:176, :187`). `HIRE_REVIEWED` goes to the side that did not act, whether or not it already wrote: this is F4.
- **Deal notices:** `market/notify.py:135` `_notify`, kind `MARKET_DEAL_UPDATE`; hires use `HIRE_UPDATE`. Both keep the quiet hours (21:00-09:00) and the cap of 3 pushes a day per person (`market_push_daily_cap`). A push over the cap still waits in the notification centre.
- **Job:** `worker/main.py` runs in UTC, so 11:00 Dhaka is `hour={5}, minute=0`. The name `reviews_due` is outside the prefixes the runbook and bench tests look for, so its runbook and its bench entry (`capacity/bench.py`) are added by hand.
- **Admin:** queues in `admin/home.py` `_QUEUES`; decisions like `api/v1/market_admin.py`; page `apps/web/app/admin/moderation/page.tsx`.

### For S2 and S3
- **Admin home:** the API now sends a queue `reviews`. `QUEUES[key]` in `app/admin/page.tsx` has no entry for it, and an unknown key breaks that page. S2 adds it to `QueueKey` and `QUEUES` (`lib/admin-menu.ts`). **S4: the web goes live before the API, or right with it.** So the new web must bear an API without the new routes and fields for a few minutes.
- **Deal notices** carry `target.contract_id` (routes `market_seller`, `market_studio`); hire notices `target.id`, as before.
- V5 applications: `counterpart` now has `rating_avg` and `reviews` (S2, one more read a page).
- **What the web has (S2):** a deal's reviews sit in its card (`ContractCard`), read when opened; they are open at once for a deal that waits for a review and for `?reviews=<contract_id>`, where a deal's review notice leads. The Studio's reviews moved from Level to `/studio/reviews`; `/creators/reviews` is in the seller's menu.
- Web review card: `components/hire/HireDetail.tsx:164` (after the result card). Phone: `features/hire/hire_screens.dart:342`.
- Home rows: `needsToday` in `lib/seller-overview.ts:67` (test `tests/seller-screens.test.mjs`).
- A new `hire.w.*` / `hire.d.*` text on the web also goes into the phone's `l10n/hire_*_strings.dart`: a Flutter test compares the keys.

## Operator actions

1. **Read the switch:** `/admin/flags`, is `market_reviews_enabled` on or off for everyone? Or say yes in chat to one read-only production query, which also gives the numbers of S0 step 1.
2. S4: a clear yes for the merge and release, then a separate yes for the switch.
3. After S4: the new Android build; the lawyer's look at the review lines in the drafts.

## Log

- 2026-12-25 S4, release (UTC). `a80001` 10:46, web 10:48, merge 10:49, API + worker 10:51, public site 11:09; 10 minutes watched with no failed request and no error in the logs. The switch: on at about 11:06, after its own yes. At 11:14 the host replaced the API container and the API answered 503 for about 3 to 4 minutes; the log shows no app error, and the same replacement had happened at 10:43, before the release.
- 2026-12-25 S4, live check. Done on production: a test shop's deal stays out of the public list, the sitemap, its direct link and a non-test creator's app. **Not done: writing a review there.** The shop and the creator at hand had the same owner, which the app refuses, and no other test sign-in was used. In its place, on a local stack with the released code: 10 shops, 10 creators, 100 deals and 171 reviews made through the API, about 1,270 checks (sealing, reveal, replies, reports, staff decisions, averages, bars, cards, the 3 newest per writer, the 14 days), no product fault. Hires were not part of that run.
- **Operator actions:** the new Android build; the lawyer's look at the terms and the two privacy drafts; a look at the first real review.
- 2026-12-25 S4, checks. Main had not moved: no rebase, one head (`a80001`). The full suites ran once each in CI: backend on SQLite and PostgreSQL with the migrations from empty, web, phone. CI caught two things the targeted runs had missed, both fixed in the code, not in the guards: the founding list read the ratings in two extra statements (now in the list's own read: `with_numbers`, also used by Explore and the creator profile), and Home's "Needs you today" sent its own request (now Home asks for the count only once its numbers name a deal or a hire; that guard names the new read). Production build and OpenNext dry run: fine, 2,589 KiB compressed.
- 2026-12-25 S4, walk on a local stack with an older database moved up to `a80001`: a hire and a deal reviewed by both, sealed until both wrote, a reply, a report, hide / remove / restore / remove by staff (average, bars, count and cards changed each time), a hire cancelled after its start with one review (sealed, then readable after its 14 days, a late one refused), requests once per side. EN and BN, 1366 and 360: no sideways scroll, no console error. Found and fixed: a reader saw a creator's niche as a code (web and phone), "1 reviews to write".
- Left as it was: the niche chips on creator cards and profiles show the code (`womens-fashion`); a hire's timeline repeats its state when something else happens on it. Both are older than this work.
- 2026-12-25 S3: phone, all steps. `flutter analyze` clean; 9 touched or nearby test files green, each new screen and card at 360x800 in EN and BN. The shop card and Explore's creator card open `ReviewsScreen`; a deal's reviews sit in its card, read when asked, open at once for a deal that waits for a review or that a notice named. A tapped **push** still only opens the app, as every push but the Inbox's does: it carries no workspace, so the exact screen could be the wrong workspace's. The notice in the app opens the exact hire or deal.
- 2026-12-25 S2: web, all seven steps. 19 node test files (122 tests), typecheck and lint green; `test_market_deals.py` 29 green after the applications fields. Changed on purpose: the menu, section and Level tests. New guard: every queue the API's admin home sends must have a page. Not looked at in a browser yet: that is the walk in S4.
- 2026-12-25 S1: backend. New tests `test_reviews_counted.py` (13) and `test_reviews_flow.py` (13), and 26 touched or nearby files, all green on SQLite, the migration round trip included. **Not run: PostgreSQL (no server on this machine; CI has it, read in S4).** Changed on purpose: `test_hire_reviews.py` (F4; five reviews now come from five shops), `test_q1_deal_rating.py` (+ `rating_avg`), `test_perf_r3.py` (the numbers may come with the list). ruff clean; mypy clean in every changed line (9 old messages in `features.py`, `rewards.py`, `bench.py:718`). Production not read. Checkpoint saved, start a new session with Prompt B.
- 2026-12-25 S0: map of the code, no code changed. Baseline `test_hire_reviews.py` + `test_market_trust.py`: 19 passed. Production not read (no credentials used without the operator's yes). Checkpoint saved, start a new session with Prompt B.
