# Network-first + Glass — progress ledger

Program: `docs/build/NETWORK_GLASS_PROMPT.md` (v1, 2026-12-13). Glass details: `docs/build/GLASS_PROMPT.md`.
Design: `docs/design/network-first/`.

**Now:** P0 in progress on branch `nf/p0-glass-foundation`.

## Phases

| Phase | What | Branch / PR | Status |
| --- | --- | --- | --- |
| P0 | Glass foundation (no visible change) | `nf/p0-glass-foundation` | in progress |
| P1 | Shells and landing (web; D1–D5) | `nf/p1-shells` | — |
| P2 | Honest states (API + web; D2, D7) → Release 1 | | — |
| P3 | L1 CSS glass on every page (D12) | | — |
| P4 | Seller screens (D6, D8–D10, D13) | | — |
| P5 | Creator screens and Shop profile (D5, D11, D13) → Release 2 | | — |
| P6 | L2 kit glass on chosen controls → Release 3 | | — |
| P7 | Phone app (Flutter) | | — |
| P8 | Finish (full suites once) | | — |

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

## Operator actions

- [ ] Run `node scripts/glass-login.mjs` once (from `apps/web`, local app running) to save `qa-output/.auth.json` for signed-in screenshots.

## Session log

- 2026-12-13 S1: program files moved into `docs/build/` + `docs/design/network-first/` (first commit of the P0 branch, not a separate commit on main); ledger created; P0 started.
