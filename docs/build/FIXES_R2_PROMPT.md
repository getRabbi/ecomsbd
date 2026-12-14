# ecomsbd — Round 2 fixes after the production walk (2026-12-14, main cfe188f)

Put this file at `docs/build/FIXES_R2_PROMPT.md`. Use the same ledger,
`docs/build/PROGRESS_NETWORK_GLASS.md`: add a "Round 2" phase table F1–F6. Sections 0, 2,
3 and 4 of `NETWORK_GLASS_PROMPT.md` still apply (intent, decisions D1–D16, working rules,
hard rules). Design: `docs/design/network-first/` (SPEC.md and the `.dc.html` files).

## What the operator found (production, 2026-12-14)

1. A creator sign-up gets a seller account; from the seller side the Creator Studio does
   not open.
2. The notifications bell is static.
3. The search box still offers Workstation features in the Network and the Studio.
4. Deals, Campaigns, Hires, Messages, Payments, Shop profile and Settings are missing or do
   not work.
5. Settings must be much richer.
6. Remove "request access". Everyone joins like sellers do; after opening the account and
   submitting it, the account goes through verification, which ecomsbd staff check by hand.
7. Many links and routes send people to the wrong place. Check the whole structure.

## Root causes already found in the code (start from these; do not re-investigate)

- (1) `app/sign-in/page.tsx` only knows the role from `?as=` (`readRole`) or Supabase
  `user_metadata.signup_intent`; `PUT /me/signup-intent` failures are swallowed; with no
  intent `ShopGate` (`components/ShopSetup.tsx` ~548) shows the seller `ShopForm`, and the
  shop provider may still hold a `/me` loaded before the PUT. Result: creators create a
  seller shop.
- (1) `components/shells/index.tsx` `AppLayout`: a SELLER workspace on `/studio` stays in
  the Network shell and is offered "make your Studio", even when the account already has a
  Studio; nothing switches the active workspace.
- (3) `components/CommandPalette.tsx` uses `QUICK_ACTIONS` (all Workstation) and
  `navFor('network') + navFor('workstation')` for every seller.
- (2) `components/shell.tsx` Topbar: the bell is only a link to `/notifications` with an
  unread count.
- (4) `(seller)/creators/hires` 18 lines, `inbox` 22, `money` 47, `account` and
  `studio/settings` 8 (`AppSettings`, language only).
- (7) `(seller)/creators/[...section]` and `(studio)/studio/[...section]` catch-alls turn
  any unknown or old link into a "coming soon" page.
- (6) No migration needed: `tenants.network_status` NONE/REQUESTED/APPROVED/DECLINED plus
  `network_note` and `network_reason` already exist.

## Decisions for this round (final)

- R1 Every account has a role from the first second: seller or creator. A creator never
  gets a seller shop unless they open one themselves ("Open a shop"). With no known role,
  show a two-button chooser ("I sell products" / "I create content"), never the shop form.
- R2 An account with both a shop and a Studio switches in one tap from the avatar menu
  ("Switch to Creator Studio" / "Switch to {shop}"): set the active workspace, then go to
  its home. With no Studio yet, "Become a creator" makes one (`POST /creators`) and
  switches.
- R3 Verification replaces "request access", with the same columns:
  NONE = not submitted, REQUESTED = in review, APPROVED = verified,
  DECLINED = needs changes (`network_reason` says what).
  - Everyone joins freely. Before verification they can browse, build their profile, draft
    deals and shortlist.
  - Publishing a deal, inviting, applying or taking a deal, messaging and appearing in
    search need VERIFIED.
  - A checklist decides when "Submit for verification" is allowed.
    - Seller: shop name, category, phone, Facebook page or website, logo.
    - Creator: name, handle, niche, city, at least one channel link or connected channel,
      a receive method.
  - Staff verify or ask for changes in the admin queue, renamed "Verification". The person
    gets an in-app notice, and SMS or email where they already allow it.
  - No promise of a review time in the copy.
  - Old `POST /network/access/request` keeps working for old app builds.
