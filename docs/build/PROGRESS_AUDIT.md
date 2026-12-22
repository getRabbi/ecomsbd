# Audit fixes, 22 December 2026: build ledger

Base: main `ab7fc6f` · **One branch (`fix/audit-1222`), one draft PR ("Audit fixes 22 Dec"), one merge, in R4**

The audit report and the brief stay out of this public repo. Only item IDs and short titles are here.

## Now

**R4 released on 22 December 2026** (#192 `3e4c8c5`, then #193 from the live check). Left: section J parts that need a sign-in or a verified shop, and the operator actions below.

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| R0 | Pre-flight: production facts, PR #187 merged into this branch | done | "audit: R0 pre-flight" |
| R1 | 1 January safety and security: B1, C2, C3, C4, C5 | done | "audit: R1 ..." |
| R2 | Bugs and unfinished bits: E2–E10, F9, the TrxID list | done | "audit: R2 ..." |
| R3 | Speed (E1), polish (G1–G12), docs (H1–H10) | done | "audit: R3 ..." |
| R4 | Full suites, the merge, production checks, the rest of the audit (section J) | released; section J partly open | #192, #193 |

## Process

- One branch, one DRAFT PR. Each phase: one commit + push, then stop. No merge and no deploy until R4. CI runs on push; read it only in R4.
- Targeted tests per phase. Each full suite once, in R4: backend pytest on PostgreSQL + the alembic round trip; web typecheck, `npm test`, `next build`, OpenNext dry run; `flutter analyze`, `flutter test`. Output through `tail -n 30`.
- UI: EN + BN together, Bangla digits in BN, glass wrappers on web, 360×800.
- Production is read-only until the R4 merge. Secrets are never printed (names and set/missing only, and only in chat). Shop counts go to the operator in chat.

## Items

| ID | Short title | Phase |
| --- | --- | --- |
| C1 | Payment numbers set on Admin > Payments | done after R0 |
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
- **R-D3 (C1, operator):** the bKash / Nagad numbers are set on Admin > Payments (`/admin/payments`), not in Northflank. They live in the `manual_payments_enabled` flag's global payload (no migration), super admin only, audited with masked numbers. Sellers see a change at once. `MANUAL_PAYMENT_ACCOUNTS` stays as the fallback until a list is saved there once; an empty saved list means no payments.
- **R-D4 (E10, R2):** the admin sign-in form has no field name today, so a click before the page is ready sends nothing. When E10 adds a name, the form must not be able to submit by GET (token in the address bar): add `method="post"` or keep the button off until the page is ready.

- **R-D5 (B1):** neither side rendered shop pages any more (the app's page went when the public pages moved to the site), so each sent the visitor to the other. The site owns them now, as a static shell like deal, order and creator pages (`/shop/{slug}` served by `/shell/shop`, noindex). The app keeps its one 301 to the site.
- **R-D6 (C2):** `pricing.notice` is no longer claimed by the outbox dispatcher. Its own cron job (`send_pricing_notices`, every second minute) claims 50 at a time: one session a batch, claim + notices + DONE in one transaction, 1 second between batches, stop at the outbox time budget. A crash loses at most the open batch, which is then sent once.
- **R-D7 (C5):** `GET /billing/plan-options` answers `features: {auto_calls, ai_parse}` for this shop. An older API without it is not read as "off".

- **R-D8 (E5):** the flag is `tenants.is_test`. The public creators list, creator pages, videos, media kits and shop pages answer 404 for a test account, like an unknown name. Signed-in test shops still see test creators.
- **R-D9 (E6):** a refund reaches us twice (Google's notification and the Voided Purchases API, read twice a day), with one key, so it is applied once. Unused units are taken back, never below 0, and a pack refunded whole ends at once. Units already used open a support case for a person. A part refund waits for the API, because the notification does not say how many packs.
- **R-D10 (E8):** a pack bought while SMS and calls are free lasts 90 days from the day they start to be counted, not from the day it is bought. With no such day scheduled, packs stay off sale.
- **R-D11 (E9):** the site build asks the public API if there is a live deal. With none, `/deals` is out of the sitemap and noindex; with one, both change by themselves at the next site build.
- **R-D12 (F9):** the flag switch and the retry use the existing repairs (reason, own key, audit). Turning a flag off also ends a percentage rollout. Failed billing messages are read only: the stored copy has no purchase token, so there is nothing to run again, and the sender repeats by itself.

- **R-D13 (E1, the 42 s):** it was not the database. FastAPI builds the dependencies of all 655 routes when a path is first matched: about 2.4 s of CPU on a PC, 20 to 40 s on the API's 0.2 vCPU, during which nothing else answers. The API now does it at start-up, before it reports ready (`warm_up` in `app/main.py`), and reads the sign-in keys then too.
- **R-D14 (E1, the rest):** the API and the database are 180 ms apart, so a page's time is its number of reads one after another. Reads were joined (`app/db/reads.py`), not run in parallel: the pool has 5 connections. No index was missing, so there is no migration.
- **R-D15 (E1):** the shell starts `/app/bootstrap` once for a page and a person, also when React renders twice.
- **R-D16 (G7):** a price notice with the same title and day as a newer one is not listed or counted. Nothing is deleted.
- **R-D17 (G8):** Bangla notices are worded when read, so their numbers turn into Bangla digits there. Order numbers, phones and dates keep the digits they were written with.
- **R-D18 (E6, left from R2):** a pack bought in Google Play also lasts 90 days from the day SMS and calls are counted (R-D10).

## R3 results: speed

Reads per request, without sign-in, held by `backend/tests/test_perf_r3.py`. Live times are p50 / p95 over 48 hours before the release; the "after" times are read in R4.

| Endpoint | Reads before | Reads after | Live before (ms) |
| --- | --- | --- | --- |
| plan options | 7 | 4 | 3312 / 42120 |
| my promotions | 17 | 5 | 5174 / 9003 |
| analytics home | 11 | 5 | 3981 / 4264 |
| explore creators | 8 | 4 (8 with creators to show) | 2774 / 4521 |
| insights overview | 26 | 16 | 8405 / 10687 |
| packs | 14 | 7 | 3621 / 6175 |
| credits | 8 | 5 | 1783 / 4261 |
| app start | | | 1402 / 6245 |
| sign-in, added to a request when it is not cached | 5 | 2 | |

## R4: release and live checks

- **#192** merged 10:26 UTC. API and worker on the new build at 10:28, no failed readiness sample; web and site after it. 10-minute watch: 75 of 75 answers fine. Worker jobs run as before, no error lines.
- **#193**, from the live check: Insights took 6 to 7 s and Explore 4.2 to 4.5 s at 360 px, so Insights asks half as often and Explore keeps the creator signals for five minutes. Also `/network` and `/automation/new` ran wider than a phone, and some counts showed English digits in Bangla. A request whose reader left is now logged 499; it was logged 500, which looked like faults (also before this release).
- #193 merged 13:34 UTC, live 13:37, no failed readiness sample. Watch: 71 of 72 (one time-out at 13:41; the API had answered 200 in 15 ms), then a second watch, 75 of 75. No 5xx after it.
- Rollback point of #193: main `3e4c8c5`, web version `28d1fcfd`. Of #192: main `ab7fc6f`, web `76131e21`, site `ba67aded`. No migration in either.

### Live times after #193

From the API's access log, 30 minutes from 13:38 UTC on 22 December, mostly our own test walks (few requests each, so p95 is close to the slowest one). "Before" is the 48 hours before the release.

| Endpoint | Before p50 / p95 (ms) | After p50 / p95 (ms) | Target p95 | Met |
| --- | --- | --- | --- | --- |
| plan options | 3312 / 42120 | 1370 / 2280 | 1500 | no (median yes) |
| my promotions | 5174 / 9003 | 1313 / 2737 | 1000 | no |
| analytics home | 3981 / 4264 | 1452 / 2363 | 2000 | no (median yes) |
| explore creators | 2774 / 4521 | 1210 / 3390 | 1500 | no (median yes) |
| app start | 1402 / 6245 | 392 / 1317 | 1000 | no (median yes) |
| insights overview | 8405 / 10687 | 2113 / 3709 | | |
| packs | 3621 / 6175 | 1919 / 2401 | | |
| credits | 1783 / 4261 | 1068 / 2298 | | |

Pages at 360 px, our test shop (target: ready in 4 s): Receivables 1.2 to 1.6 s, Home 2.0 to 3.2 s, Workstation 3.1 to 4.1 s. Insights shows its first numbers in 2.9 to 3.9 s and is complete in 4.0 to 4.8 s, so the whole page misses the target. Explore 2.6 to 4.5 s, once 6.8 s. The first minutes after a deploy are slower (Insights up to 8.7 s).

What is left is mostly distance and CPU: one read costs 180 to 340 ms, and a page's reads share 5 connections and 0.2 vCPU. Fewer reads still help; a server nearer to the database would help more.

### Section J

| Part | Result |
| --- | --- |
| Shop pages, EN and BN, both hosts | no loop any more, one hop from the app to the public site; checked with a made-up address, not with a real shop |
| Seller pages in Bangla at 360 px | 68 opened with our test shop; the findings are fixed in #193 |
| Price version 5 | SCHEDULED for 1 January 2027, 00:00 BDT |
| Flags, promotions, coupons, support cases, failed webhooks | read from the database, read-only: 3 promotions active and 1 draft, no coupon code, no failed webhook, nothing waiting in the outbox |
| Admin pages on screen | not opened: needs the operator's admin sign-in |
| Creator side, signed in | not opened: needs a creator sign-in |
| Courier booking, creator profile, sponsored offer, campaign brief, hire | needs a verified test shop |

## Operator actions

| # | What | Needed by |
| --- | --- | --- |
| 1 | ~~The Northflank value R4 needs~~ | Done 2026-12-22 |
| 1b | Enter the bKash / Nagad numbers on Admin > Payments | Right after the R4 release, before 1 January |
| 2 | Say whether a verified test shop exists | R4 (section J) |
| 3 | Sign in as the test creator, then with the admin token, in a fresh browser profile with no saved passwords | R4 (section J) |

## Log

- 2026-12-22, R0: production facts read, PR #187 merged into the branch (its 3 tests pass), ledger written, draft PR opened. No code of our own yet.
- 2026-12-22, C1 (operator's request): Admin > Payments. `GET` / `PUT /v1/admin/payments/accounts`, the page, runbook. Tests: manual payments 34, market money 12, plans 23, web 26, all pass; walked in Chrome against a local API (bad number refused, saved list kept, no sideways scroll at 360).
- 2026-12-22, R1: B1, C2, C3, C4, C5. Tests: 500 shops told once each on one connection, through two crashes, while another job claims in between; every redirect of both hosts followed (no loop, at most one hop for shop pages); start-up refused without the code secret; plan lines. Backend 219 (pricing 44, plans 27, config and primitives 148), web 48, phone 18 pass.
- 2026-12-22, R2: E2 to E10, F9, and Approve / Reject for TrxID payments on Admin > Payments. New pages: Flags, Failed jobs, Support cases. The files touched pass: backend credits and billing, admin, manual payments, network access, site directory; web 127; phone 40.
- 2026-12-22, R3: E1, G1 to G12, H1 to H10; PRs #144, #120, #115, #102 and #80 closed. Tests of the files touched pass: backend about 700, web 526, phone 32. Walked locally in Bangla at 320, 330 and 340 px: 14 Workstation and Network pages, no sideways scroll, one app start a page.
- 2026-12-22, R4: suites and CI green, #192 and #193 released, live checks above.
