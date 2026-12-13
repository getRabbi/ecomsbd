# ecomsbd — Liquid Glass UI, web + phone (v2, checked 2026-12-11)

Before the first session, put two files in the repo:
- this file → `docs/build/GLASS_PROMPT.md`
- `ecomsbd-glass-g0.patch` → `docs/build/glass-g0.patch`

Then paste **Prompt A** into Claude Code. After every "Checkpoint saved", start a new session and paste **Prompt B**.

---

## What was checked before this prompt was written (main 65e49f3a, kit 03e26e0)

The checks ran on a copy of `apps/web`. Results:

| Check | Result |
| --- | --- |
| G0 patch on clean main | applies; `npm install` OK; typecheck 0 errors; `npm test` 314/314 (313 + 1 new); OpenNext build OK |
| Worker size (`wrangler deploy --dry-run`) | 2167.65 → 2167.74 KiB gzip (+0.09). The real baseline is 2.12 MiB, not the "1.5 MiB" written in CLOUDFLARE.md; the limit is 3 MiB |
| First-load JS / CSS of existing pages | unchanged (home 433 KiB JS, creators 415, index 387; CSS +0.1 KiB) |
| Kit cost when it loads | about 115 KiB gzip JS (6 components) + 11.7 KiB CSS, in a lazy chunk after first paint |
| Kit loaded during SSR (wrong way) | Worker +122 KiB and the page's first load +113 KiB. So the kit is never imported on the server |
| Lite → full swap | CLS 0, FCP not delayed (lite 576 ms, full 688 ms, 6× CPU throttle) |
| Screenshots of 14 pages × 2 sizes before/after `globals.css` change | 25/28 identical; the other 3 differ only in animation timing or a caret, nothing visible |

Problems found and already fixed in the patch:
1. The kit fails our typecheck: 261 errors, because our tsconfig sets `noUncheckedIndexedAccess`.
   - Fix: `scripts/glass-kit.mjs` vendors the kit and adds one line, `// @ts-nocheck`, to the top of each kit file.
   - `KIT_LOCK.json` stores the sha256 of every upstream file. `tests/glass-kit.test.mjs` fails if anyone edits a kit file.
2. Our unlayered `globals.css` (`* { box-sizing }`, `button {…}`, `:focus-visible`) beat the kit's Tailwind utilities.
   - Result: action-button labels were cut off ("Send of").
   - Fix: the element defaults moved into `@layer app-base`. Every class rule stays unlayered, so screenshots are unchanged.
3. Without Tailwind's preflight, kit buttons had grey browser borders.
   - Fix: a reset scoped to the kit, in `components/glass/kit.css`.
4. Tint classes written in `app/` pages were never generated, because Tailwind scans only the kit and `components/glass`.
   - Fix: all tints live in `components/glass/tones.ts`.
5. The kit's `GlassSwap` splits a changing string label with `Array.from(text)`, one span per code point. That cuts Bangla conjuncts into separate spans.
   - Chrome happened to draw it correctly at rest; other engines and the animation frames are not guaranteed.
   - Fix: wrappers always pass labels as an element.
6. The shadcn CLI would rewrite `globals.css` and add `components.json`. **Do not use it.** Install the kit only with `scripts/glass-kit.mjs sync`.

---

## Prompt A — first session

