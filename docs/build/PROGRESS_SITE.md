# WP-S build ledger (public site + role-based onboarding)
Brief: operator message 2026-12-10 ("New project: ecomsbd public site + role-based onboarding") · Rules: V4 §1.6 · Started: 2026-12-10 · Branch: `site/s0` (from main `a396ac7`)

Operator rules for this project: no production credentials or production changes without asking in chat; never overwrite a file not created in this project without checking `git log`; per WP only its tests + lint/typecheck; once at the end web tests, Flutter analyze and CI on the PR; release only on the operator's go (public market and creator sign-up flags stay as they are). Checkpoint 2 (home page screenshots) waits for the operator's approval before anything else is built.

## Now
**WP "Static public site" (operator decision 2026-12-11: stay on the Cloudflare Workers Free plan; split the public site
from the app).** Branch `site/static` (from main 153c495). ecomsbd.com becomes static files on a new Worker
`ecomsbd-site`; app.ecomsbd.com stays on the Next Worker `ecomsbd-web`. Steps: 2.1 static pages, 2.2 the Worker, 2.3
preview on next.ecomsbd.com (full gate, fold, /go and order flows, Workers analytics), 2.4 cutover only on the
operator's go, 2.5 after 24 h stable a small PR removes the apex rewrites and public pages from the Next app; then
STEP 3 (app Worker CPU audit) and STEP 4 (daily read-only Cloudflare check). Details: "WP Static public site" below.
**State 2026-12-11 (UTC):** cutover done (ecomsbd.com on `ecomsbd-site` since 2026-12-10 21:32 UTC); STEP 3 live (web
52b99680), its 24 h CPU p99 due 2026-12-11 22:14 UTC. Operator decisions 2026-12-11 (see "Operator decisions
2026-12-11"): www on its own redirect Worker and every storefront on the static site (PR #114), STEP 4 with revised
alerts merged with the token (PR #113), then the 24 h report and, with zero 1102s, step 2.5. **Done 2026-12-11
06:33–06:40 UTC** (see "Results 2026-12-11"): #113 + #114 merged (main 65e49f3, api and worker on it), www on
`ecomsbd-www`, site a6274054, web ff354162, smokes pass. Next: the 24 h report after 22:14 UTC.

## Plan (pilot prep)
**Pilot prep + three site polishes, then release run 4 with the ledger PR #108.** Brief: operator message 2026-12-10 ("Next WP: pilot prep + 3 small site polishes"). Branch `pilot/prep` = main 5ffd21a + #108's ledger commit eb39a84 (so #108 and then this PR merge cleanly and the API restarts once).
Plan:
1. A1 early-access approval without restarts: `early_access_requests` gains `status` (PENDING / APPROVED / DECLINED), `channel_links`, `decided_at`, `decided_by` (migration `a68001`; the table is already protected by `a67001`'s RLS). Admin API `GET /v1/admin/early-access`, `POST /v1/admin/early-access/{id}/approve|decline` (permission `admin.pilot_manage`: SUPPORT, OPS, SUPERADMIN; audited `admin.early_access_decided`; approval email when the transport is configured). `creator_signup_open` reads the approval on every call, so an approved creator can start a Studio at once; `MARKET_CREATOR_SIGNUP_ALLOWLIST` stays as the fallback. Web page `app.ecomsbd.com/admin/early-access`; the waitlist form takes up to five channel links.
2. A2 test accounts: `tenants.is_test` (same migration, false for every row) + `PUT /v1/admin/tenants/{id}/test` (audited `admin.tenant_test_marked`). Left out: the admin product funnel, the hire funnel, network benchmarks, the reviews leaderboard and niche boards, the site's public counts, discovery training (Stage B rows and readiness). Nothing is deleted.
3. A3 pilot runbook (below).
4. B1 header over dark sections: solid white at 95% (no blur) while a `[data-dark]` section or the footer is under it; B2 FAQ: title column sticky from 1100 px (not under reduced motion: gate g holds nothing on screen), "Still have a question? Talk to support" under it; B3 hero below 700 px tall: top padding 24 → 16 px (`--s5` → `--s4`; the ≤ 720 px rule already took it from 32), H1 56 → 40 px; fold test gains 1366×600.
5. Tests, gate, CI on one PR; release run 4 (below).

Status: merged (#109, main 2a02399); API + worker live on `a68001`; web accf79d0 live since 2026-12-10 18:11 UTC (release run 4 finished with a light smoke, see "Finish"). Next: WP "Static public site" (operator brief 2026-12-11).

## Plan (home v2, WP-S2 "Two doors")
Brief: operator message 2026-12-10 (every design and copy decision final). Branch `site/s2` = main 32211ae + #106's ledger commit 4ccad93 (so #106 then `site/s2` merge cleanly).
Plan:
1. Design system in `components/site/site.module.css`: light only, ink #0B1220, orange accent, 1200/12-col grid (gutter 24/16), spacing 4…128, section 96/64, radii 16/24, two shadows, type 56/34 · 40/28 · 22/18 · 18/16, eyebrow 13 caps (EN); hero-weight preloads (fallback-metric faces tried and dropped, see Decisions).
2. Shared components (`components/site/`): Header (sticky 64→56, blur + ADR 0005 fallback), MobileMenu (full-height sheet), Door, HeroObject (CSS 3D, 7 s loop, offscreen pause), FlowScrub, PlacementStage, BentoCard, SplitToggle (CSS radios, no JS), LaptopFrame, FeeTable, FAQ, FinalDoors, Footer, StatusBadge (`data-feature`/`data-status`).
3. Home `/` + `/bn` in the brief's order (2.1–2.9); old "Three steps", hero card, Trust and live strips leave the home.
4. `/sell`, `/earn`, `/how-it-works`, `/fees` rebuilt from the same parts; `/deals`, `/@handle` (network Shell) get the site Header + Footer + tokens only.
5. `cta_click` gains `position` (hero | mobile_row | split | final | header): beacon + `POST /v1/public/site-events` allowlist (backend, no migration).
6. OG images EN + BN from the new hero (static JPEGs, as before).
7. Gate: Playwright `tests/e2e/site-gate.e2e.mjs` (a)–(g) + JS weight at 1366×650, 1440×900, 390×740, 360×640 × EN/BN × flags off/on; hero-fold test extended; screenshots + 10 s scroll video in `design-review/site-v2/`; self-review below.
8. Then web tests + tsc + lint, Flutter analyze, backend targeted tests, PR + CI, release (pilot-prep PR: none exists → skipped).

Status: done and live (release run 3, 2026-12-10 13:48 UTC); `/deals` and `/@handle` restyle beyond Header/Footer/tokens stays deferred.

## Plan (WP-S0)
**Sitemap (apex ecomsbd.com; every page also under `/bn`).** `/` home (existing rewrite → `/ecomsbd`, content replaced) · `/sell` new · `/earn` exists, upgraded · `/deals`, `/deals/:slug` exist, visual upgrade only · `/@handle` (+ `/media-kit`) exist, visual upgrade only · `/explore` new public creator directory · `/fees` new · `/how-it-works` new · legal pages unchanged (`/terms`, `/privacy-policy`, `/account-deletion`, `/ecomsbd-support`). The four V5/V6 legal drafts in `app/terms/*.md` stay unpublished. `sitemap.ts`, hreflang, OG images and JSON-LD cover all of them.
**Route names vs WORKSPACE_ROUTES** (`(app)` folders + `sign-in`, `reset-password`): `sell`, `fees`, `how-it-works`, `explore` are free (checked 2026-12-10 against the 32 `(app)` folders). A `SITE_PUBLIC_ROUTES` list joins `MARKET_PUBLIC_ROUTES` in the collision test (`tests/market.test.mjs`). New app-origin pages: `signup` (added to the explicit list next to `sign-in` so the apex redirects it) and Seller Home at `(app)/home`.
**Web structure.** New pages in a route group `app/(site)/`; shared server components in `components/site/` (header, footer, path cards, deal card, channel card, bid table, earnings and hire timelines, fee table, FAQ) and two small client islands (tabs, placement frame). Data contract `lib/site-config.ts`: server fetch of `GET /v1/public/site-config` (no-store; the page is edge-cached by `Cache-Control: public, s-maxage=60, stale-while-revalidate=300` from `next.config.ts`); API unreachable → everything off and fees hidden. Old home files (`app/ecomsbd/home.tsx`, `content.ts`, `home.module.css`, `store-links.*`, `mobile-menu.tsx`; created 2026-10-03/17, last changed 2026-11-25) are replaced, and `tests/site.test.mjs` moves to the new copy, keeping every honesty and canonical check.
**Components reused.** `lib/network.ts` (DealCard type, `money`, `perDelivered`, `toBangla`, `localPath`), `lib/channel.ts` (ChannelProfile), `lib/couriers.ts` (`LIVE_COURIERS`), the brand tokens in `globals.css`, `public/brand/*`. Fonts: Noto Sans Bengali + Reddit Sans, the two faces the Flutter app ships (`apps/mobile_flutter/assets/fonts`), self-hosted as WOFF2 subsets (no third-party font host). Workspace `components/market|hire/*` are client components tied to the session and API, so the site renders the same data shapes with its own server components instead.
**Bundle.** `SessionProvider` (Supabase JS) sits in the root layout and ships on every public page; it moves into the layouts that need it (`(app)`, `sign-in`, `reset-password`, `signup`, index) so the home stays ≤ 120 KB gzip JS.
**New backend pieces (after approval).**
1. `GET /v1/public/site-config` (no auth, 60 s in-process cache + `Cache-Control`): `market.public`, `market.creator_signup` OPEN|ALLOWLIST|CLOSED, `hire.{enabled,campaigns,direct,swarm,cpm,explore}`, `money.escrow_live` (settlement ESCROW + `market_escrow_enabled`), `disputes`, `verified_platforms` (`social_{youtube,meta→facebook/instagram,tiktok}_enabled`), `fees` (market seller bps per plan + promo, hire seller bps per plan, hire creator bps), `plans` (code, name, monthly price, key entitlements from `plan_catalog()`), `counts` (live deals, public creators; null below k = 5).
2. Public creator directory `GET /v1/public/market/creators` (published channel profiles only, behind `market_public_enabled`) for `/explore` and the home's "rising creators" strip.
3. Signup intent: `users.signup_intent` (SELLER|CREATOR) + `PUT /v1/me/signup-intent`; carried across the email OTP round trip in Supabase `user_metadata` and `?as=`.
4. `tenants.workspace_mode` NETWORK_SIMPLE|FULL (migration `a67001`, existing rows FULL), `PATCH` on the current shop (shop settings permission); navigation only, entitlements unchanged.
5. Creator waitlist: table `creator_waitlist` + `POST /v1/creators/waitlist` (signed-in, rate-limited).
6. Funnel events in `product_events`: landing_view, cta_click{role} (anonymous first-party beacon, no cookies, rate-limited), signup_started/completed{role}, creator_waitlist_joined, business_dashboard_enabled, first_deal, first_take, first_hire.

## Status
| WP | Status | Commit | Verified | Notes |
|---|---|---|---|---|
| WP-S0 | DONE | (this commit) | docs only | plan above |
| WP-S1 | AWAITING_APPROVAL | (this commit) | tsc + eslint (changed files); Playwright 390/1440 × BN/EN × flags off/on: no x-overflow, no console errors | home `/` + `/bn`; budgets below |
| WP-S1b | DONE | (this commit) | tsc + eslint (changed files); site-public + site + market tests; Playwright hero-fold check 1366×650 / 390×740 × BN/EN pass; screenshots no x-overflow, no console errors | operator's five changes: first glance (what/headline/subline/two role buttons), LIVE / EARLY_ACCESS / COMING_SOON, `/fees` + `/bn/fees`, ~30% less section padding (home 1440 EN: 7,884 → 6,754 px flags off, 9,875 → 8,731 on), couriers from config |
| WP-S2 | DONE | (this commit) | ruff + mypy (new modules); pytest test_site_public, test_site_directory (14), test_market_growth, test_product_events, test_market_deals | `GET /v1/public/site-config` (status map, couriers from their flags, fees from settings, plans from `plan_catalog()`, free-launch/billing, k ≥ 5 counts, 60 s cache); `GET /v1/public/market/creators`; `POST /v1/public/site-events` (text/plain beacon, no cookie, deduped per address hash/page/day, platform workspace); new event names + `SITE_FUNNEL_STEPS` |
| WP-S3 | DONE | (this commit) | tsc --noUnusedLocals, eslint (touched files); node tests site-public, market, terms, network, market-growth; build + screenshots 390/1440 BN/EN flags off/on (no x-overflow) | `/sell`, `/earn` (site page, `?ref` rides sign-up to the Studio), `/how-it-works`, `/explore` (GET filters, niche names from categories, verified marks); first-party beacon in `SiteShell` + `data-cta` on every role button; sitemap + hreflang + per-page metadata; `public/fonts/OFL.txt`. **Deferred:** `/deals` and `/@handle` restyle (data contracts untouched; still the V5 network look) |
| WP-S4 | DONE | (this commit) | ruff + mypy (touched); pytest test_site_account (8), test_auth_flow, test_tenant_kind, test_migrations, test_shop_switches, test_market_growth; tsc, eslint (touched); node tests signup, market, workspace-kind, shell | migration `a67001` (`users.signup_intent`, `users.last_tenant_id`, `tenants.workspace_mode` FULL for every existing row, `early_access_requests`); `PUT /v1/me/signup-intent` (+ `signup_completed`); `GET/POST /v1/early-access` (+ `early_access_requested`, `creator_waitlist_joined`); `PATCH /v1/workspace/mode` (+ `business_dashboard_enabled`, S5); `/me` gains `signup_intent`, `last_tenant_id`, per-tenant `workspace_mode`; a session opens the last workspace when the user's workspaces differ in kind (two shops still choose); web `/signup` → `/sign-in?mode=signup&as=`, role picker, role in Supabase `user_metadata`, creator start or waitlist in the first-run gate, Seller/Creator switch in the header |
| WP-S5 | DONE | (this commit) | tsc, eslint (touched); node tests seller-home, signup, shell, workspace-kind, market, courier-reconnect, network, notification-labels, ops, referral; pytest test_site_account | `/home` Seller Home (checklist courier / first deal / first creator; deal steps early access while the market is off, with Request access; creator results from contracts, statements and hires; Business card with one Turn on → `PATCH /v1/workspace/mode` FULL → `/dashboard?setup=business` three-step guided setup); `?access=<feature>` from the site recorded on arrival; NETWORK_SIMPLE nav (Home, Orders, Couriers, Money; Creators: overview, deals, and campaigns / explore / hires with hire on; Notifications, Team, Settings); `/dashboard` → `/home` in Network mode; header Network \| Business; trimmed shop form (name + type) for a site seller; plan upsell on Free only while plans are sold, from the API's own deal fees, never during a launch offer. Business card picture (release run, operator 2026-12-10: no screenshots, no mock API): the home page's own `DashboardPreview` under the "Preview · sample shop" label; the site's colour tokens are shared by `.site` and a new `.embed` wrapper |
| WP-S6 | DONE | (this commit) | flutter analyze --no-pub (touched); flutter test market_shell (30), main_shell, free_launch, connections_hub, menu_sign_out, analytics_screens, auth, auth_flows (149 in all) | `TenantSummary.mode` / `AccountProfile.workspaceMode` + `offersModeSwitch` + `signupIntent`; Network mode tabs Home · Orders · Creators (market on) · Money · More; More lists couriers, payouts, team, plan, settings and help only; the Turn on card (same copy as the web) on Home and at the top of More → `PATCH /v1/workspace/mode` FULL and a fresh `/me`; "Network view" in More for a FULL shop where the switch applies; `workspaceModeProvider` so screens without a signed-in controller never touch it |
| WP-S7 | DONE | (this commit) | ruff, mypy (touched); pytest test_hires (8) | `first_hire` for both workspaces when a hire is agreed (ACCEPTED, HIRED or JOINED on `hire.changed`), once per workspace; an offer never accepted is not counted. The brief's funnel maps to: landing_view, cta_click{role}, signup_started{role} (site beacon, S2/S4); signup_completed{role} (S4); creator_waitlist_joined (S4); business_dashboard_enabled (S5); first_deal = `first_listing`, first_take = the creator's `first_contract` (V5 M6.2, unchanged); first_hire (this WP) |
| WP-S8 | DONE | 84047ac, d2a93c8 | web `npm test` 285/285, tsc, eslint (touched); pytest test_site_public, test_site_account, test_market_supply (53); CI below | PR #103; rebased on #94; Business card preview; site-config reads the allowlist directly (+ ALLOWLIST test) |
| Release | ROLLED_BACK | main b7dc0e1 | see "Release run" | operator's go 2026-12-10; one post-deploy check failed |
| Fix: Turn on | DONE | 7c7f8d8 | tsc, eslint (touched), `npm test` 287/287 (+2: `shownShop`, order in `change()`) | `ShopProvider` shows a mode the API confirmed at once until `/me` answers again (`shownShop` in `lib/me.ts`); `change()` notes it before navigating. Phone unaffected (it awaits a fresh `/me` before changing state) |
| Release 2 | DONE | main 32211ae | every post-deploy check (see "Release run 2") | live 2026-12-10 10:44 UTC |
| Release 3 (home v2) | DONE | main 5ffd21a | every post-deploy check (see "Release run 3") | live 2026-12-10 13:48 UTC; web 025b62c4 |
| Home v2 "Two doors" | LIVE | 7a5141b (main 5ffd21a) | gate `site-gate.e2e.mjs` 63/63 and `hero-fold.e2e.mjs` 8/8, flags off and on; web `npm test` 291/291, tsc, eslint (touched); pytest test_site_public (14), ruff, mypy; `flutter analyze --no-pub` clean | design system + 14 shared components; home, /sell, /earn, /how-it-works, /fees rebuilt; /deals and /@handle in the site Header/Footer; `cta_click.position`; OG EN/BN v2. See "Home v2 gate" |
| Pilot prep | DONE | (this PR) | pytest test_pilot_prep (8) + test_admin, test_migrations, test_site_account, test_site_public, test_product_events, test_network, test_risk_network_v37, test_creator_growth, test_hire_signals, test_discovery_api, test_market_trust, test_tenant_kind (196 passed, 2 skipped); ruff, ruff format, mypy (touched); web `npm test` 295/295, tsc, eslint; gate `site-gate.e2e.mjs` 63/63 and `hero-fold.e2e.mjs` 10/10, flags off and on; admin page walked against a local stand-in API | migration `a68001`; A1 approvals, A2 `is_test`, A3 runbook; B1–B3 site polish. See "Now" and "Pilot runbook" |
| Release 4 (pilot prep) | DONE | main 2a02399, web accf79d0 | see "Release run 4" ("Finish") | stopped at the prod gate (1102, web rolled back), finished 2026-12-10 18:11 UTC with a light smoke on the operator's decision; CI back on 18:19 UTC |
| STEP 3 app shells | LIVE | main 466102f (#112), web 52b99680 | see "STEP 3" (release + before → after) | ten detail pages static (cache HIT), `/signup` a config redirect; 24 h p99 measurement due 2026-12-11 22:14 UTC |
| STEP 4 Workers check | LIVE | main 65e49f3 (#113) | pytest test_workers_budget (10), test_config, test_production_config_check (100 in all); ruff, ruff format, mypy; one read-only run with the operator's token | daily read-only analytics job; alerts revised 2026-12-11 (1102 per Worker = primary, requests > 70k, CPU p99 information only); both keys in the secret group 2026-12-11; first run 2026-12-12 03:25 UTC |
| www Worker | LIVE | main 65e49f3 (#114), `ecomsbd-www` 4975d546 | web `npm test` 313/313 (+4 `www-storefront.test.mjs`), tsc, eslint (touched) | `ecomsbd-www`: 301 to the apex for every www request; `wrangler.jsonc` drops www; rollback `scripts/cf-domain.mjs` |
| Storefronts → static site | LIVE | main 65e49f3 (#114), site a6274054, web ff354162 | same as above + local parity check (see "Operator decisions 2026-12-11") | app `/u/{handle}` 301 → `ecomsbd.com/@{handle}` (config redirect); static shell shows the V6 channel page (`ChannelBody`) |
| Static public site | LIVE | main 0484425 (#111), `ecomsbd-site` 3a139418 | see "Cutover done" | ecomsbd.com on `ecomsbd-site` since 2026-12-10 21:32 UTC; gate 63/63, fold 10/10, 0 Worker invocations for page views; www finding open |

### WP-S1 measurements (local `next start`, mock API; 2026-12-10)
- LCP, Playwright slow-4G + 4x CPU, 390 px: EN 1.35 s, BN 2.15 s (flags off) / 2.11 s (on). CLS 0 in all three. LCP element: the hero paragraph.
- Home JS 138.5 KB gzip vs the 120 KB budget. The framework floor is ~128 KB (Next 16 + React 19 App Router runtime): `/ecomsbd-support`, which ships no client code of its own, already loads 135 KB. Site code is ~10 KB. Meeting 120 KB needs a non-React static page; operator decision.
- Fonts: EN 49 KB (Reddit Sans subsets), BN 129 KB (Noto Sans Bengali 400/700 subsets + Reddit Sans for Latin). Self-hosted, immutable cache.
- First paint was layout-bound, not network- or JS-bound: with JS off, layout took 5.6 s at 4x CPU on BN. Fixes: (1) dropped the size-adjusted `local()` fallback faces (~3 s of layout on their own; CLS stays 0 without them); (2) `content-visibility: auto` on below-the-fold sections. BN LCP went from 6.2–8.0 s to ~2.1 s.

## Release run (step 4)
Operator's go 2026-12-10, with six decisions: (1) Business card: no screenshots; reuse the home page's dashboard preview; don't
restart the mock API. (2) Merge #94 first, then #103; rebase #103 if needed; CI green on what is merged; CI results in this
ledger in the release commit. (3) `npm ci` in `apps/web` and next 16.4.6 locally; the deploy installs from `package-lock.json`.
(4) Order: pause auto-build → merge → pg_dump → build → migrate to `a67001` right after the build → API/worker → web.
(5) Post-deploy checks on production, read-only except the test accounts; email codes from the operator in chat; no admin API,
no service-role key. (6) Auto-build back on only after every check passes; on any failure stop, roll back (below), report.
Flags stay as they are.
Allowlist (asked in chat, operator chose "set, check, remove"): production had no `MARKET_CREATOR_SIGNUP_ALLOWLIST`. For the
allowlisted-creator check, only the new `+site1210creator` test user's id is added (secret group 106 → 107), the API restarted,
the Studio checked, then the key removed and the API restarted (back to 106; site-config CLOSED again).

**CI (GitHub Actions, all six checks):**
- #94 9006e44 (rebased on main a396ac7), run 48496606250: Backend (SQLite + PostgreSQL, 1 h 7 min), Flutter, Backend image, Secret scan, Backup restore drill, Chrome extension: all success.
- #103 d2a93c8 (`site/s0` rebased on 9006e44 + 84047ac Business card + d2a93c8 allowlist read), run 48499615892: Backend (1 h 6 min), Flutter, Backend image, Secret scan, Backup restore drill, Chrome extension: all success.
- Before the rebase #103 was green on 5a8a9b5 (run 48486150108).
- This ledger commit is docs-only and `[skip ci]`: the code merged is the tree CI ran on (checked at merge).

**Local checks before pushing:** #94 after the rebase (one conflict, `GET /v1/me`: kept V6 `hire_available` and the allowlist
line): ruff; pytest test_market_supply, test_market_foundations, test_hires (71 passed). #103: pytest test_site_public,
test_site_account, test_market_supply (53 passed); web tsc, eslint (touched), `npm test` 285/285; OpenNext build at d2a93c8 OK.

**Rollback (in this order; then stop and report):**
1. API + worker: deploy the existing build `open-jeans-7883` (a396ac7, V6) to ecomsbd-api and ecomsbd-worker, and at once run
   `alembic -x database-only=true downgrade a66001` (drops `users.signup_intent`, `users.last_tenant_id`,
   `tenants.workspace_mode`, `early_access_requests`). `/health/ready` needs the exact head, so the two go together.
2. Web: `wrangler rollback 5f0d1c43-90fe-4699-8390-2340709b818d` (V6 version live before this release).
3. Allowlist: remove `MARKET_CREATOR_SIGNUP_ALLOWLIST` if present; restart ecomsbd-api.
4. Northflank CI stays paused; `main` is reverted by a PR (the #103 merge, then the #94 merge) before CI is resumed.
5. Data: the pre-migration dump in `.env.backup-pre-a67001/` (git-ignored) only if rows were damaged.

**What happened (2026-12-10, UTC):**
- 09:01:37 preflight (read only): a396ac7 / `a66001`, 63 workspaces (61 shops, 1 Studio, 1 platform), 26 flag rows, 34 MB.
- 09:01:47 Northflank CI paused. #94 merged (b673fd2, tree = 9006e44); #103 merged (main b7dc0e1, tree = 7151e9e; differs
  from the CI'd d2a93c8 only in this ledger).
- 09:03:38 pg_dump → `.env.backup-pre-a67001/ecomsbd-prod-public-pre-a67001-20261210T090338Z.dump` (1,282,810 bytes, 60 s,
  sha256 b6473b0ef11db1b9…, `pg_restore --list` 214 tables).
- 09:05:02 build `different-flame-3980` (b7dc0e1) → SUCCESS 09:05:42 → `alembic upgrade a67001` 09:05:59 (16.9 s). CD rolled
  api + worker. `/health/ready` 503 09:05:59–09:06:44 (~49 s: the migration finished before the new pod was ready), 200 from
  09:06:48.
- Web: `npm ci` build at b7dc0e1 (next 16.4.6) → version 0f9b0757-9e68-4f69-b75c-5854c3c626f6.
- Checks that passed: `/`, `/bn`, `/fees`, `/sell`, `/earn`, `/how-it-works` 200; hero fold 1366×650 and 390×740, EN and BN
  (4/4); site-config: every built feature EARLY_ACCESS, escrow and Facebook/Instagram/TikTok COMING_SOON, market public false,
  creator sign-up CLOSED; 26 flag rows byte-identical to preflight; existing test shop → `/dashboard`, FULL, full navigation
  (27 links); all 63 workspaces from before the release FULL; seller sign-up (`/signup?as=seller`, emailed code) → short shop
  form (2 fields) → `/home`, NETWORK_SIMPLE navigation, Business card with the dashboard preview, Network | Business shown.
- **Failed: "Turn on".** The PATCH sets FULL, but the browser ends on `/home` and the guided setup never shows. Trace:
  PATCH `/v1/workspace/mode` 200 at +15.6 s, navigation `/dashboard?setup=business` +15.6 s, `/home` +15.7 s, `GET /v1/me` 200
  at +18.8 s; the server then reads FULL. Cause: `useWorkspaceMode().change()` (`components/WorkspaceMode.tsx`) calls
  `reload()` without waiting and pushes at once; `/dashboard` still sees the cached NETWORK_SIMPLE mode and replaces to
  `/home`. The same lag shows the business navigation on `/home` for ~3 s after "Network" (GET `/v1/me` takes ~3 s from here).
- Not run (stopped at the failure): allowlisted creator → Studio, non-allowlisted creator → waitlist, Seller | Creator
  switch. `MARKET_CREATOR_SIGNUP_ALLOWLIST` was never set (secret group still 106 vars).

**Rollback (operator rule: any failed check → stop, roll back, report):**
- 09:19:02 build `open-jeans-7883` (a396ac7) deployed to api and worker; 09:19:12 `alembic downgrade a66001` (7.5 s).
  `/health/ready` 503 09:19:14–09:20:04, 200 from 09:20:08 on `a66001`.
- Web: `wrangler rollback` → 5f0d1c43-90fe-4699-8390-2340709b818d (100%).
- After: api + worker deployedSHA a396ac7, alembic `a66001`, flag rows identical to preflight, `GET /v1/public/site-config`
  404 (V6 has none), test shop `/v1/me` 200, site pages 200.
- Northflank: CI paused on ecomsbd-api; deploying a build by id also set CD off on api and worker and pinned their source to
  a396ac7 (it was `main` latest). Turning auto-build back on = source back to `main` latest, CD and CI on, after the fix.
- Left in production: shop "Site Release Test 1210" (a plain shop again) owned by a throwaway-inbox test user (mail.tm, the
  operator's instruction for the codes), and three unconfirmed `+site1210…` sign-ups. Logins: git-ignored
  `.env.site-release.local`. Screenshots: `design-review/site-release/`.
- Fix to make before the next release: wait for the `/me` reload before navigating in `change()` (or let `/dashboard` hold its
  redirect while a mode change is in flight), plus a web test for the order. Done in 7c7f8d8 (operator: fix forward, then
  release again; #104 closed unmerged).

## Release run 2
Operator 2026-12-10: "fix forward, then release again". The six decisions of run 1 stand (order, checks on production with
test accounts only, auto-build back on only after every check passes, roll back on any failure; flags unchanged; allowlist
"set, check, remove"). Email codes: the operator said to create the test inboxes myself (mail.tm throwaway inboxes).

**CI:** #105 8174a72 (on main b7dc0e1), run 48517324767: Backend (SQLite + PostgreSQL), Flutter, Backend image, Secret scan, Backup restore drill, Chrome extension: all success. The ledger-only release commit (this one) is `[skip ci]`.

**Order (Northflank CD is off and pinned to a396ac7 since the rollback):** CI stays paused → merge #105 → pg_dump (`a66001`) →
build main → on SUCCESS point ecomsbd-api back at `main` latest (deploys the build; CD back on) → once the new API pod runs
(unready), `alembic upgrade a67001` → ecomsbd-worker back at `main` latest → web (`npm ci` folder) → every check of run 1,
then the creator, allowlist and Seller | Creator checks that run 1 never reached → Northflank CI resumed.
**Rollback:** as in run 1 (build `open-jeans-7883` + `alembic downgrade a66001`, `wrangler rollback 5f0d1c43…`, allowlist
removed + API restart, CI stays paused).

**Run 2 (2026-12-10, UTC):**
- 10:40:25 preflight (read only): a396ac7 / `a66001`, 26 flag rows (= run 1 preflight), allowlist absent, CI paused.
- #105 merged (main 32211ae, tree = 0a56801; differs from the CI'd 8174a72 only in this ledger).
- 10:40:53 pg_dump → `.env.backup-pre-a67001/ecomsbd-prod-public-pre-a67001-20261210T104053Z.dump` (1,284,441 bytes, 79 s,
  sha256 ddf3b536c7ac6387…, 214 tables).
- 10:42:33 build `beneficial-hope-8386` (32211ae) → SUCCESS 10:43:38. 10:43:49 ecomsbd-api back on `main` latest (the deploy
  body needs `id: ecomsbd-api` with `branch`; the first call without it was refused, nothing changed); new API pod running
  10:44:36; `alembic upgrade a67001` 10:44:50 (14.2 s); 10:44:51 ecomsbd-worker back on `main` latest. `/health/ready` 503
  10:44:51–10:45:03 (~12 s; run 1 had ~49 s), then 200 on `a67001`.
- Web: `npm ci` folder (next 16.4.6 = lock) → version 1cfb6df6-3ba4-4eed-82d6-27dfe47825b9 (rollback 5f0d1c43).
- Checks, all PASS: `/`, `/bn`, `/fees`, `/sell`, `/earn`, `/how-it-works` 200; hero fold 4/4 (1366×650, 390×740, EN, BN);
  site-config: built features EARLY_ACCESS, escrow + Facebook/Instagram/TikTok COMING_SOON, market public false, creator
  sign-up CLOSED; 26 flag rows byte-identical; all 64 workspaces from before the release FULL; existing test shop →
  `/dashboard`, FULL, full navigation (27 links); new seller (`/signup?as=seller`, emailed code) → short form (2 fields) →
  `/home` NETWORK_SIMPLE, Business card with the dashboard preview → **Turn on → `/dashboard?setup=business`, full
  navigation, guided setup** → Network → `/home` → header Business → `/dashboard` → header Network → `/home`; creator and
  non-allowlisted creator → waitlist screen (the second joined the waitlist); allowlist set (`+creator` test user only, 106 →
  107, API restart) → `/me` `market_creator_signup` true for that user only, site-config ALLOWLIST → Studio start → Studio
  created; that user opened a shop (`POST /v1/tenants` + onboarding COMPLETE, its own token) → Seller | Creator: Seller →
  `/dashboard`, Creator → `/studio`; allowlist removed (107 → 106, API restart) → site-config CLOSED, the Studio stays.
- Readiness after 10:45:05: 175 × 200, one 10 s client timeout from this machine (10:49:56), no 503 during either restart.
- 10:58:24 Northflank CI resumed: ecomsbd-api CI and CD on, api and worker on `main` latest (32211ae).
- Test accounts left (logins in git-ignored `.env.site-release.local`, mail.tm inboxes): run-2 seller "Site Release Test 1210"
  (NETWORK_SIMPLE), run-1 seller's shop of the same name (FULL), creator with Studio + "Site Release Creator Shop 1210",
  waitlisted creator, three unconfirmed `+site1210…` sign-ups. Screenshots: `design-review/site-release/` (run 1 in `run1/`).

## Release run 3 (home v2, 2026-12-10, UTC)
Operator's WP: release when the gate passes; pilot-prep PR if one exists; auto-build paused for the merges; one API/worker
build; web with `npm ci`; checks (a)–(g) on ecomsbd.com, public pages, existing seller FULL, site-config honest, flags
unchanged; auto-build back on; on failure roll back web to 1cfb6df6 and the API to `beneficial-hope-8386`.
- **CI:** PR #107 at 7a5141b, run 48549696573: Backend, Flutter, Backend image, Secret scan, Backup restore drill, Chrome
  extension: all success.
- Pilot-prep PR (early-access approval + `is_test`): none exists → skipped.
- 13:41:53 preflight: api + worker on 32211ae (build `beneficial-hope-8386`), CI/CD on; site-config snapshot taken.
- 13:42:04 Northflank CI paused. 13:42:17 #106 merged (933bf21), 13:42:22 #107 merged (main 5ffd21a; tree = 7a5141b's,
  `8886f4ab`). No migration → no pg_dump.
- 13:42:54 build `flat-company-860` (5ffd21a) → SUCCESS 13:43:50 → CD rolled api (13:44:31) and worker (13:44:32), one
  restart each; `/health/ready` 23 × 200 during and after, no 503.
- Web: `npm ci` folder (next 16.4.6, react 19.3.0, OpenNext 1.20.18, wrangler 4.166.0 = lock) → version
  `025b62c4-523b-4d09-a871-812bd9e23825` (rollback `1cfb6df6-3ba4-4eed-82d6-27dfe47825b9`); new HTML at the edge 13:48:05.
- Checks on production, all PASS: 20 public URLs 200 (`/`, `/bn`, /sell, /earn, /how-it-works, /fees, /explore in both
  languages, terms, privacy, account deletion, support, sitemap, robots, both OG cards); `site-gate.e2e.mjs` 63/63 and
  `hero-fold.e2e.mjs` 8/8 against ecomsbd.com (badges = live site-config: built features EARLY_ACCESS, escrow and
  Facebook/Instagram/TikTok views COMING_SOON, market closed); site-config byte-identical before and after (flags unchanged;
  checked through the public endpoint, no database read); existing test seller → `/dashboard`, full navigation (27 links),
  no page errors.
- 13:57:12 Northflank CI resumed: ecomsbd-api CI and CD on, api and worker on `main` latest (5ffd21a).
- Screenshots of the live checks: `design-review/site-v2/release/`.

## Pilot runbook (10 sellers, 50 creators)
Follows the V5 pilot plan, stage 2 (`docs/build/PROGRESS_V5.md`, "Pilot plan (WP-M7.3)"); every flag is the operator's
(`docs/runbooks/MARKET_KILL_SWITCHES.md`). Creator sign-up stays CLOSED: creators come in through the waitlist and support's
approval, one by one. `market_public_enabled` stays off until stage 3 (attribution runs on promo codes and seller tags).

**Before the first invite (operator):** this release live; the stage-1 walk on the test shop and test creator (one deal end to
end with a promo code); `market_disputes_enabled` on (DIRECT statements need "Not received"); a SUPPORT admin token for whoever
approves (`python -m app.admin.issue_token --label <name> --role SUPPORT` in the API container's shell; the shared
`ADMIN_API_TOKENS` bootstrap works too but is not for daily use); release test accounts
marked (list below).

**Links to send** (Bangla first; the English page is one tap away in the header):
- 10 sellers: `https://ecomsbd.com/bn/sell` (English `https://ecomsbd.com/sell`). Straight to sign-up:
  `https://app.ecomsbd.com/signup?as=seller&next=%2Fhome`.
- 50 creators: `https://ecomsbd.com/bn/earn` (English `https://ecomsbd.com/earn`). Straight to sign-up:
  `https://app.ecomsbd.com/signup?as=creator&next=%2Fstudio`.
- Send each link personally (WhatsApp / phone), with one line: "sign up with your email; you get a 6-digit code".

**What each sees first:**
- Seller: the site's seller page → "Start free as a seller" → email + 6-digit code → a two-field shop form (name, type) →
  Seller Home (`/home`, Network view): a checklist (connect a courier, first deal, first creator) and the Business card.
  Until the operator turns `market_enabled` on for that shop, the deal steps say Early access with "Request access"
  (the request shows on the admin Early access page with Requests = Every feature; it is opened by the flag, not by Approve).
  With `market_enabled` on: Creators → New deal.
- Creator: the site's creator page → "Request early access" → email + 6-digit code → the creator start screen: name, up to
  five channel links, "Join the waitlist" → "You're on the list". After support approves: on their next visit (or reload) the
  same screen says "Your request was approved. Create your Studio below." → Create Studio → `/studio`. No restart, no flag.
  An approval email ("You're in: create your ecomsbd creator Studio", EN + BN) goes out only where the email transport is
  configured; the page's answer line says whether it went.

**Approval steps (support, once a day, after the daily check):**
1. Open `https://app.ecomsbd.com/admin/early-access`, paste the admin token (kept in the tab's memory only; a reload signs out).
2. Status = Pending, Requests = Creator waitlist (the defaults). Each row: name, email, channel links, date asked.
3. Open the links. Approve when the channel is real and active and its audience fits at least one pilot seller's products;
   otherwise Decline. Decline can be undone with Approve later (and the other way round), each one audited.
4. Read the answer line: "email sent", or "no email sent (…)" → tell the creator by WhatsApp / phone that their Studio is open.
5. Keep the count: Status = Approved shows everyone let in; stop at 50 for the pilot.
6. A test account: type the reason in "Reason for test marks", then "Mark as test" on its workspace (or
   `PUT /v1/admin/tenants/{id}/test` `{"is_test": true, "reason": "..."}`).

**Daily check (10:00 BDT, admin token, read only):**
- Orders: `GET /v1/admin/tenants?q=<shop>` per pilot shop (`order_count`, plan, status); the product funnel
  `GET /v1/admin/ops/funnel?from=<d>&to=<d>` (shops) and `&kind=CREATOR` (Studios); test workspaces are left out.
- Attributions: `GET /v1/admin/market/integrity` (held commissions, highest score first); clear or void each
  (`POST /v1/admin/market/commissions/{id}/integrity`); revoke a wrong attribution with
  `POST /v1/admin/market/attributions/{id}/revoke`.
- Commissions: `GET /v1/admin/market/statements` (overdue first), `GET /v1/admin/market/disputes`,
  `POST /v1/admin/market/ledger/invariants` (must report no failure).
- Errors: `GET /v1/admin/ops/counts` (failure queues), outbox `market.*` dead letters, Northflank api / worker logs (5xx,
  tracebacks), `https://api.ecomsbd.com/health/ready` 200, Sentry on market routes, DB size (`market_db_size_guard`).
- Waitlist: pending creator requests (the approval steps above).
- Note the numbers in a dated line in this ledger's pilot log (sellers live, deals, contracts, attributed / delivered /
  voided commissions, statements paid / overdue, errors).

**Stop rules** (switch off the narrowest thing, then investigate; the V5 plan's nine rules apply as written):
1. Ledger invariant failure or a commission that is not `compute()`'s → `market_enabled` off for the sellers involved.
2. A customer's name, phone or address visible to a creator or on a public page → `market_public_enabled` off at once
   (privacy incident).
3. A seller > 14 days overdue, or > 20% of statements overdue for two weeks → that seller's `market_enabled` off.
4. > 10% of a week's attributed orders on an integrity hold → stop approving creators; review the holds.
5. > 5% of a week's commissions disputed → pause new contracts for the sellers involved.
6. One seller's attributed orders delivered < 50% after ≥ 20 orders → pause that seller (fake orders suspected).
7. `market.order_outcome` dead letters for over an hour → fix and replay (no flag: money must settle).
8. A creator who was never approved (and is not on the allowlist) opens a Studio, or a waitlisted person's email shows
   anywhere outside the admin page → stop approving, check `creator_signup_open` and the sign-up flag; privacy incident for the
   second.
9. Approvals that do not open the Studio for two creators in a day → stop inviting creators; fall back to the allowlist
   (`MARKET_CREATOR_SIGNUP_ALLOWLIST`, needs a restart) while it is fixed.

**Release test accounts to mark `is_test`** (from these ledgers; logins in git-ignored `backend/.env` and
`.env.site-release.local`; marked in release run 4):
- "Launch Test 2511" (`01a20eed-48b1-…`, V4 launch runs 12–18, `PROGRESS.md`).
- "Site Release Test 1210", run-1 seller's shop (FULL) and run-2 seller's shop (NETWORK_SIMPLE).
- The site creator's Studio and their "Site Release Creator Shop 1210" (release run 2).
- The waitlisted site creator's Studio, made in release run 4's approval check.
- "V5 Pilot Test Creator" (`01a24cdd-…`), the V5 release run 2 test creator of 2026-12-07 (a plus-alias of the test shop's
  inbox; login in git-ignored `.env.v5-creator.local`). The V5 ledger never recorded it; it is the one Studio that existed
  before the site release.
- Not marked: the three unconfirmed `+site1210…` sign-ups (no workspace); the platform workspace (it holds the site's
  anonymous events, not a test account); any workspace not named here. Ids come from each test user's own `/v1/me`.

## Release run 4 (pilot prep, with #108)
Operator's WP 2026-12-10: CI green on one PR; release in the documented order with #108 so the API restarts once: pause
auto-build → merge #108, then this PR → pg_dump → build → migrate `a68001` → API/worker → web. Checks on production: site gate
(+ fold with 1366×600); the existing seller lands on `/dashboard` FULL; the admin Early access page shows the waitlisted test
creator → approve → Studio opens without a restart → mark it `is_test`; the other ledger test accounts marked; flags unchanged
(site-config byte-identical); auto-build back on. Admin API use (token from the git-ignored env) is limited to those steps.
**Rollback (then stop and report):** api + worker to build `flat-company-860` (5ffd21a) and at once
`alembic -x database-only=true downgrade a67001` (drops `tenants.is_test` and the four early-access columns); web
`wrangler rollback 025b62c4-523b-4d09-a871-812bd9e23825`; Northflank CI stays paused; `main` reverted by a PR; the dump in
`.env.backup-pre-a68001/` only if rows were damaged.

**CI:** #109 at 3f23ddb, run 48586131112: Backend (SQLite + PostgreSQL), Flutter, Backend image, Secret scan, Backup
restore drill, Chrome extension: all success. The first run (48575353106, b6d36fe) failed one test,
`test_product_events::test_flag_off_records_nothing`: the pilot tests' autouse fixture left a committed global
`product_events_enabled` row; 0017b45 removes it after each test. Before pushing the fix, the touched suites (112) and the
migration chain (head → a67001 → head → base) also passed on a local PostgreSQL 16.

**What happened (2026-12-10, UTC):**
- 17:02:09 preflight: api + worker 5ffd21a (`flat-company-860`), CI/CD on, alembic `a67001`, site-config sha256
  `aed45732…` (= release run 3's), admin token answers (bootstrap, SUPERADMIN).
- 17:02:27 Northflank CI paused. 17:02:38 #108 merged; 17:02:44 #109 merged → main 2a02399 (tree `0516550` = 3f23ddb's).
- 17:02:51 pg_dump → `.env.backup-pre-a68001/ecomsbd-prod-public-pre-a68001-20261210T170251Z.dump` (1,295,179 bytes, 87 s,
  sha256 d5d81ad68d241408…, `pg_restore --list` 215 tables).
- 17:04:41 build `poised-tin-6576` (2a02399) → SUCCESS 17:05:21 → CD rolled api; new API pod running 17:06:02;
  `alembic upgrade a68001` 17:06:03–17:06:11 (8.2 s); api and worker on 2a02399, one restart each (17:06:14).
  `/health/ready`: 2 × 503 (17:06:13, 17:06:17), then 200.
- Web: `npm ci` folder (next 16.4.6, react 19.3.0, OpenNext 1.20.18, wrangler 4.166.0 = lock) → version
  `accf79d0-faad-496f-a590-fe7f1b938629` 17:09:48; new HTML at the edge 17:10:05; `app.ecomsbd.com/admin/early-access` 200
  with `no-store`, `noindex, nofollow`, `no-referrer`; 18 public URLs 200.
- **Failed: site gate on ecomsbd.com** (17:10–17:17): 44/63 passed (every (a)–(f) check, four sizes, EN and BN), then the
  last 19 tests (reduced motion, Save-Data) got HTTP 503 = Cloudflare **error 1102 "Worker exceeded resource limits"** on
  every ecomsbd.com page, and the fold run after it 0/10 for the same reason. `app.ecomsbd.com` and the API kept answering
  200 throughout.
- 17:21:20 `wrangler rollback` → `025b62c4-523b-4d09-a871-812bd9e23825`; every site page 200 from 17:21:31. The public site
  pages answered 1102 for about five minutes (≈ 17:16–17:21).
- Stopped there (operator rule: stop, roll back, report). The API and worker were **not** rolled back: they were healthy, the
  migration is additive and the old web works with them; rolling back means `alembic downgrade a67001` (drops the new
  columns), which the spec says to ask about first.

**Diagnosis (local, no production change):** the same two OpenNext builds under `wrangler dev` (workerd), with the
`ecomsbd.com` host: render time equal (~0.31 s, mostly the site-config fetch), workerd CPU per site render equal (old
39–40 ms, new 37 ms; 100 renders × 2 rounds each), memory growth equal (500 requests each). The Worker is on the Free plan
(`wrangler.jsonc`: "Free plan on purpose"), which allows 10 ms CPU per request; Cloudflare tolerates bursts above it and
answers 1102 once a Worker stays above it under load. The gate (63 browser tests over every page, four sizes, two
languages) is such a load; release run 3's identical gate passed on the same plan, so the margin was already thin.
Most likely cause: the Free plan's CPU limit under sustained load, not this release's code (which costs the same per
render). Not proven: the Worker's invocation logs (Cloudflare observability, per-request CPU and outcome) were not read.
Real traffic is far below the gate's, but a crawler burst or a busy hour could trigger the same answer on the live version.

**State after the run:** api + worker 2a02399 / `a68001` (ready 10/10); web 025b62c4 (no admin page, no channel links, no
header/FAQ/hero polish yet); site-config byte-identical (`aed45732…`); existing test seller → `/dashboard`, FULL (27
links); Northflank CI **paused**; no approval, no `is_test` mark, no other admin call. Not run: the admin Early access
check, approval → Studio, the test marks, CI resume.

**Finish (operator decision 2026-12-11: stay on the Workers Free plan; split the public site from the app, WP "Static
public site"; today finish release 4 with a light smoke instead of the burst gate).** UTC, 2026-12-10:
- 18:09:26 preflight: api + worker 2a02399 / `a68001`, CI paused, `/health/ready` 200, site-config sha256 `aed45732…`.
- 18:11:27 `wrangler versions deploy accf79d0-faad-496f-a590-fe7f1b938629@100%`; new HTML at the edge 18:11:32.
- 18:11:33–18:12:16 light smoke (each public URL once, 2 s apart): 20/20 200, no 1102 (`/`, `/bn`, /sell, /earn,
  /how-it-works, /fees, /explore in both languages, terms, privacy, account deletion, support, sitemap, robots, both OG
  cards); site pages 360–490 ms, static pages 70–110 ms.
- Existing test seller → `/dashboard`, FULL (27 links), no page errors.
- `app.ecomsbd.com/admin/early-access` 200 (`no-store`, `noindex, nofollow`) lists the waitlisted test creator (Pending,
  Approve offered). 18:13:18 Approve → "approved: they can create a Studio now (in the app), no email sent (email transport
  not configured)". The creator signs in: `market_creator_signup` true, Create Studio → `/studio` (7 links), no restart.
  The walk's instant check for the "approved" line on the start screen ran before `GET /v1/early-access` answered (the API
  returns `APPROVED` for that request); the line itself was not seen in the screenshot.
- `is_test` on the 7 release test workspaces: six through `PUT /v1/admin/tenants/{id}/test` (Launch Test 2511, both "Site
  Release Test 1210" shops, "Site Release Creator 1210" + its shop, "V5 Pilot Test Creator"), the new "Site Release Waitlist
  Creator 1210" Studio with "Mark as test" on the admin page. Excluded, checked on the admin product funnel
  (2026-11-01…2026-12-11) before → after: creators `creator_created` 3 → 0 (every creator step 0); shops `shop_created`
  14 → 12, `first_order` 3 → 2, `weekly_active` 3 → 2, listing / contract / attribution / commission steps 1 → 0. Admin
  shop search shows `is_test` true on every test shop.
- Flags unchanged: site-config byte-identical before and after (`aed45732…`; public counts are off while the market is
  closed, so the marks do not touch it).
- Then: this ledger merged (#110), Northflank CI resumed, health checked (results in the static-site PR's ledger).
- 18:19:03 Northflank CI resumed on api + worker; no build started (main 153c495 = #110, docs only, `[skip ci]`); api
  and worker stay on 2a02399, deploy COMPLETED. 18:19:34–18:20:04 five rounds 7 s apart: `/health/ready`,
  `/health/live`, ecomsbd.com and app.ecomsbd.com all 200.

## WP Static public site (2026-12-11)
**Why.** Release run 4's gate tripped Cloudflare 1102 on ecomsbd.com: the Workers Free plan allows 10 ms CPU per
request and one server-rendered site page costs about 40 ms. The operator chose to stay on Free and serve the public
pages as static files, so a page view runs no Worker at all.

**Design (2.1, 2.2).**
- One code base. `npm run site:build` (`scripts/site-build.mjs`) runs `next build` with `SITE_BUILD=static`:
  `output: 'export'`, `pageExtensions: ['site.tsx', 'site.ts']`, so only the `*.site.tsx` entries build, and each
  re-exports the live page (no copy of any page). Output `apps/web/.next-site/` (git-ignored): 33 routes, 178 files,
  5.8 MiB. `sitemap.xml` and `robots.txt` are `route.site.ts` handlers over the same `sitemap()` / `robots()`
  (byte-identical to live); the OG images are the existing static files.
- Conservative HTML. The build reads `GET /v1/public/site-config` once (it stops if the API does not answer) and clamps
  it (`lib/site-static.ts`): LIVE → EARLY_ACCESS, creator sign-up CLOSED, market not public, escrow off, no counts. Fees,
  plans and couriers are the build's.
- Live update. `components/site/live.tsx` (client) fetches site-config once per page and swaps the status badges, the
  creator button ("Request early access" ↔ "Join as a creator") and the fee cells. Every variant is already in the HTML,
  in one grid cell with the inactive ones `visibility: hidden` (`.swap`), so nothing moves (CLS 0). `/earn?ref=…` still
  carries the invite to the creator sign-up buttons. Pure helpers in `lib/site-live.ts` (no `lib/network` copy tables in
  the browser).
- Worker `ecomsbd-site` (`wrangler.site.jsonc`, `site-worker/index.ts`, plain TypeScript, no Next). Static assets first;
  the script runs only for `/go/*` and the order form's `POST /o/*/order` (`run_worker_first`). `/go/{code}` = one
  HMAC-signed `POST /v1/public/market/go/{code}` + 302 (+ the `mkt_vid` cookie); the order post = known fields only,
  signed with `CF-Connecting-IP`, forwarded to `POST /v1/public/market/landing-orders`, answered `no-store`. Both use
  `lib/market-link.ts`, which the Next routes now share. Secret `MARKET_LINK_HMAC_KEY`: a wrangler secret on this Worker,
  the API's value.
- `_redirects` (generated from `workspaceRoutes()`, the list `next.config.ts` uses, now in `workspace-routes.mjs`): every
  workspace path → app.ecomsbd.com 302 with the query kept; `/c/*`, `/ecomsbd/*`, `/shop/*` and the media kit → app
  (they stay server-rendered); `/ecomsbd` and `/ecomsbd/bn` serve the home. 92 rules (53 dynamic; limits 2,000 / 100),
  exact paths first.
- `/deals`, `/deals/{slug}`, `/@handle`, `/u/{handle}`, `/o/{slug}` (+ `/bn`): static shells (`app/(network)/shells.tsx`)
  that read the public market API in the browser, with `noindex` (meta tag + `X-Robots-Tag` on `/shell/*`).
- `_headers`: `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`,
  `Permissions-Policy`; one-year immutable cache for `/_next/static/*` and `/fonts/*`.

**Local checks (wrangler dev on the build + mock API, 2026-12-11).** Gate `site-gate.e2e.mjs` 63/63 and
`hero-fold.e2e.mjs` 10/10, flags off and on (with flags on the badges turn LIVE after load, CLS 0). Shells: deals list,
a deal in Bangla (language links follow the URL), a storefront and a moved handle (→ new handle), the order form
submitted through the Worker: all 200, CLS 0, no console errors. `/go`: one signed call, IP = `CF-Connecting-IP`
(`X-Forwarded-For` ignored), `mkt_vid` kept, 302 to the API's target; unknown hosts → `/deals`. Order post: signed, the
body's `ip` / `listing_slug` / extra fields dropped. Workspace paths 302 to app.ecomsbd.com with the query; unknown paths
404. Unit tests `tests/site-static.test.mjs` (9 after the preview fixes); web `npm test` 303/303 before them, tsc, eslint.

**Preview (2.3, next.ecomsbd.com, 2026-12-10 UTC).** Built from the PR (`git archive` + `npm ci`, API
`https://api.ecomsbd.com/v1`, site-config from production: every badge EARLY_ACCESS / COMING_SOON). `npx wrangler deploy
--config wrangler.site.jsonc` 19:17:57 (Worker script 6.75 KiB, 2.47 KiB gzip); `MARKET_LINK_HMAC_KEY` put as a wrangler
secret from the API's secret group (piped, never printed; 64 chars, sha256 prefix `963f34d7` on both sides). Live
version after the fixes below: `709e44d3-592e-4e89-bb20-2dcb3bd8fb76` (19:39:43, PR head 26dca6f).
- HTTP (`curl`, one request each): 34 public addresses 200 (pages, `/bn` pages, legal, sitemap, robots, OG images,
  `/ecomsbd`, the shells); 12 workspace addresses 302 to app.ecomsbd.com with the query kept, each landing on the app
  after one redirect (no loop); unknown path 404; `/sell/` → 307 `/sell`. Headers: `X-Frame-Options: DENY`, `nosniff`,
  `Referrer-Policy`, `Permissions-Policy` on pages; `X-Robots-Tag: noindex, nofollow` on every shell address;
  `/_next/static/*` immutable. `sitemap.xml` and `robots.txt` byte-identical to ecomsbd.com's.
- Found and fixed on the preview (two commits on the PR):
  - `/@handle/media-kit` served the storefront shell. The edge ignores a `_redirects` placeholder inside a segment
    (`/@:handle`) and a splat with more path after it (`/@*/media-kit`), although local `wrangler dev` accepts the
    second. Now the storefront shell sends `/@handle/media-kit` on to the app; a unit test bans both rule forms.
  - `X-Robots-Tag` was missing on shell addresses: `_headers` matches the address asked for, not the rewritten file.
    The headers now list every address a shell answers.
  - The support page's "About ecomsbd" was a Next `<Link>` to `/ecomsbd`. Its prefetch
    (`/ecomsbd/__next._tree.txt`) followed `/ecomsbd/*` to the app Worker on every visit and kept the page's network
    busy (gate timeout). Now a plain link, and a unit test keeps static pages free of Links to app-bound addresses.
- **CORS:** the API's CORS list has ecomsbd.com and app.ecomsbd.com, not next.ecomsbd.com. On the preview the
  browser therefore blocks the live update (site-config), the beacon and the shells' market reads. The pages stay
  correct (conservative), but they log console errors. The gate ran with the test browser's CORS check off (Chromium
  `--disable-web-security`; nothing changed in production). After the cutover the origin is ecomsbd.com, already
  allowed, so this check is repeated for real by the post-cutover gate.
- Gate `site-gate.e2e.mjs` on next.ecomsbd.com (19:39–19:47): 62/63. The one failure is the JS baseline: with the
  CORS check off, Chromium reports every resource size as 0. The same JS check run separately in a normal browser:
  every page 5.4–6.9 KB over the baseline (`/ecomsbd-support`, 137.4 KB; limit 15 KB). `hero-fold.e2e.mjs`: 10/10.
  The live-update module is 1.0 KB gzip; the home's JS is +1.3 KB gzip over the live SSR home.
- `/go` and the order post. `market_public_enabled` is off in production, so the API answers 404 before it checks the
  signature, and the signed end-to-end flow (test listing, allowlisted test creator) cannot run without a flag change.
  Instead: parity with today's Next routes on ecomsbd.com, one request each.
  - `GET /go/PREVIEW1`: both 302 → `/deals`, `Cache-Control: no-store`, the same `mkt_vid` cookie (Path=/go, one year,
    Secure, HttpOnly, SameSite=Lax).
  - `POST /o/{slug}/order`: both pass the API's `NOT_FOUND` 404 through unchanged.
  - Malformed body: both 400 `{"ok":false}`.

  The signature itself is unit-tested (`tests/site-static.test.mjs`) and uses the same module as the Next routes.
- Workers analytics (GraphQL `workersInvocationsAdaptive`, read-only, wrangler login; Workers Logs per-path query is
  not allowed for that token, so per-path CPU comes from `wrangler tail`):
  - `ecomsbd-site`, 19:15–19:54 (listed as `__unknown__` while new): 15 invocations = exactly the scripted `/go` and
    order requests, 13 subrequests (malformed bodies make none). CPU p50 1.01 ms, p99 1.46 ms, max 1.46 ms.
  - Per path (`wrangler tail`): `GET /go/{code}` 1, 1 ms; `POST /o/{slug}/order` 0, 1, 1, 1 ms. Wall ≈ 1.3 s, the API
    round trip, which the CPU limit does not count.
  - Static pages: **0 invocations** for two full gate runs, the fold run and the probes (hundreds of page loads).
  - For STEP 3, `ecomsbd-web` over the last 24 h (2026-12-09 20:00 → 12-10 20:00 UTC): 3,428 requests, 46
    `exceededResources` (the release-4 1102s), CPU p50 4.3 ms, p99 333 ms, max 538 ms.

**Cutover (2.4), only on the operator's go.** Commands, checked with `--dry-run --show-diff` on 2026-12-10 (the
diff adds exactly `ecomsbd.com` and `www.ecomsbd.com` to `ecomsbd-site`).
- Run from `apps/web` with the PR's build in `.next-site/` and no `CLOUDFLARE_API_TOKEN` (wrangler login). The cutover
  commit sets `routes` in `wrangler.site.jsonc` to next.ecomsbd.com, ecomsbd.com and (per the www decision)
  www.ecomsbd.com. Then:

  `npx wrangler triggers deploy --config wrangler.site.jsonc` (triggers only: no new version, no upload).
- Without a terminal (the agent's shell), wrangler sends `override_existing_origin` and moves the hostnames from
  `ecomsbd-web`; in a terminal it asks "Update them to point to this script instead?", answer `y`.
- Then: the domain list (`ecomsbd.com → ecomsbd-site`), the full gate and fold on ecomsbd.com (a normal browser now),
  the HTTP checks, and a Workers analytics read.
- **Rollback = move the apex back** (about a minute; the app version stays accf79d0). From any checkout of `main`:

  `cd apps/web && mkdir -p .open-next/assets && CLOUDFLARE_API_TOKEN= npx wrangler triggers deploy --config wrangler.jsonc`

  This republishes `ecomsbd-web`'s custom domains: ecomsbd.com, www.ecomsbd.com and app.ecomsbd.com, as listed in
  `wrangler.jsonc`. It moves the apex (and www) back. The empty assets folder only satisfies the config check; nothing
  is uploaded. Dry run checked 2026-12-10: no change while the apex is still on `ecomsbd-web`.
- Trap until 2.5: `wrangler.jsonc` keeps ecomsbd.com and www, so a `wrangler deploy` or `wrangler triggers deploy` of
  the app moves the apex back. Web releases use `wrangler versions upload` + `wrangler versions deploy` (as every
  release run has), which leave domains alone. 2.5 removes the apex hostnames from `wrangler.jsonc` with the apex
  rewrites and public pages.
- www: `_redirects` cannot match on the host, so on `ecomsbd-site` www.ecomsbd.com would serve the pages itself (not
  redirect), and its browser calls would fail CORS. Choices:
  - Recommended: one zone Redirect Rule `www.ecomsbd.com/*` → `https://ecomsbd.com/${1}` 301 with the query kept
    (dashboard, Free plan allows 10). It runs before any Worker, so www costs no Worker CPU. Then move www too.
  - Or keep www on `ecomsbd-web`, which redirects it today (one cheap Worker request per www visit). Drop it from the
    cutover routes.

**Cutover done (2.4, operator's go 2026-12-11; times UTC 2026-12-10).**
- #111 CI fully green at 8bf21d2 (all six jobs, run 48641491320; the Backend job had failed once on an unordered
  audit query in `test_pilot_prep`, fixed by ordering it). Documented order: Northflank CI paused 21:30:44 → #111
  merged 21:30:49 (main 0484425, tree identical to 8bf21d2) → CI resumed 21:32:51. API and worker stayed on 2a02399 /
  `a68001` (no rebuild: the merge changes only the web app, a test and docs).
- `ecomsbd-site` version `3a139418-aa3a-47d6-837d-476e088e5314` (8bf21d2, with the Bangla line-wrap fix)
  uploaded and deployed 21:31:40 (`wrangler versions upload` + `versions deploy`; previous 709e44d3), checked on
  next.ecomsbd.com first.
- 21:32:29–21:32:37 `npx wrangler triggers deploy --config wrangler.site.jsonc` from the build folder (no
  `CLOUDFLARE_API_TOKEN`). Domains after: ecomsbd.com and next.ecomsbd.com → `ecomsbd-site`; www.ecomsbd.com and
  app.ecomsbd.com → `ecomsbd-web` (www left where it was, operator 2026-12-11).
- Gate `site-gate.e2e.mjs` on https://ecomsbd.com in a normal browser (CORS check on, the real origin): **63/63**
  (21:33–21:40, JS baseline included). `hero-fold.e2e.mjs`: **10/10**.
- HTTP (`curl`, one request each): 50 checks pass: pages, `/bn` pages, legal, sitemap, robots, OG images, shells,
  headers, unknown path 404, and every workspace path 302 to app.ecomsbd.com with the query kept. `/@handle/media-kit`
  answers the storefront shell, which sends it on to the app in the browser (known: see Decisions).
- Bangla line wrap: 516 Bangla heading and subline renders (every `/bn` site page, 6 widths) and none ends on a single
  word.
- Workers analytics, 21:33–21:59: `ecomsbd-site` **0 invocations** while the apex served about 180 page views and
  their assets (`httpRequestsAdaptiveGroups`, host ecomsbd.com). `ecomsbd-web`: 6 = the five www checks + one
  app.ecomsbd.com request.
- site-config unchanged before and after (sha256 prefix `aed45732`).
- **www finding:** www.ecomsbd.com/sell answers **308** (not 301) → https://ecomsbd.com/sell from `ecomsbd-web`
  (Next's own host redirect, path and query kept); `http://www…` first gets Cloudflare's 301 to https. So the zone
  Redirect Rule is not taking effect: each www visit is still one cheap `ecomsbd-web` request (1–11 ms CPU in the
  tail). The cutover did not change www, so this is no rollback reason. Operator action below.
- The signed `/go` and order-form tests run on the public-market launch day (operator 2026-12-11): they need
  `market_public_enabled` + `market_landing_orders_enabled`, which stay off until then.
- 2.5 (remove the apex rewrites, public pages and the apex/www hostnames from the Next app) waits for 24 h stable.

**Paid-plan triggers (Workers Paid, $5/month).** Any of these means the Free plan no longer fits:
- The STEP 4 alerts persist (see "STEP 4"): error 1102 from one Worker on two days in a week (the primary signal), or
  more than 70,000 Workers requests a day on the account (the Free limit is 100,000). CPU p99 is information only
  (operator 2026-12-11: cold starts at low traffic inflate it). One alert is a signal to look; the same alert again
  the next week is the trigger.
- The public market launch needs server-rendered SEO pages: titles, descriptions and JSON-LD per deal and storefront
  (`/deals`, `/deals/{slug}`, `/@handle`) need server rendering (about 40 ms CPU per request); on Free they stay
  client-rendered shells with `noindex`.

## STEP 3: app Worker CPU (2026-12-11, PR #112)
**Goal (operator).** App Worker (`ecomsbd-web`) CPU p99 ≤ 10 ms on the 10 most-used routes, measured over 24 h after
release, with no change in behaviour.

**Before.** Workers analytics, 2026-12-09 20:00 → 12-10 20:00 UTC: 3,428 requests, CPU p50 4.3 ms, **p99 333 ms**, max
538 ms, 46 `exceededResources` (1102); hourly p99 130–520 ms. `wrangler tail` (50 min, 267 events) per route:
- ecomsbd.com site pages, server-rendered by the Next app: `/` p50 207 ms (max 728), `/bn`, `/sell`, `/earn`, `/fees`,
  `/how-it-works`, legal pages 25–365 ms; scanners' junk addresses on the apex (`/%5C…`, `/terms%5C`) 4–272 ms.
  **Most of the p99.** Gone since the cutover (static files, 0 Worker invocations).
- `app.ecomsbd.com/signup`: p50 79 ms, max 329 ms (n = 23). A server page whose only job was a redirect to
  `/sign-in?mode=signup` (plus `as` and `next`), so every visit rendered the React tree on the server.
- The ten detail pages (`/customers/{id}`, `/automation/{id}`, `/campaigns/{id}`, `/creators/campaigns/{id}`,
  `/creators/hires/{id}`, `/integrations/{id}`, `/procurement/{id}`, `/studio/deals/{slug}`, `/studio/hires/{id}`,
  `/studio/opportunities/{id}`): dynamic routes, so each view was a server render (`/customers/{id}` 53 ms in the
  tail) although the page is a client component that fetches its data in the browser.
- Workspace list pages (`/dashboard`, `/orders`, `/customers`, `/money`, `/notifications`, `/expenses`, …),
  `/sign-in`, `/`, legal pages: already prerendered and served from the OpenNext cache (`x-opennext-cache: HIT`),
  1–4 ms.
- Not a cause: there is no middleware (no `middleware.ts` / `proxy.ts`), no server-side Supabase session refresh (the
  session lives in the browser), and no server-side API call during any workspace render (every `(app)` page is a client
  component reading `NEXT_PUBLIC_API_BASE_URL` in the browser).
- Rare outliers on cheap addresses (`/.well-known/security.txt` 115 ms, `/sign-in%5C` 126 ms) are first requests in a
  new isolate (module start-up counted as CPU). They remain.

**Fix (#112, behaviour unchanged).**
- `/signup` → a `next.config.ts` redirect to `/sign-in?mode=signup` (307, the query is passed through, so `as` and
  `next` arrive as before; the sign-in page already validates both). `app/signup/page.tsx` and `signupRedirect` are
  removed; `tests/signup.test.mjs` checks the redirect and that the sign-in page reads `as` and `next` the same way.
- The ten detail routes are static shells: each gets a `layout.tsx` with `generateStaticParams()` → one prerendered
  page per route with the placeholder `_shell`, and an `afterFiles` rewrite `/{prefix}/:id` → `/{prefix}/_shell`
  (`shell-routes.mjs`). The OpenNext cache serves it (HIT) for every id; the page reads the real id from the address in
  the browser (`useShellParam`, after hydration) and renders exactly the component it rendered before, keyed by id.
  Unit tests `tests/app-shells.test.mjs` (every route listed, rewrites, the id parsing).
- Left dynamic on purpose: `/u/{handle}` and `/u/{handle}/media-kit` (server-rendered storefront and media kit for
  sharing; low traffic).
- Verified before the PR: web `npm test` 309/309, tsc, eslint; `opennextjs-cloudflare preview` (local workerd + the
  build's cache): every shell route 200 with `x-opennext-cache: HIT` for any id, and a Playwright walk with a mocked
  session and API renders each detail page with its own id's data.

**Release (operator's go 2026-12-11: documented order, light smoke, no burst; UTC 2026-12-10).**
- #112 CI fully green at 5a035c8 (six jobs, run 48647905484). Northflank CI paused 22:13:08 → #112 merged 22:13:12
  (main 466102f, tree identical to 5a035c8) → CI resumed 22:13:18. **Northflank still built and redeployed api and
  worker at 466102f** (new pods 22:14:27, rolling): with only 6 s between merge and resume, GitHub's push webhook
  most likely arrived after the resume. Runtime code is identical to 2a02399 (the only backend difference is
  `tests/test_pilot_prep.py`), the migration stays `a68001`, `/health/ready` and `/health/live` 200. **Trap:** after
  the merge, wait about two minutes (or until Northflank shows the new commit as skipped) before resuming CI.
- Web built from 5a035c8 (`git archive` + the lock's node_modules: next 16.4.6, react 19.3.0, OpenNext 1.20.18,
  wrangler 4.166.0); the build lists the ten `/{prefix}/_shell` pages as prerendered, and only `/u/[handle]` and
  `/u/[handle]/media-kit` stay dynamic. `opennextjs-cloudflare upload` → version
  `52b99680-db98-4a31-aa65-3c2f75d06339` (startup 17 ms); 22:14:12 `wrangler versions deploy …@100%` (no
  `wrangler deploy`, domains unchanged: ecomsbd.com and next. → `ecomsbd-site`, www and app. → `ecomsbd-web`); the new
  version answered at 22:14:32.
- Light smoke (each address once, 2 s apart), before (accf79d0) and after: `/`, `/sign-in`, eleven workspace pages and
  the legal pages 200 + `x-opennext-cache: HIT` both times; the ten detail pages (`/customers/smoke1`, …) 200 **without**
  a cache header before (a server render each) and **HIT** after. `/signup` 307 → `/sign-in?mode=signup` both times;
  `/signup?as=creator&next=%2Fstudio` 307 → before `/sign-in?mode=signup&as=creator&next=%2Fstudio`, after
  `/sign-in?as=creator&next=%2Fstudio&mode=signup` (the same three parameters; the sign-in page reads each by name).
- Signed-out browser pass (Chromium, one visit each): `/signup` and `/signup?as=creator&next=/studio` open "Create
  account" with `as` and `next` kept; `/customers/smoke1` and `/studio/deals/smoke1` go to
  `/sign-in?next=%2Fcustomers%2Fsmoke1` (the real id, not `_shell`); `/dashboard` → `/sign-in`; 0 page errors.
  No signed-in walk in production (the detail pages' data walk ran locally against a mocked API before the PR).
- Rollback: `npx wrangler versions deploy accf79d0-faad-496f-a590-fe7f1b938629@100% --config wrangler.jsonc -y` from
  the web build folder (about a minute; the merge on main stays, or revert #112).

**Before → after (`ecomsbd-web`, CPU per request).**
| Window (UTC) | Requests | p50 | p99 | Max | 1102 |
|---|---|---|---|---|---|
| 24 h before (12-09 20:00 → 12-10 20:00) | 3,428 | 4.3 ms | 333 ms | 538 ms | 46 |
| 24 h to the release (12-09 22:14 → 12-10 22:14) | 3,906 | 4.75 ms | 381 ms | 729 ms | 47 |
| After the cutover, old app version (21:33 → 22:14) | 34 | 3.5 ms | 163 ms | 163 ms | 0 |
| After the release, first minutes (22:14 → 22:17) | 73 | 1.9 ms | 153 ms | 153 ms | 0 |

Per route after the release (`wrangler tail`, 63 events): the ten most-used routes (`/privacy-policy`, `/terms`,
`/account-deletion`, `/sign-in`, `/signup`, `/`, `/dashboard`, `/expenses`, `/orders`, `/notifications`) and every
detail page 1–4 ms; their RSC prefetches 1–13 ms. The two above 13 ms: the first request to the new version
(`/customers/probe1`, 153 ms, a new isolate starting up) and `/u/{handle}` (120 ms, server-rendered on purpose).
- **The 24 h measurement is still due** (window 2026-12-10 22:14 → 12-11 22:14 UTC). Warm requests are well under
  10 ms; the risk is isolate start-ups (about 100–150 ms CPU each, the whole OpenNext server loading on the first
  request). At a few hundred app requests a day they can be more than 1% of requests and hold p99 above 10 ms on their
  own. If the 24 h number shows that, the next lever is the start-up itself (OpenNext loads the Next server even for
  a cache hit), not the routes. STEP 4's daily job reports the same number from then on.

## STEP 4: daily Workers Free plan check (2026-12-11, PR #113)
- `app/site/workers_budget.py`, worker cron `workers_budget_check` daily 03:25 UTC (09:25 BDT, after the UTC day
  closes). Read-only: GraphQL `workersInvocationsAdaptive` for each of the last seven full UTC days (requests, CPU
  p50/p99 per Worker, and the `exceededResources` count = error 1102).
- Ops alerts, the database size guard's way (an ERROR log line that reaches Sentry, at most once a BDT day per code).
  Revised by the operator 2026-12-11:
  - `ERRORS_1102` (primary signal): one Worker answered any error 1102 on two or more of the seven days. Counted per
    Worker per day; a day without data is a gap, never a zero; two Workers with one day each is no alert;
  - `REQUESTS`: the account's Workers served more than 70,000 requests yesterday (Free plan: 100,000 a day, for every
    Worker on the account, including two that are not ecomsbd's);
  - CPU p50/p99 per Worker: logged, information only (cold starts at low traffic hold p99 above 10 ms without any
    1102). The earlier `APP_CPU_P99` alert is gone.
- Every run logs one INFO line `workers budget`: `exceeded_by_worker` (the 1102 count per Worker per day for the
  week), `days_with_1102` per Worker, then yesterday per Worker (requests, 1102, p50, p99) and `days_missing`.
- Off until `CLOUDFLARE_ANALYTICS_TOKEN` is set (a token with Account Analytics: Read only). Such a token sees no
  accounts at `/accounts` (checked 2026-12-11 with the operator's token: 0), so the account comes from
  `CLOUDFLARE_ANALYTICS_ACCOUNT_ID`. It has its own key because `CLOUDFLARE_ACCOUNT_ID` alone, without
  `CLOUDFLARE_AI_API_TOKEN`, fails the settings check at startup (the Workers AI pair "go together"): **never put
  `CLOUDFLARE_ACCOUNT_ID` alone in the secret group.** `python -m app.site.workers_budget` prints the week by hand.
- Read-only run with the operator's token, 2026-12-11 about 05:20 UTC (days 12-04 → 12-10): the token reads all seven days;
  the account has four Workers on those days (`ecomsbd-web`, `ecomsbd-site`, and two that are not ecomsbd's, about
  1,700 requests a day together); daily totals 2,280–5,724 requests; the only 1102s are 12-10's 47 on `ecomsbd-web`
  (release run 4), so `days_with_1102` = {ecomsbd-web: 1}, no alert.
- Tests `tests/test_workers_budget.py` (10: the 1102 rule per Worker and its edges, the per-day counts, p99 never
  alerts, the requests threshold, a failed day is a gap, one query per UTC day, the configured account needs no
  account listing, once a day per alert, the token never logged). The paid-plan triggers are under "WP Static public
  site".

## Operator decisions 2026-12-11 (www Worker, storefronts, STEP 4 merge, 24 h report, 2.5)
Operator message 2026-12-11; production changes in it are authorized. Chat: one line per step + a final summary.

**1. www without the zone rule (PR #114).**
- `ecomsbd-www` (`apps/web/wrangler.www.jsonc`, `apps/web/www-worker/index.ts`): plain TypeScript, no assets, no
  bindings; every request (any method) → **301** `https://ecomsbd.com` + the same path + query (the host is fixed,
  so `//evil.example` stays on the apex). `wrangler.jsonc` (`ecomsbd-web`) no longer lists www.
- Move, from `apps/web` of a `main` checkout after #114 (wrangler login, no `CLOUDFLARE_API_TOKEN`):
  `CLOUDFLARE_API_TOKEN= npx wrangler deploy --config wrangler.www.jsonc`. Without a terminal wrangler sends
  `override_existing_origin`, so www moves from `ecomsbd-web` to `ecomsbd-www` and nothing else changes
  (`ecomsbd-www`'s domain list is only www).
- **Rollback (written before the move):** from `apps/web` of a `main` checkout,
  `node scripts/cf-domain.mjs www.ecomsbd.com ecomsbd-web` (dry run: prints the owners and the change), then the same
  with `--apply`. It points www back at `ecomsbd-web` with `override_scope: false`, so `ecomsbd-web` keeps
  app.ecomsbd.com and the apex stays on `ecomsbd-site`; `ecomsbd-web` answers www with Next's 308 to the apex until 2.5
  removes that rule. Not `wrangler triggers deploy --config wrangler.jsonc`: it replaces `ecomsbd-web`'s whole list
  and would also move the apex. Last resort: dashboard → Workers → `ecomsbd-web` → Domains & Routes → add
  www.ecomsbd.com (it offers to take it from `ecomsbd-www`). After 2.5 the rollback target no longer redirects www:
  roll back `ecomsbd-www`'s own version instead (`npx wrangler rollback --config wrangler.www.jsonc`).
- Checks after the move: `http://` and `https://www.ecomsbd.com/sell` (and with a query) → only 301s → final
  `https://ecomsbd.com/sell`; apex `/` and `/sell` 200 from `ecomsbd-site`; `app.ecomsbd.com/sign-in` 200 from
  `ecomsbd-web`; the custom domain list (www → `ecomsbd-www`, apex + next. → `ecomsbd-site`, app. → `ecomsbd-web`).
- The operator's zone Redirect Rule (www → apex) is then not needed and can be disabled (it never took effect).

**2. Every public storefront on the static site (PR #114).**
- `next.config.ts`: on host app.ecomsbd.com, `/u/:handle` → `https://ecomsbd.com/@:handle` and `/bn/u/:handle` →
  `https://ecomsbd.com/bn/@:handle`, **301** (`statusCode`, not `permanent`, which is 308), query kept, from OpenNext's
  routing layer (no server render). `/u/{handle}/media-kit` stays on the app (the static shell sends
  `/@{handle}/media-kit` there; a placeholder inside a segment cannot be matched by `_redirects`).
- App links already point at `https://ecomsbd.com/@{handle}` (creators/explore, JSON-LD); the API's `/go` fallback is
  the relative `/u/{handle}`, which resolves on ecomsbd.com where `_redirects` serves the storefront shell.
- Parity: the server render showed the V6 channel page (hire bar, badges, hire record, stats, tabs, videos, rates,
  reviews, about, JSON-LD) when `channel` is set (hires on for the creator); the static shell did not. The markup
  moved into `ChannelBody` (`channel-views.tsx`, plain markup), used by both; the Videos tab reads
  `/creators/{handle}/videos` in both.
- Release (after the merge): `ecomsbd-site` new version (`npm run site:build` with the production env,
  `wrangler versions upload` + `versions deploy`); `ecomsbd-web` new version (`opennextjs-cloudflare build` +
  `upload` + `wrangler versions deploy`, never `wrangler deploy`). Rollbacks, from the web build folder:
  `npx wrangler versions deploy 3a139418-aa3a-47d6-837d-476e088e5314@100% --config wrangler.site.jsonc -y` and
  `npx wrangler versions deploy 52b99680-db98-4a31-aa65-3c2f75d06339@100% --config wrangler.jsonc -y`.
- Checks: `app.ecomsbd.com/u/{handle}?code=X` → 301 `https://ecomsbd.com/@{handle}?code=X` (and `/bn/`), media kit not
  redirected, the static `/@{handle}` 200, light smokes of both hosts (each address once, 2 s apart).

**3. STEP 4 merge (this PR).** Both PRs green → `CLOUDFLARE_ANALYTICS_TOKEN` (from `backend/.env`, never printed) and
`CLOUDFLARE_ANALYTICS_ACCOUNT_ID` added to the secret group (the running pods ignore unknown keys) → Northflank CI
paused → merge #113 and #114 → build the new `main` by hand (CD rolls api and worker once; the worker gets the cron
and the keys) → wait at least two minutes after the last merge → CI resumed. The job's first run is the next 03:25
UTC.

**4. 24 h report (due 2026-12-11 22:14 UTC):** `ecomsbd-web`'s 1102 count, CPU p50 and p99 for 2026-12-10 22:14 →
12-11 22:14 UTC. Zero 1102s → step 2.5 as a small PR + a light-smoke release.

### Results 2026-12-11 (UTC)
- **STEP 4 merge.** 06:32 both PRs green (Backend, image, Flutter, restore drill, extension, secret scan). 06:33
  `CLOUDFLARE_ANALYTICS_TOKEN` + `CLOUDFLARE_ANALYTICS_ACCOUNT_ID` added to `ecomsbd-production` (106 → 108 keys, every
  other key unchanged by hash; values never printed; the running pods did not restart). CI paused; #113 merged 06:33:56
  (490f04f), #114 06:34:06 (65e49f3; `apps/web` tree = #114's checked tree, `backend` = #113's). Build
  `open-event-3999` (65e49f3) by hand 06:34:19 → SUCCESS 06:35:01; api and worker on 65e49f3 06:35:35 (new pods),
  `/health/ready` 200 × 17 through the roll, `/health/live` 200. CI resumed 06:36:44 (2 min 38 s after the last merge).
  The merged module read the real week again (read-only, by hand): `days_with_1102` = {ecomsbd-web: 1} (12-10), no
  alert. The job's first scheduled run is 2026-12-12 03:25 UTC. API rollback, if ever needed: the 466102f build
  `free-north-7583` (the change is additive: one cron, two optional keys).
- **Step 1, www.** `ecomsbd-www` deployed 06:34:54 (version 4975d546-613c-4349-873f-52753cca4762); www moved from
  `ecomsbd-web` to it, nothing else changed (domains: www → `ecomsbd-www`, apex + next. → `ecomsbd-site`, app. →
  `ecomsbd-web`). Checks, each once: `http://` and `https://www.ecomsbd.com/sell` (and with `?ref=abc&x=1`), `/` and
  `/bn/fees` → only 301s → the same path and query on `https://ecomsbd.com` → 200 (http: Cloudflare's 301 to https,
  then `ecomsbd-www`'s 301); apex `/`, `/sell`, `/bn` 200; `app.ecomsbd.com/sign-in` and `/dashboard` 200. The
  rollback's dry run (`node scripts/cf-domain.mjs www.ecomsbd.com ecomsbd-web`) shows one change only: www updated, no
  removals. **The operator's zone Redirect Rule (www → apex) can be disabled.**
- **Step 2, storefronts.** Built from main's `apps/web` tree (all 475 files equal; lock = installed). `ecomsbd-site`
  a6274054-fadc-4f32-a6bf-b1e054669c0f at 100% 06:37:51; `ecomsbd-web` ff354162-f770-4e95-8273-710f9d38e7a5 at 100%
  06:38:50 (versions upload + deploy; the domain list unchanged). Checks: `app.ecomsbd.com/u/rimi?code=AB12CD` → 301
  `https://ecomsbd.com/@rimi?code=AB12CD`; `/bn/u/rimi` → 301 `https://ecomsbd.com/bn/@rimi`; `/u/rimi/media-kit` not
  redirected (404 while the market is off, as before); `ecomsbd.com/@rimi`, `/bn/@rimi` and the relative
  `/u/rimi` 200 from the static shell. Light smokes: site (every public page, sitemap, robots, OG images) PASS; app
  0 failures (the `/signup` check now compares query parameters in any order: Next writes
  `/sign-in?as=creator&next=%2Fstudio&mode=signup`). Data parity: with the market off, the API answers 404 for every
  handle, so production shows only the not-found state; the shared `ChannelBody` render was compared locally against
  a stand-in API with a V6 channel profile (PARITY PASS, see step 2 above). Known, unchanged difference: an unknown
  handle is 200 + "No deals match yet" on the static shell (the server render was 404).

## Home v2 gate (local `next start` + mock API, 2026-12-10)
Run: `SITE_URL=http://127.0.0.1:3100 SITE_CONFIG_URL=http://127.0.0.1:8787/v1/public/site-config node --test tests/e2e/site-gate.e2e.mjs` and `tests/e2e/hero-fold.e2e.mjs` (on ecomsbd.com add `HOME_EN_PATH=/ HOME_BN_PATH=/bn`).
- Flags off: gate 63/63, fold 8/8. Flags on (market public, creator sign-up OPEN, every hire mode on, YouTube verified): gate 63/63, fold 8/8.
  The gate covers 10 pages (home, /sell, /earn, /how-it-works, /fees × EN/BN) at 1366×650, 1440×900, 390×740, 360×640: (a) no empty band > 120 px inside a section or a door while scrolling, (b) hero doors/object within 15% (now equal: the object scales to the doors' row), (d) no x-overflow, (e) no console errors or failed requests, (f) every badge = site-config, (g) reduced motion: no running animation, no pinned section, final states shown; Save-Data: no loop; off screen: the loop pauses; plus JS ≤ 15 KB over `/ecomsbd-support`.
- First run found and fixed: a 145 px hole above the seller door's button at 1440 (doors shorter than the object), role heroes centred in a full screen (220–265 px bands), the pinned flow and placements leaving 126–130 px above and below their content, the object on /sell and /earn shrinking to its smallest step (zero-height column), the Bangla seller button wrapping at 1440.
- Speed (390 px, slow 4G 150 ms / 1.6 Mbps, 4× CPU, three runs): LCP home EN 2.0 s, home BN 2.0 s, /sell 1.5 s, /bn/earn 1.9–2.0 s; CLS 0 on all; no long task while the hero loops (8 s window). With size-adjusted `local()` fallback faces: LCP 2.3–3.6 s and one 3.2 s long task → dropped (Decisions).
- JS (compressed, 1440): baseline `/ecomsbd-support` 133.1 KB; home EN/BN, /sell, /earn, /how-it-works 138.3 KB (+5.2), /fees 135.2 KB (+2.1).
- Screenshots (every section, 1440 and 390, EN and BN, all five pages), 10 s scroll videos (home EN 1440, home BN 390) and the two OG cards: `E:\ecomsbd\design-review\site-v2\` (not committed, like `site-release/`).

### Self-review (home v2)
- Hierarchy: one H1 per page; the hero reads eyebrow → headline → subline → two doors, and each door leads with its audience ("For sellers" / "For creators") before its two lines and one button. Sections alternate white / band / dark so each block starts visibly.
- Alignment: everything sits on the 1200 / 12-column grid; centred section heads only where the content below is symmetric (flow, ways, business, fees, final doors); the hero's three columns end level by construction (container-query scale).
- Spacing: only scale values (4…128); sections 96 / 64; the gate's band check holds every section and door to ≤ 120 px of nothing.
- Contrast: body #3A4554 and ink on white; small orange text uses `--brand-ink` #B53100 (≥ 4.5:1); the orange button carries ink text; badges are tinted pairs ≥ 4.5:1; focus ring 3 px orange on every interactive element.
- Honesty: every LIVE / EARLY_ACCESS / COMING_SOON comes from site-config (gate f, flags off and on); every preview carries one "Sample" label; names are generic (@creator, CREATOR10, "Your shop"); no counts, logos or partners.
- Both audiences in 5 s: the headline names both ("Sellers bring products. Creators bring buyers."), and each has its own door with its own button in the first viewport on a laptop (1366×650 and 1440×900) and its own button ("I'm a seller" / "I'm a creator") on a phone (390×740, 360×640), EN and BN (fold test 8/8).

## Operator actions waiting (things only Rabbi can do)
- [ ] Optional: disable the zone Redirect Rule (www → apex): www is on `ecomsbd-www` since 2026-12-11 06:34 UTC and
  passes every check without it (see "Results 2026-12-11"). It never took effect.
- [x] (2026-12-11: the operator's token is in `backend/.env`; the agent adds it and `CLOUDFLARE_ANALYTICS_ACCOUNT_ID`
  to the secret group at the merge) STEP 4 token.
- [x] (2026-12-11: superseded by the `ecomsbd-www` Worker) www.ecomsbd.com: the zone Redirect Rule was not taking
  effect (www answered 308 from `ecomsbd-web`).
- [ ] Signed `/go` + order-form flow end to end (test listing, allowlisted test creator): on the public-market launch
  day, when `market_public_enabled` + `market_landing_orders_enabled` go on (operator 2026-12-11).
- [x] (2026-12-11: go given; cut over 2026-12-10 21:32 UTC, see "Cutover done") WP Static public site: cutover go (2.4).
- [x] (2026-12-11: www stays on `ecomsbd-web`; zone Redirect Rule added by the operator) www.ecomsbd.com at the cutover.
- [x] (2026-12-11: not needed; the post-cutover gate ran on ecomsbd.com in a normal browser, 63/63) Optional: add
  `https://next.ecomsbd.com` to the API's CORS list.
- [x] (2026-12-11: stay on Free; split the public site into a static Worker; accf79d0 redeployed with a light smoke, release 4 finished) Release run 4 (pilot prep) stopped at the production gate: Cloudflare 1102 on the site pages under the gate's load (Workers Free plan, 10 ms CPU; a site render costs ~40 ms). Choose: (a) Workers Paid ($5/month, 30 s CPU per request), then redeploy `accf79d0` and run the remaining checks (gate, fold, admin Early access → approve → Studio → `is_test`, the test marks, CI resume); (b) stay on Free and make the site pages cheaper first (serve them cached or prerendered), then release the web again; (c) redeploy `accf79d0` as it is and skip the full gate. Also: keep the API on 2a02399 / `a68001` (recommended: healthy, additive) or roll it back too (`flat-company-860` + `alembic downgrade a67001`).
- [x] Checkpoint 2: approve the home page or send changes.
- [ ] Decide the JS budget: accept ~138 KB (framework floor ~128 KB), or have the public pages served as static HTML outside the React runtime (large deviation).
- [x] (2026-12-10 release run: `npm ci` in `apps/web` → next 16.4.6; the deploy folder installs with `npm ci` from `package-lock.json` → next 16.4.6, react 19.3.0, OpenNext 1.20.18, wrangler 4.166.0, all equal to the lock) Local `apps/web/node_modules` had Next 16.4.2 while `package-lock.json` pins 16.4.6; `next build` stops once with a "known security vulnerability" notice for 16.4.2 and then builds on retry. Re-run `npm ci` in `apps/web` (local only; CI installs from the lock file).
- [x] (2026-12-10: rebased on main as 9006e44, merged first; `site/s0` rebased on it) PR #94 (`v5/allowlist`, creator sign-up allowlist) is not on `main`; site-config's ALLOWLIST state and "sign up as creator (allowlisted test user)" need it. Merge #94 first, or let WP-S4 rebase `site/s0` on it.

## Decisions made during build (brief was silent)
- 2026-12-11 static site: what follows site-config without a rebuild = status badges, the creator button and fees. What
  changes only on a rebuild = the parts that depend on `market.public` (Deals / Explore in the nav, live-deal strips,
  counts, the Explore directory), escrow copy and the FAQ's sign-up answers. Turning the market public or opening creator
  sign-up therefore needs `npm run site:build` + deploy (minutes, no API change).
- 2026-12-11 static site: the shells answer HTTP 200 with a "not found" message for an unknown deal or handle (a static
  file cannot know); they are `noindex`, so search engines do not list them.
- 2026-12-11 static site: the storefront shell shows the creator's deals; the V6 channel tabs stay on the app's
  server-rendered storefront until the paid plan (above).
- 2026-12-11 static site: `/shop/*`, `/c/*` and the media kit stay server-rendered on app.ecomsbd.com (302 from the apex).
- 2026-12-11 static site: `/@handle/media-kit` goes on to the app from the storefront shell (a client redirect, not
  a 302), because the edge's `_redirects` cannot match a handle after `@`. `/u/{handle}/media-kit` stays a 302.
- 2026-12-11 static site: the preview gate ran with the test browser's CORS check off rather than changing the API's
  CORS list (a production change the brief did not list); the JS check was rerun in a normal browser.
- 2026-12-10 pilot: only creator waitlist rows are decided on the Early access page; a seller's request ("Request access" on Seller Home) is listed for context and opened per shop by `market_enabled` (a flag stays the operator's). Approve and Decline may be reversed; each change is audited, a repeat is a no-op.
- 2026-12-10 pilot: the page shows the requester's email in full (the brief lists it; support has to reach the person). Everything else in the console stays masked. The token lives in the tab's memory only; the page is `no-store`, `noindex` and sends no referrer.
- 2026-12-10 pilot: "in-app notice" = the creator start screen itself: on the next visit it says the request was approved and offers Create Studio (it reads `/me` and `/early-access`). No push or notification row, which needs a workspace the creator does not have yet.
- 2026-12-10 pilot: an approval does not change `GET /v1/public/site-config` (`creator_signup` stays CLOSED for the public), so "flags unchanged" stays a byte-for-byte check.
- 2026-12-10 pilot: `is_test` leaves out what feeds metrics and models (product and hire funnels, network benchmarks, leaderboards and niche boards, public counts, discovery training); it does not touch operations (admin failure queues, support cases, money jobs, ledgers), so a test account's problems still surface. Events recorded on the platform workspace (anonymous site events, a creator's sign-up before a Studio exists) cannot be told apart by workspace and stay counted.
- 2026-12-10 pilot: the sticky FAQ title is off under reduced motion: gate (g) requires that nothing is held on screen there.
- 2026-12-10 v2: branch `site/s2` = main 32211ae + #106's ledger commit 4ccad93, so merging #106 and then `site/s2` is conflict-free.
- 2026-12-10 v2: no `frontend-design` skill is available in this session either; the brief's rules are the design.
- 2026-12-10 v2: the home follows the brief's order exactly, so the Trust block, the live-counts strip and the old "Three steps" leave it; /sell and /earn keep their own FAQs and get the same parts.
- 2026-12-10 v2: hero object, flow and placements use generic names only (@creator, CREATOR10, "Your shop" / "আপনার শপ", one sample product); the bento's bid table keeps its WP-S1 sample rows under the "Sample" label.
- 2026-12-10 v2: the split section's heading is "What you get" / "আপনি কী পাবেন" (the brief gave the outcomes, not a title); /earn opens it on Creator.
- 2026-12-10 v2: FinalDoors repeats the hero headline under a "Get started" eyebrow; /how-it-works ends with FinalDoors so the page has a way on.
- 2026-12-10 v2: footer = the brief's list (product links, terms / privacy / account deletion, support, language, "© ecomsbd · Made in Bangladesh"); the old tagline and "no third-party trackers" line are gone (the beacon is still first-party only).
- 2026-12-10 v2: Deals / Explore show in the nav only when `market.public` and commission deals are LIVE (`marketLive`). A creator sign-up in ALLOWLIST is treated as closed on the site ("Request early access").
- 2026-12-10 v2: `cta_click.position` is part of the event's dedupe key, so a hero click and a final-doors click on the same day both count; unknown positions are dropped by the API's allowlist (no migration).
- 2026-12-10 v2: the "build check" for page JS does not exist in the repo or CI; the gate now measures it (compressed script bytes vs `/ecomsbd-support` of the same build, ≤ 15 KB).
- 2026-12-10 v2: the hero object is drawn at 480×460 (phone 220×440) and scaled in steps by container queries on its column, which has size containment: the doors set the row height and the object fits it, so the columns end level (gate b). Tall desktops give the doors a 440 px minimum (object at 0.95); phones cap at 0.727 (phone 160×320) and go smaller only where the column is narrower (0.65 at 360 px).
- 2026-12-10 v2: the order card moves on its `offset-path` by animating `offset-distance` (the motion path is part of the element's transform) with opacity; nothing animates layout. Reduced motion, Save-Data and off screen: the final state (Delivered, +৳180 commission), no loop.
- 2026-12-10 v2: on a phone the doors sit below the object, so the compact "I'm a seller / I'm a creator" row under the subline is the first-viewport pair (the brief's fallback); it scrolls to the doors and reports `position: mobile_row`.
- 2026-12-10 v2: scroll-driven holds only where the whole held screen fits: the flow at ≥ 1100 px wide and 600–1000 px tall, the placements at ≥ 1100 × 760–1000 (frame sized by width so it stays 16:9); elsewhere the static row / list. The placement tabs follow the scroll only under the same media query.
- 2026-12-10 v2: the header's 64 → 56 px is a scaled bar layer plus a 4 px lift of the row (no layout change, CLS 0); under reduced motion it stays 64.
- 2026-12-10 v2: metric-matched `local()` fallback faces (Arial / Nirmala UI, size-adjust and overrides computed from the WOFF2 files) were tried again and dropped: +0.8–1.5 s LCP and a 3.2 s long task at 4× CPU, against CLS 0 without them (WP-S1 found the same).
- 2026-12-10 v2: OG cards are new static files `public/brand/og-en.v2.jpg` / `og-bn.v2.jpg` (the hero at 1440×756 captured at 1200×630); `siteMetadata` picks the page's language. `og-image.jpg` stays for the unused legacy home in `app/ecomsbd/`.
- 2026-12-10 v2: tests moved to the new copy and parts, not loosened: the hero test checks both doors' lines and buttons, the fee note counts `<StatusBadge` in FeeTable, the funnel-marker test covers the new components and `data-cta={role}`, and new tests pin `CTA_POSITIONS` to the API's list, `marketLive`, `verifiedViews` and the OG files.
- 2026-12-10 v2: between 900 and 1199 px the Bangla seller button may wrap to two lines (outside the gate sizes; 1366 and 1440 hold it on one).
- 2026-12-10 S5: the header's Network \| Business switch shows for a shop in Network mode, a shop whose creator deals are on, or a user who signed up from the site as a seller. Every shop from before the site sees no change.
- 2026-12-10 S5: the command palette keeps the whole page list in Network mode, so every business screen stays findable; the mode changes the sidebar, the home and the first screen only.
- 2026-12-10 S5: `views_youtube` joined the accepted early-access features: it is built and waits on the hire switch, so the site can show it as early access.
- 2026-12-10 S4: the sign-up form stays on `/sign-in` (the address Supabase allows for email confirmation); `/signup?as=` redirects there with `mode=signup`. The role rides the query string, session storage and Supabase `user_metadata`, and is stored with `PUT /v1/me/signup-intent` once a session exists.
- 2026-12-10 S4: "route by the last active tenant" is server-side: `users.last_tenant_id` is set on every `select-tenant`, and a new session opens it only when the user's workspaces are of different kinds. Two shops still get the picker, so a seller never books against the wrong shop.
- 2026-12-10 S4: a NETWORK_SIMPLE shop is decided server-side at shop creation: the owner's first workspace, with `signup_intent = SELLER` (set only by the site's sign-up). Sellers who sign up in the app, and every existing shop, stay FULL.
- 2026-12-10 S4: `early_access_requests` is user-owned (a waitlisted creator has no workspace); its events go to the seller's shop, or to the platform workspace for the creator waitlist and `signup_completed`.
- 2026-12-10 S3: `/deals` and `/@handle` keep the V5 network look in this branch; restyling them waits so sign-up routing, Seller Home and Flutter land first. Their data contracts are unchanged either way.
- 2026-12-10 S3: the site beacon sends only `landing_view` and `cta_click` (role, page code, locale) as `text/plain` to `POST /v1/public/site-events`; nothing is stored in the browser, which keeps the footer's "no third-party trackers" true.
- 2026-12-10 S2: production runs `FREE_LAUNCH_MODE=true`, so site-config reports `billing.free_launch` and the fee table says every shop has full access today and the monthly prices apply once paid plans open. Commission fees still follow the stored plan (`fee_bps_for` uses the real plan code), so the fee rows stay true.
- 2026-12-10 S2: couriers named on the site are those whose global switch is on (`steadfast/pathao/redx/carrybee_enabled`); without an answer none is named ("your courier"). The sample dashboard preview no longer shows RedX.
- 2026-12-10 S2: anonymous site events are stored in the platform workspace (`PLATFORM_TENANT_ID`); `product_events` is tenant-owned and the platform row is the one tenant that is no shop. `first_deal` = `first_listing`, `first_take` = a creator's `first_contract`.
- 2026-12-10 S2: `creator_signup` is OPEN or CLOSED on this branch; ALLOWLIST lights up when PR #94's `MARKET_CREATOR_SIGNUP_ALLOWLIST` is merged (read with `getattr`).
- 2026-12-10 S1b: status model. `GET /v1/public/site-config` adds `status` (feature → LIVE | EARLY_ACCESS | COMING_SOON) and `couriers`. The web takes the API's EARLY_ACCESS/COMING_SOON as given but shows LIVE only when the switches it also sent agree; without an answer a built feature is EARLY_ACCESS and only escrow and Facebook/Instagram/TikTok verified views are COMING_SOON.
- 2026-12-10 S1b: headline "Sell through creators, on terms you set." rather than "pay after delivery": DIRECT-Unprotected hires take an advance of up to 50% (V6 §2.7), so "after delivery" would be untrue for paid work.
- 2026-12-10 S1b: "Request access" on an EARLY_ACCESS seller feature links to `app.ecomsbd.com/signup?as=seller&next=/home?access=<feature>`; Seller Home records the request (WP-S4/S5).
- 2026-12-10 S1b: the old home files in `app/ecomsbd/` stay: `content.ts` and `store-links.tsx` still serve the legal and support pages, and `tests/site.test.mjs` still guards them. The new site has its own `tests/site-public.test.mjs`.
- 2026-12-10 S1b: the hero-fold Playwright check is `apps/web/tests/e2e/hero-fold.e2e.mjs` (node:test, run against a running site; `playwright` is not an app dependency, so it is not in `npm test` or CI).
- 2026-12-10 S0: URLs stay as they are (English at `/`, Bangla at `/bn`, brief: "keep /bn versions"); the copy is written Bangla-first.
- 2026-12-10 S0: no `frontend-design` skill is available in this session; the design follows the brief's rules.
- 2026-12-10 S1: fonts are WOFF2 subsets of the Flutter app's own TTFs (both SIL OFL 1.1); WP-S3 adds `public/fonts/OFL.txt` with the two copyright lines before release.
- 2026-12-10 S0: English display face = Reddit Sans (the app's product typeface) rather than a new font, so site and app read as one brand.

## Session log (newest first, one line each)
- 2026-12-11 (UTC) 06:33–06:40: analytics keys in the secret group; #113 + #114 merged (main 65e49f3), api/worker on it (build `open-event-3999`), CI resumed 06:36:44; www → `ecomsbd-www` 4975d546 (all 301 checks pass); site a6274054, web ff354162 (storefront 301s live); smokes pass. Next: 24 h report after 22:14 UTC
- 2026-12-10 (UTC) STEP 3 released: #112 merged (main 466102f), web 52b99680; ten detail pages static (HIT), `/signup` config redirect; light smoke + signed-out browser pass clean; CPU p50 4.75 → 1.9 ms, warm top-10 routes 1–4 ms, p99 over 24 h due; api + worker rebuilt at 466102f anyway (resume 6 s after the merge), healthy; STEP 4 PR opened (daily read-only Workers check), not merged
- 2026-12-10 (UTC) cutover: #111 merged (main 0484425), `ecomsbd-site` 3a139418 (Bangla wrap fix), ecomsbd.com → `ecomsbd-site` 21:32; gate 63/63 + fold 10/10 on ecomsbd.com, HTTP checks pass, 0 Worker invocations for page views; www still 308 from the app Worker (zone rule not in effect)
- 2026-12-10 (UTC) static site preview on next.ecomsbd.com (`ecomsbd-site` 709e44d3): HTTP checks pass, gate 62/63 + JS check 10/10 (CORS check off: next. is not on the API list), fold 10/10, /go + order parity with Next, Worker CPU p50 1.0 ms, pages 0 invocations; three fixes found on the preview; waiting for the cutover go
- 2026-12-11 WP Static public site built on `site/static` (static export + `ecomsbd-site` Worker); local gate 63/63 + fold 10/10 (flags off and on), shells, /go and order post checked, npm test 303/303; PR, then the preview
- 2026-12-10 release run 4 finished: web accf79d0 redeployed (light smoke 20/20, no 1102), waitlisted creator approved → Studio without restart, 7 test workspaces `is_test` (funnel excludes them), existing seller FULL, flags unchanged
- 2026-12-10 release run 4: #108 + #109 merged (main 2a02399), build poised-tin-6576, `a68001` live; web accf79d0 → Cloudflare 1102 on site pages during the prod gate → web rolled back to 025b62c4; CI paused; operator decision pending
- 2026-12-10 pilot prep built on `pilot/prep` (approvals, `is_test`, runbook, header/FAQ/hero polish); gate 63/63 + fold 10/10 (flags off and on), npm test 295/295, backend targeted 196 + 8; PR + CI, then release run 4 with #108
- 2026-12-10 release run 3 live: #106 + #107 merged (main 5ffd21a), build flat-company-860, web 025b62c4; every check passed; CI back on
- 2026-12-10 home v2 "Two doors" built on `site/s2`; gate 63/63 + fold 8/8 (flags off and on), npm test 291/291, Flutter analyze clean; PR + CI, then release with #106
- 2026-12-10 release run 2 live (32211ae, a67001, web 1cfb6df6); every check passed; allowlist set/checked/removed; Northflank CI back on
- 2026-12-10 #105 CI green; release run 2 starts from this commit
- 2026-12-10 operator: fix forward, then release again; Turn on fix 7c7f8d8 on `site/fix-turn-on`, #104 closed
- 2026-12-10 release run: merged + deployed (b7dc0e1, a67001, web 0f9b0757); "Turn on" check failed (lands on /home); rolled back to a396ac7 / a66001 / web 5f0d1c43; revert PR opened, CI paused
- 2026-12-10 release run: #94 rebased (9006e44), `site/s0` rebased on it + Business card preview + allowlist read; CI green on both; npm ci → next 16.4.6; this commit records CI and the rollback before merging
- 2026-12-10 S1b operator approved the home with five changes; hero, status model, /fees, spacing and courier facts done; fold check passes
- 2026-12-10 S1 home built (EN + BN, flags off/on); visual review fixed: invisible creator CTA text (`.site a` outranked `.btnDark`), squeezed flow-card rows, frame/tab alignment, empty deal-image strip, phone hire timeline; checkpoint 2 sent
- 2026-12-10 S0 plan written; branch `site/s0` from main a396ac7
