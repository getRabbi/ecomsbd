# V6 build ledger (Creator Hire & Sponsored Content)
Spec: docs/V6_CREATOR_HIRE_SPEC.md · Started: 2026-12-07 · Branches: v6/h0 (from main `1b9b30b`), v6/h1 … v6/h6 (each from the previous one)

Operator override (2026-12-07): start now; the V5 G-M7 prerequisite in spec §11 is waived. No production changes for V6 (no deploy, no production migration, no flags). Per WP: only that WP's new or changed test files + ruff and mypy on the changed files; the full backend suite, web tests and Flutter analyze once at the end.

## Now
WP: WP-H0.3 — flags, permissions, entitlements, config, error codes, realtime topic HIRE   Step: flags in feature_flags.py, `hire.manage`/`hire.money`, entitlements, Settings, error codes, RealtimeTopic.HIRE

## Status
| WP | Status | Commit | Verified | Notes |
|---|---|---|---|---|
| WP-H0.1 | DONE | (this commit) | docs only, no code | ADR 0009 (hires, verification ladder, CPM only with API views), ADR 0010 (SocialPlatform port + manifests); V5 WP-M6.4 marked superseded in PROGRESS_V5.md |
| WP-H0.2 | DONE | (this commit) | new `test_hire_settlement.py` 290 table cases (A.1 exact; CPM 120-case grid, FLAT+CPM 60, CPC 12 with bot exclusion and caps, FLAT/removal/UGC licences, snapshot choice, guarantees, holdback 20 %/50 %, recheck drop rule incl. exactly −10 %, recheck day, hybrid + CPA, fees per plan + unused-cap refund, 400 random balanced settlements) + `test_hire_terms.py` 32 (catalogue = §2.2, CPM never without an API, format rules, invalid terms, funding); ruff + format + mypy clean (app/hires + the two tests) | `app/hires/formats.yaml` (14 formats) + `formats.py`, `terms.py` (FLAT, CPM, FLAT_PLUS_CPM, CPC, CPA = V5 TermsV1, HYBRID; licences; funding), `settlement.py` (`settle()`, `recheck()`, `views_at()`, `fee_paisa()`); package-data `app.hires`; no migration, flag or env var |
| WP-H0.3 | TODO | | | |
| WP-H1.1 | TODO | | | |
| WP-H1.2 | TODO | | | |
| WP-H1.3 | TODO | | | |
| WP-H1.4 | TODO | | | |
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
| G-H1 | NOT MET | |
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
- 2026-12-07 WP-H0.2: Format defaults the spec leaves open: SLA days MIDROLL/DEDICATED/BUNDLE 14, SHORT/END_CARD/LIVE_*/GIVEAWAY 7, overlays and UGC 10, PINNED_LINK/STORY_SET 3; on-screen minimum lower third 10 s, corner 30 s, top banner 10 s, live shout-out 120 s. HYBRID only where §2.2 says "hybrid with CPA" (midroll, live shout-out, live selling) and in BUNDLE; the hybrid's base model must itself be allowed for the format and platform.
- 2026-12-07 WP-H0.2: The settle-day reading is the newest API snapshot (L1/L2) within 24 h before the settle day, else the first API snapshot after it; none = AWAITING_READING (nothing settles). The recheck is on day 30 after publish (A.1's V30); with a settle day at or past day 30 it is 30 days after the settle day; never before a FLAT part's `min_live_days`.
- 2026-12-07 WP-H0.2: `settle()` settles the hire's own (escrowed) money only. The CPA part of CPA/HYBRID hires is paid by the hire's V5 contract through the V5 commission engine; `settle()` reports its sum as `cpa_paisa` and never adds it to `gross` (no double pay).
- 2026-12-07 WP-H0.2: `min_guarantee_views` changes no formula: a missed guarantee pays pro rata (`floor(rate × V / 1000)`, capped), the explain records `met` and the shortfall (input for reliability/disputes). CPC has no holdback (ecomsbd-tracked clicks; a platform cannot remove them).
- 2026-12-07 WP-H0.2: Content removed before the settle day: no FLAT part, CPM on the last API reading at or before removal, no holdback (the automatic dispute decides the rest, §2.6). CPM content removed after settling but before the recheck: holdback HELD_FOR_DISPUTE. FLAT/FLAT_PLUS_CPM removed before `min_live_days`: the whole holdback goes back to the seller. FLAT_PLUS_CPM's views rule reduces its whole holdback pro rata (seller-safe).
- 2026-12-07 WP-H0.2: Fees: seller fee = floor(paid gross × plan bps) (the fee funded on the unused cap is refunded, and at a reduced recheck the fee on the refunded part); creator fee = floor(released amount × 5 %) on each release (settle-day payable, then the released holdback).

## Session log (newest first, one line each)
- 2026-12-07 WP-H0.2 DONE: formats catalogue, terms, pure settle()/recheck(), 322 tests.
- 2026-12-07 WP-H0.1 DONE: ADR 0009, ADR 0010, V5 M6.4 superseded.
- 2026-12-07 SETUP: spec moved to docs/V6_CREATOR_HIRE_SPEC.md (unchanged), branch v6/h0 from main `1b9b30b`, this ledger.
