# V6 build ledger (Creator Hire & Sponsored Content)
Spec: docs/V6_CREATOR_HIRE_SPEC.md · Started: 2026-12-07 · Branches: v6/h0 (from main `1b9b30b`), v6/h1 … v6/h6 (each from the previous one)

Operator override (2026-12-07): start now; the V5 G-M7 prerequisite in spec §11 is waived. No production changes for V6 (no deploy, no production migration, no flags). Per WP: only that WP's new or changed test files + ruff and mypy on the changed files; the full backend suite, web tests and Flutter analyze once at the end.

## Now
WP: WP-H2.1 — campaigns and templates   Step: branch v6/h2 from v6/h1; a62001 (`campaigns`, `campaign_items`, …); `app/campaigns/` brief model, lifecycle, moderation through V5 `market.moderation`, entitlement `hire_active_campaigns`, routes; read spec §2.5, §2.10.5, §6.3, §6.4 for it

## Status
| WP | Status | Commit | Verified | Notes |
|---|---|---|---|---|
| WP-H0.1 | DONE | (this commit) | docs only, no code | ADR 0009 (hires, verification ladder, CPM only with API views), ADR 0010 (SocialPlatform port + manifests); V5 WP-M6.4 marked superseded in PROGRESS_V5.md |
| WP-H0.2 | DONE | (this commit) | new `test_hire_settlement.py` 290 table cases (A.1 exact; CPM 120-case grid, FLAT+CPM 60, CPC 12 with bot exclusion and caps, FLAT/removal/UGC licences, snapshot choice, guarantees, holdback 20 %/50 %, recheck drop rule incl. exactly −10 %, recheck day, hybrid + CPA, fees per plan + unused-cap refund, 400 random balanced settlements) + `test_hire_terms.py` 32 (catalogue = §2.2, CPM never without an API, format rules, invalid terms, funding); ruff + format + mypy clean (app/hires + the two tests) | `app/hires/formats.yaml` (14 formats) + `formats.py`, `terms.py` (FLAT, CPM, FLAT_PLUS_CPM, CPC, CPA = V5 TermsV1, HYBRID; licences; funding), `settlement.py` (`settle()`, `recheck()`, `views_at()`, `fee_paisa()`); package-data `app.hires`; no migration, flag or env var |
| WP-H0.3 | DONE | (this commit) | new `test_hire_foundations.py` 17 (12 flags off; seller roles → hire.manage/hire.money, FINANCE hire.money only, none in a creator workspace, hidden while the market is off; entitlements per plan; settings defaults; fee per plan; TikTok pair + token key length; 5 error codes with Bangla; `RealtimeTopic.HIRE`); market_foundations/team/entitlements 91 with it (108); web `ops.test.mjs` 10 (labels EN/BN); ruff + format + mypy clean (changed files) | flags `hire_enabled` … `hire_ai_helpers_enabled` (12, off) + `HIRE_FLAGS`; permissions `hire.manage`, `hire.money`; entitlements `hire_active_campaigns`, `hire_ai_monthly`, `creator_explore_advanced_filters`, `hire_swarm`; settings `HIRE_*`, `YOUTUBE_API_KEY`, `YOUTUBE_DAILY_UNIT_BUDGET`, `TIKTOK_CLIENT_KEY/SECRET`, `SOCIAL_TOKEN_ENC_KEY` (both env examples); error codes `HIRE_DISABLED`, `HIRE_INVALID_STATE`, `HIRE_CPM_NOT_ALLOWED`, `SOCIAL_PLATFORM_UNAVAILABLE`, `SOCIAL_QUOTA_EXHAUSTED`; `RealtimeTopic.HIRE`; `app/hires/fees.py`; no migration |
| WP-H1.1 | DONE (live use BLOCKED: YOUTUBE_API_KEY_REQUIRED) | (this commit) | new `test_social_youtube.py` 28 (URL resolver 13 forms + 7 refusals; manifests; 121 ids → 3 calls of ≤ 50; unavailable/private; channel stats, uploads; quota 403 → exhausted, 503 → unavailable after one attempt, key never in an error; no key → refused; buckets 3,000/2,000, one alert at 70 %, platform total cap) + `test_social_channels.py` 6 (add by video or channel link → PENDING L0 with code, idempotent; code in channel or own video description → VERIFIED L1; another channel's video refused; channel proven elsewhere → SOCIAL_CHANNEL_CLAIMED; outsider 404; shop refused; flags off → 503 FLAG_OFF / 403 HIRE_DISABLED; realtime mapping); realtime + migrations 37 (+2 skipped); ruff + format + mypy clean (changed files) | migration a61001 (`social_channels`, RLS); `app/social/` (port, 4 manifests, YouTube adapter, fakes, registry, quota bucket, channel service); `GET /v1/social/platforms`, `GET/POST /v1/social/channels`, `POST /v1/social/channels/{id}/verify-ownership`, `DELETE /v1/social/channels/{id}` (CREATOR, `hire_enabled`); admin `GET /v1/admin/social/status`; error codes `SOCIAL_URL_UNSUPPORTED`, `SOCIAL_OWNERSHIP_UNPROVEN`, `SOCIAL_CHANNEL_CLAIMED`; `app/api/v1/hire_access.py` |
| WP-H1.2 | DONE (live use BLOCKED: META_APP_REVIEW_REQUIRED, TIKTOK_APP_APPROVAL_REQUIRED) | (this commit) | new `test_social_connected.py` 27 on recorded fixtures (`tests/fixtures/social/recorded.json`): URL forms 10 + refusals 6; token cipher (row-bound, no key = blocked code); Meta grant → Pages with ANALYZE + their Instagram, TikTok grant + refresh + revoked refresh; missing app credentials → blocked codes; FB Page / Instagram (shortcode → media id) / TikTok (≤ 20 per query) stats, channel stats, recent items; expired token → `TokenExpiredError`; API: start → consent URL with one-use state, callback → LIVE connections + L2/OAUTH channels, replayed/unknown/wrong-provider state → expired, declined, flag off 503, no token in any view, outsider 404, revoke clears tokens + removes the channel; refresh job: refreshed / failed → EXPIRED / refresh window over → EXPIRED; social channels/YouTube/realtime/migrations 98 (+2 skipped); ruff + format + mypy clean; worker imports with 54 crons | `social_connections` (a61001, RLS, encrypted tokens); `app/social/{oauth,connected,connections,tokens}.py`; `GET /v1/social/connections`, `POST /v1/social/connections/{platform}/start`, `DELETE /v1/social/connections/{id}`, public `GET /v1/social/oauth/{meta|tiktok}/callback` (302 to `/studio/channels?social=`); job `social_token_refresh` hourly (:41); registry serves Meta/TikTok adapters with app credentials + a connection |
| WP-H1.3 | DONE | (this commit) | new `test_channel_profile.py` 8 (median of the last 10 verified videos, none under 3, L0 never counts; rate-card validation, CPM only with the flag + a proven channel on a platform with verified views, package ids kept; sync upserts, removed video leaves the public page and keeps its last reading; only own videos; media kit private until published, brands opt-in; no private key at any depth of the public answers; kill switch hides the profile at once; hire settings); market_supply/market_foundations/migrations/realtime green; web: typecheck, new `hire-profile.test.mjs` 9 with market/network/ops/parity (40), eslint on the changed files; ruff + format + mypy clean | a61001 + `portfolio_items`, `rate_cards`, `rate_card_packages`, `media_kits`, V6 columns on `creator_profiles` (capacity, availability, 18+) and `market_public_creators`; `GET/PUT /v1/rate-card`, `/v1/media-kit`, `GET/POST/PATCH /v1/portfolio`, `GET/PATCH /v1/hire-settings`, `GET /v1/hire-formats`; public `/v1/public/creators/{handle}[/videos|/media-kit]` (also under `/v1/public/market/creators`); `/v1/me` `hire_available`; job `portfolio_sync` 01:30; web: channel tabs on `/@handle`, `/@handle/media-kit`, `/studio/channels`, `/studio/rate-card` |
| WP-H1.4 | DONE | (this commit) | new `test_creator_explore.py` 22 (17 filter cases, unknown numbers never pass a range, declared ≠ verified, reasons; API: explore → shortlist → compare → similar, nothing private in the answer, other shop and creator refused, hidden creator drops out and stays as an empty saved row; advanced filters refused on Free and allowed on Starter; flag off); migrations/realtime green; web: typecheck, eslint (changed files), new `hire-explore.test.mjs` 5 with hire-profile/market/parity (26); Flutter: analyze clean (changed files), new `hire_explore_test.dart` 4 (360×800 EN/BN) with market_supply/shell/deals/discovery (82) | a61001 + `seller_shortlists`, `seller_shortlist_items`; `GET /v1/creators/explore`, `/v1/creators/compare?ids=`, `/v1/creators/{handle}/similar`, `GET/POST/DELETE /v1/shortlists[/{id}[/items[/{item}]]]` (SELLER, `creator_explore_enabled`); web `/creators/explore`; Flutter Creators → Explore |
| WP-H2.1 | TODO | | | |
| WP-H2.2 | TODO | | | |
| WP-H2.3 | TODO | | | |
| WP-H2.4 | TODO | | | |
| WP-H2.5 | TODO | | | |
| WP-H3.1 | TODO | | | |
| WP-H3.2 | TODO | | | |
| WP-H3.3 | TODO | | | |
| WP-H3.4 | TODO | | | |
| WP-H3.5 | TODO | | | |
| WP-H4 | TODO | | | |
| WP-H5.1 | TODO | | | |
| WP-H5.2 | TODO | | | |
| WP-H5.3 | TODO | | | |
| WP-H5.4 | TODO | | | |
| WP-H6 | TODO | | | |

## Gates
| Gate | Met? | Evidence |
|---|---|---|
| G-H1 | PARTIAL | automated on fakes: YouTube channel proven by code → portfolio with verified views → rate card on the public profile → seller filters, shortlists, compares; no private field at any depth (API tests), 360×800 EN/BN. Open (operator): the same with a real `YOUTUBE_API_KEY`, and a look at `/@handle` and Explore on web and phone |
| G-H2 | NOT MET | |
| G-H3 | NOT MET | |
| G-H6 | NOT MET | |

## Platform approvals
| Approval | Status | Date |
|---|---|---|
| YouTube Data API key (`YOUTUBE_API_KEY`) | waiting on operator | |
| Meta App Review (`pages_read_engagement`, `read_insights`, `instagram_business_manage_insights`) | waiting on operator | |
| TikTok app (Login Kit + Display API: `user.info.basic`, `video.list`) | waiting on operator | |
| Payment partner (V5 ESCROW) | waiting on operator | |

## Quota usage
| Day | YouTube units used | Budget | Notes |
|---|---|---|---|
| — | 0 | 3,000 snapshots + 2,000 portfolio (alert at 70 %) | no key yet; fakes only |

## Operator actions waiting (things only Rabbi can do)
- [ ] Spec §10 checklist (YouTube key, Meta review, TikTok app, payment partner, fee confirmation, legal texts, price seeds, pilot).

## Decisions made during build (spec was silent)
- 2026-12-07 WP-H1.4: Explore reads only `market_public_creators` (what each creator published) and filters in memory over at most 2,000 newest profiles, so PostgreSQL and SQLite behave alike; move to indexed columns before the directory nears that size. Free plan filters: text, platform, niche, district, verified, available; the numeric, format, pricing, language and rating filters are `creator_explore_advanced_filters`.
- 2026-12-07 WP-H1.4: Not offered because no data exists for them yet: the "Rising" sort, gender, audience BD share and on-time rate filters (they join when readings/hires exist). "Recommended" is a deterministic score with reason chips until the discovery surface (WP-H5.4). "Invite to campaign" from Explore comes with campaigns (H2).
- 2026-12-07 WP-H1.3: The media kit's PDF is the browser's print-to-PDF of `/@handle/media-kit` (EN and BN), like every other document in the product: the server has no PDF or image library (§6.1 keeps it that way). An auto-rendered OG image is not built for the same reason; completed hires, on-time rate and response time join the stats strip when hires exist (H3/H4). The Reviews tab waits for hire reviews (H6); V5 deals are the Shop tab.
- 2026-12-07 WP-H1.3: A portfolio video must belong to a channel the creator has proven, also when it is added by link, so nobody can show someone else's work. Medians and engagement use the last 10 API-read videos and are empty under three.
- 2026-12-07 WP-H1.3: The channel profile is part of the V5 storefront answer (`channel`, null while `hire_enabled` is off for the creator), so `/@handle` stays one API call and web and API can deploy in either order. A package's CPA/hybrid pricing is agreed in a hire, not on the rate card form.
- 2026-12-07 WP-H1.2: One Meta login connects every Page the creator manages with the ANALYZE task (insights need it) and each Page's Instagram professional account (Page token). Meta Page tokens from a long-lived user token do not expire, so only TikTok has a refresh flow (2 h ahead). The callback redirects to `app.ecomsbd.com/studio/channels?social=connected|declined|expired|failed`; a failure is logged without details of the token or code.
- 2026-12-07 WP-H1.2: Tokens are AES-256-GCM under SHA-256(`SOCIAL_TOKEN_ENC_KEY`), each bound to (tenant, platform, account, access|refresh); revoking clears both and removes the channel the connection proved. An expired connection is marked EXPIRED with a reason; the creator's notification comes with the V6 notification kind in WP-H2.3.
- 2026-12-07 WP-H1.2: Adapter pacing is per instance from the manifest's `rate_limit.per_second`; 429 and 4xx answers fail at once (no retry storms; the job retries on its next run).
- 2026-12-07 WP-H1.1: Meta and TikTok manifests declare `verified_views: false` until their app reviews pass (V4 rule: an unverified capability is unsupported); turning them on is a manifest + flag change (ADR 0010). The registry serves an adapter only with its flag on and its credentials set; the reason (`FLAG_OFF` or the manifest's blocked code) goes in the 503's `details`.
- 2026-12-07 WP-H1.1: Ownership code `ECOMSBD-` + 6 characters (no 0/O/1/I), in the channel description or in the description of a video that belongs to the channel; the API checks it (1 unit). One VERIFIED row per channel across all creator workspaces (`SOCIAL_CHANNEL_CLAIMED`). Removing a channel is a soft remove (hires will point at it).
- 2026-12-07 WP-H1.1: Quota purposes: `snapshots` 3,000 units/day and `portfolio` 2,000 (portfolio sync and interactive calls: channel adds, ownership checks), never above `YOUTUBE_DAILY_UNIT_BUDGET` together; Redis down = no unmetered calls (503, retry later).
- 2026-12-07 WP-H1.1: V6 routes need `hire_enabled` for the workspace; a shop also needs `market_enabled` (hires build on V5 threads, links and codes).
- 2026-12-07 WP-H0.3: `hire.manage` / `hire.money` are part of `MARKET_PERMISSIONS` (shown only once the shop's market is on, like every market permission). OWNER and MANAGER get both, FINANCE gets `hire.money` (fund, release, refund), ORDER_OPERATOR and VIEWER none. A creator workspace acts on hires with its V5 `market.manage` / `market.money` (spec §2.1 "creator roles as V5"). The V5 foundations test's FINANCE set was updated to include `hire.money` (a spec extension, not a weaker check).
- 2026-12-07 WP-H0.3: `hire_ai_monthly` mirrors `market_ai_monthly` (FREE 20 · STARTER 200 · PRO 1,000): the spec names the entitlement without values. `social_meta_enabled` reuses the existing `META_APP_ID` / `META_APP_SECRET` (the WhatsApp app); no second Meta app. Error codes added now are the ones every phase needs; later WPs add their own (as V5 M0.5).
- 2026-12-07 WP-H0.2: Format defaults the spec leaves open: SLA days MIDROLL/DEDICATED/BUNDLE 14, SHORT/END_CARD/LIVE_*/GIVEAWAY 7, overlays and UGC 10, PINNED_LINK/STORY_SET 3; on-screen minimum lower third 10 s, corner 30 s, top banner 10 s, live shout-out 120 s. HYBRID only where §2.2 says "hybrid with CPA" (midroll, live shout-out, live selling) and in BUNDLE; the hybrid's base model must itself be allowed for the format and platform.
- 2026-12-07 WP-H0.2: The settle-day reading is the newest API snapshot (L1/L2) within 24 h before the settle day, else the first API snapshot after it; none = AWAITING_READING (nothing settles). The recheck is on day 30 after publish (A.1's V30); with a settle day at or past day 30 it is 30 days after the settle day; never before a FLAT part's `min_live_days`.
- 2026-12-07 WP-H0.2: `settle()` settles the hire's own (escrowed) money only. The CPA part of CPA/HYBRID hires is paid by the hire's V5 contract through the V5 commission engine; `settle()` reports its sum as `cpa_paisa` and never adds it to `gross` (no double pay).
- 2026-12-07 WP-H0.2: `min_guarantee_views` changes no formula: a missed guarantee pays pro rata (`floor(rate × V / 1000)`, capped), the explain records `met` and the shortfall (input for reliability/disputes). CPC has no holdback (ecomsbd-tracked clicks; a platform cannot remove them).
- 2026-12-07 WP-H0.2: Content removed before the settle day: no FLAT part, CPM on the last API reading at or before removal, no holdback (the automatic dispute decides the rest, §2.6). CPM content removed after settling but before the recheck: holdback HELD_FOR_DISPUTE. FLAT/FLAT_PLUS_CPM removed before `min_live_days`: the whole holdback goes back to the seller. FLAT_PLUS_CPM's views rule reduces its whole holdback pro rata (seller-safe).
- 2026-12-07 WP-H0.2: Fees: seller fee = floor(paid gross × plan bps) (the fee funded on the unused cap is refunded, and at a reduced recheck the fee on the refunded part); creator fee = floor(released amount × 5 %) on each release (settle-day payable, then the released holdback).

## Session log (newest first, one line each)
- 2026-12-07 WP-H1.4 DONE: seller Explore, shortlists, compare on web and phone. Phase H1 code complete.
- 2026-12-07 WP-H1.3 DONE: portfolio + nightly sync, rate card, media kit, public channel profile, Studio screens.
- 2026-12-07 WP-H1.2 DONE: Meta/Instagram/TikTok adapters (recorded fixtures), OAuth connections, token refresh job (BLOCKED for live use).
- 2026-12-07 WP-H1.1 DONE: SocialPlatform port, YouTube public adapter, quota bucket, channels + ownership proof (a61001).
- 2026-12-07 WP-H0.3 DONE: 12 flags, hire permissions, entitlements, settings, 5 error codes, realtime HIRE.
- 2026-12-07 WP-H0.2 DONE: formats catalogue, terms, pure settle()/recheck(), 322 tests.
- 2026-12-07 WP-H0.1 DONE: ADR 0009, ADR 0010, V5 M6.4 superseded.
- 2026-12-07 SETUP: spec moved to docs/V6_CREATOR_HIRE_SPEC.md (unchanged), branch v6/h0 from main `1b9b30b`, this ledger.