```text
GOAL
ecomsbd is now the meeting place of sellers and creators. Give the whole product, web
(apps/web) and phone (apps/mobile_flutter), one premium liquid-glass look. Every screen
changes; no screen gets slower; nothing breaks. The full plan, the checks already done and
their numbers are in docs/build/GLASS_PROMPT.md: read its tables first, then this prompt.

THE DESIGN DECISION (final, do not re-open)
Three layers. Each one alone is safe to ship.
L1 CSS glass, zero JavaScript, everywhere. globals.css restyles the classes every page
   already uses (.btn 569 uses in 113 files, .card, .tile, .chip, .input, .select,
   .segmented, .notice, .topbar, .drawer, .popover, .menu, .palette, .table header).
   This is how "every page" changes without touching 113 files.
L2 Kit glass (github.com/bilalgursen/liquid-glass @ 03e26e0, WebGL2), only on chosen
   controls in the signed-in workspace, through our wrappers in components/glass/. It
   loads after first paint, when the browser is idle, and only on capable devices (tier
   'full'). Everyone else, and every first paint, sees the L1 look in the same box.
L3 Phone app: our own GlassSurface v2 in lib/design/glass.dart. No new Flutter package:
   the Flutter liquid-glass packages are experimental and Impeller-only, and GlassCard is
   used 227 times through one widget, so one change reaches every screen.
The public site (ecomsbd.com, static export) and the public Network pages (/deals, /earn,
/u/…, /shop/…, /bn/…) get L1 only. No kit there: those pages are SEO pages, mostly opened
on phones, and served by a Worker on the Free plan.

WORKING RULES (credit-safe)
- Ledger: docs/build/PROGRESS_GLASS.md. It holds the Now line, a phase table, decisions,
  operator actions and one log line per session. It is your memory between sessions.
- One branch and one PR per phase (ui/glass-g0 …). Merge when CI is green. After each
  phase: update the ledger, write "Checkpoint saved — start a new session with Prompt B",
  and stop.
- Read narrowly: use grep and line ranges.
- NEVER open these kit files: engine.ts, dom-snapshot.ts, glass-popup.tsx, glass-sweep.ts,
  glass-wave-*.ts, controls/glass/runtime.ts. They are huge and are vendored as they are.
  For one component's props, read only its section in
  https://liquidglass.onemorethink.dev/docs/<page>.md or the kit repo's
  skills/liquid-glass/references/components.md.
- Tests: only the targeted tests of the files you touch. Run the full suites ONCE, at the
  end of G4. Pipe long output through tail -n 30.
- Screenshots: only the pages the phase changed. Sizes 360×800 and 1440×900, EN and BN.
  Save them to qa-output/glass-<phase>/ (git-ignored). Look at them before you say a phase
  is done.
- Signed-in pages: ask the operator once to run `node scripts/glass-login.mjs`. You write
  it in G0. It opens a headed browser on the local app; the operator signs in to the test
  shop and the script saves qa-output/.auth.json (git-ignored). Never ask for a password.
- Production: deploy only at the end of a phase. Note the rollback id and watch for
  10 minutes. Never run the 63-test site gate or any load test against production: that
  load caused the 1102 outage (PROGRESS_SITE.md). Run it against local wrangler dev or
  preview. Never print secrets.

HARD RULES FOR THE KIT
1. Install and update the kit only with
   `node scripts/glass-kit.mjs sync <checkout> 03e26e0`.
   - Never use the shadcn CLI.
   - Never edit components/liquid-glass/. `npm test` checks that the files match upstream.
   - Customise the kit only through props, className from tones.ts, and --glass-tint.
2. No global Tailwind preflight. Tailwind scans only components/liquid-glass and
   components/glass (kit.css). Never add @source for app/.
3. Kit code is imported only through components/glass/kit-entry.ts, which runtime.ts loads
   lazily. Never import @/components/liquid-glass from a page or from a server component.
   A test enforces this (G0 step 4).
4. Every label goes to the kit as an element, never as a bare string. Wrappers do this.
5. Glass goes on controls; panels stay plain.
   - Clear glass only over colour or imagery. Over flat surfaces use material="tinted"
     with a tone.
   - Rows are 40 or 48 px high. Separate glass buttons are at least 8 px apart.
   - One ActionButton per screen. One sweep in the whole app.
   - Return the real promise to onAction/onConfirm, never a timer.
6. Budget: at most 8 kit glass views on screen at once. No kit inside table rows, list
   rows or repeated cards: those keep L1 .btn.

BASELINES (re-measure in G0, then gate every phase against them)
- Worker gzip about 2168 KiB, from `npx opennextjs-cloudflare build` then
  `npx wrangler deploy --dry-run --outdir /tmp/wo`. Gate: +20 KiB per phase at most;
  stop and report if the total passes 2600 KiB.
- First-load JS and CSS per page: scripts/glass-size.mjs (write it in G0). It reads the
  prerendered HTML in .next/server/app/*.html and sums the gzip size of every listed chunk.
  Gate: JS +0, CSS +4 KiB at most on any page.
- Phone profile: scripts/glass-check.mjs (Playwright). 360×800, CPU throttle 6×, network
  1.6 Mbps with 150 ms latency. It reports FCP, LCP, CLS, long tasks and TBT, in lite and
  in full (full = navigator.hardwareConcurrency and deviceMemory forced to 8).
  Gate: lite within 5% of baseline; CLS 0 in both; full FCP within 10% of lite.

PHASE G0 — Foundation (apply the patch already checked; no visible change)
1. git apply --3way docs/build/glass-g0.patch, then npm install in apps/web.
   - The patch pins @ui-sdk/* to 0.1.0-beta.13 and tailwindcss / @tailwindcss/postcss to
     4.3.5.
   - It adds components/glass/{runtime.ts, kit-entry.ts, kit.css, tones.ts, Button.tsx},
     scripts/glass-kit.mjs, tests/glass-kit.test.mjs and postcss.config.mjs.
   - It changes globals.css (app-base layer and .glass-lite), eslint ignores and the test
     list in package.json.
2. Clone the kit to a temp dir, check out 03e26e0, and run
   `node scripts/glass-kit.mjs sync <dir> 03e26e0`. Commit components/liquid-glass/,
   including KIT_LOCK.json and LICENSE.
3. Write scripts/glass-size.mjs, scripts/glass-check.mjs and scripts/glass-login.mjs, and
   record the baselines in the ledger.
4. Add tests/glass-boundary.test.mjs. It greps app/ and components/ outside
   components/glass and components/liquid-glass, and fails on any import of
   'components/liquid-glass'.
5. CLOUDFLARE.md: correct the bundle size line (2.12 MiB measured).
6. Gate:
   - typecheck, the targeted tests and next build pass;
   - Worker gzip delta under 1 KiB; first-load numbers unchanged;
   - `npm run site:build` passes;
   - screenshots of /, /sign-in, /terms, /deals and 4 signed-in pages are pixel-identical
     to main.

PHASE G1 — L1: CSS glass on every page (zero JS)
- Tokens at the top of globals.css:
  --glass-fill, --glass-fill-strong, --glass-rim (inset 0 1px 0 rgba(255,255,255,.9)),
  --glass-shadow, --glass-blur (16px).
  Keep them in step with the phone tokens: glass #FFFFFFAB, glassStrong #FFFFFFE0,
  whiteStroke.
- Restyle by class, never by editing pages:
  - .btn and its variants: --primary keeps --brand as a tinted glass pill; --ghost is
    clear glass.
  - Also .card, .tile, .chip, .input, .select, .segmented, .notice, .table thead and
    .pagination.
  - No backdrop-filter on anything that repeats or scrolls.
- backdrop-filter is allowed only on fixed or overlay surfaces: .topbar, .drawer,
  .popover, .menu, .palette, the bulk bar and modals.
  - Wrap it in @supports (backdrop-filter: blur(1px)).
  - Drop it under @media (prefers-reduced-transparency: reduce) and under the
    "Kom effect" setting (html[data-glass="lite"]).
- One quiet brand backdrop behind the workspace header only (two soft radial gradients of
  --brand and --info at about 8% opacity), so the glass has something to show. Content
  areas stay flat.
- Public site and Network CSS modules (site.module.css, network.module.css,
  home.module.css): the same tokens. Their existing backdrop-filter uses (11 today) stay
  only on fixed elements.
- Contrast: every text on glass is at least 4.5:1, measured on the screenshots.
- Gate:
  - phone-profile lite within 5% of baseline; first-load CSS +4 KiB at most; Worker +1 KiB
    at most;
  - screenshots of every top-level workspace route (workspace-routes.mjs), signed in,
    plus the public pages, 360 and 1440, EN and BN;
  - no text cut off and no overflow at 360.

PHASE G2 — L2: kit glass where sellers and creators meet, plus the everyday controls
Build the wrappers first, in components/glass/, one file each. Each wrapper:
- renders the .glass-lite look until useKit() returns the kit (the box matches within
  1 px; the patch's Button is the pattern);
- renders the kit component after that;
- keeps the same props in both states.
Wrappers to build (kit component in brackets):
- ActionButton (GlassActionButton)
- Tabs (GlassTabs)
- Card (GlassCard)
- Toaster + toast() (GlassToaster)
- Confirm (GlassDialog + createConfirm)
- Switch
- Select (GlassSelect)
- Search (GlassSearch)
- SlideToConfirm (GlassSlideToConfirm)
- DateReel (GlassDateReel)
Also add the "Kom effect" switch in Settings: localStorage glass:lite plus
html[data-glass].

Replace, in this order:
1. Everyday controls (workspace):
   - all 9 window.confirm() calls → Confirm, written the kit's way: the title says what
     happens, Cancel first, the main action last;
   - the web has no toast system today: mount one Toaster in the workspace layout, and send
    transient "saved / sent / copied" messages to toast(). Error and warning notices that
    must stay on screen remain .notice;
   - role="tablist" segmented controls with 5 options or fewer → Tabs;
   - settings on/off checkboxes and the role="switch" → Switch.
   - <select> elements in forms stay native, with the L1 look. Use Select only for the
     few filters a screen is built around.
2. Seller ↔ creator screens:
   - pages (app)/creators, network, studio, campaigns, inbox;
   - components components/hire/* and components/market/*.
   What changes there:
   - Creator discovery → Search, with layers Creators (search API), Deals, Products and
     Categories.
   - Creator profile card with a photo → Card, clear glass over the photo; the creator
     LIST keeps L1 cards.
   - The one main action per screen → ActionButton with the real promise. "Send offer" or
     "Hire" on a creator; "Accept deal" for a creator. Labels EN + BN.
   - Money leaving a seller (escrow or advance release, paying a creator, in
     market/MoneyViews) → SlideToConfirm.
   - Deal deadline → DateReel, date mode, min today.
   - The single sweep: when a seller and a creator close their FIRST deal ("Deal done"),
     ActionButton sweep={{ change }} to the deal page.
Gate:
- G1 gate again, in lite and full, on these pages;
- full-tier CLS 0;
- kit views on screen 8 or fewer (count [data-glass-host] in the check script);
- both roles walked end to end on the test shop with a test creator account (EN + BN,
  360 and 1440);
- screenshots saved.

PHASE G3 — L3: phone app (Flutter 3.44.1; no new dependency)
- GlassSurface v2 (lib/design/glass.dart; it stays the one switch):
  - add a rim light: a 1 px stroke painted with a LinearGradient shader, white 60% → 10%,
    top-left to bottom-right, in a small CustomPainter;
  - add a top sheen: a gradient from white 35% to 0 over the top 40%;
  - add an optional tone (brand, ink) for primary buttons and pills;
  - rim and sheen show in BOTH modes (they cost no blur).
  - BackdropFilter stays only where it is today: top pills and bar, bottom navigation,
    sheets. GlassCard and StrongGlassCard keep blurSigma 0.
  - Mirror the web tokens.
- Device tier (main.dart _detectDeviceTier).
  - Today it switches to reduced only when Android is 9 or lower or the device reports
    ram.low, although its comment says "below 3GB". So most 2–3 GB phones on Android
    11–13 get full blur.
  - Fix: read the RAM fields that device_info_plus 11.5.0 has (check AndroidDeviceInfo in
    the pub cache for physicalRamSize / isLowRamDevice). Under 4096 MB → reduced.
  - Add the same "Kom effect" switch in Settings, persisted, that overrides
    effectsModeProvider.
- Apply the tone to primary buttons, and the v2 look to the seller–creator screens:
  features/creator_studio, hire, market_deals, market_money, market_seller, market_trust.
- Tests (targeted):
  - GlassSurface in full and in reduced: reduced has no BackdropFilter; rim and sheen are
    present in both;
  - a BackdropFilter budget test: in full mode, at most 4 on Home, Orders, Studio and
    Deals;
  - 360×800 EN + BN, no overflow, on the changed screens.
  No golden files: there are none today, and CI fonts differ.
- Do NOT build an APK. The operator builds it.

PHASE G4 — Finish
- Run each once: web typecheck, npm test, next build, OpenNext dry-run; flutter analyze;
  flutter test --exclude-tags perf; flutter test --tags perf. Fix only what fails.
- Run the site gate (tests/e2e) against local wrangler dev, not production.
- Ledger final summary and a row in docs/IMPLEMENTATION_STATUS.md.
- Deploy web: note the rollback id, watch for 10 minutes, then do one light check in
  production (each changed URL once, 2 s apart).
- Operator actions in the ledger:
  - build the Android release and check 5 screens on a 2–3 GB phone;
  - if creator photos come from R2, add a CORS rule on the public bucket for
    https://app.ecomsbd.com, so clear glass can show the photo (without it the photo is
    only left out of the glass, nothing breaks);
  - decide whether "Kom effect" starts ON for the pilot.

REPORT per phase, 6 lines at most: the PR; what changed; gate numbers (Worker delta,
first-load delta, FCP/CLS/TBT lite and full, kit views per screen); the screenshots
folder; anything the operator must do; next.
Start with G0.
```

---

## Prompt B — every next session

```text
Continue the ecomsbd glass redesign. Read docs/build/PROGRESS_GLASS.md (Now line and
decisions), then only the current phase's section of docs/build/GLASS_PROMPT.md, plus its
WORKING RULES and HARD RULES FOR THE KIT. Gate the phase against the baselines in the
ledger. Checkpoint after the phase. Report in 6 lines.
```
