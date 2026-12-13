# ecomsbd — Network-first + Glass program (v1, checked 2026-12-13 on main 6c4062b)

This one file replaces the "Network-first app" WP prompt and the order of phases in
GLASS_PROMPT.md. It holds the product decisions, the checks already done, the rules and
every phase. Claude Code reads it in parts (see Prompt B).

Put these in the repo before the first session (one commit on main, docs only):
- this file → `docs/build/NETWORK_GLASS_PROMPT.md`
- `glass-g0.patch` (v2) → `docs/build/glass-g0.patch` (replaces v1)
- `GLASS_PROMPT.md` (the glass plan of 2026-12-11, unchanged) → `docs/build/GLASS_PROMPT.md`.
  This file overrides its phase order and the points in section 1.
- the design pack → `docs/design/network-first/` (SPEC.md, canvas.json, 9 `.dc.html` files)

Then paste **Prompt A** (end of this file). After every "Checkpoint saved", start a new
session and paste **Prompt B**.

---

## 0. Product intent (the single source of truth; check every change against it)

1. ecomsbd's main product is the network between F-commerce sellers and content creators:
   commission on delivered orders (V5); paid creator work through campaigns, direct hire
   and swarm (V6); creator channel-style profiles with verified stats and rate cards;
   seller shop profiles that creators browse.
2. A seller signs in and lands on the Seller Dashboard, which is the network.
3. The old seller workstation stays 100% intact (orders, courier, COD, inventory, profit,
   automation, SMS, order inbox …) but is its own app: a small "Workstation" button in the
   top bar opens it, and "← Network" comes back. It is never mixed into the network nav.
4. A creator signs in and lands on Creator Studio, with its own look.
5. The seller SaaS (Workstation + plans) is the upsell; a paid plan lowers marketplace fees.
6. Payments are platform-managed: DIRECT now (seller pays creator, ecomsbd keeps the
   accounts); ESCROW later, when a licensed partner is signed.

## 1. What was checked before this prompt was written

Run on a copy of the repo at main `6c4062b` (Personas release), 2026-12-13.

| Check | Result |
| --- | --- |
| Glass patch v1 (from 2026-12-11, base 65e49f3a) on today's main | Does NOT apply: `globals.css` (new Personas CSS at the end) and `package.json` (test list gained `tests/personas.test.mjs`) |
| Glass patch v2 (attached) on a fresh clone of main | Applies cleanly with plain `git apply` |
| v2: `npm install` | OK (633 packages) |
| v2: `node scripts/glass-kit.mjs sync <kit> 03e26e0`, then `verify` | 39 files synced and match upstream |
| v2: `npm run typecheck` | 0 errors |
| v2: `npm test` | 319 / 319 pass (318 + `glass-kit.test.mjs`) |
| v2: `next build` (CI placeholder env) | OK |
| v2 vs main, built client assets | JS gzip 872.2 → 872.3 KiB; CSS gzip +0.13 KiB; kit not in any chunk yet (no page imports it) |
| v2: `eslint` on the glass files | clean. `eslint .` also reports `shell-routes.d.mts` parse error: it is on main already; CI does not run lint |
| Kit external imports | only `react`, `react-dom`, `@ui-sdk/react/*`: covered by the patch's pinned deps |
| Kit `index.ts` exports | GlassButton, GlassActionButton, GlassTabs, GlassBadge, GlassSlideToConfirm, GlassCard, GlassButtonGroup, GlassLens, GlassPopup*, GlassLayer … NOT GlassDialog/createConfirm, GlassToaster, GlassSearch, GlassSelect, GlassDateReel, Switch: import those from their own files (`glass-dialog`, `glass-toast`, `glass-search`, `glass-select`, `glass-date-reel`, `controls/Switch`) in `kit-entry.ts` |
| Orders from creators, existing API | `GET /v1/orders?via_creator=true` lists creator orders with their creator; order create takes `creator_code`; `/consignments` records a parcel sent by hand and what happened to it; `POST /market/attributions` tags a creator; claims exist. Phase P4 needs almost no new backend |

