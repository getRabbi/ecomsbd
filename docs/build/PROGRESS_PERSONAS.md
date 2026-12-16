# WP "Two personas, one key" build ledger
Brief: operator message 2026-12-11 (Part A housekeeping, Part B WP "Two personas, one key") · Rules: V4 §1.6 + the operator's hard rules · Branch: `app/personas` (from main `65e49f3`)

Operator rules for this WP: decisions in the brief are final; deviations are logged under "Decisions" below. No production credentials, admin APIs or DB writes without asking in chat (the brief itself authorizes A1, the A2 report and the B7 release steps). Per WP only its own tests + lint/typecheck; full web tests and Flutter analyze once; CI green. Every new test account is marked `is_test`; flags otherwise unchanged. "sita fashion" is approved ONLY after asking the operator in chat.

## Now
- **Released 2026-12-12 20:27–20:33 UTC** (see "B7 release"): Part B (#116) + step 2.5 (#117), main `1ae9e62`, alembic `a69001`.
- **"sita fashion" APPROVED 2026-12-12 20:46 UTC** on the operator's word, through the audited admin flow (see "Network approval: sita fashion").
- **Follow-up PR #119** (`app/network-followups`): the Studio's `/billing/entitlements` and `POST /hire/events` before approval no longer answer 403 (Decisions 22–23). Released at night with this ledger PR (see "Follow-up release").
- Still open: commit before every response (one WP for all routes, see Decision 19). Creators that migration `a69001` approved from a waitlist row have no flag rows of their own (Decision 24).

## Plan
1. **B2 gating (backend)**: migration `a69001` adds `tenants.network_status` NONE → REQUESTED → APPROVED / DECLINED (+ requested/decided times, who, reason, note, `network_invited_by`) and moves today's state into it (sellers with a tenant `market_enabled` row → APPROVED; sellers with early-access rows → REQUESTED; creators approved on the waitlist or with a tenant `hire_enabled` row → APPROVED; declined → DECLINED; other creators → REQUESTED; projections of non-approved creators removed). Approval writes the workspace's own flag rows (sellers: `market_enabled`, `hire_enabled`, `creator_explore_enabled`; creators: `hire_enabled`, `creator_explore_enabled`), so every V5/V6 route keeps its check; global flags stay kill switches.
2. **Browse before approval**: Explore, full profiles (`GET /v1/network/creators/{handle}`), shortlists, the Founding rail and Brands need no approval; the global `creator_explore_enabled` row off closes browsing. Creators build profile, rate card, media kit, channels and read Opportunities while REQUESTED; taking or applying to deals, accepting invites, threads, offers and bids wait for approval.
3. **One admin queue** `GET /v1/admin/access-requests` (kind, status, checklist complete, min channels, invited) + approve / decline (reason required to decline; `admin.pilot_manage`; audited `admin.network_access_decided`; email + in-app notice; no restart). Legacy waitlist rows without a Studio show as source "waitlist" and are decided on `/admin/early-access`. Web page `/admin/access-requests`.
4. **Creator sign-up always makes a Studio** (REQUESTED unless open sign-up, the allowlist (read once, this release only) or an approved waitlist row). Shop invite links (`/studio?invite=`, HMAC) mark the creator invited and put them first in the queue.
5. **B4 privacy**: unapproved creators never projected; test creators shown to test shops only; public pages carry no rate-card packages or availability (the "from" price stays); creators hide followers / median views from public pages (`PUT /v1/network/public-stats`); contacts stay masked.
6. **B5 events** (first-party, outside the shop funnel): `network_access_requested{kind}`, `network_access_approved{kind}`, `explore_profile_viewed`, `shortlist_saved`, `invite_link_created`, `invited_creator_signed_up`, `profile_strength{bucket}`.
7. **B1/B3 web**: seller Network nav (Home · Explore creators · Deals · Campaigns · Hires · Messages · Money · Operations (Orders, Courier) · Settings) shown before approval, with honest empty states + "Request network access"; Creator Studio shell (own name, violet accent from tokens; Home · Opportunities · Brands · My work · Messages · Earnings · Profile · Settings); avatar menu (switch, "Create a creator profile", "Open a shop"); Explore channel cards + Founding rail + invite panel; in-app creator profile (header, stats with sources, five tabs, sticky Save / Invite / Hire / Message); Brands + shop profile; Creator Home (approval checklist, strength meter, earnings, matched opportunities); Network Home request card.
8. **Flutter**: creator tabs Home · Opportunities · My work · Earnings · Profile (Messages and Brands from Home); approval banner; a Network-mode shop's Home asks for access; `AccountProfile.networkStatus`.
9. B6 walks, CI, B7 release.

## Status
- Backend: done (commits 996cf30, 374f3ed).
- Web: done (bcced94).
- Flutter: done (114c286, CRLF kept on home_screen.dart in a follow-up commit).
- B6 walks: **32/32 checks pass** (2026-12-12, see "B6 walks" below); five findings fixed (Decisions 17–21).
- A1: done 2026-12-11 08:10 UTC — Northflank `ecomsbd-api` disabledCI=false (auto-build ON), `ecomsbd-worker` follows its builds; `https://api.ecomsbd.com/health/ready` and `/health/live` 200. No change was needed.
- A2: done (see "A2 report").

## A2 report (24 h, 2026-12-10 22:14 → 2026-12-11 22:14 UTC, `cf_cpu.py`, read-only)
| Worker | Requests | Errors | 1102 (exceeded CPU) | CPU p50 | CPU p99 | CPU max |
|---|---|---|---|---|---|---|
| ecomsbd-web (app) | 754 (751 success, 3 client disconnects) | 0 | **0** | 1.96 ms | 130.42 ms | 275.57 ms |
| ecomsbd-www | 56 | 0 | 0 | 0.35 ms | 1.68 ms | 1.68 ms |
| ecomsbd-site | 0 invocations (pages are static assets) | – | – | – | – | – |

The p99 is the cold-isolate start (~130 ms), as predicted at the STEP 3 release; no request was cut off (no `exceededCpu` / `exceededResources` status in the window). Zero 1102s → step 2.5 goes ahead.

## Decisions (deviations and choices where the brief was silent)
1. **Browsing kill switch**: only the global `creator_explore_enabled` row, when present and off, closes browsing. With no row (prod has none), every signed-in seller and creator can browse without approval. Other global-only flags (`hire_direct`, `hire_campaigns`, `hire_swarm`, `market_public`, `social_*`) keep their meaning (absent = off), so in prod an approved shop still meets "not open yet" on Hire until the operator turns those globals on. The UI says so ("Not open yet") instead of pretending. Flags were not changed.
2. **Approval = the workspace's own flag rows**, so V5/V6 route checks are unchanged; `network_status` is the review state plus the creator projection gate. Declining after an approval turns those rows off.
3. **Creator sign-up is always open.** A new Studio starts APPROVED when global creator sign-up is on (open sign-up = no review), the user is on the env allowlist (read once, at creation; remove next release) or their waitlist request was approved; DECLINED when their waitlist request was declined; otherwise REQUESTED. Tests that asserted a 403 on creator sign-up were updated to the new spec: `test_market_supply` (2), `test_pilot_prep` (2), `test_social_channels` (a creator connects channels before approval), `test_market_growth` (network events are outside every funnel). Web `signup.test.mjs` (no waitlist screen) and the nav tests were updated the same way.
4. **Creator acting gate** (B2 "cannot apply, bid, take deals, message"): routes refuse only REQUESTED / DECLINED Studios (`creator_waiting`), so a workspace from before this WP with status NONE keeps working. V6 bids answer `HIRE_DISABLED`, V5 take/apply/accept/threads/messages/offers `MARKET_DISABLED`.
5. **Opportunities are browsable before approval** (`/opportunities` read routes use `building=True`); the global `hire_campaigns_enabled` switch still rules.
6. **Test creators** are visible only to test shops (Explore, the in-app profile, Brands, the Founding rail).
7. **Public pages** drop rate-card packages and availability; the "from" price stays public. The in-app Hire page reads the signed-in profile (`/network/creators/{handle}`), because `/public/creators/{handle}` no longer carries packages. The public Rates tab says "Packages and availability show to signed-in shops."
8. **Notices** reuse the HIRE_UPDATE notification kind with new templates (NETWORK_APPROVED / NETWORK_DECLINED, EN + BN): no new NotificationKind.
9. **Legacy waitlist rows** for people without a Studio appear in the one queue as source "waitlist" and are decided on `/admin/early-access` (unchanged).
10. **Seller listed permissions are unchanged** (market permissions listed only once the market is on), so the team screen and FULL shops do not change; the Network nav items name no permission.
11. **Creator "Settings"** in the Studio nav is a Settings group holding Team (a creator has no shop settings).
12. **"View as seller"** opens the public page once the Studio is approved (before that it reads "Public preview · After approval"); the seller-only in-app profile is not served to creators.
13. **"Message" before a deal or hire** opens Messages (threads exist only for a deal or a hire); "Invite to deal" opens the shop's invite form pre-filled with the handle.
14. **Avatar menu**: the header's Seller | Creator buttons moved into the avatar menu (B1). FULL shops keep their navigation and header; the avatar menu gains "Create a creator profile" (B1 requires it for every seller without a Studio).
15. Web route for the in-app profile is `/creators/profile?handle=` and Brands is `/studio/brands?shop=` (query parameters, no new dynamic routes for the static shell pages).
16. New ledger file (this one) so the open PR #115 (PROGRESS_SITE.md) does not conflict.
17. **`/market/categories` needs no market flag** (found by walk (a)): it is the niche taxonomy, no workspace data, and Explore's niche filter and the Studio read it before approval. Before, an unapproved shop's niche filter was empty (403).
18. **A first Save makes the shortlist and its item in one request** (`POST /shortlists` takes an optional `handle`; found by walk (a)). The API commits after it answers, so the second request (`POST /shortlists/{id}/items`) could arrive before the new list existed and answer 404. The profile page and Explore use it; later saves still add to the open list.
19. **Commit before answering on the two-step flows** (found by walks (a)–(c)): the request session commits after the response is sent (FastAPI `yield` dependency), so the app's very next call could read the state from before the write. `POST /tenants`, `PATCH /tenant`, `POST /creators` and `POST /auth/select-tenant` now commit before they answer (the new shop's first `PATCH /tenant` used to get 403 "session not attached" and needed a second click; after the setup form `/me` could still say "Finish setting up your shop"; a new Studio's `select-tenant` got 403; a switch could wait on a `/me` that still named the old workspace), and so do the creator onboarding writes (`PATCH /market/creator/profile`, `POST /market/creator/terms`, `POST`/`DELETE /market/creator/channels`), whose next-step read and approval checklist otherwise lagged one write behind; a Studio whose last step raced was never marked onboarded, so approval did not make it public. The general fix (commit before every response) touches every route and is left for its own WP.
20. **"Open a shop" from the Studio waits for `/me`** (found by walk (c)): it now goes through the shop switch (`switchShop`, "Switching…" until `/me` reports the new shop). Before, Home rendered on the Studio's `/me` answer and sent the user back to the Studio while the session already pointed at the shop (403s on the Studio's calls).
21. **A Creator Studio reads the notification centre** (`/notifications`, unread count, mark read): the four routes moved to their own router mounted for sellers and creators. They were seller-only, so the Studio's bell answered 403 and a creator never saw the B2 in-app approval notice. `/billing/entitlements` stays seller-only (the Studio's call to it is a known 403, outside this WP).
22. **`/billing/entitlements` serves a Creator Studio** (PR #119). The route has its own router, mounted for sellers and creators; the rest of `/billing` stays seller-only. A creator workspace gets only the entitlements a creator spends, `CREATOR_ENTITLEMENTS`: `team_member_limit`, `market_ai_monthly` (smart replies) and `hire_ai_monthly` (pitches, scripts). A shop's answer is unchanged.
23. **`POST /hire/events` uses the browsing gate** (PR #119): `network_viewer` = `seller_browse` / `creator_browse`. The lists it reports on (Explore, profiles, Opportunities) are open before approval, so their events are too. The global `creator_explore_enabled` kill switch still closes them; `hire_enabled` no longer does (`test_hire_signals` was updated). A creator viewer needs `market.view` (it was `market.manage`).
24. **Migration-approved creators lack their flag rows.** `a69001` set a creator APPROVED from an approved waitlist row without writing its own `hire_enabled` / `creator_explore_enabled` rows (by design, "flags unchanged"). So the creator's channel profile (`availability`) is not projected, and Explore and the Founding rail leave it out, although its profile opens by link. Approving again does nothing (the status is already APPROVED). In production this held only for the test creator "Site Release Waitlist Creator 1210"; on the operator's word it was declined and approved again (both audited), which wrote the rows. Any later case needs the same, or a small "re-apply approval" admin action.

## Tests run (targeted only)
- Backend (repo root, `-p no:cacheprovider`): `test_network_access.py` (new, 6), then `test_creator_explore`, `test_channel_profile`, `test_pilot_prep`, `test_site_account`, `test_tenant_kind`, `test_product_events`, `test_migrations`, `test_social_channels`, `test_v6_naming`, `test_site_public` (108 passed, 2 skipped after the spec updates), `test_market_supply`, `test_market_growth`, `test_hire_foundations`, `test_site_directory`, `test_tenant_isolation`, `test_admin`, `test_market_foundations` (184 passed after the spec updates). `ruff check` / `ruff format --check` / mypy on changed modules clean.
- Web: `tsc --noEmit` clean; eslint on changed files clean (one `<img>` warning, as elsewhere); `personas`, `seller-home`, `market`, `shell`, `app-shells`, `workspace-kind`, `signup`, `admin`, `parity`, `hire-profile` tests pass.
- After the B6 fixes (2026-12-12): backend `test_network_access`, `test_creator_explore`, `test_tenant_kind`, `test_onboarding`, `test_site_account`, `test_market_supply`, `test_notifications`, `test_analytics_api`, `test_supabase_auth`, `test_security`, `test_market_foundations` (256 passed, 1 skipped); ruff / format / mypy on the changed modules clean; web `tsc --noEmit` clean, eslint on the changed files clean, `personas`, `hire-profile`, `parity`, `signup`, `shell` tests (36) pass.
- Flutter: `flutter analyze --no-pub` clean; `dart format` clean; `market_shell_test` (36), plus `auth_test`, `analytics_screens_test`, `discovery_screens_test`, `hire_intel_test`, `market_deals_screens_test`, `market_money_screens_test` pass.

## B6 walks
Local stack (Postgres `ecomsbd_personas` at `a69001`, the API on this branch, `next build` + `next start` of apps/web, a loopback Supabase stand-in), Playwright Chromium, EN + BN at 1366×650 and 390×740. Every account is new for the run and marked `is_test`. Screenshots: `E:\ecomsbd\design-review\personas\` (62 PNGs + `walk-results.json`).

Final run 2026-12-12 ~19:00 UTC: **32/32 checks pass.**
- Setup: a new creator starts REQUESTED.
- (a) new seller: Network nav (Explore, Deals, Campaigns, Hires, Messages) before approval; Network Home "Request network access" card; the approved creator's channel card in Explore; the invite panel follows the approved-creator count (shown below six; this DB holds earlier walks' creators); rate-card packages for a signed-in shop; Save → shortlist; Hire reads "Request network access", then "Approval pending" after the request; support approves in `/admin/access-requests` (in-app notice sent; no email locally, no transport); Hire enabled with no restart.
- (b) new creator: the Studio at once (no waitlist screen); "Creator Studio" name and violet accent; approval banner while REQUESTED; checklist sees profile + rate card; not in Explore and no public page while REQUESTED; approved in the admin queue → in Explore, public page 200 without packages or availability, banner gone; the public creator page renders (locally the app's `/u/{handle}`: in production `/@handle` is the static site's shell over the same API).
- (c) both kinds: "Open a shop" from the Studio → seller shell; avatar menu switch to the Studio and back.
- (d) FULL shop: the Business navigation is exactly the 26 items it had; no Network | Business switch; shop accent.

Findings on the way (each fixed in this branch, Decisions 17–21): the niche filter was empty before approval; a first Save could 404; the commit-after-response race on shop and Studio creation, the setup form, the switch and the creator onboarding steps; "Open a shop" bounced back to the Studio; the Studio could not read its approval notice.

Known page errors left (not this WP's defects): `GET /opportunities` 403 `HIRE_DISABLED` while the global `hire_campaigns_enabled` kill switch is off (the Studio shows "No open opportunities"); `GET /billing/entitlements` 403 from the Studio shell (seller-only route, pre-existing); `POST /hire/events` 403 when a not-yet-approved shop opens a profile (the discovery event needs hire access; `explore_profile_viewed` is still recorded by the profile read).

Harness notes (local only, not product code): the API's `MARKET_IP_HASH_KEY` must be set or `/public/market/*` answers 503; a sign-in form filled before React hydrates is wiped (the walk refills until the button enables); the API-driven setup steps are paced 400 ms apart like a person.

## B7 release (2026-12-12, UTC)
Order per the brief; flags unchanged; no new production accounts (the smoke made none, so nothing to mark `is_test`).
- 20:23:46 Northflank CI paused (`disabledCI` true; CD stays on).
- #116 (`ac74ea3`, CI green after `test_hires` asked for the two network notices in `RECIPIENTS`) and #117 (`cb6d4e3`) merged → main `1ae9e62`.
- 20:26:02 pg_dump of the public schema: `E:\ecomsbd\.env.backup-pre-a69001\ecomsbd-prod-public-pre-a69001-20261212T202428Z.dump` (1.33 MB, 215 tables, `alembic_version` data present, sha256 `d28204ed762382b3…` in the `.sha256` file next to it; git-ignored).
- 20:26:28 build `short-hall-607` at `1ae9e62` → SUCCESS 20:27:02 → new API pod 20:27:37 → 20:27:48 `alembic upgrade a69001` (10.7 s, rc 0) → api 20:27:52 + worker 20:27:53 on `1ae9e62`. `/health/ready` samples: 200 × 19, 503 × 1 (the pod before the migration).
- Web, built and tested before the merge from the identical tree (`apps/web` tree `f2f22dd9`; full web suite 318/318, tsc clean): app `ecomsbd-web` `19af9126` live 20:32:56, site `ecomsbd-site` `b3036d7f` live 20:33:05 (`wrangler versions upload` + `versions deploy`; never `wrangler deploy`).
- 20:33:28 CI resumed (9 min after the merge; no extra build).
- Light smoke (one request each, 2 s apart): site 20/20 PASS (`light_smoke.py`); API ready 200, `/v1/network/access` and `/v1/market/categories` 401 without a session (routes live); app `/sign-in` 200; step 2.5: `app.ecomsbd.com/sell` → 301 `ecomsbd.com/sell`, `/u/test?x=1` → 301 `ecomsbd.com/@test?x=1`; www → 301 apex; `ecomsbd.com/bn` 200.
- Rollbacks (ask first): API/worker `personas_ops.py rollback <buildId of open-event-3999>` (65e49f3) after `alembic downgrade a68001`; app `npx wrangler versions deploy ff354162-f770-4e95-8273-710f9d38e7a5@100% --config wrangler.jsonc -y`; site `npx wrangler versions deploy a6274054-fadc-4f32-a6bf-b1e054669c0f@100% --config wrangler.site.jsonc -y` (from the web build folder). The old app version still lists apex and www in its own config, but `versions deploy` does not move custom domains.

## Network approval: sita fashion (2026-12-12, UTC; operator's word in chat 2026-12-13 BDT)
Script: scratchpad `686526750691/scratchpad/ops/sita_ops.py` (admin token, never printed). Snapshots: `E:\ecomsbd\design-review\personas\sita\flags-{before,after,final}.json`.
- sita fashion (`01a159ae…`, SELLER, owner = the operator, `is_test` false) had status NONE: it had never asked, so it was not in the queue. `POST /v1/admin/access-requests/{id}/approve` (reason "Operator approved in chat 2026-12-13") → APPROVED 20:46:19, `changed` true, in-app notice sent, email `NOT_CONFIGURED`; audit `admin.network_access_decided` (previous NONE).
- Flags (resolved, `GET /v1/admin/flags`), before → after: only sita's own `market_enabled`, `hire_enabled` and `creator_explore_enabled` went off → on. Global flags unchanged, `market_public_enabled` off before and after, and a control shop (Launch Test 2511) unchanged.
- As the shop (the operator's signed-in Chrome, app.ecomsbd.com), with nothing created:
  - Network Home shows "Open" where it asked for access.
  - Deals → "Create a deal" opens step 1 (product; sita has no products yet, the category list loads).
  - Hires and Messages open.
- Explore was empty. Two causes:
  - Test creators show to test shops only (Decision 6).
  - The only approved creator (a test one) had never finished onboarding.
- What the operator chose:
  1. Mark sita `is_test` for the check, then unmark (both audited, `admin.tenant_test_marked`).
  2. Finish the test creator's onboarding as that test user: handle `srtestcreator1210`, 3 niches, one declared YouTube link, Dhaka, terms, a bio saying it is a test, a published one-package rate card (৳1,000).
  3. Decline and approve it again (Decision 24).
- Result as sita fashion (marked test): Explore and the Founding rail list "Site Release Test Creator 1210". On its profile, Save, Invite to deal, Hire (package) and Message are enabled, and the Hire form opens (nothing sent). No hire, deal or shortlist was made.
- sita marked real again; the final flags equal "after". Screenshot: `design-review\personas\sita\explore-as-test-shop.jpg`.

## Follow-up release r119 (PR #119 + ledger PR #118; started 2026-12-12, finished 2026-12-13, UTC)
No migration; flags unchanged; no new production accounts.
- 2026-12-12 22:51:53 Northflank CI paused.
- 22:52:10 #119 (`a140774`) and #118 (`e156352`) merged → main `6c4062b`.
- The pg_dump then hung (no file written) and the PC restarted. Production stayed on `1ae9e62` with CI paused. Resumed on the operator's word in chat 2026-12-13 (12:10 BDT), from the dump; nothing repeated.
- 2026-12-13 06:15:02 pg_dump of the public schema: `E:\ecomsbd\.env.backup-pre-r119\ecomsbd-prod-public-pre-r119-20261213T061340Z.dump` (1.34 MB in 66 s, 215 tables, `alembic_version` data present, sha256 `4e899a44551272ea…` in the `.sha256` file next to it; git-ignored).
- 06:15:35 build `youthful-horse-240` at `6c4062b` → SUCCESS 06:16:16 → api 06:17:52 + worker 06:17:54 on `6c4062b` (new pods). `/health/ready` samples: 200 × 25.
- Light smoke 06:20 (`smoke_r119.py`, test accounts only, one request each): 9/9 PASS. The two 403s are gone: the test Studio's `/billing/entitlements` answers 200 with creator keys only, and a test shop with status NONE gets 200 from `/hire/events` on a creator profile; the shop's entitlements are unchanged.
- 06:20:16 CI resumed (2 min 22 s after the deploy).
- Rollback (ask first): `personas_ops.py rollback <buildId of short-hall-607>` (`1ae9e62`); no migration to undo. Web and site not touched.

## Session log (newest first, one line each)
- 2026-12-13 (BDT): follow-up release r119 finished after the PC restart: main `6c4062b` live (build `youthful-horse-240`), smoke 9/9, CI resumed.
- 2026-12-13 (BDT): "sita fashion" approved (audited; only its 3 flags changed); checked as the shop; follow-up PR #119 (Decisions 22–24).
- 2026-12-12: B7 release: main `1ae9e62`, `a69001`, app `19af9126`, site `b3036d7f`; smoke PASS; "sita fashion" waits for the operator.
- 2026-12-12: resumed after the PC restart; A2 report (zero 1102s → 2.5 ships); B6 walks 32/32 after five fixes (Decisions 17–21); targeted tests green.
- 2026-12-11: backend, web and Flutter slices committed; A1 confirmed; A2 not yet due.
