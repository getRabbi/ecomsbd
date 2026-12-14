# Network-first + Glass — progress ledger

Program: `docs/build/NETWORK_GLASS_PROMPT.md` (v1, 2026-12-13). Glass details: `docs/build/GLASS_PROMPT.md`.
Design: `docs/design/network-first/`.

**Now:** Analytics + Matching (2026-12-15): A-1 analytics backend in progress (`an/a1-analytics-backend`). Listings L-5 was already released (see the Listings table).

Before Analytics: Listings RELEASED 2026-12-14 19:03 UTC (12-15 BDT): main 6e853ed (c63765c + #142 test-shop filter + #141 ledger), migration a71001, API+worker build towering-stem-7182, web ecomsbd-web c4cb2072, site ecomsbd-site 91356859. Northflank auto deploy RESUMED (API CI+CD on, worker CD latest). Rollbacks (ask first): api/worker noted-bag-834 (a223ec8; ready on the ahead DB, no downgrade), web fd31d1b1, site b3036d7f. OPEN: the signed-in pass (operator: test later): shots 360/1440 EN/BN + the seller→creator→seller walk. Blockers for it: no saved sign-ins (`qa-output/.auth-*.json`), and the production API's CORS allows only https://app.ecomsbd.com, so a local web cannot call it (operator decides: allow http://localhost:3000, or walk on app.ecomsbd.com).

## Analytics + Matching

Program: `docs/build/ANALYTICS_PROMPT.md` (2026-12-15). Decisions A1–A16 (seller Analytics) and M1–M12 (matching feeds), backend B1–B9 there; D1–D16, sections 0 and 2–4 of `NETWORK_GLASS_PROMPT.md`, R1–R5 and L1–L12 still apply. One branch/PR per phase, merged when CI is green; one release in A-5. Canvas: `docs/design/network-first/SellerAnalytics.dc.html`; `SellerFeed.dc.html` and `CreatorFeed.dc.html` were NOT in the repo at the start (needed in A-3/A-4).

| Phase | What | Branch / PR | Status |
| --- | --- | --- | --- |
| A-1 | Analytics backend B1–B4 + tests | `an/a1-analytics-backend` | in progress |
| A-2 | Matching backend B5–B8 (B9 only if needed) + tests | `an/a2-matching-backend` | — |
| A-3 | Web: Analytics page, seller + creator feeds, Home top-3, ⌘K | `an/a3-web` | — |
| A-4 | Phone (Flutter): Analytics screen, both feeds | `an/a4-phone` | — |
| A-5 | Finish: full suites once, release, smoke, watch, signed-in shots, flag report | `an/a5-finish` | — |

Decisions touched (hard rule 1):
- A-1: A2 (one module `app/market/analytics.py`; Home's overview, the listing page's creators/performance, `/market/seller/analytics` and its CSV all count with it: Dhaka days, ACTIVE attributions, delivered/returned/finished/cancelled, rate = delivered ÷ finished, commission on delivered orders by the order's date, human clicks, people per Dhaka day, "New" when the previous value is 0, lower commission/cost = green), A3 (7/30/90, listing filter), A4 (`{code, params, action}` rules in order, max 3, "too few" line under 10 orders), A5/A6/A7/A8/A9/A10/A11/A12/A13 data, A15 (CSV without customer fields), A16 (`MARKET_VIEW`, `seller_tenant_id` only, SELLER_ONLY router), D7, D16. Nothing needs a different decision.

Analytics + Matching gaps (not built; operator decides):
- A2 "on the way": LOST, DAMAGED and FAILED parcels are neither delivered, returned nor cancelled, so by the written rule ("every other order") they count as on the way.

## Listings (Upwork/Fiverr-style listings)

Program: `docs/build/LISTINGS_PROMPT.md` (2026-12-14). Decisions L1–L12 and backend B1–B6 there; D1–D16, sections 0 and 2–4 of `NETWORK_GLASS_PROMPT.md` and R1–R5 still apply. One branch/PR per phase, merged when CI is green; one release in L-5.

| Phase | What | Branch / PR | Status |
| --- | --- | --- | --- |
| L-1 | Backend B1–B6 + migration a71001 (up/down local) | `ls/l1-backend` | MERGED #137 (2deeefd); CI green; Northflank paused before the merge |
| L-2 | Seller web: 7-step wizard on `deals/new` (autosave), `/creators/deals/[id]`, Home + ⌘K entries | `ls/l2-seller-web` | MERGED #138 (0b3e3f1) |
| L-3 | Creator web: deal page rework, Opportunities cards + filters | `ls/l3-creator-web` | MERGED #139 (bd6e825) |
| L-4 | Phone (Flutter): seller Post a listing + listing page; creator deal page | `ls/l4-phone` | MERGED #140 (c63765c) |
| L-5 | Finish: full suites once, release (migration → API/worker → web), smoke, watch, resume | `ls/l5-finish` #141, `ls/l5-test-shops` #142, `ls/l5-ledger` | RELEASED 2026-12-14 19:03 UTC (main 6e853ed): suites web 386/386 + tsc 0, backend + Flutter = CI green; #142 test shops' deals hidden from real users; smoke 11/11 API + 20/20, watch 76/76. Signed-in pass OPEN |

Decisions touched (hard rule 1):
- L-5 (web, full suite once): tsc 0; `npm test` 386/386 after `site-static` `/go` was moved to the B6 rule (a REDIRECT to https = the seller's website, which the API validates; http, `javascript:`, `//` and any FALLBACK off ecomsbd.com still go to /deals). Backend and Flutter full suites = CI on each PR.
- L-4 (phone): L1 (`np.postDeal` / `mkt.deals.new` = "Post a listing", Home + Deals → `PostListingScreen`), L2 (pick or add inline via B1; photos not on the phone: "add photos later" note), L3 (percent/fixed, discount 0–30 step 5, samples, live "What creators see" + cost), L4 (OPEN/APPROVAL, niches, platforms, min followers, max creators), L5 (4 destinations, https check), L6, L7 (rows with Edit; a not-joined shop accepts the terms with Publish; an unverified shop gets the API's own refusal), L8 (`ListingScreen`: KPIs from B5, Creators from B4, copy deal page link; deal rows open it), L9 (earn card with plain lines, hold days, per-week → per-month estimate, brief points, You qualify ✓/✗, Apply with a pitch, Take disabled when a requirement is unmet; link/code/caption/post via the existing ContractTile), L12. Back/Next are a fixed bottom bar. Phone gaps: no listing edit (L11) and no Requests/Performance tabs on the phone listing page (web has them).
- L-3: L9 (`/studio/deals/[slug]`: gallery, trust line = verified shop + earned badges + the 5+ creators band, brief, "You earn ~৳X" from the terms, plain lines with hold days from `/me`, calculator per week → per month with an "estimate" chip, "You qualify" ✓/✗ from B3, Take (OPEN) / Apply with a pitch (APPROVAL), sample behind its button, after joining DealShare (link, code, caption) + ContractCard (change the code once, add your post)), L10 (cards: "You earn ~৳X", buyer discount, trust, creators band; filters niche / earning / discount over the loaded feed), L12. Gap: "new shops" filter needs a shop age the feed does not send → ledger, not built. Rating ★ on the trust line is not in the creator deal view → not shown (real numbers only).
- L-2: L1 ("Post a listing" = Deals header, Home `sh.postDeal`, ⌘K `pal.net.postDeal`; "Get content made" shows `EarlyAccess` for campaigns, or the campaign brief when OPEN), L2 (pick or add inline; new → B1 with photos shrunk to ≤ 1 MB in the browser), L3 (percent/fixed, discount 0–30 step 5, samples, folded bonus/tier/cap, live "What creators see" + "Your cost, clearly" labelled as an example), L4, L5, L6, L7 (summary rows with Edit; unverified = no market call, local draft + VerificationCard), L8 (`/creators/deals/[id]` shell; KPIs from B5, conversion = orders ÷ human link clicks; recommended picks from `/discovery/creators/recommended`, only while live), L11 (edit = `?id=`; the commission step says better-now / lower-after-7-days), L12, D7, D15. Nothing needs a different decision.
- L-1: L5 (WEBSITE destination + `/go`), L6 (brief), L4/B3 (requirements in `auto_approve`; OPEN take only on a match; APPROVAL shows match/no match), L8/B4–B5 (seller page data), L9 (`/listings/{id}/me` adds brief, qualify list, hold and notice days), L2/B1 (product + photos + listing in one transaction, stock tracking off), D7 (all routes keep the market flag), D16. Choices inside the file: a rule with only the old keys (`min_level`, `districts`) keeps its old auto-approve meaning; one with any new key never auto-approves (L4 "I approve each creator"). "N creators on it" (L10) uses the existing k-anonymous band (`5+`, hidden below 5): no new API. Before verification the market routes stay closed (flag), so the L7 draft of an unverified seller is the web's autosaved draft.

Listings gaps (not built; operator decides):
- L10 "new shops" filter: discovery items carry no shop age or first-published date; needs a field on `MarketPublicListing` (not in B1–B6). Not built.
- L9 trust line rating (★ 4.8 (6)): `/market/deals/{slug}` carries badges, not the review average; not in B1–B6. Not shown.

## Round 2 (fixes after the production walk)

Program: `docs/build/FIXES_R2_PROMPT.md`. Decisions R1–R5 there; D1–D16 and sections 0, 2–4 of `NETWORK_GLASS_PROMPT.md` still apply. One branch/PR per phase; one release in F6.

| Phase | What | Branch / PR | Status |
| --- | --- | --- | --- |
| F1 | Route map and link audit (R5): `scripts/route-audit.mjs`, `ROUTES.md`, crawl both roles, delete catch-alls, redirects, `notFound()` | `r2/f1-routes` / PR #131 | merged 2026-12-14 (7257dd7); audit clean, apex same; crawl in the signed-in pass |
| F2 | Roles, switching, verification (R1–R3) | `r2/f2-roles` / PR #132 | merged 2026-12-14 (3a26149); pytest + web targeted green; walks + shots in the signed-in pass; prod count done |
| F3 | Search and notifications per app (R4) | `r2/f3-palette-bell` / PR #133 | merged 2026-12-14 (6cb4660); pytest 6 + web 41 targeted green |
| F4 | Network pages that do not work yet (D6–D10, SPEC.md) | `r2/f4-network-pages` / PR #134 | merged 2026-12-14 (a875292); web 58 + pytest 2 targeted green |
| F5 | Rich Settings (both apps) | `r2/f5-settings` / PR #135 | merged 2026-12-14 (a223ec8); web 63 targeted green |
| F6 | Finish (full suites once) and release; resume auto deploy | `r2/f6-finish` (ledger) | done 2026-12-14: suites once, released a223ec8, auto deploy resumed; signed-in pass open |

Northflank (paused for Round 2, operator OK 2026-12-14): `ecomsbd-api` disabledCI on and deployment pinned to cfe188f (buildSHA `cfe188f5bec5…`; pinning = CD off; one pod roll, ready 200 throughout); `ecomsbd-worker` is a deployment service (no CI) pinned to cfe188f. Resume in F6: `C:\Users\userw\ecomsbd-retry-ops\rel.py resume` + deploy `{"internal":{"id":"ecomsbd-api","branch":"main","buildSHA":"latest"}}`.

Round 2 gaps (not in this round's scope; operator decides):
- Courier accounts live only in the Workstation: Home's setup step "Connect a courier" and the booking panel in Orders from creators link to `/couriers` (listed R5 exits in `scripts/route-audit.mjs`).
- `/creators/reviews` (seller Reviews & badges) is linked from nowhere; F4's Shop profile is its natural home.
- F2: the "Verified"/"Needs changes" notice goes in-app and by email only; no SMS path exists for network events (adding one is outside "use existing APIs").
- F2: a creator's "city" on the checklist is `audience_districts` (no city column; no migration). A seller's "phone" is the pickup phone or the WhatsApp number (Shop profile now has the WhatsApp field).
- F2: Studios still at NONE from before the personas release can no longer apply, take deals or message until they submit (R3). How many exist is part of the F2 production count (operator OK needed).
- `/pricing`, `/subscription`, `/upgrade` are kept as aliases of `/plans` (outside links may use them); `/quick-order` is the browser extension's target.
- F5 (no API, "Contact support" shown): changing name, email or phone; a channel per notice kind (push/SMS are global switches, categories on/off); a note on creator statements ("Paying creators"); a default "who approves applications" (approval is per deal: OPEN vs APPROVAL, by members who may manage deals).
- F4: Mark as paid keeps method and reference together in the statement's TrxID (40 chars); a separate method column would need a migration.

## Phases

| Phase | What | Branch / PR | Status |
| --- | --- | --- | --- |
| P0 | Glass foundation (no visible change) | `nf/p0-glass-foundation` / PR #121 | gated except signed-in shots; not merged |
| P1 | Shells and landing (web; D1–D5) | `nf/p1-shells` | built, targeted tests pass; final test pending |
| P2 | Honest states (API + web; D2, D7) → Release 1 | `nf/p2-honest-states` | built, targeted tests pass; final test pending |
| P3 | L1 CSS glass on every page (D12) | `nf/p3-glass-l1` | built; P8 pass |
| P4 | Seller screens (D6, D8–D10, D13) | `nf/p4-seller-screens` | built; P8 pass |
| P5 | Creator screens and Shop profile (D5, D11, D13) → Release 2 | `nf/p5-creator-screens` (migration a70001) | built; P8 pass |
| P6 | L2 kit glass on chosen controls → Release 3 | `nf/p6-glass-l2` | built; P8 pass |
| P7 | Phone app (Flutter) | `nf/p7-phone` | built; P8 pass; APK is the operator's |
| P8 | Finish (full suites once) | `nf/p8-finish` (ledger only) | done 2026-12-13 |

## Decisions (final; one-liners of section 2)

- D1 Landing: SELLER → `/home`, CREATOR → `/studio`, always (safe `next=` wins).
- D2 Workstation is its own app: top-bar "Workstation" button ("Set up Workstation · free" until used), "← Network" inside; URLs unchanged; only the "Today in your Workstation" strip on Home.
- D3 No modes: remove Network | Business switch, Business "Turn on" card, `?setup=business`, every `workspace_mode` read; keep column + PATCH; no migration.
- D4 Seller nav: Home · Creators · Deals · Campaigns · Hires · Messages · Payments · Shop profile · Settings.
- D5 Studio nav: Home · Opportunities · Brands · My work · Messages · Earnings · Profile · Settings.
- D6 Money loop inside the network: Deals › "Orders from creators" (list, add with creator code, ship courier/by hand, delivered/returned).
- D7 Honest states from `/me.network_features` (OPEN, EARLY_ACCESS, NEEDS_APPROVAL, PENDING, DECLINED, COMING_SOON); no API call for non-OPEN; errors in UI language.
- D8 Payments = network money only (statements, fees, disputes); COD stays in the Workstation.
- D9 Creators = one screen: Search · Recommended for your deals · Shortlists; empty → "Creators are joining now" + invite link.
- D10 Deals = one screen: Your deals · Requests · Creators · Orders from creators.
- D11 Creator Opportunities = commission deals (live) + paid briefs (early access) together.
- D12 Look: network and Studio light, card-led; Workstation keeps navy; L1 CSS glass everywhere, L2 kit glass on chosen controls; orange buttons carry ink text.
- D13 Home psychology, honest only: "Needs you today", visible progress, reasons, instant feedback, real proof, plain bad news; no fake timers/scarcity/numbers.
- D14 L2 kit glass is polish, never blocks the pilot; pilot may start after Release 2.
- D15 Every new string in English and Bangla; every screen works at 360 px.
- D16 Production: flags only on operator's word; test accounts `is_test`; no prod credentials without asking; check `git log` before overwriting others' files.

## Decisions touched per phase (hard rule 1)

- P0: D12 (glass foundation only, no visible change), D14 (kit is lazy polish, never on first paint), D16 (no prod credentials; files placed by the operator moved, not overwritten). Hard rules 6–8 (kit sync only, no preflight, kit only via kit-entry). Nothing seems to need a different decision.

- P1: D1–D5 (route groups, own app shells, no modes, navs), hard rule 3 (skeleton before /me). Nothing needs a different decision.
- P2: D2 (workstation_used label + Home strip), D7 (network_features, no call for non-OPEN, errors in UI language), D9 (Explore empty states). Nothing needs a different decision.
- P3: D12 (L1 CSS glass: tokens, pills, blur only on topbar/popover/palette/drawer, off under reduced transparency and `data-glass=lite`; orange buttons carry ink text).
- P4: D6 (Orders from creators: list, add with code, ship by courier/by hand, delivered/returned), D8 (Payments = network money), D9 (one Creators screen; `/creators` → Explore), D10 (Deals tabs), D13 (Home: greeting, honest summary, Needs you today, featured/matched creators with reasons). New API `GET /market/seller/overview`.
- P5: D5, D11 (Opportunities = live deals + paid briefs early access), D13 (Studio Home: money pipeline, level, share kit). Shop profile fields + logo/cover (migration a70001, additive).
- P6: D12/D14 (kit only through kit-entry, lazy; lite look first). Toaster + Confirm (the 9 `window.confirm()`), Tabs, Switch, ActionButton (Invite on Home), SlideToConfirm (statement paid), "Kom effect" in both Settings pages. The kit's own dialog is not used: Confirm is a native `<dialog>` with the L1 glass look (focus trap and Escape for free, no kit code on first load).
- P7: D1–D5 on the phone (network tabs, Workstation area, no modes, splash until the profile is known), D13 (phone Homes), G3 (GlassSurface v2, 4 GB tier, Kom effect). One adjustment: in the Workstation the top bar keeps the section title and puts an icon-only "← Network" before it (a labelled pill plus three actions overflows 320 dp); that pill has no live blur so Orders stays at 4 BackdropFilters.

- F2: R1 (role from the first second: CREATOR → Studio start, no role → chooser, a failed intent save shows a retry, never the shop form), R2 ("Switch to {shop}" / "Switch to Creator Studio"; "Become a creator" = `POST /creators` + switch; a seller with a Studio on `/studio…` is switched), R3 (verification on the same columns; `GET /network/access` adds `verification`; `POST /network/verification/submit` checks the checklist; admin Verify / Ask for changes on `/verify` and `/request-changes`, old `/approve` `/decline` and `POST /network/access/request` kept; creators act only when VERIFIED; shop profile/settings endpoints open before verification, the public page still needs the flag), D7 (feature states unchanged; copy "Verify your account to use this" / "In review"), D16 (no prod reads without OK). Nothing needs a different decision.
- F1: R5 (links stay in their app; no catch-alls; old paths redirect; real 404), D9 (Creators = Search · Recommended for your deals · Shortlists; `/creators/discover` merged as a tab), D10 (Requests/Creators tabs kept as pages), D2 (Workstation Settings no longer links the Network's deal settings), D7 (the Recommended tab calls deals APIs only while deals are OPEN). Nothing needs a different decision.
- F5: one Settings page per app with a section list (`?s=`; side list ≥900 px, list then section on phones). Network: Account (AccountSecurity: email/name/phone shown, password via reset, sessions + sign out others), Language, Notifications (push/SMS switches, per-category on/off, quiet hours), Verification, Team, Deal defaults (default commission → `default_terms`), Paying creators (support line), Plan, Privacy and data (exports, deletion), Display (Kom effect), Workstation (Open + Workstation settings). Studio: Account, Language, Notifications, Verification, Receive method, Profile visibility (public stats + leaderboard), Deal preferences (`/discovery/preferences`), Privacy, Display. "Verify your account" → `?s=verification`; checklist receive item → `?s=receive`. Nothing needs a different decision.
- F4: D6 (Deals header "Add an order with a creator code" + "Post a deal", `&add=1` opens the form), D8 (Payments tabs Due now · History · Fees · Disputes; Mark as paid asks method + reference, stored in the 40-char TrxID as "bKash 8N7A…", no migration), D7 (Payments/Disputes get their own not-open copy instead of "Deals"; `/creators/settings` open like Shop profile), D10/SPEC (two-pane Messages for both apps with deal/hire context card, unread marks, list-then-detail on phones; commission offers only in deal chats). Nothing needs a different decision.
- F3: R4 (palette per app: Network actions + creators/your deals/creator orders search + one "Open Workstation"; Studio actions + deals/brands search; Workstation unchanged; bell popover = latest 10 of this app, mark one/all, "See all" in the same frame, live count from the realtime "notifications" topic, fallback poll 60 s), R5 (a notice opens in its app: network `order`/`hire`/`network_access` targets mapped), D7 (deals/explore searched only while OPEN). API: `app=network|studio|workstation` on list, unread-count, read-all (Network/Studio = MARKET, Workstation = the rest). Nothing needs a different decision.

## Baselines (measured in P0)

Measured 2026-12-13 on a scratch worktree (clean `npm ci`, placeholder `NEXT_PUBLIC_*`, no `.env.local`), main `6c4062b` vs P0.
Files: `docs/build/glass-baseline/` (`size-p0.json` is the baseline for later phases: `node scripts/glass-size.mjs --compare ../../docs/build/glass-baseline/size-p0.json`).

| What | main 6c4062b | after P0 | Gate |
| --- | --- | --- | --- |
| Worker gzip (`wrangler deploy --dry-run`) | 2126.57 KiB (11558.02 raw) | 2126.64 KiB | +20 KiB/phase; stop at 2600 |
| First-load JS (`glass-size.mjs`, 107 pages) | `/` 389.21 · `/sign-in` 407.28 · `/home` 440.13 (max) · `/dashboard` 421.21 · `/creators` 419.12 · `/studio` 422.10 · `/terms` 173.37 KiB | +0.00 on 106 pages; `/feedback` +0.08 (*) | glass +0; network +8 |
| First-load CSS | 6.55 KiB (app pages), 8.14 (`/terms`) | +0.15 every page (`.glass-lite`, layer, disabled fix) | +4 |
| Phone profile lite (`glass-check.mjs profile`, 3 runs median, ms) | `/` FCP 592 LCP 4756 TBT 1678 · `/sign-in` 1352/1352/1191 · `/terms` 1724/1724/1037; CLS 0 | same build reruns swing ±10 % (**) | lite ±5 %, CLS 0 |
| Phone profile full | `/` 732/4596/1675 · `/sign-in` 1296/1296/1193 · `/terms` 1636/1636/1175; CLS 0 | — | full FCP ≤ lite +10 % |
| Apex redirects | `workspaceRoutes()` 37 paths (sha256 of sorted JSON `b823fa2c08f4`); site `_redirects` 90 rules (51 dynamic), sha256 `d76aadaae019` | `_redirects` and `_headers` byte-identical | same before/after P1 |
| `.btn` uses | 593 in 113 files (word `btn` in .ts/.tsx under app, components, lib; kit excluded) | — | — |

(*) `app/(app)/feedback` imports `package.json` for the version, so the whole file is in its client chunk; it grows with every script/dependency line. Not glass code. A later phase can import only the version.
(**) The 5 % phone gate is under this laptop's noise: the same P0 build gave `/sign-in` lite FCP 1292 then 1420 ms. main itself fails "full FCP ≤ lite +10 %" on `/` (732 vs 592) with no kit at all. For P3/P6: run base and head back to back, `--runs 7`, and judge medians; the gate script applies a 50 ms floor.

## P8 gate (2026-12-13, run once each)

| Check | Result |
| --- | --- |
| Web typecheck (`tsc --noEmit`, clean `.next`) | 0 errors |
| Web `npm test` | 343/343 |
| `next build` + OpenNext build | OK (Next 16.4.6, OpenNext 1.20.18, wrangler 4.166.0 = lock) |
| OpenNext dry-run (`wrangler deploy --dry-run`) | 11440.82 KiB raw / **2113.55 KiB gzip** (main 2126.57: −13 KiB; Free plan limit 3072) |
| First-load JS (`glass-size.mjs` vs main 6c4062b, 110 pages) | **+10.6 KiB on most app pages**, max +24.9 `/creators/deals`, `/studio` +16.5, `/terms` +0.26; 3 new pages. Over the "+8 network" budget: see open items |
| First-load CSS | +2.15 KiB every page (gate +4) |
| Backend pytest (SQLite, local) | 1933 + 2329 passed, 6 skipped (run in two parts: `-x` stopped at `test_inventory_v2`, whose backfill test needs `backend/` as CWD for alembic's `migrations` path, as in CI: 23/23 from a clean folder). One real failure: `test_v6_naming` read `(app)/campaigns/page.tsx`, moved by P1 into `(workstation)` → fixed on P1 and merged forward; 5/5. PostgreSQL run: CI |
| `flutter analyze` | no issues |
| `flutter test --exclude-tags perf` | 858/858 |
| `flutter test --tags perf --concurrency=1` | 9/9 |
| Site gate (`tests/e2e`, 63 + hero-fold 10) against local `wrangler dev` + mock site-config | 73/73 |
| Apex routes | 37 paths, `b823fa2c08f4` (same); site `_redirects` same 90 rules (order only), `_headers` byte-identical |

Open items (not blocking, D14): first-load JS is ~2.6 KiB over the +8 network budget on app pages (shared strings and shells) and +24.9 on `/creators/deals` (orders tab, courier booking reuse); a later pass can split `network-strings` per app and lazy-load the Orders tab. Phone profile (FCP/TBT lite/full) and signed-in screenshots were not run (operator login).

## Operator actions

- [ ] Signed-in screenshots (P0 gate): start the local app with the production PUBLIC values (`NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_API_BASE_URL`: none of the local env files has them), then from `apps/web` run `node scripts/glass-login.mjs --base http://localhost:3000` and sign in to the TEST shop. It saves `qa-output/.auth.json`. Playwright is not an app dependency: `npm i --prefix <dir> playwright@1.57.0`, then set `PLAYWRIGHT_MODULE=<dir>/node_modules/playwright` and, if needed, `CHROME_PATH=%LOCALAPPDATA%/ms-playwright/chromium-1243/chrome-win64/chrome.exe`.
- [x] Merge and deploy: operator chose "all phases now, test once, then deploy" (S1); Northflank token + wrangler approved for this release only.
- [ ] Android release build and 5 screens on a 2–3 GB phone (seller Home, Creators, Deals, Workstation Orders, Studio Home); no APK was built here.
- [ ] R2 CORS for creator photos if they come from R2 (rule for https://app.ecomsbd.com) so clear glass can show them; without it the photo is just left out of the glass.
- [ ] Decide whether "Kom effect" starts ON for the pilot (today it starts off; phones under 4 GB are reduced anyway).
- [ ] Signed-in screenshots (see the first item) are still owed.
- [ ] R2 F1 crawl: put the production PUBLIC values in `apps/web/.env.local` (`NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_API_BASE_URL`), start the app, then from `apps/web` run `node scripts/glass-login.mjs --out qa-output/.auth-seller.json` (TEST seller) and `--out qa-output/.auth-creator.json` (TEST creator). Then `node --experimental-strip-types scripts/route-crawl.mjs --role seller --auth qa-output/.auth-seller.json` and the same with `--role creator`.

- [ ] R2 F2 walks (after the F1 sign-ins): sign up a new TEST seller and a new TEST creator (EN and BN), finish the checklist, Submit, then Verify on `/admin/access-requests` ("Verification") and confirm the first gated action unlocks. Screenshots 360/1440 EN/BN of the chooser, the verification card and the admin page.
- [x] R2 F2 production count: done 2026-12-14 (see the session log).

## Session log

- 2026-12-13 S1: program files moved into `docs/build/` + `docs/design/network-first/` (first commit of the P0 branch, not a separate commit on main); ledger created. P0: patch v2 applied (clean) + lock; kit synced 03e26e0 (39 files, verify OK); glass-size/check/login scripts + boundary test; baselines above. Fix on top of the patch: `button:disabled` unlayered again (the patch's `@layer app-base` let `.choice`/`.tabbar__tab`… cursor:pointer win on disabled buttons). Secret scan: KIT_LOCK.json sha256 of `tokens.ts` was flagged as generic-api-key, so it got a narrow allowlist entry (path AND value). Gate: typecheck 0, targeted tests 25/25, next build + site:build OK, Worker +0.07 KiB, JS +0 (`/feedback` +0.08 = package.json), CSS +0.15, 32/32 public screenshots pixel-identical, `_redirects`/`_headers` identical. Open: signed-in shots (operator), merge.
- 2026-12-13 S1 (cont.): operator: "finish everything, test once, then deploy" → all phases now, one test pass, one release. P1 (`nf/p1-shells`): route groups (seller/studio/shared/workstation), AppLayout/SharedLayout, nav per app, ← Network / Your apps, landing D1, modes removed (D3), App settings pages; apex path set unchanged (37, b823fa2c08f4); targeted tests pass. P2 (`nf/p2-honest-states`): API `app/network/features.py` + `/me.network_features`, `workstation_used` (6 pytest pass); web `lib/features.ts`, NetworkGate/GatedAction/FeatureGate, EarlyAccess (SellerCampaigns.dc.html), message_bn, Explore empty states, Workstation label/strip; 51 targeted web tests pass.
- 2026-12-13 S1 (cont.): P3 L1 CSS glass; P4 seller screens + `GET /market/seller/overview` (2 pytest); P5 shop profile (a70001 round trip on postgres:16) + Studio Home; P6 kit wrappers, Confirm/Toaster (9 confirms), Kom effect; P7 phone (network tabs, Workstation area, Homes, Glass v2, 4 GB tier, Kom effect; 37 shell tests, glass v2 tests, budget ≤ 4). P8 once: see "P8 gate". CI on the stacked PRs (#122–#128) found two format checks (ruff on the P4 test, dart format on the P7 harness) and the naming test: fixed on the branch that introduced each and merged forward (merge commits, no rebase). Trap: Windows `write_text` turned six LF files CRLF in P3–P5 (normalised in P6); Git Bash rewrites `HOME_EN_PATH=/` into a Windows path for node (`MSYS_NO_PATHCONV=1 MSYS2_ENV_CONV_EXCL='*'`).
- 2026-12-14 R2 S1: FIXES_R2_PROMPT.md placed in `docs/build/`; Round 2 table. Operator OK → Northflank paused (API CI off + pinned cfe188f; worker pinned). F1 (`r2/f1-routes`): `scripts/route-audit.mjs` (links from nav.ts, QUICK_ACTIONS, href, router.push/replace, notification route maps; resolved against `app/` + next.config redirects; app of a file from the import graph) found 3 unknown paths, 7 app exits, 10 orphan pages. Fixed: automation run → `/orders/{id}` (no such page) now `/orders?order=`; Workstation Settings' link into the Network removed; both `[...section]` catch-alls, the `/creators` client redirect page and StudioPlaceholder deleted; config redirects `/creators` → Explore, `/creators/discover` → `?tab=recommended`; Explore has the D9 tabs (Recommended = the old Discover, D7-gated). `docs/build/ROUTES.md` written (111 pages, 25 redirects). `tests/route-audit.test.mjs` (in `npm test`); targeted tests 42/42 (7 files incl. route-audit), typecheck 0, eslint clean; apex 37 / b823fa2c08f4. Local `next dev`: `/creators` 307 → Explore, `/creators/discover` 307 → `?tab=recommended`, `/creators/nope`, `/creators/foo/bar`, `/studio/nope` 404. Crawl (`scripts/route-crawl.mjs`) not run: no signed-in sessions and no PUBLIC env locally (operator action).
- 2026-12-14 R2 S2: F2 (`r2/f2-roles`, stacked on F1). API (ded7e74): verification view/checklist/submit, creator gate = APPROVED, new Studio starts NONE, admin `/verify` + `/request-changes` + NONE/test filters + `missing`, notice/email copy without review time, shop profile endpoints open before verification (deadlock found: the checklist could not be finished without the flag). Web (aeab12c): sign-in intent retry, RoleChooser, avatar menu switch/"Become a creator", AppLayout switch, VerificationCard on both Homes + both Settings, Access.tsx without "Request access", shop phone field, admin page "Verification". Tests: pytest network_access/features/matrix 15, creator_growth/market_deals/market_supply/shop_profile 108, hires parity 1; web 102 across 19 files (new `tests/roles-verification.test.mjs`; stale F1 path in features.test fixed); typecheck 0; eslint clean; route audit 0/0/0. Not run: walks and shots (no sign-ins), prod count (needs OK).
- 2026-12-14 R2 S3: sign-ins still missing (no `qa-output/.auth*.json`); operator: finish all phases, sign in and test once at the end. Signed-in gates of F1–F5 move to F6.
- 2026-12-14 R2 S3 (cont.): F3 (`r2/f3-palette-bell`, on F2). API: `?app=` filter on `/notifications`, `/unread-count`, `/read-all` (service `app_clauses`); pytest notifications 6/6 targeted. Web: `lib/palette.ts` (actions/pages/sources per app, EN+BN), CommandPalette per app (copy-my-link in place, `&add=1` opens Add order), bell popover in the Topbar, `useShellApp()` so `/notifications` lists the frame's app, `hrefFor(n, app)` + missing market targets (earnings, money, disputes). `tests/palette-bell.test.mjs` 7 + shells/roles/route-audit/notification-labels: 41/41; tsc 0; eslint clean; route audit 0/0/0.
- 2026-12-14 R2 S3 (cont.): F4 (`r2/f4-network-pages`, on F3). Payments page in four tabs (`StatementsCard` states/expanded), pay method + reference (`paidRef`), API `MarkPaidPayload.trx_ref` max 40 (was 60 > column 40: a long TrxID was a 500). Messages: `DealInbox` two panes + `ContextCard` + phone list/detail CSS. Hires/Campaigns empty states with how-to-start + "Hire a creator". Gate: payments screen copy. Shop profile: category suggestions from `/market/categories`; save path read end to end (PATCH trims/validates, images need R2 in prod); Studio Brands already shows logo/cover/about/city/links. `tests/network-pages.test.mjs` 6; web targeted 58/58; pytest market_money 2; tsc 0; eslint clean.
- 2026-12-14 R2 S3 (cont.): F5 (`r2/f5-settings`, on F4). `lib/app-settings.ts` (sections, `percentToBps`, EN+BN), `components/AppSettings.tsx` rewritten (reuses AccountSecurity, PrivacyData, ReceiveMethodCard, LeaderboardCard, FeedSettings now exported), settings CSS. `tests/settings-r2.test.mjs` 5; web targeted 63/63; tsc 0; eslint clean; route audit 0/0/0.
- 2026-12-14 R2 S3 (cont.): production count (operator-approved read-only: read-only transaction, 30 s timeout, counts only, is_test excluded): creator sign-ups (signup_intent CREATOR) 1; of them owning a SELLER shop 1 (shop used = has a product, order or deal: 0; unused: 1). CREATOR workspaces by state: REQUESTED (in review) 1; NONE 0, APPROVED 0, DECLINED 0. Nothing changed or deleted. F6 gate run once: web `npm test` 374/374, tsc 0; backend pytest 1942 + 2332 + 22 passed, 6 skipped (three parts, SQLite); the only failure is the known CWD-bound `test_inventory_v2` backfill test (needs `backend/` as CWD, where the operator's `backend/.env` breaks Settings; CI PostgreSQL ran it green on all five PRs). Flutter unchanged (not run).
- 2026-12-14 R2 S3 (cont.): F6 release (manual procedure, no migration): API build noted-bag-834 of a223ec8 → api then worker 10:24 UTC (new pod boot 53 s, ready 200 at_head a70001 throughout, 17/17); web OpenNext build of a223ec8 (lock 6854afc4) uploaded as ecomsbd-web fd31d1b1 and deployed 100% 12:43 UTC; smoke `smoke_r2.py` 33/33 (changed pages, /creators → explore 307, /creators/discover → ?tab=recommended 307, new API paths 401 without a session); 10-min watch 84/84 at 200. Resumed: API disabledCI off + CD deploy {branch main, buildSHA latest}; worker CD deploy latest (both rolled a pod, ready 200, a223ec8). Tools: `C:\Users\userw\ecomsbd-retry-ops\` (rel.py MAIN_SHA a223ec8; backup rel.py.bak-cfe188f).
- 2026-12-14 L S1: LISTINGS_PROMPT.md moved into `docs/build/`, the three screens into `docs/design/network-first/` (first commit of `ls/l1-backend`). Sign-ins still missing (`qa-output/.auth-*.json`): per the operator's Round 2 rule, all phases are built first and the signed-in pass runs once at the end. L-1: `app/market/listing_extras.py` (requirements, brief, https URL), `ListingService.create_with_product` + `POST /market/listings/with-product` (multipart `data` JSON + `images`), PATCH takes `destination_url`/`brief`, publish checks the URL, WEBSITE refused as a shop default; take refuses unmet requirements (`MARKET_NOT_ELIGIBLE`, reason `requirements`, `unmet`); applications carry `requirements` {ok, unmet, checks} for the seller; `/listings/{id}/me` adds brief, destination, requirements, qualify, hold_days, notice_days; `GET /market/listings/{id}/creators` (B4) and `/performance?weeks=` (B5: totals incl. human clicks 30 d, Dhaka weeks, order hours); `/go` WEBSITE redirect (B6) + public deal `order_on`; web `goTarget` accepts the https page on REDIRECT and now refuses `//host` paths (an older gap found by the new test).
- 2026-12-14 L S1 (cont.): Northflank paused before the L-1 merge (`C:\Users\userw\ecomsbd-retry-ops\pause_l.py`: API disabledCI on + both services pinned to a223ec8b; the worker's deployment names the API as its build source; ready 200 throughout). L-2: `lib/listings.ts` (draft, payloads, estimates, strings EN+BN), `components/listings/ListingWizard.tsx` + `ListingSeller.tsx`, `deals/[id]` shell (SHELL_ROUTES), deal cards open the listing, palette results open it too; `tests/listings.test.mjs` (in `npm test`); `seller-screens` test follows the wizard into its component; ROUTES.md rewritten by the audit.
- 2026-12-14 L S1 (end): #137–#140 merged in order (merge commits; stacked PRs retargeted to main). Stop reason 1: the saved test sign-ins are missing when the signed-in pass is due, so no release. Northflank stays paused (pre-approved for this run).
- 2026-12-15 L S2 (operator: test-shop filter, then release; "baki kaaj sesh koro, test pore korbo"): PR #142 `app/market/visibility.py` `hidden_listing_ids(db, viewer)`: listings of `tenants.is_test` shops are left out of Opportunities (`/discovery/feed|search|similar`), creator `/market/deals` + `/market/deals/{slug}`, the creator read of `/market/listings/{id}`, and the public site (`/public/market/deals`, deal page + similar, storefront items, seller pages) for real creators and visitors; test workspaces still see them (as Explore). `/go` and the seller's own reads are not filtered. Test `test_market_test_shops.py` + 13 related green; CI green. #142 then #141 merged → main 6e853ed (diff from c63765c = only these two).
- 2026-12-15 L S2 sign-ins: `glass-login.mjs` windows (1280×860) did not fit the operator's 1366×768 screen (the form's lower half was off-screen, the page did not scroll); the script also saved too early when the page went to Google (fix kept local in the scratchpad: wait for the app's own origin, maximized window). Google sign-in from localhost does not come back (Supabase redirect allow-list); the production API refuses Origin http://localhost:3000 (CORS 400), so a local web cannot be walked against production without an operator decision. Sign-up check on app.ecomsbd.com (operator's ask): code mail in 6 s, verify → /home → "Create your shop"; a throwaway seller login (no shop, not is_test) is in git-ignored `.env.l5-release.local`. Seen: the "Continue with Apple" button renders as an empty white box on sign-in and sign-up (local and production).
- 2026-12-15 L S2 release (UTC 12-14): paused state confirmed (API disabledCI+CD, worker pinned, a223ec8). The API pod restarted by itself ~18:48 (same build; 503 "no healthy upstream" while it booted, then 200). pg_dump 18:55 → `C:\Users\userw\ecomsbd-backups\ecomsbd-prod-public-pre-a71001-20261214T185528Z.dump` (outside the repo; 215 tables, 89 s). Build towering-stem-7182 (6e853ed). alembic a70001→a71001 7.6 s (old API 200 ahead). api+worker 18:59: boot 28 s, at_head a71001 at +46 s, 15/15 ready 200. API smoke 11/11. Web OpenNext build (lock 6854afc4) → ecomsbd-web c4cb2072 100% 19:03:10. After 2 min: resume (API disabledCI off + CD main latest; worker CD latest; one pod each, ready 200, 6e853ed). Smoke `smoke_l5.py` 20/20 (changed pages, new API paths 401 without a session). Site: `/go` (B6 WEBSITE redirect) runs in the ecomsbd-site Worker, last built from 1ae9e62; trial build of 6e853ed vs live: text same on 11 pages, pixels same at 1440 and 360 (only /deals' data message differs) → ecomsbd-site 91356859 100% 19:16. 10-min watch 76/76 at 200. Tools: `C:\Users\userw\ecomsbd-retry-ops\` rel_l5.py, resume_l5.py, smoke_l5.py, watch_l5.py.
