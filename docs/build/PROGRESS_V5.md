# V5 build ledger (Creator Marketplace)
Spec: docs/V5_CREATOR_MARKETPLACE_SPEC.md · Started: 2026-12-03 · Branch: v5/m0

## Now
WP: WP-M0.3 — `PartyOwned` guard   Step: read WP-M0.3 + §2.3; mixin in `app/db/base.py`, guard rules in `app/db/tenancy.py`

## Status
| WP | Status | Commit | Verified | Notes |
|---|---|---|---|---|
| WP-M0.1 | DONE | 21c6dc4, see log | docs only; backend ruff + format + mypy clean (424 files); no tests (no code) | spec in docs/, ledger, ADR 0006/0007/0008, V5 row in IMPLEMENTATION_STATUS; no flag/env/migration |
| WP-M0.2 | DONE | see log | new `test_tenant_kind.py` 12; migrations/auth_flow/tenant_isolation/admin/notifications/network/product_events 178 (+2 skipped); forecasting/onboarding/team/device_links/realtime/feedback/product_events_emits 93; billing/intake_capture 73; ruff + format + mypy clean (424 files); web 155 tests + typecheck + eslint; Flutter analyze + `auth_test.dart` 20 | migration a50001; no flag (no behaviour change for sellers); no new env var |
| WP-M0.3 | TODO | | | |
| WP-M0.4 | TODO | | | |
| WP-M0.5 | TODO | | | |
| WP-M1.1 | TODO | | | |
| WP-M1.2 | TODO | | | |
| WP-M1.3 | TODO | | | |
| WP-M1.4 | TODO | | | |
| WP-M1.5 | TODO | | | |
| WP-M2.1 | TODO | | | |
| WP-M2.2 | TODO | | | |
| WP-M2.3 | TODO | | | |
| WP-M2.4 | TODO | | | |
| WP-M2.5 | TODO | | | |
| WP-M3.1 | TODO | | | |
| WP-M3.2 | TODO | | | |
| WP-M3.3 | TODO | | | |
| WP-M3.4 | TODO | | | |
| WP-M3.5 | TODO | | | |
| WP-M4.1 | TODO | | | |
| WP-M4.2 | TODO | | | |
| WP-M4.3 | TODO | | | |
| WP-M4.4 | TODO | | | |
| WP-M4.5 | TODO | | | |
| WP-M5.1 | TODO | | | |
| WP-M5.2 | TODO | | | |
| WP-M5.3 | TODO | | | |
| WP-M5.4 | TODO | | | |
| WP-M5.5 | TODO | | | |
| WP-M5.6 | TODO | | | |
| WP-M5.7 | TODO | | | |
| WP-M5.8 | TODO | | | |
| WP-M6.1 | TODO | | | |
| WP-M6.2 | TODO | | | |
| WP-M6.3 | TODO | | | |
| WP-M6.4 | TODO | | | |
| WP-M7.1 | TODO | | | |
| WP-M7.2 | TODO | | | |
| WP-M7.3 | TODO | | | |

Statuses: TODO · IN_PROGRESS · DONE · BLOCKED: <CODE> · PARTIAL: <what remains>

## Gates
| Gate | Met? | Evidence |
|---|---|---|
| G-M0 | | |
| G-M1 | | |
| G-M2 | | |
| G-M3 | | |
| G-M4 | | |
| G-M5 | | |
| G-M7 | | |

