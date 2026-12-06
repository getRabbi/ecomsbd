# V6 build ledger (Creator Hire & Sponsored Content)
Spec: docs/V6_CREATOR_HIRE_SPEC.md · Started: 2026-12-07 · Branches: v6/h0 (from main `1b9b30b`), v6/h1 … v6/h6 (each from the previous one)

Operator override (2026-12-07): start now; the V5 G-M7 prerequisite in spec §11 is waived. No production changes for V6 (no deploy, no production migration, no flags). Per WP: only that WP's new or changed test files + ruff and mypy on the changed files; the full backend suite, web tests and Flutter analyze once at the end.

## Now
WP: WP-H0.2 — formats, pricing terms, settlement engine   Step: `app/hires/formats.yaml` + loader, Pydantic terms, pure `settle()` + ≥ 150 table cases

## Status
| WP | Status | Commit | Verified | Notes |
|---|---|---|---|---|
| WP-H0.1 | DONE | (this commit) | docs only, no code | ADR 0009 (hires, verification ladder, CPM only with API views), ADR 0010 (SocialPlatform port + manifests); V5 WP-M6.4 marked superseded in PROGRESS_V5.md |
| WP-H0.2 | TODO | | | |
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

## Session log (newest first, one line each)
- 2026-12-07 WP-H0.1 DONE: ADR 0009, ADR 0010, V5 M6.4 superseded.
- 2026-12-07 SETUP: spec moved to docs/V6_CREATOR_HIRE_SPEC.md (unchanged), branch v6/h0 from main `1b9b30b`, this ledger.
