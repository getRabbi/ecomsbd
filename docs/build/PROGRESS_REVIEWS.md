# Ratings and reviews: build ledger

Brief: `docs/build/REVIEWS_PROMPT.md` (Parts 1-3 = the decisions, final) · Base: main `0cfa399` · **One branch (`reviews/all`), one draft PR ("Ratings and reviews"), one merge, in S4**

## Now

**S0 done. Next: S1 (backend).** Read "Decisions", "Findings checked" and "Seams" first; where they differ from the brief, they win.

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| S0 | Map (no code) | done (the production reading is an operator action) | "reviews: S0 map" |
| S1 | Backend: migration, the counted rule, summary, reading, reply, report, admin, notices | next | |
| S2 | Web | | |
| S3 | Phone | | |
| S4 | Rebase, full suites, walk, docs, the one merge, release | | |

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
- Web review card: `components/hire/HireDetail.tsx:164` (after the result card). Phone: `features/hire/hire_screens.dart:342`.
- Home rows: `needsToday` in `lib/seller-overview.ts:67` (test `tests/seller-screens.test.mjs`).
- A new `hire.w.*` / `hire.d.*` text on the web also goes into the phone's `l10n/hire_*_strings.dart`: a Flutter test compares the keys.

## Operator actions

1. **Read the switch:** `/admin/flags`, is `market_reviews_enabled` on or off for everyone? Or say yes in chat to one read-only production query, which also gives the numbers of S0 step 1.
2. S4: a clear yes for the merge and release, then a separate yes for the switch.
3. After S4: the new Android build; the lawyer's look at the review lines in the drafts.

## Log

- 2026-12-25 S0: map of the code, no code changed. Baseline `test_hire_reviews.py` + `test_market_trust.py`: 19 passed. Production not read (no credentials used without the operator's yes). Checkpoint saved, start a new session with Prompt B.
