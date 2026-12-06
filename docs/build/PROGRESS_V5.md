# V5 build ledger (Creator Marketplace)
Spec: docs/V5_CREATOR_MARKETPLACE_SPEC.md · Started: 2026-12-03 · Branches: v5/m0, v5/m1 (from v5/m0)

## Now
WP: WP-M2.1 — Contracts   Step: Phase M1 code done (G-M1 manual checks and the full SQLite + PostgreSQL runs are operator actions); next: branch `v5/m2` from `v5/m1`, read WP-M2.1 + §6.3

## Status
| WP | Status | Commit | Verified | Notes |
|---|---|---|---|---|
| WP-M0.1 | DONE | 21c6dc4, 1ef62e9 | docs only; backend ruff + format + mypy clean (424 files); no tests (no code) | spec in docs/, ledger, ADR 0006/0007/0008, V5 row in IMPLEMENTATION_STATUS; no flag/env/migration |
| WP-M0.2 | DONE | 21f463d | new `test_tenant_kind.py` 12; migrations/auth_flow/tenant_isolation/admin/notifications/network/product_events 178 (+2 skipped); forecasting/onboarding/team/device_links/realtime/feedback/product_events_emits 93; billing/intake_capture 73; ruff + format + mypy clean (424 files); web 155 tests + typecheck + eslint; Flutter analyze + `auth_test.dart` 20 | migration a50001; no flag (no behaviour change for sellers); no new env var |
| WP-M0.3 | DONE | 7ae5212 | isolation suite 49 (16 new PartyOwned: reads, materialisation, raw SQL, writes, party columns immutable incl. system session, HTTP 404 via a sample route, realtime both channels, RLS helper); sample of suites over every ORM query: realtime/tenant_kind/orders/ledger 141 with isolation, money_api/migrations/customers/imports_sync 83 (+2 skipped); ruff + format + mypy clean (425 files) | no migration (no party table yet); `protect_tables()` PostgreSQL path first runs with M1 party tables / G-M0 PG suite |
| WP-M0.4 | DONE | 55cd388 | new `test_market_outbox.py` 10 (guard; other topics 0 queries; no lookup 0 queries; unattributed 0 rows; attributed exactly 1; replay in-transaction and after flush 0; order-level keys; handler refuses without consumer, hands over with one); platform_primitives/integrations_sync (enqueue + dispatch paths) inside the 355 below; ruff + format + mypy clean (428 files) | no migration, flag or env var; hook inert until WP-M3.1 installs the attribution lookup |
| WP-M0.5 | DONE | 6379a3f | new `test_market_foundations.py` 31; tenant_kind/team/team_invitations/admin/config/entitlements/production_config_check/platform_primitives/integrations_sync/realtime/analytics_api 355; web typecheck + eslint + 162 tests (new `market.test.mjs` 7, `ops.test.mjs` permission labels); Flutter analyze (13 files) + market_shell 23 (360×800 EN/BN) + main_shell/components/screens/auth 69 | flags all off; new env vars in both examples (none required until a flag is on); no migration |
| WP-M1.1 | DONE | 7fdbe05, 6c5428f, fe0c152 | backend: new `test_market_supply.py` 30; market_foundations/market_outbox/tenant_kind/realtime/migrations/entitlements/admin/team/config/production_config_check/platform_primitives/ai_parse/tenant_isolation 425 (+2 skipped; the 2 entitlement usage-list failures fixed, entitlements rerun 43); ruff + format + mypy clean (445 files); web typecheck + eslint + 168 tests; Flutter `market_supply_screens_test` 21 (onboarding steps 360×800 EN/BN, handle save) | migration a51001 (creator_profiles, creator_channels, market_handle_redirects, market_follows); flag `market_creator_signup_enabled`; `/v1/me` `market_creator_signup` |
| WP-M1.2 | DONE | 7fdbe05 | backend: new `test_market_supply.py` 30; market_foundations/market_outbox/tenant_kind/realtime/migrations/entitlements/admin/team/config/production_config_check/platform_primitives/ai_parse/tenant_isolation 425 (+2 skipped; the 2 entitlement usage-list failures fixed, entitlements rerun 43); ruff + format + mypy clean (445 files) | a51001 (market_listings, market_listing_terms, seller_market_settings); `taxonomy.yaml`; admin `market_moderate`; topic `market.listing.changed` |
| WP-M1.3 | DONE | 7fdbe05 | backend: new `test_market_supply.py` 30; market_foundations/market_outbox/tenant_kind/realtime/migrations/entitlements/admin/team/config/production_config_check/platform_primitives/ai_parse/tenant_isolation 425 (+2 skipped; the 2 entitlement usage-list failures fixed, entitlements rerun 43); ruff + format + mypy clean (445 files) (copilot fake model, schema violation discarded, cache; content kit preview; advisor = Appendix A numbers) | flag `market_ai_copilot_enabled`; env `MARKET_AI_DAILY_GLOBAL_CAP`, `MARKET_AI_MONTHLY_SHOP_CAP`; `ai_usage` purposes market_* |
| WP-M1.4 | DONE | 7fdbe05, 6c5428f | backend: new `test_market_supply.py` 30; market_foundations/market_outbox/tenant_kind/realtime/migrations/entitlements/admin/team/config/production_config_check/platform_primitives/ai_parse/tenant_isolation 425 (+2 skipped; the 2 entitlement usage-list failures fixed, entitlements rerun 43); ruff + format + mypy clean (445 files) (whitelist, public API flag/key/cache/search/redirect/storefront); web `network.test.mjs` 6 + parity rule | a51001 (market_public_listings/creators/sellers); flag `market_public_enabled`; env `MARKET_IP_HASH_KEY` required before it; topic `market.public_profile.changed`; nightly `market_projection_sync` 02:15 BDT |
| WP-M1.5 | DONE | 6c5428f, fe0c152 | web typecheck + eslint + 168 tests; Flutter analyze clean, `market_supply_screens_test` 21 (Join owner/non-owner, deals list, wizard step 1, become creator, 360×800 EN/BN) + market_shell/main_shell/components/screens/auth 92 | flag `market_enabled` per shop; seller terms `2026-12-seller-v1` |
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
| G-M0 | PARTIAL | isolation incl. `PartyOwned` (WP-M0.3), audit recorded, sellers unchanged with flags off (`/v1/me` + team lists, web `navFor`, Flutter `shellTabs` tests); targeted SQLite suites green. Open: full SQLite + PostgreSQL suites (operator action below) |
| G-M1 | PARTIAL | automated: listing from product → terms → publish → projection → public API (`test_market_supply`), public page has no private field (projection whitelist + API card keys), storefront renders for a creator with no contracts, onboarding screens fit 360×800 EN/BN. Open (operator): the same listing published end to end on web and phone against staging, a manual look at the public page, a timed ≤ 60 s onboarding on the phone |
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
- [ ] G-M0: run the full backend suite on SQLite and on PostgreSQL (`docker compose up -d`, `DATABASE_URL=postgresql+asyncpg://ecomsbd:ecomsbd@localhost:5432/ecomsbd_test`) for `v5/m0` (not run here: operator rule, targeted tests only; the 8 GB laptop killed the last PG run)
- [ ] Confirm §9 fee/limit defaults before any `market_*` flag is turned on (`MARKET_FEE_BPS_*`, commission bounds, hold days)
- [ ] G-M1 manual checks on staging: publish a listing from a product on the web wizard and on the phone, open its public page (no private field), time a creator onboarding on a 360×800 phone (≤ 60 s)
- [ ] Before `market_public_enabled`: set `MARKET_IP_HASH_KEY` (32+ random characters) on the API; the public API answers 503 without it
- [ ] Apply migration a51001 on staging/production (10 tables, RLS on) with the M1 release; the full PostgreSQL suite also covers it
- [ ] Review the creator and seller terms text behind `2026-12-creator-v1` / `2026-12-seller-v1` (the apps show the summary; a full terms page is not written yet)