What v2 changes from v1:
1. Rebased onto today's `globals.css` and test list.
2. `components/glass/runtime.ts`: no `setState` inside an effect (fails
   `react-hooks/set-state-in-effect`); a module-level `started` flag instead.
3. Brand tone uses ink text, not white: white on `#ff4500` is 3.4:1, ink `#11161d` is 5.3:1
   (`.glass-lite--brand` and `tones.ts`). The public site already does this.
4. `package-lock.json` is NOT in the patch: run `npm install` and commit the lock
   (CI uses `npm ci`).

Corrections to GLASS_PROMPT.md (this file wins where they differ):
- Its G2 list "pages (app)/creators, network, studio, campaigns, inbox" is wrong:
  `/network` is the Workstation's risk page, `/campaigns` the Workstation's offer
  campaigns, `/inbox` the order inbox. The seller↔creator screens are the `(seller)` and
  `(studio)` route groups made in P1, plus `components/hire/*`, `components/market/*`,
  `components/network/*`.
- `.btn--primary` today is white on orange (3.4:1). In G1 it becomes ink on orange.
- `.btn` has 597 uses in 119 files today (not 569 / 113). Re-measure every baseline in P0.

Root causes already found by the code audit (fix these, do not re-investigate):
- One signed-in frame for all products: `app/(app)/layout.tsx` → `components/shell.tsx`;
  nav from `lib/nav.ts navFor(kind, market, hire, mode)`; `FULL` mode = workstation nav.
- Landing: `app/page.tsx` always `/dashboard`; `lib/signup.ts landingFor`;
  `/dashboard` → `/home` only in NETWORK_SIMPLE (`dashboard/page.tsx:110-113`).
- Wrong-nav flash: `ShopGate` renders the shell before `/me` (`ShopSetup.tsx:525-529`);
  `lib/me.ts` defaults kind SELLER and mode FULL; switcher shows `?` and `—`.
- Campaigns error: approval writes the shop's `hire_enabled`, so `/me.hire_available` is
  true while global `hire_campaigns_enabled` is off → 403 `HIRE_DISABLED`; `lib/api.ts:97`
  always shows `message_en`.
- Explore: "No creator matches. Remove a filter." (`lib/hire-explore.ts:118`) shown with no
  filters; zero results are real (real shops never see test creators).
- Flutter: same modes in `features/shell/shell_tabs.dart`, `business_mode_card.dart`.

## 2. CEO decisions (final; do not re-open, do not "improve" them away)