## "All shops" audit (WP-M0.2)
| File:line | Means all shops? | Change |
|---|---|---|
| backend/app/notifications/jobs.py:49 `_active_tenants` | Yes: smart-alert scan, Friday summary | + `Tenant.kind == SELLER` |
| backend/app/forecasting/jobs.py:25 | Yes (reuses `_active_tenants`) | covered by the line above |
| backend/app/analytics/network.py:143 benchmark counts | Yes | + `Tenant.kind == SELLER` |
| backend/app/analytics/network.py:206 `_eligible` (cohorts) | Yes | + `Tenant.kind == SELLER` |
| backend/app/admin/service.py:136 `search_tenants` | Yes (console shop list) | `kind` filter, default SELLER; `kind` in the summary; `GET /v1/admin/tenants?kind=` |
| backend/app/product_events/service.py:196 `funnel` | Yes (distinct shops per step) | only SELLER tenants count |
| backend/app/auth/service.py:537 `_load_memberships` | No (one user's memberships) | returns `kind` (→ `/v1/me`, principal) |
| backend/app/autopilot/service.py:282 | No (one shop's status) | none |
| backend/app/referrals/service.py:189 | No (one shop) | none (referrals router is SELLER_ONLY) |
| backend/app/privacy/service.py:146 | No (restores one shop) | none |
| backend/app/confirmations/jobs.py:383 | No (joins seller-only confirmation rows) | none |
| backend/app/automation/jobs.py:753 | No (tenants from `automation_rules`) | none |
| backend/app/intake/coverage.py:139 | No (tenants from Meta connections) | none |
| backend/app/couriers/jobs.py:74 | No (tenants with courier accounts) | none |
| billing `reconcile_billing` / `expire_subscriptions` | No (subscription rows) | none; revisit if creator plans get subscriptions (WP-M0.5) |
| backend/app/api/v1/admin.py:317, :956; backend/app/voice/credits.py:633; backend/app/voice/routing.py:294 | No (joins from seller-owned rows) | none |

## Simulation results (WP-M5.5)
| Ranker | EDCI | NDCG@10 | Gini | New-listing min reached |
|---|---|---|---|---|

## Operator actions waiting (things only Rabbi can do)
- [ ] ...

## Decisions made during build (spec was silent)
- 2026-12-03 WP-M0.2: `require_kind` only marks the request; `get_principal` enforces it (whichever resolves second checks). — A router-wide dependency on the session principal would read provider webhook `Authorization` headers and device keys as sessions (billing webhooks, intake/devices device-key routes share seller routers).
- 2026-12-03 WP-M0.2: SELLER_ONLY on every router except auth, tenants (/me, /tenant, create shop), team, account + exports, feedback, realtime, admin, public links and provider webhooks. Billing is gated whole (plans, usage, purchase). A route sweep test forces every new /v1 router to choose. — Most conservative reading of "orders, couriers, money, billing purchase…".
- 2026-12-03 WP-M0.2: PLATFORM row: name "ecomsbd platform", ACTIVE, onboarding COMPLETE, id = `PLATFORM_TENANT_ID` constant (`app/tenants/models.py`, copied into a50001). The `MARKET_PLATFORM_TENANT_ID` setting itself lands with the other §9 settings in WP-M0.5, which must validate it equals the seeded row. — §6.1: "id from config default constant".
- 2026-12-03 WP-M0.2: Admin tenant search returns one kind per list (default SELLER, `?kind=CREATOR|PLATFORM`). — §2.3 "lists get a `kind` filter".
- 2026-12-03 WP-M0.2: Clients read `kind` (web `workspaceKind()`, Flutter `WorkspaceKind`); unknown or missing = SELLER. Offline sync for creator workspaces is a WP-M0.5 shell concern. — "no UI change yet".

## Session log (newest first, one line each)
- 2026-12-03 WP-M0.2 tenants.kind + PLATFORM row (a50001), `/v1/me` kind, `require_kind`/SELLER_ONLY + MARKET_WRONG_WORKSPACE, all-shops audit (6 sites fixed), web/Flutter read kind (this commit)
- 2026-12-03 WP-M0.1 ADR 0006 tenant kinds, 0007 party-owned rows, 0008 ML ranks/rules move money; V5 status row 1ef62e9
- 2026-12-03 WP-M0.1 spec moved to docs/V5_CREATOR_MARKETPLACE_SPEC.md, ledger created 21c6dc4
