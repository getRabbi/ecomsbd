# Audit fixes, 22 December 2026: build ledger

Base: main `ab7fc6f` · **One branch (`fix/audit-1222`), one draft PR ("Audit fixes 22 Dec"), one merge, in R4**

The audit report and the brief stay out of this public repo. Only item IDs and short titles are here.

## Now

**R0 done. Next: R1** (1 January safety and security). R4 must be live before 1 January 2027, 00:00 BDT.

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| R0 | Pre-flight: production facts, PR #187 merged into this branch | done | "audit: R0 pre-flight" |
| R1 | 1 January safety and security: B1, C2, C3, C4, C5 | next | |
| R2 | Bugs and unfinished bits: E2–E10, F9 | | |
| R3 | Speed (E1), polish (G1–G12), docs (H1–H10) | | |
| R4 | Rebase, full suites, the one merge, production checks, the rest of the audit (section J) | | |

## Process

- One branch, one DRAFT PR. Each phase: one commit + push, then stop. No merge and no deploy until R4. CI runs on push; read it only in R4.
- Targeted tests per phase. Each full suite once, in R4: backend pytest on PostgreSQL + the alembic round trip; web typecheck, `npm test`, `next build`, OpenNext dry run; `flutter analyze`, `flutter test`. Output through `tail -n 30`.
- UI: EN + BN together, Bangla digits in BN, glass wrappers on web, 360×800.
- Production is read-only until the R4 merge. Secrets are never printed (names and set/missing only, and only in chat). Shop counts go to the operator in chat.

## Items

| ID | Short title | Phase |
| --- | --- | --- |
| B1 | Public shop pages: one redirect owner | R1 |
| C2 | The price notice goes out in small batches | R1 |
| C3 | Plan display name in notices, never the plan code | R1 |
| C4 | Start-up check covers every required secret | R1 |
| C5 | Plan cards say only what works for this shop | R1 |
| E2 | Analytics for an unverified shop: "Verify your account" | R2 |
| E3 | A greyed Upgrade says why | R2 |
| E4 | `/explore` "Live" badge | R2 |
| E5 | Test accounts out of the public creator and shop pages | R2 |
| E6 | Google Play voided purchases | R2 |
| E7 | Insights `{days}` | R2 |
| E8 | "Top up" while SMS and calls are free | R2 |
| E9 | `/deals` and the sitemap | R2 |
| E10 | Admin token field and sign-in autofill | R2 |
| F9 | Admin web pages: flags, failed jobs, support cases | R2 |
| E1 | Slow pages | R3 |
| G1–G12 | Polish | R3 |
| H1–H10 | Stale docs; old PRs #144, #120, #115, #102, #80 | R3 |
| J | Audit parts not checked yet: creator side, admin, verified-shop flows, seller pages in BN and at phone size | R4 |

## R0 results

Read 2026-12-22 07:58 UTC, READ ONLY, counts and set/missing only. Alembic `a77001`.

| Asked | Answer |
| --- | --- |
| Pricing version 5 on 1 January | **SCHEDULED**, 2027-01-01 00:00 BDT, Free fee 1500 bps, metered. Version 4 is ACTIVE (1000 bps, not metered). |
| Stored phone verifications | **0**, so nothing to mark for re-verification (R-D1). |
| Auto-calls, AI reading, by shop | Auto-calls: on for one test shop, off for every other shop. AI reading: off for every shop. No global row for either, so the code default (off) decides. |
| Manual payments switch | **ON** for every shop since 22 December. Buying now waits only on the receiving accounts. |
| Oldest pending outbox event | None pending, none failed or dead. |
| PR #187 (cache reload fix) | Merged into this branch. One conflict, the test list in `apps/web/package.json`: both sides kept. |

## Decisions

The brief's decisions are final. Added while building:

- **R-D1 (C4):** no stored verification exists, so R1 builds no re-verification state. R4 counts again just before the merge; if the count is not 0, stop and add it first.
- **R-D2 (PR #187):** not merged by itself. GitHub closes it when this branch merges. It changes the app Worker's entry file, so the R4 web release needs `upload-app`.

## Operator actions

| # | What | Needed by |
| --- | --- | --- |
| 1 | The two Northflank values named in chat (R0) | Before the R4 merge: **R4 stops without the first one** |
| 2 | Say whether a verified test shop exists | R4 (section J) |
| 3 | Sign in as the test creator, then with the admin token, in a fresh browser profile with no saved passwords | R4 (section J) |

## Log

- 2026-12-22, R0: production facts read, PR #187 merged into the branch (its 3 tests pass), ledger written, draft PR opened. No code of our own yet.