- D1 Landing: SELLER → `/home`, CREATOR → `/studio`, always (a safe `next=` still wins).
- D2 Workstation = its own app. Top-bar button "Workstation" (label "Set up Workstation ·
  free" until the shop has used it), "← Network" inside it. All Workstation URLs stay as
  they are. Nothing from it on network screens except the "Today in your Workstation"
  strip on Home, shown only when the shop uses the Workstation.
- D3 No modes. Remove the Network | Business switch, the Business "Turn on" card,
  `?setup=business` steps and every `workspace_mode` read. Keep the column and the PATCH
  endpoint for old app builds; no migration.
- D4 Seller nav, exactly: Home · (Work with creators) Creators · Deals · Campaigns · Hires ·
  Messages · (Money and shop) Payments · Shop profile · Settings.
- D5 Studio nav, exactly: Home · Opportunities · Brands · My work · Messages · Earnings ·
  Profile · Settings.
- D6 The money loop closes inside the network: Deals › "Orders from creators" lists
  creator orders, adds an order with a creator code, ships by courier or by hand, and
  marks delivered/returned. A seller never needs the Workstation for creators to get paid.
- D7 Honest states: every network feature is OPEN, EARLY_ACCESS, NEEDS_APPROVAL, PENDING,
  DECLINED or COMING_SOON, from one field `/me.network_features`. A screen never calls an
  API for a feature that is not OPEN, and never shows an API error for a switched-off
  feature. API errors show in the UI's language.
- D8 Payments = network money only (statements, fees, disputes). COD stays in the
  Workstation.
- D9 Creators = one screen: Search · Recommended for your deals · Shortlists (Explore and
  Discover merged). Empty list → "Creators are joining now" + invite link.
- D10 Deals = one screen: Your deals · Requests · Creators · Orders from creators.
- D11 Creator Opportunities = commission deals (live) and paid briefs (early access) in one
  place.
- D12 Look: network and Studio are light and card-led; the Workstation keeps its navy
  frame. Glass (L1 CSS) on every app; kit glass (L2) only on chosen controls. Orange
  buttons carry ink text.
- D13 Home psychology, honest only: open tasks first ("Needs you today"), visible progress
  (7 / 30 days, goals like "2 of 5 joined"), a reason on every suggestion, instant
  feedback on every tap, proof from real data only, bad news said plainly. No fake timers,
  no made-up scarcity, no invented numbers.
- D14 Kit glass (L2, WebGL) is polish: it never blocks the pilot. The pilot can start after
  Release 2.
- D15 Every new string in English and Bangla. Every screen works at 360 px.
- D16 Production: flags change only when the operator says; test accounts are `is_test`;
  never use production credentials (service-role key, admin APIs, DB writes) without
  asking in chat; never overwrite a file you did not create without checking `git log`.

The design for D1–D13 is in `docs/design/network-first/`: `SPEC.md` (what each screen
holds and which API feeds it) and the `.dc.html` source of each screen (exact copy,
colours, layout). Build to it. Sample names and numbers in the design are made up.

## 3. Working rules (credit-safe)

- Ledger: `docs/build/PROGRESS_NETWORK_GLASS.md`: Now line, phase table, decisions,
  operator actions, one log line per session. It is your memory between sessions.
- One branch and one PR per phase (`nf/p0-glass-foundation`, `nf/p1-shells` …). Merge when
  CI is green. After each phase: update the ledger, write "Checkpoint saved — start a new
  session with Prompt B", and stop.
- Read narrowly: grep and line ranges. Read a screen's `.dc.html` only when building that
  screen.
- NEVER open these kit files: `engine.ts`, `dom-snapshot.ts`, `glass-popup.tsx`,
  `glass-sweep.ts`, `glass-wave-*.ts`, `controls/glass/runtime.ts`. For a component's props
  read only its section in `https://liquidglass.onemorethink.dev/docs/<page>.md`.
- Tests: only the targeted tests of the files you touch. Full suites ONCE, in P8. Pipe long
  output through `tail -n 30`.
- Moving files: `git mv` first, in its own commit, then edits, so review stays readable.
- Screenshots: only the pages the phase changed; 360×800 and 1440×900; EN and BN; to
  `qa-output/<phase>/` (git-ignored). Look at them before you call a phase done.
- Signed-in pages: the operator runs `node scripts/glass-login.mjs` once (written in P0);
  it saves `qa-output/.auth.json`. Never ask for a password.
- Releases follow the operator's procedure: pause Northflank auto-build → merge →
  `pg_dump` → build, then migrate right after → API/worker → web → wait 2 min → resume CI →
  light smoke (each changed URL once, 2 s apart). Note the rollback id; watch 10 minutes.
  Never run the 63-test site gate or any load test against production (1102 outage).

## 4. Hard rules

Network-first (anti-drift):
1. Before writing code in a phase, list the D-decisions it touches in the ledger and check
   the change against them. If something seems to need a different decision, stop and ask.
2. No screen may show the Workstation's nav, Orders, Couriers or COD inside the network
   shell, and no screen may show the network's nav inside the Workstation shell.
3. No nav, no shop name and no brand is drawn from defaults before `/me` answers.
4. URLs that exist today keep working (route groups do not change URLs). Do not reuse
   `/network` (Workstation risk page) or the `(network)` route-group name (public pages).
5. Workers Free CPU (10 ms): signed-in pages stay client-rendered or prerendered; no new
   server rendering on the app Worker.

Glass kit (from GLASS_PROMPT.md, unchanged unless noted):
6. Install and update the kit only with `node scripts/glass-kit.mjs sync <checkout> 03e26e0`.
   Never the shadcn CLI; never edit `components/liquid-glass/` (`npm test` checks it).
   Customise only through props, classes from `tones.ts` and `--glass-tint`.
7. No global Tailwind preflight. Tailwind scans only `components/liquid-glass` and
   `components/glass`. Never add `@source` for `app/`.
8. Kit code only through `components/glass/kit-entry.ts`, loaded lazily by `runtime.ts`.
   Never import `@/components/liquid-glass` from a page or a server component
   (`tests/glass-boundary.test.mjs`, written in P0, enforces it).
9. Every label goes to the kit as an element, never a bare string (Bangla conjuncts).
10. Glass on controls; panels stay plain. Clear glass only over colour or imagery; over
    flat surfaces `material="tinted"` with a tone. Rows 40 or 48 px; glass buttons ≥ 8 px
    apart. One ActionButton per screen; one sweep in the whole app. Return the real
    promise to onAction/onConfirm, never a timer.
11. At most 8 kit glass views on screen. No kit inside table rows, list rows or repeated
    cards: those keep L1 `.btn`.
12. `backdrop-filter` only on fixed or overlay surfaces (top bar, drawers, popovers,
    menus, palette, bulk bar, modals), inside `@supports`, dropped under
    `prefers-reduced-transparency` and `html[data-glass="lite"]`.
13. Text on glass ≥ 4.5:1, measured on the screenshots.

## 5. Baselines and gates

Measure in P0 (after the patch, before any visible change) and write them in the ledger:
- Worker gzip: `npx opennextjs-cloudflare build` then
  `npx wrangler deploy --dry-run --outdir /tmp/wo`. Gate per phase: +20 KiB at most; stop
  and report if the total passes 2600 KiB (limit 3 MiB).
- First-load JS and CSS per page: `scripts/glass-size.mjs` (P0). Gate: glass phases JS +0
  and CSS +4 KiB at most per page; network phases JS +8 KiB at most per page.
- Phone profile: `scripts/glass-check.mjs` (Playwright; 360×800, CPU 6×, 1.6 Mbps / 150 ms).
  FCP, LCP, CLS, long tasks, TBT, in lite and full. Gate: lite within 5% of baseline; CLS 0
  in both; full FCP within 10% of lite.
- Apex redirects: the set of workspace paths that `workspace-routes.mjs` gives
  `next.config.ts` and `scripts/site-build.mjs` must be the same before and after P1.

## 6. Phases

Order: P0 → P1 → P2 (Release 1) → P3 → P4 → P5 (Release 2, pilot may start) → P6
(Release 3) → P7 (phone) → P8 (finish). One session per phase; split a phase into a/b
sessions only if it will not fit, and say so in the ledger.

### P0 — Glass foundation (no visible change)
1. `git apply docs/build/glass-g0.patch`; `npm install` in `apps/web`; commit the lock.
2. Clone the kit to a temp dir at `03e26e0`; `node scripts/glass-kit.mjs sync <dir> 03e26e0`;
   commit `components/liquid-glass/` with `KIT_LOCK.json` and `LICENSE`.
3. Write `scripts/glass-size.mjs`, `scripts/glass-check.mjs`, `scripts/glass-login.mjs`
   (as GLASS_PROMPT.md describes); record all baselines (section 5).
4. Add `tests/glass-boundary.test.mjs` (fails on any import of `components/liquid-glass`
   outside `components/glass`).
5. `CLOUDFLARE.md`: correct the bundle size line to the measured number.
Gate: typecheck, targeted tests, `next build`, `npm run site:build`; Worker delta < 1 KiB;
first-load numbers unchanged; screenshots of `/`, `/sign-in`, `/terms`, `/deals` and 4
signed-in pages identical to main.

### P1 — Shells and landing (web; D1–D5, hard rules 1–5)
1. Inside `app/(app)/` make nested route groups and `git mv` pages into them (URLs do not
   change): `(seller)` = `home`, `creators/**`; `(studio)` = `studio/**`; `(shared)` =
   `team`, `notifications`, `feedback`, `plans`, `pricing`, `subscription`, `upgrade`;
   `(workstation)` = every other route there today (`dashboard`, `orders`, `money`, …).
2. `app/(app)/layout.tsx` keeps only the providers (Session, Shop, Access, Realtime). Until
   `/me` answers it shows a neutral skeleton: no nav items, no shop name, no brand words.
   It may draw the right shell at once from `localStorage['ecomsbd.kind']` and confirm when
   `/me` answers. Remove ShopGate's "render children before /me" path for the shell.
3. Shells in `components/shells/`: `NetworkShell` (light sidebar, brand "ecomsbd", D4 nav,
   top bar with search, Workstation button, notifications, language, avatar),
   `WorkstationShell` (today's navy `Shell`, brand "ecomsbd Workstation", today's `NAV`
   minus "Creators", "Risk & network" relabelled "Risk check", "← Network" in the top bar),
   `StudioShell` (purple, brand "Creator Studio · by ecomsbd", D5 nav). Shared top-bar
   parts live once. The `(shared)` group uses the shell of the app the user came from
   (`sessionStorage['ecomsbd.app']`, default Network for sellers, Studio for creators).
4. Each group layout guards kind: a CREATOR workspace in `(seller)` or `(workstation)` goes
   to `/studio`; a SELLER workspace in `(studio)` goes to `/home`.
5. Landing (D1): `app/page.tsx`, sign-in without `next`, and shop switch land on
   `homeHref(kind)`. `/dashboard` no longer redirects anywhere: it is the Workstation home.
6. D4 URLs: Creators `/creators/explore`, Deals `/creators/deals`, Campaigns
   `/creators/campaigns`, Hires `/creators/hires`, Messages `/creators/inbox`, Payments
   `/creators/money`, Shop profile `/creators/settings` (relabelled "Shop profile" until
   P5), Settings → new `/creators/account` (language, notifications, team, plan, a line
   "Courier, SMS and other Workstation settings are in the Workstation", sign out).
   D5: Studio Settings → new `/studio/settings` (same parts, no Workstation line).
7. Workstation button opens the app menu of the design (`AppSwitch.dc.html`): ecomsbd
   Network (you are here) / Workstation (Open →). Label is "Workstation" in P1 (P2 adds the
   "Set up" label).
8. Remove (D3): `ModeSwitch`, `BusinessCard`, `BusinessSetup`, `showModeSwitch`,
   `networkNav()`'s Orders, Couriers and Money, every NETWORK_SIMPLE branch in `nav.ts`,
   the mode redirects in `home` and `dashboard`, and every `PATCH /workspace/mode` call.
9. Copy: `app.tagline` and the sign-in brand lines stop saying "Seller workstation"; sign-in
   headline "Where sellers and creators grow together" (EN + BN).
10. `workspace-routes.mjs` walks nested `(group)` folders; a test pins the path set.
11. Tests: update `market.test.mjs`, `seller-home.test.mjs`, `signup.test.mjs` (they assert
    modes); add landing-per-kind, nav-per-kind, no-nav-before-/me, nested-routes tests.
12. Walk (Playwright, signed in): seller → `/home` with screenshots at 300 ms and 3 s (no
    workstation nav in either) → Workstation → `/dashboard` → ← Network; creator → `/studio`.
Gate: typecheck, targeted tests, `next build`, `site:build`, section 5 gates, apex path set
unchanged, screenshots.

### P2 — Honest states (API + web; D2, D7) → Release 1
API:
1. `/v1/me` gains `network_features: {deals, campaigns, direct_hire, swarm, cpm, explore,
   overlays}` → one of OPEN | EARLY_ACCESS | NEEDS_APPROVAL | PENDING | DECLINED |
   COMING_SOON, from ONE resolver (new `app/network/features.py`): COMING_SOON for features
   in `site/config.py NOT_BUILT`; EARLY_ACCESS when the global switch is off (the same
   global values `site/config.py` reads); NEEDS_APPROVAL / PENDING / DECLINED from
   `network_status`; OPEN only when global and workspace switches are on and approved.
   Keep every old `/me` field for old app builds.
2. `/v1/me` gains `workstation_used: bool` (any order not attributed to a creator, any
   courier account or any product).
3. Unit tests for every resolver state; a test that `/me` keeps its old fields.
Web:
4. `lib/features.ts` reads `network_features` (old fields as fallback). `NetworkGate`,
   `AccessStatus` and every seller/creator screen use it; no API call for a non-OPEN
   feature.
5. `EarlyAccess` component per `SellerCampaigns.dc.html` (status chips, how it works,
   "Tell me when it opens" → existing `POST /early-access`, "Meanwhile, post a commission
   deal"). Used by Campaigns, Hires and the Studio's paid briefs.
6. `lib/api.ts`: show `message_bn` when the UI is Bangla, `message_en` otherwise.
7. Empty states per SPEC.md for Deals, Hires, Messages, Campaigns, Explore (each: what it
   is, one next step, the invite link). "Remove a filter" only when a filter is set.
8. Workstation button label and the Home strip follow `workstation_used`; the strip reads
   `/analytics/home`.
Gate: targeted pytest + web tests; walk as an approved test shop with hires off: Campaigns
shows the explainer and the network log has no 403; BN screens have no English words.
Release 1: API + web, with ledger PR #120 merged in the same release.

### P3 — L1 CSS glass on every page (zero JS; D12)
As GLASS_PROMPT.md phase G1, plus: the new shell classes from P1; `.btn--primary` ink text
on orange; the quiet brand backdrop only behind the top bar; network and Studio stay
light. Gate as G1 (screenshots of every top-level route in all three shells, 360 and 1440,
EN and BN; no text cut at 360; contrast ≥ 4.5:1).

### P4 — Seller screens (D6, D8–D10, D13)
Build to SPEC.md and the `.dc.html` files: Seller Home (`SellerHome.dc.html`), Creators
(`SellerCreators.dc.html`), Deals with "Orders from creators" (`SellerDeals.dc.html`),
Payments.
1. Reuse existing APIs first (SPEC.md lists them). Allowed new backend: one read endpoint
   `GET /v1/market/seller/overview?days=7|30` (orders, delivered, delivery rate, commission
   to pay, daily or weekly series, best creator, top 4 team) if the numbers cannot come from
   one existing call; `reasons` (top 2 human-readable factors from real data) on
   `/discovery/creators/recommended`. Nothing else without asking.
2. Orders from creators: `GET /orders?via_creator=true`; "Add an order with a creator code"
   (slim form on the existing order create with `creator_code`); Ship drawer: book a
   courier (existing booking) or "Ship it myself" (`/consignments` by hand); "Mark
   delivered" / "Returned" (`/consignments` outcome); "Why?" on a void commission.
3. `/creators` (the page of links) redirects to `/creators/explore`; its terms acceptance
   moves to a one-time dialog before the first deal is published.
4. Interactions the design shows must work: 7/30 switch, task done, featured next/prev,
   invite → "Invited ✓", save to shortlist, deal tabs, copy link.
Gate: targeted tests; walk on the test shop: add an order with a test creator's code →
ship by hand → mark delivered → the commission appears for the test creator; screenshots.

### P5 — Creator screens and Shop profile (D5, D11, D13) → Release 2
1. Studio Home (`StudioHome.dc.html`): money pipeline from commission states (on the way =
   TRACKED/PENDING, on hold = EARNED, due = RELEASABLE/STATEMENTED, paid = SETTLED), level
   from `/market/trust`, share kit (link, code, caption template EN/BN per deal, per-deal
   clicks/orders/delivered/earned), deals picked for you (`/discovery/feed` with filters),
   brands (`/network/brands`, follow), leaderboard only if the creator opted in and boards
   are on, activity from existing notifications.
2. Opportunities: commission deals and paid briefs in one place; briefs use `EarlyAccess`
   while campaigns are off.
3. Shop profile: migration with the next free id after `a69001`: logo, cover, about (EN,
   BN), category, Facebook page, website, city for a shop (on `seller_market_settings` or a
   new table, your call, one migration). Images through the existing market image
   pipeline. Seller page `/creators/shop-profile` with a completeness meter; the Studio's
   Brands list and brand page show the new fields; deal defaults move to seller Settings;
   the nav item points to the new page.
Gate: migration up and down on a local DB; targeted tests; walk both roles EN + BN, 360 and
1440. Release 2 (API with migration + web). Operator may start the pilot.

### P6 — L2 kit glass on chosen controls → Release 3
As GLASS_PROMPT.md phase G2, with the corrected screen list (section 1) and the kit-entry
imports noted there. Wrappers in `components/glass/`, one file each, lite look until the
kit loads, same box ±1 px. Toaster in the shared layout; the 9 `window.confirm()` → Confirm;
tabs with ≤ 5 options → Tabs; on/off settings → Switch; Creators search → Search; one
ActionButton per screen ("Invite"/"Hire" on a creator, "Take this deal" for a creator);
paying a creator's statement → SlideToConfirm; one sweep on the first "Deal done". "Kom
effect" switch in both Settings pages. Gate as G2. Release 3.

### P7 — Phone app (Flutter 3.44.1; no new dependency; no APK)
1. Structure (D1–D5): seller tabs Home · Creators · Deals · Messages · More (More: Payments,
   Shop profile, Campaigns, Hires, Settings, Workstation); creator tabs Home · Opportunities
   · My work · Earnings · Profile. Workstation is its own area (today's tabs) with
   "← Network". Remove `WorkspaceMode` use and `business_mode_card.dart`. Show the splash
   until the profile is known (no default-to-shop tabs).
2. Home screens per `SellerPhone.dc.html` (Bangla) and `StudioPhone.dc.html`.
3. Glass as GLASS_PROMPT.md phase G3 (GlassSurface v2, device tier under 4096 MB →
   reduced, "Kom effect").
Gate: targeted widget tests; 360×800 EN + BN, no overflow; BackdropFilter budget test.

### P8 — Finish
Run each once: web typecheck, `npm test`, `next build`, OpenNext dry-run; backend pytest;
`flutter analyze`; `flutter test --exclude-tags perf`; `flutter test --tags perf`. Fix only
what fails. Site gate against local `wrangler dev`. Ledger summary; a row in
`docs/IMPLEMENTATION_STATUS.md`; deploy web; operator actions in the ledger (Android
release and 5 screens on a 2–3 GB phone; R2 CORS for creator photos if used; whether "Kom
effect" starts on).

Report per phase, 6 lines at most: the PR; what changed; gate numbers; screenshots folder;
operator actions; next.

---

## Prompt A — first session

```text
You are continuing ecomsbd (repo root E:\ecomsbd). Read docs/build/NETWORK_GLASS_PROMPT.md
sections 0 to 5 once, fully. Create docs/build/PROGRESS_NETWORK_GLASS.md (Now line, phase
table P0–P8, decisions D1–D16 copied as one-liners, operator actions, session log). Then do
Phase P0 only, following section 6 and its gate. Read docs/build/GLASS_PROMPT.md only for
the P0 script details it describes (glass-size, glass-check, glass-login). Do not start
P1. When P0's gate passes: update the ledger, report in 6 lines, write "Checkpoint saved —
start a new session with Prompt B", and stop.
```

## Prompt B — every next session

```text
Continue the ecomsbd network-first + glass program. Read docs/build/PROGRESS_NETWORK_GLASS.md
(Now line, decisions, last log line). From docs/build/NETWORK_GLASS_PROMPT.md read only
sections 2, 3, 4 and the current phase in section 6. For a screen, read only its section in
docs/design/network-first/SPEC.md and its .dc.html. For a glass phase, read only that
phase in docs/build/GLASS_PROMPT.md plus its HARD RULES. List in the ledger the decisions
this phase touches before you code. Gate the phase; checkpoint; report in 6 lines; stop.
```