- R4 Search and notifications belong to the app you are in (Network, Workstation, Studio).
  The Network offers one "Open Workstation" entry, nothing else from it.
- R5 Every link stays inside its app unless it is the Workstation button, the Home strip,
  or an explicit "Open Workstation" line. No catch-all "coming soon" pages: old paths
  redirect, unknown paths are a real 404.

## Rules for this round (credit-safe)

- Pause Northflank auto deploy on the API and the worker before F1 (operator-approved).
  Phase PRs merge to main as usual. One release in F6, then resume.
- One branch and PR per phase (`r2/f1-routes` …). Targeted tests only; full suites once in
  F6. Screenshots only of changed screens: 360 and 1440, EN and BN, signed in as `is_test`
  seller and creator (`qa-output/.auth.json`).
- Use existing APIs. If a screen needs something missing, add only what this file names;
  write any other gap in the ledger and move on.
- After each phase: ledger, "Checkpoint saved — start a new session with Prompt B", stop.
  Report in 6 lines.

## Phases

### F1 — Route map and link audit (R5)
1. `scripts/route-audit.mjs`:
   - Static pass: collect every internal path from `lib/nav.ts`, `QUICK_ACTIONS`,
     `href=` / `Link`, and `router.push`/`replace`.
   - Resolve each path against the `app/` tree (groups, dynamic segments,
     `shell-routes.mjs` rewrites) and against `next.config.ts` redirects.
   - Report: unknown paths; paths that land in a catch-all; links that leave their app
     (R5).
   - Write `docs/build/ROUTES.md`: path → app → page → one-line purpose.
2. Playwright crawl, local, as the test seller and the test creator:
   - Open every nav item of each app, then click every in-page link one level deep.
   - Assert for each: final URL in the expected app, no 404, no redirect loop, no
     "coming soon" text, no console error.
3. Fix everything the audit finds.
   - Delete both `[...section]` catch-alls.
   - Redirect old or orphan paths to where their job lives now: `/creators` →
     `/creators/explore`, plus any other the audit finds.
   - Keep `/creators/applications` and `/creators/contracts`: they are the Requests and
     Creators tabs of Deals (`components/network/DealTabs.tsx`).
   - `/creators/discover` is linked from nowhere. Make its "recommended for a deal" list
     the "Recommended for your deals" tab of Creators (D9: Search · Recommended for your
     deals · Shortlists), then redirect the old path to that tab.
   - `notFound()` for the rest.
4. A test runs the static pass and fails on any unknown path or catch-all landing.

Gate: audit clean, crawl green for both roles, apex path set unchanged.

### F2 — Roles, switching, verification (R1–R3)
1. Sign-up and first sign-in follow R1.
   - Reload `/me` after `PUT /me/signup-intent`. Surface its failure with a retry; never
     fall back to the shop form.
   - CREATOR intent → `CreatorStart` only.
   - Tests: creator sign-up never yields a SELLER workspace; no role → chooser.
2. Switching per R2: avatar menu items; a SELLER on `/studio` who has a Studio is switched,
   not offered a new one.
3. Verification per R3.
   - API: `GET /network/access` adds `verification: {state, missing[], reason}`.
   - API: `POST /network/verification/submit` checks the checklist and returns the missing
     items.
   - API: the admin queue's approve and decline become Verify and Ask for changes (with
     reason). Notify through the existing notification path.
   - `network_features` keeps its states; the UI copy becomes "Verify your account to use
     this" (with the checklist link) and "In review".
   - Web: remove every "Request access" button. Add a verification card (Home of both
     apps, and Settings) that shows the checklist, Submit, and the review state or reason.
   - Gate actions per R3 in the UI and in the API.
   - Admin page renamed "Verification", with filters and the `is_test` marker.
4. Report the count of creator accounts that already have an unwanted seller shop (read
   only). Do not change or delete them; the operator decides.

Gate: targeted pytest and web tests; walk sign-up for both roles (EN, BN), submit, verify
from admin, the first gated action unlocks.