## Decisions made during build (spec was silent)
- 2026-12-04 WP-M1.1: `POST /v1/creators` answers 409 `MARKET_CREATOR_EXISTS` with `details.tenant_id` when the user already owns a creator workspace (the client switches to it): "idempotent per user" without a second workspace, and §7 "refuses if the user already owns one". The workspace gets a Free subscription (the AI allowance is per tenant) and `onboarding_step=COMPLETE` (creator onboarding lives on the profile, `next_step`).
- 2026-12-04 WP-M1.1: Choosing the first handle starts no clock; only a change does (then once per 30 days). The old handle redirects for 90 days and nobody else can take it meanwhile; taking back one's own old handle ends its redirect. Reserved: platform/route words and anything starting `ecomsbd`.
- 2026-12-04 WP-M1.1: Channel URLs must be on the platform's own host; a new declared count drops the support verification. Support verifies through `POST /v1/admin/market/channels/{id}/verify` (new `admin.market_moderate`, SUPPORT/OPS/SUPERADMIN). The public storefront shows links only, never a follower count.
- 2026-12-04 WP-M1.1: `/v1/me` gains `market_creator_signup` (the global flag) so clients offer "Become a creator" only while sign-up is open; the web entry is `/studio` (and `/earn`'s CTA), the phone's is a More row. A creator workspace's `/dashboard` sends it to `/studio`.
- 2026-12-04 WP-M1.1: `market_follows` table ships with M1's migration (§6.2) but no endpoints: the "Following" feed and its follow button are WP-M5.3.
- 2026-12-04 WP-M1.2: Moderation: prohibited category or a prohibited keyword (whole words, bn/en/Banglish, `taxonomy.yaml`) holds a listing (`PENDING_REVIEW`); with `market_ai_copilot_enabled` the model can only add a hold, never clear one (M8). New words on a live deal are moderated again. A reject needs a reason. "acid" is not a keyword (hyaluronic acid serums); it stays a hazardous-category synonym.
- 2026-12-04 WP-M1.2: `hold_days_override` must be ≥ `MARKET_HOLD_DEFAULT_DAYS` ("may only lengthen the computed hold": the per-segment KM hold does not exist until M3.4, the default is its floor proxy). A listing is created with the shop's default terms or 10% when those fit the bounds; otherwise it waits for the wizard's terms.
- 2026-12-04 WP-M1.2: `market_listing_terms.change` records IMPROVEMENT / REDUCTION / NEUTRAL against the previous version (first = NEUTRAL); any worse field makes the whole change a REDUCTION. Rows refuse ORM update/delete (append-only).
- 2026-12-04 WP-M1.2: Publishing needs the seller terms (`SELLER_TERMS_VERSION`), accepted by `settings.manage` (the owner) through "Join ecomsbd Network"; `market_active_listings` counts ACTIVE + PENDING_REVIEW. `MARKET_MIN_WALLET_TO_PUBLISH_PAISA` is ESCROW-only and not checked in DIRECT (M4.3).
- 2026-12-04 WP-M1.2/M1.4: Two outbox topics drive the projections: `market.listing.changed` (§7) and a new `market.public_profile.changed` (kind CREATOR / SELLER) for storefronts and seller pages, which §7 does not list but M1.4 needs ("projection handlers for listings/creators/sellers").
- 2026-12-04 WP-M1.3: `market_ai_monthly` is metered (copilot, content kit); moderation assist is not (it is the platform's check). Market quotas are left out of the plan-usage list so shops without the market see no new row. Free Launch Mode caps market AI at `MARKET_AI_MONTHLY_SHOP_CAP` (100) per tenant a month, plus `MARKET_AI_DAILY_GLOBAL_CAP` (500) a day for everyone (the M0.5 follow-up).
- 2026-12-04 WP-M1.3: Content kit: a seller gets the full kit for its own listing; a creator gets a preview (1 caption, 1 hook, 3 hashtags, no script) until an ACTIVE contract exists (M2). Either is charged to the caller's tenant. Copilot/kit/moderation answers that break the schema are discarded and recorded INVALID.
- 2026-12-04 WP-M1.3: Advisor inputs: average of the shop's inside/outside Dhaka charges, else ৳90; delivered rate from ≥ 20 finished parcels, else 70%; COD fee 1%; return loss = delivery + ৳20; fee share from the plan (or the promo until its date). Every default is named in `inputs.estimated`.
- 2026-12-04 WP-M1.4: Public API rate limit 120/min per HMAC(`MARKET_IP_HASH_KEY`, client address). The web SSR fetches arrive from Cloudflare's addresses, so a per-visitor key (signed forwarded address) is deferred to WP-M2.3, which already needs the `/go` HMAC. "Recommended" sort is newest-first until the M5 ranker serves it. Cursor is an offset, capped at 960.
- 2026-12-04 WP-M1.4: Image URLs are presigned for an hour per response (computed locally, no bucket call); none while R2 is not configured. The sitemap lists `/deals` and `/earn` (EN/BN); deal pages are reached from them (no build-time API call).
- 2026-12-04 WP-M1.4: Public pages live in an `(network)` route group with `/bn/...` copies (the site's own `/terms/bn` style would collide with `/deals/[slug]`); `bn` joins the public route names the collision test guards. `lib/network-api.ts` is the one server-side fetch, allowed by the parity test and pinned to `${apiBaseUrl}/public/market`.
- 2026-12-04 WP-M1.5: The seller "Creators" overview is the Join card until joined; Settings links to `/creators/settings` (public page) for `market.view`. The phone wizard is the same four steps, compact (product + category, rate slider with advisor, words with AI, publish).
- 2026-12-04 Phase M1 commits are per layer (backend, web, Flutter) rather than per WP: the WPs share the migration, the `market` router and the shells.
- 2026-12-03 WP-M0.4: The duplicate guard found no existing duplicate (35 topics, one handler each), so there was no winner to keep. Re-registering the same definition (same module + qualname, e.g. a re-import) is allowed. — "keep today's effective winner explicitly" had nothing to keep.
- 2026-12-03 WP-M0.4: The fan-out does **not** check `market_enabled`. An attribution only exists for a shop that used the market; dropping an attributed order's delivery because the shop's flag was later switched off would leave its commission stuck for ever and the event could never be replayed. The flag gates new deals and screens, not the accounting of orders already attributed. — §1.1 financial correctness ranks above the §10 wording "if market_enabled for the tenant and …".
- 2026-12-03 WP-M0.4: No attribution table exists before M3 (`a53001`), so the hook's lookup is a seam (`set_attribution_lookup`) that WP-M3.1 installs with the one indexed read; until then the hook returns without a query. WP-M3.1 must also make sure an attribution created in the same transaction as `order.created` is visible to the lookup (or enqueue the outcome itself).
- 2026-12-03 WP-M0.4: Only `market.order_outcome` is declared now (M0.4 produces it). Its handler routes to a consumer WP-M3.3 installs (`set_outcome_consumer`) and raises `OutcomeNotConsumedError` while none is installed, so an outcome retries and parks DEAD rather than being acknowledged unprocessed. The other seven §7 topics are declared in the WP that consumes them: `market.listing.changed` M1.2/M1.4, `market.contract.changed` M2.1, `market.message.created` M2.2, `market.commission.changed` M3.3, `market.statement.changed` M4.2, `market.dispute.changed` M4.4, `discovery.embed_requested` M5.2. — §10 "a topic is added in the WP that consumes it".
- 2026-12-03 WP-M0.4: Order-level dedupe keys use `-` for the consignment; `order.created` (no status in its payload) uses `CREATED`, which is not an `OrderStatus`. Probe-then-insert like the other deduped producers (the order/parcel row is locked by the change). — key format `mkt:{order_id}:{consignment_id}:{new_status}` had no order-level case.
- 2026-12-03 WP-M0.5: A fourth permission `market.tag` ("tag a creator on an order") for ORDER_OPERATOR, also held by OWNER/MANAGER; the seller-tag endpoint (M3.1) accepts it. — §3.1 gives ORDER_OPERATOR "view + tag creator on an order" but lists tags under `market.manage`.
- 2026-12-03 WP-M0.5: Creator role matrix: OWNER market view/manage/money + team, settings, billing, data export; MANAGER view + manage; FINANCE view + money; ORDER_OPERATOR and VIEWER view. No shop permission (orders, money, stock) in a creator workspace. `permissions_for(role, kind)`; `Principal.can` passes the workspace kind. — §3.1 "same role names".
- 2026-12-03 WP-M0.5: `/v1/me`, the team member/role/invitation lists hide `market.*` for a shop whose `market_enabled` is off (`listed_permissions`); the checks themselves do not use the list. Market routers will also refuse a shop whose market is off (`MARKET_DISABLED`). — G-M0 "no visible change": the team matrix and permission counts render every listed permission.
- 2026-12-03 WP-M0.5: `/v1/me` gains `market_available` (the flag for the active workspace) and `market_seller_tab` (`MARKET_SELLER_TAB`); clients read both, missing = off / TAB. A creator workspace gets its Studio regardless of the flag. — clients had no way to learn a flag.
- 2026-12-03 WP-M0.5: Error codes added now (final copy, like the reserved V1 codes): `MARKET_DISABLED` 403, `MARKET_LISTING_NOT_ACTIVE` 409, `MARKET_SELF_DEAL` 409, `MARKET_CREATOR_EXISTS` 409, `DISCOVERY_UNAVAILABLE` 503 retryable. Later WPs add their own. — §10 lists "error codes" without names; these are the ones §3/§7/§10 name.
- 2026-12-03 WP-M0.5: "REQUIRED WHEN `market_public_enabled` / `market_embeddings_enabled`" cannot be checked at boot (flags live in the database): settings refuse short link/IP keys (< 32) and `EMBEDDINGS_PROVIDER=fake` in deployed environments and half a Cloudflare pair anywhere; the public endpoints (M1.4/M2.3) and the embed job (M5.2) must refuse while their key is missing. `MARKET_PLATFORM_TENANT_ID` must equal the a50001 row (config keeps its own copy of the constant; a test keeps them equal).
- 2026-12-03 WP-M0.5: Free Launch Mode lifts the market entitlements like every other (so `market_ai_monthly` is unlimited there). WP-M1.3 must add a per-shop monthly AI cap for market calls the way launch run 19 did for `ai_parse_monthly` (model spend). — §9 "FREE_LAUNCH_MODE makes limits unlimited as today".
- 2026-12-03 WP-M0.5: Flutter keeps the locked `MainDestination` (five seller tabs, their tests unchanged); marketplace tabs are a separate `MarketDestination` enum behind a `ShellTab` interface, and `BottomGlassNavigation` takes the list. TAB mode pins Money at the top of More and Home's money card opens it as a pushed page; MORE mode pins Creators. The creator shell has no new-order, search or bell (seller-only APIs). — §2.5.
- 2026-12-03 WP-M0.5: Web: Creators is the first item of Grow (`market.view`); creator nav = Studio (Feed, My deals, Earnings, Inbox, Profile) + Team; the palette offers no shop shortcuts to a creator. `/creators/*` and `/studio/*` are optional catch-all placeholders. Sign-in still lands on `/dashboard`: WP-M1.1 (the first way to get a creator workspace) must land a creator on `/studio`. — §2.5/§5.3/§5.4.
- 2026-12-03 WP-M0.2: `require_kind` only marks the request; `get_principal` enforces it (whichever resolves second checks). — A router-wide dependency on the session principal would read provider webhook `Authorization` headers and device keys as sessions (billing webhooks, intake/devices device-key routes share seller routers).
- 2026-12-03 WP-M0.2: SELLER_ONLY on every router except auth, tenants (/me, /tenant, create shop), team, account + exports, feedback, realtime, admin, public links and provider webhooks. Billing is gated whole (plans, usage, purchase). A route sweep test forces every new /v1 router to choose. — Most conservative reading of "orders, couriers, money, billing purchase…".
- 2026-12-03 WP-M0.2: PLATFORM row: name "ecomsbd platform", ACTIVE, onboarding COMPLETE, id = `PLATFORM_TENANT_ID` constant (`app/tenants/models.py`, copied into a50001). The `MARKET_PLATFORM_TENANT_ID` setting itself lands with the other §9 settings in WP-M0.5, which must validate it equals the seeded row. — §6.1: "id from config default constant".
- 2026-12-03 WP-M0.2: Admin tenant search returns one kind per list (default SELLER, `?kind=CREATOR|PLATFORM`). — §2.3 "lists get a `kind` filter".
- 2026-12-03 WP-M0.3: Party columns are immutable in every session (system included); a set whose old value was never loaded is refused (fail closed) — `active_history` was tried and removed: an async session cannot load an expired value on set (MissingGreenlet). — §2.3 "can never change after insert".
- 2026-12-03 WP-M0.3: The test party model lives on its own `DeclarativeBase`/metadata and its table is created by the test, so the drift test and realtime table map never see it; `party_owned_table_names()` walks `PartyOwned` subclasses (any registry). — "isolation suite extended with a test model" without a migration for a test table.
- 2026-12-03 WP-M0.3: Insert/update/delete of a party row need the active tenant to be a party; the guard does not check that the other party is the right kind (self-deal M16 and kind checks are service rules). — guard stays generic like ADR 0001.
- 2026-12-03 WP-M0.2: Clients read `kind` (web `workspaceKind()`, Flutter `WorkspaceKind`); unknown or missing = SELLER. Offline sync for creator workspaces is a WP-M0.5 shell concern. — "no UI change yet".

## Session log (newest first, one line each)
- 2026-12-04 Phase M1 Flutter: market data layer, creator onboarding on the Feed tab, Become a creator, seller Creators tab (Join, deals, 4-step wizard) fe0c152
- 2026-12-04 Phase M1 web: ecomsbd Network pages (EN/BN, SSR, cache headers, sitemap), Studio create/onboarding/profile, Creators overview/settings/deals/wizard 6c5428f
- 2026-12-04 Phase M1 backend: a51001, creators + handles + channels, taxonomy, listings + terms + moderation, AI copilot/kit/assist, advisor, projections + public API, admin queue 7fdbe05
- 2026-12-03 WP-M0.5 flags, permissions (+ creator matrix, hidden while market off), entitlements, §9 settings, MARKET_/DISCOVERY_ codes, RealtimeTopic.MARKET, /me market fields; web nav by kind + placeholders + route-collision test; Flutter shell tabs by kind/flag + placeholders 6379a3f
- 2026-12-03 WP-M0.4 register_handler duplicate guard, `app/market/hooks` enqueue-time fan-out to `market.order_outcome`, handler awaiting the M3.3 consumer 55cd388
- 2026-12-03 WP-M0.3 PartyOwned mixin + guards (read or_, materialisation, flush, raw SQL), realtime to both parties, `app/db/rls.py`, ADR 0007 limits 7ae5212
- 2026-12-03 WP-M0.2 tenants.kind + PLATFORM row (a50001), `/v1/me` kind, `require_kind`/SELLER_ONLY + MARKET_WRONG_WORKSPACE, all-shops audit (6 sites fixed), web/Flutter read kind 21f463d
- 2026-12-03 WP-M0.1 ADR 0006 tenant kinds, 0007 party-owned rows, 0008 ML ranks/rules move money; V5 status row 1ef62e9
- 2026-12-03 WP-M0.1 spec moved to docs/V5_CREATOR_MARKETPLACE_SPEC.md, ledger created 21c6dc4