### F3 — Search and notifications per app (R4)
1. `CommandPalette` by app.
   - Network:
     - actions: Post a deal, Invite creators, Find creators, Add an order with a creator
       code, Payments, Shop profile, Settings, Open Workstation;
     - text search: creators, your deals, creator orders by number.
   - Workstation: today's actions and pages.
   - Studio:
     - actions: Find deals, Copy my link, Share kit, Earnings, Rate card, Settings;
     - text search: deals and brands.
2. Bell becomes a popover.
   - Latest 10 notices for the current app, each with its deep link from ROUTES.md.
   - Mark one or all read; "See all" goes to `/notifications` in the same shell.
   - Live count from the existing realtime hub. Fallback poll no faster than every 60 s.
   - Add an app or kind filter to the notifications API only if it is missing.

Gate: tests for palette contents per app; the bell updates when a test notice is sent.

### F4 — Network pages that do not work yet (D6–D10, SPEC.md)
- Campaigns and Hires:
  - OPEN: list, detail, create (brief or hire) with the existing hire APIs;
  - EARLY_ACCESS or not verified: the explainer;
  - useful empty states.
- Messages: two panes (threads, conversation) with the deal or hire context card, unread
  marks and empty state. One component for Network and Studio, on the existing deal and
  hire thread APIs.
- Payments: tabs "Due now" (weekly statements with lines per creator), History, Fees
  (ecomsbd invoices), Disputes. "Mark as paid" asks for method and reference (it becomes
  SlideToConfirm when the kit loads).
- Shop profile: save works end to end (images, about EN and BN, category, links). The
  Studio's Brands page shows the profile. Completeness feeds the R3 checklist.
- Deals: check every tab against SellerDeals.dc.html, and fix what does not work.
- Every page: real data, 360 px, EN and BN, no placeholder text.

Gate: walk each page as the test seller (and Messages as the test creator), screenshots.

### F5 — Rich Settings (both apps)
- Layout: one page with a section list (side list on desktop, list then detail on phone).
- Network Settings sections:
  - Account: name, email, phone, password, active sessions with sign-out everywhere;
  - Language;
  - Notifications: event × channel, existing preferences API;
  - Verification;
  - Team and roles;
  - Deal defaults: default commission, who approves applications;
  - Paying creators: the note shown on statements;
  - Plan and billing;
  - Privacy and data;
  - Display: "Kom effect";
  - Workstation: one line and a button.
- Studio Settings sections:
  - Account; Language; Notifications; Verification;
  - Receive method;
  - Profile visibility: `PUT /network/public-stats`, leaderboard opt-in;
  - Deal preferences: `/discovery/preferences`;
  - Privacy and data;
  - Display.
- Only existing APIs. A section whose API is missing shows a short "Contact support" line,
  and the gap goes in the ledger.

Gate: each section saves and reloads; screenshots.

### F6 — Finish and release
1. Run each once: web typecheck, `npm test`, `next build`, OpenNext dry-run; backend
   pytest; `flutter analyze` and `flutter test` if Flutter changed.
2. Fix only what fails.
3. Release with the manual procedure. No migration is expected; if one appeared, expand
   first, as the release doc says.
4. Smoke, then the 10-minute watch, then resume auto deploy on the API and the worker.
5. Ledger: Now line "Next: pilot prep".

## Prompt A

```text
Read docs/build/FIXES_R2_PROMPT.md fully, then sections 0, 2, 3 and 4 of
docs/build/NETWORK_GLASS_PROMPT.md. Add a "Round 2" table F1–F6 to
docs/build/PROGRESS_NETWORK_GLASS.md. Ask me once to confirm pausing Northflank auto deploy
on the API and the worker; after I confirm, pause it and do phase F1 only. Start from the
root causes listed in the file; do not re-investigate them. Gate, checkpoint, report in 6
lines, stop.
```

## Prompt B

```text
Continue Round 2. Read docs/build/PROGRESS_NETWORK_GLASS.md (Now line, last log line),
then from docs/build/FIXES_R2_PROMPT.md only "Decisions", "Rules" and the current phase.
For a screen, read only its part of docs/design/network-first/SPEC.md and its .dc.html.
Gate, checkpoint, report in 6 lines, stop.
```