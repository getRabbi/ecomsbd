# ecomsbd V5 — Creator Marketplace ("ecomsbd Network") Master Build Spec

> **Where this file lives:** copy it to `docs/V5_CREATOR_MARKETPLACE_SPEC.md` in the repo.
> **Who reads it:** Claude Code, one work package (WP) at a time. Read §1 once per session,
> then only the section of the WP you are working on (search for its `### WP-` heading).
> **Progress lives in:** `docs/build/PROGRESS_V5.md` (template in §11). The ledger is the
> source of truth for what is done; this file is the source of truth for what to build.
> **Run prompts:** §13 (Prompt A once, Prompt B every next session).

Written 2026-12-03 against `main` @ `850799b` (V4 live, migration head `a48001`).

---

## 0. What V5 is

### 0.1 The product in one paragraph

ecomsbd becomes a two-sided network. **ecomsbd.com** is an open marketplace where
F-commerce sellers list products as *deals* (commission %, terms, deal type) and
content creators take deals, promote them on their own Facebook/Instagram/TikTok/
YouTube/WhatsApp, and earn **only on delivered orders**. Orders still land in the
seller's own Page/inbox/courier flow, which ecomsbd already runs. ecomsbd tracks
who sold what, verifies delivery from courier truth, computes commission, holds it
until returns are unlikely, and manages the payment. The marketplace is the **main
product**. The existing seller SaaS (orders, couriers, COD, profit) is the **upsell**:
marketplace sellers convert to paid plans because creator orders flow through the
same pipeline and a paid plan lowers the marketplace fee.

Promise (use in copy): **"Product dao, creator share korbe, delivered hole tobei
commission — hishab ar taka ecomsbd sambhalabe."**

### 0.2 Why this wins (the moat to protect in every decision)

1. **Delivered-only commission needs courier truth.** ecomsbd already has courier
   status sync, `status_maps`, consignment outcomes and COD reconciliation. Reseller
   platforms and single-store affiliate programs do not see the seller's courier.
2. **Orders stay in the seller's own channel** (Page, inbox, WhatsApp), not a
   foreign storefront. Sellers keep their customers.
3. **Trust layer:** platform-managed payment, hold, disputes, verified performance
   (delivered rate, pays-on-time). Off-platform deals lose all of this.
4. **Matching engine:** the feed shows each creator the deals they will actually
   *deliver* sales on, and each seller the creators who deliver, not who has the
   most followers.

### 0.3 What changed vs the earlier chat plan (deep review against the code)

| # | Earlier idea | Final | Why (code evidence) |
|---|---|---|---|
| 1 | Creator = user with no tenant | Creator = **tenant with `kind=CREATOR`** | Realtime, notifications, `ai_usage`, `product_events`, RBAC (agency teams), privacy export/delete and ADR 0001 guards are all per tenant. Persona switch = existing "point this session at one of the caller's shops". |
| 2 | Creator workspace at `ecomsbd.com/creator` | Creator Studio at **`app.ecomsbd.com/studio`** | `next.config.ts`: the Supabase session is per origin; signing in on the apex leaves the user signed out on `app.`. ecomsbd.com stays the public network. |
| 3 | Creator dashboard reads projection copies | Bilateral rows are **`PartyOwned`** (new guard, ADR 0007) | One row, two tenants, guard-enforced. Copies drift. |
| 4 | New buckets in the seller COD ledger | **COD ledger untouched**; profit gets 2 new columns; marketplace money has its **own double-entry ledger** | `LedgerBucket` is courier money (COD receivable/settled). Mixing marketing money into it breaks reconciliation. `ProfitSnapshot` already models per-parcel costs (`ad_cost_paisa`…). |
| 5 | Commission engine registers a handler on `consignment.status_changed` | **Enqueue-time fan-out** (like public webhooks + automation) + duplicate-handler guard | `worker/jobs.py` stores `HANDLERS[topic] = func`: one handler per topic. A second registration silently replaces `integrations.outbound.on_consignment`. |
| 6 | `go.ecomsbd.com` short links | **`ecomsbd.com/go/{code}`** | No new hostname, no DNS/CORS/Supabase change; the web Worker is on the free plan with three routes. |
| 7 | `/@handle` page folder | `/@handle` → **rewrite** to `/u/[handle]` | App Router treats `@folder` as a parallel-route slot. Public paths must also avoid workspace route names (`products`, `pricing`, `network`… redirect to `app.`). |
| 8 | Messenger `ref` as the main attribution | Launch on **landing order form + promo code (parser + composer field) + seller tag**; Messenger `ref` when the Meta official path is live | Meta app review is still an operator item. |
| 9 | Escrow from day one | **`DIRECT` settlement at launch → `ESCROW`** when the bank/PSP partner is signed | Same commission state machine; only funding/release steps differ. No rework later. |
| 10 | Generic "ML" | ML sized for the **real free tier** | API/worker are `nf-compute-20` (0.2 vCPU, 512 MB); Supabase Free 500 MB DB (read-only above), session pooler max 15 clients; Workers AI 10k neurons/day. |
| 11 | — | **ML ranks, rules move money** | Same principle as V4 L9 (explainable policy with reason codes). |
| 12 | — | Self-deal refused by reusing `referrals.service._share_an_owner` | A seller must not "hire" their own creator workspace. |

### 0.4 Scope

**In V5:** creator workspaces and public profiles/storefronts; deal listings (from
existing products); deal types (open, approval, invite, custom offer, product
seeding); deal chat with anti-bypass masking; tracking links and promo codes;
attribution (landing form, code, composer field, seller tag, claims, Messenger ref
when Meta is live); commission engine (delivered units, partial, returns, holds,
clawback); market ledger, DIRECT and ESCROW settlement, payment-rail port; disputes;
reviews, levels and badges; discovery engine (feeds, search, recommendations,
auto-match, notifications ranking, experiments); AI copilot (listing copy, content
kit, moderation assist, commission advisor); seller "Creators" section (web + app);
creator Studio (web + app); public network pages (SEO); public API webhooks.

**Not in V5:** hosting creator videos, paid ad buying, cross-border sellers, creator
loans/advances, TikTok Shop or Meta Shops integration, customer-facing wallet,
native iOS-specific work beyond what Flutter already ships.

---

## 1. Global rules (read every session)

### 1.1 Precedence

Financial correctness → security and privacy → data integrity → V4 §1.2 invariants →
this spec's locked decisions (§1.3) → this spec's product rules (§3) → UX (§5).
Where this spec and V4 conflict, this spec wins **except** on financial correctness,
security, privacy and data integrity.

### 1.2 Invariants (never break)

All of V4 §1.2 still holds: integer **paisa**; tenancy guards + RLS on every new
table with client-role grants revoked; append-only ledgers; side effects through the
outbox and **every new outbox topic gets a handler in the same commit**; idempotency
on money/provider requests; no secrets, phone numbers or customer message text in
logs, exceptions, Sentry or snapshots; an unverified provider capability is
unsupported; webhook verifiers refuse everything when their secret is missing; an
estimate never renders as exact; cross-tenant access returns 404 and logs at ERROR;
every new feature ships behind a flag that **defaults off**.

Marketplace invariants added by V5:

1. **Privacy walls.** A creator never sees a customer's name, phone or address. A
   seller never sees a creator's payout details (except, in DIRECT mode, the receive
   number printed on that seller's own statements). Public pages never show product
   cost, margin, customer data, exact seller revenue (bands only) or any count
   below **k = 5**.
2. **Commission truth.** A commission exists only for an attribution, becomes
   `EARNED` only from a consignment outcome whose status `produces_collectible`, and
   only for delivered units. Amounts come only from `commissions.engine.compute()`
   using the contract's frozen terms version.
3. **One creator per order.** An attribution is never edited. A change is
   `REVOKED` + a new attribution, with a reason code and an actor (support or
   dispute outcome).
4. **No mutation of earned money.** An `EARNED`/`RELEASED` commission's amounts never
   change. Corrections are new transitions and new ledger entries.
5. **Balanced books.** Every market journal entry balances (Σ debit = Σ credit), is
   append-only and has a unique `business_key`.
6. **ML never moves money.** No model output changes a commission state, a hold or
   an amount. Integrity rules are deterministic, explainable and store a reason code.
7. **Served lists are auditable.** Every discovery response carries a `model_version`;
   sampled impressions record position and propensity.
8. **Public endpoints never trust client tenant ids**, are rate-limited and are safe to
   cache.
9. **Customer- and seller-written text is data, never instructions** to an LLM
   (V4 L12). The LLM only fills strict schemas.

### 1.3 Locked decisions (do not re-decide)

| # | Decision |
|---|---|
| M1 | A creator workspace is a **`tenants` row with `kind=CREATOR`**. Sellers are `kind=SELLER` (every existing row). One `kind=PLATFORM` row holds platform accounts. A user may own both kinds; switching persona = the existing session tenant switch. |
| M2 | Rows between one seller and one creator are **`PartyOwned`** (`seller_tenant_id`, `creator_tenant_id`), guard-enforced (ADR 0007). No ad-hoc cross-tenant joins outside `system_session(reason)`. |
| M3 | Public pages read only **public projection tables** with whitelisted columns, written by outbox handlers. |
| M4 | **Attribution priority:** promo `CODE` > `LANDING`/`REF_LINK` token > `SELLER_TAG` > approved `CLAIM`. Window 7 days (per-listing 1–30). Decided once by a versioned rule. |
| M5 | **Commission = pure function** of (terms snapshot, order snapshot, delivered units). Earned ≠ released ≠ paid. |
| M6 | Marketplace money moves only through the **market ledger** (double-entry). The COD ledger is not touched; profit sees commission via `ProfitSnapshot.creator_commission_paisa` and `market_fee_paisa`. |
| M7 | **Settlement mode** is config: `DIRECT` (launch) or `ESCROW` (partner). Same commission state machine. |
| M8 | **ML ranks, rules decide money.** |
| M9 | The ranker is a **port with versioned models**. A new model goes `SHADOW → INTERLEAVE → ACTIVE`; one flag rolls back to the Bayesian baseline. |
| M10 | **Free-tier budgets are requirements** (§1.7): no raw impression rows in Postgres, bounded job memory, embedding budget with graceful fallback. |
| M11 | The ranking **objective is delivered value** (creator earnings × seller contribution), never time-spent or clicks alone. |
| M12 | Workspaces for both personas live on **app.ecomsbd.com**. ecomsbd.com hosts the public network. Short links are **`ecomsbd.com/go/{code}`**. No new hostname at launch. |
| M13 | Market hooks on existing topics **fan out at enqueue** (`common/outbox.enqueue`), never by a second `register_handler` on an existing topic. |
| M14 | Every order source still enters the **Intake service** (V4 L1). The landing order form is a new capture source `MARKET_LANDING`. |
| M15 | **Pre-contract chat masks contact details** (phones, bKash/Nagad numbers, wa.me/m.me/t.me links, emails). |
| M16 | **Self-deal is refused**: a seller and a creator tenant that share an owner cannot contract. |

### 1.4 Conventions

Inherit V4 §1.4 (Python 3.12, FastAPI, SQLAlchemy 2 async, Alembic, ruff + format +
mypy strict; router per package in `app/api/v1/`; Riverpod/Dio/EN+BN in Flutter;
Next.js `(app)` group; stable error codes with Bangla message + `retryable`; worker
jobs registered in `app/worker/main.py`, idempotent, tenant-scoped session per tenant).
V5 specifics:

- **Backend packages:** `app/creators/`, `app/market/`, `app/attribution/`,
  `app/commissions/`, `app/market_ledger/`, `app/payment_rails/`, `app/disputes/`,
  `app/reviews/`, `app/discovery/`. Routers: `api/v1/market.py`, `creators.py`,
  `market_public.py`, `market_money.py`, `discovery.py`, `market_admin.py`.
- **Migrations:** ids `a50001` (M0), `a51001` (M1), `a52001` (M2), `a53001` (M3),
  `a54001` (M4), `a55001` (M5), `a56001` (M6), named `YYYYMMDD_0100_<id>_<slug>.py`.
  Run `alembic heads` first and chain from the real head (a48001 at writing). Single
  head, portable (ADR 0004), downgrade implemented, RLS on + grants revoked (copy the
  pattern from `a48001`).
- **Branches:** `v5/m0` … `v5/m7`, PRs into `main` by the operator only.
- **Realtime:** add `RealtimeTopic.MARKET = "market"`. Every new table goes in
  `TABLE_TOPICS` or `SILENT_TABLES` (`tests/test_realtime.py` enforces it). A
  `PartyOwned` change publishes to **both** tenants' channels.
- **Flags:** in `app/common/feature_flags.py`, default off (§9).
- **Error codes:** prefix `MARKET_` / `DISCOVERY_`, in the existing taxonomy.
- **Tests:** fake phones `017000000xx`; fake courier outcomes through the existing
  consignment service; fake LLM, fake embedding client, fake payment rail.
- **Flutter:** `lib/features/market_seller/`, `lib/features/creator_studio/`,
  strings in `lib/l10n/market_strings.dart` (EN + BN). Charts are `CustomPainter`s
  (ADR 0002), type scale per ADR 0003, blur fallback per ADR 0005, 360×800 overflow
  test for every new screen.
- **Web:** seller section `apps/web/app/(app)/creators/`, creator Studio
  `apps/web/app/(app)/studio/`; public pages `app/deals/`, `app/u/[handle]/`,
  `app/shop/[slug]/`, `app/o/[slug]/`, `app/go/[code]/route.ts`, `app/earn/`. A test
  asserts no public folder name is in `WORKSPACE_ROUTES`.

### 1.5 Definition of done (every WP)

V4 §1.5 items 1–7, plus:
8. Isolation tests for every new `TenantOwned`/`PartyOwned` table (outsider gets 404,
   both parties see a `PartyOwned` row, a third tenant does not).
9. Realtime mapping for every new table.
10. When a WP touches public data: the projection whitelist test (no column named
    like `cost`, `margin`, `phone`, `address`, `customer`, `payout`, `account`).
11. Budget checks where the WP has a job (memory, time, rows written per run).

### 1.6 Session rules for Claude Code

V4 §1.6 applies verbatim (loop per WP, hard rules, credit discipline), with the
ledger at `docs/build/PROGRESS_V5.md`. Additionally:
- Never open `docs/V4_MASTER_BUILD_SPEC.md` or `docs/CODPILOT_*` whole; `rg` them.
- Never change production flags, secrets or data. Flags are flipped by the operator.
- A WP that needs an operator input (payment partner, Cloudflare token, fee approval)
  builds port + fake + tests, marks `BLOCKED: <CODE>` and continues.

### 1.7 Free-tier budgets (hard requirements)

| Resource | Limit (verified 2026-12) | V5 budget |
|---|---|---|
| Northflank API + worker | `nf-compute-20`: 0.2 shared vCPU, 512 MB each | any job ≤ 200 MB RSS (`DISCOVERY_JOB_MAX_RSS_MB`), reads in chunks of ≤ 5,000 rows, ≤ 15 min per run, yields between chunks |
| Supabase DB | Free: 500 MB database size, read-only above it | market + discovery growth ≤ 2 MB/day at 1,000 daily active creators; size guard alerts at 350 MB, cuts sampling at 400 MB, stops sample writes at 450 MB |
| Supabase session pooler | 15 clients (production uses it) | no new engine or pool; jobs reuse the worker session; never hold a connection while computing |
| Redis (Northflank) | 4 GiB storage | discovery keys always have a TTL; total ≤ 300 MB |
| Cloudflare Workers AI | 10,000 neurons/day free; `@cf/baai/bge-m3` ≈ 1,075 neurons per M input tokens | ≤ 8,000 neurons/day (≈ 7.4 M tokens ≈ 29k listing embeddings/day); fallback to category vectors |
| Cloudflare Worker (web) | free plan, no KV/R2/D1/Queues, so no ISR | public pages SSR with `Cache-Control`; `/go` = one API call; watch requests/day |
| LLM | metered in `ai_usage` | per-tenant monthly entitlement, 24 h cache per input hash |

---

## 2. Architecture

### 2.1 System picture

```
 ecomsbd.com  (public network, SSR, no sign-in)        app.ecomsbd.com  (workspace, signed in)
 /deals  /deals/{slug}  /@{handle}  /shop/{slug}        kind=SELLER  → /creators/*  (seller section)
 /earn   /o/{slug} (order form)  /go/{code} (redirect)  kind=CREATOR → /studio/*    (creator studio)
        │                                                         │            Flutter app: shell by
        └──────────────► api.ecomsbd.com (FastAPI monolith) ◄─────┘            active tenant kind
                           creators · market · attribution · commissions
                           market_ledger · payment_rails · disputes · reviews · discovery
                             ├─ PostgreSQL (Supabase): business rows, projections, ledgers, stats
                             ├─ Redis: events, counters, feature cache, feed cache, seen-sets
                             ├─ ARQ worker: outbox handlers, rollups, training, release, digests
                             ├─ Cloudflare Workers AI (bge-m3): embeddings, free allocation
                             └─ LLM via existing AI port: copilot, content kit, moderation assist
```

### 2.2 Money and outcome flow

```
listing.published ─► moderation ─► public projection + embedding
creator takes deal ─► contract ACTIVE ─► tracking link + promo code
/go/{code} ─► click row ─► redirect (order form | Messenger | WhatsApp)
order source (form | code in chat | composer field | seller tag | Messenger ref)
   ─► Intake / draft ─► order ─► market_order_attributions (exactly one creator)
consignment.status_changed ─(enqueue-time fan-out)─► market.order_outcome
   ─► commission: TRACKED → PENDING → EARNED (hold) → RELEASABLE
        DIRECT:  weekly statement ─► seller marks paid ─► creator confirms ─► SETTLED
        ESCROW:  ledger release ─► creator available ─► payout via rail ─► PAID_OUT
returns / cancel ─► VOID (before release) or CLAWBACK (after release)
every step ─► notifications (both parties) · realtime MARKET · public webhooks · discovery signals
```

### 2.3 Tenancy model

- **`Tenant.kind`**: `SELLER` (default, all existing rows), `CREATOR`, `PLATFORM`
  (exactly one row; id in `MARKET_PLATFORM_TENANT_ID`; seeded by migration; no members).
- **`TenantOwned`** (ADR 0001): one party's own data (listings, profiles, settings,
  accounts, journal lines, interactions).
- **`PartyOwned`** (new, ADR 0007): rows between one seller and one creator
  (contracts, applications, threads, messages, links, codes, clicks, attributions,
  commissions, statements, disputes, reviews). Guard rules:
  - read and materialise only if the active tenant is the seller or the creator;
  - insert/update only if the active tenant is a party, or under `system_session`;
  - `seller_tenant_id` / `creator_tenant_id` can never change after insert;
  - outsider access → 404 + ERROR log, same as ADR 0001.
- **System tables** (no tenant): public projections, journal headers, discovery
  stats/embeddings/models, hold segments, recon runs. Written only under
  `system_session(reason)`. Public projections are read by public endpoints; the
  rest are never exposed raw.
- **"All shops" audit.** Every query that means "every shop" adds
  `Tenant.kind == SELLER`. Known sites at `850799b`: `notifications/jobs.py`
  (smart-alert scan), `analytics/network.py` (cohorts), `admin/service.py` (lists get
  a `kind` filter), plus anything `rg "select\(Tenant"`, `rg "Tenant.status =="`,
  `rg "for .* in .*tenants"` finds in jobs (Friday summary, forecasting, billing
  renewals, product events funnel).

### 2.4 Module map

| Package | Owns | Key collaborators |
|---|---|---|
| `creators` | creator workspace creation, profile, channels, handle, levels, storefront settings | tenants, auth session switch, uploads |
| `market` | taxonomy, listings, terms versions, moderation, deal types, contracts, applications, invites, offers, threads/messages + masking, links/codes, contract posts, sample requests, public projections, AI copilot | products, ai_usage, outbox, notifications |
| `attribution` | sources, priority rule, attributions, claims, Messenger ref, code detection | intake, chat_orders, orders, integrations/meta |
| `commissions` | `engine.compute()`, state machine, hold estimator, integrity rules, release job | consignments, profit, customers |
| `market_ledger` | accounts, journal, balances, DIRECT statements, fee invoices, recon | billing manual payments |
| `payment_rails` | `PaymentRail` port + YAML manifest, fake rail, partner adapter (blocked) | market_ledger |
| `disputes` | dispute lifecycle, evidence, SLA, outcomes → transitions + ledger adjustments | commissions, market_ledger |
| `reviews` | double-blind reviews, Bayesian ratings, badges | market |
| `discovery` | events, rollups, embeddings, vector index, candidates, rankers, re-rank, feeds, search, recommendations, experiments, training, monitoring, notification ranking, simulator | Redis, Workers AI, all above |

### 2.5 Surfaces and routing

| Surface | Where | Who |
|---|---|---|
| Public network | `ecomsbd.com/deals`, `/deals/{slug}`, `/@{handle}` (rewrite → `/u/[handle]`), `/shop/{slug}`, `/earn`, `/bn/...` versions | anyone (SEO) |
| Landing order form | `ecomsbd.com/o/{listing-slug}?r={link-code}` | shoppers |
| Short link | `ecomsbd.com/go/{code}` | shoppers (from creator posts) |
| Seller section | `app.ecomsbd.com/creators/*` + Flutter tab "Creators" | `kind=SELLER` with `market_enabled` |
| Creator Studio | `app.ecomsbd.com/studio/*` + Flutter creator shell | `kind=CREATOR` |
| Admin | existing admin API + `market_admin` endpoints | SUPPORT/ADMIN |

Flutter shell (flag `market_enabled`): seller tabs become **Home · Orders · Creators ·
Inbox · More** (Money moves to the top of More plus the existing Home money card;
config `MARKET_SELLER_TAB=TAB|MORE` lets the operator keep Money as a tab and put
Creators in More instead). Creator persona tabs: **Feed · Deals · Earnings · Inbox ·
Profile**.

---

## 3. Product rules (source of truth for behaviour)

### 3.1 Personas, roles, permissions

- **Seller** (`kind=SELLER`): existing roles. New permissions: `market.view`,
  `market.manage` (listings, invites, applications, contracts, tags, claims),
  `market.money` (wallet, statements, mark paid, deposits). OWNER/MANAGER: all three;
  FINANCE: view + money; ORDER_OPERATOR: view + tag creator on an order; VIEWER: view.
- **Creator** (`kind=CREATOR`): same role names. OWNER = the creator; MANAGER = an
  agency manager or assistant (can take deals, chat, see earnings); FINANCE = payouts;
  VIEWER = read. One user can be MANAGER in many creator tenants (agencies for free).
- **Support/Admin**: moderation, disputes, integrity review, ledger recon, model
  registry, experiments (existing admin roles).

### 3.2 Deal types

| Type | Starts by | Approval | Phase |
|---|---|---|---|
| `OPEN` | creator taps **Take** | none beyond eligibility (min level, districts) | M2 |
| `APPROVAL` | creator **Applies** | seller approves, or auto-approve rule matches | M2 |
| `INVITE` | seller **Invites** (private terms allowed) | creator accepts | M2 |
| `CUSTOM` | an **Offer** message in a thread (either side) | other side accepts → contract with those terms | M2 |
| `SEEDING` | creator requests a **free sample** on a listing with `samples_allowed` | seller approves → zero-value order, channel `SEEDING` | M2 |
| `SPONSORED` | offer with flat fee (+ optional commission) | fee escrowed, released on post approval | M6, `ESCROW` only |

A listing allows `OPEN` or `APPROVAL` publicly; `INVITE`/`CUSTOM` exist on top of
any listing. Capacity `max_creators` (null = unlimited) counts ACTIVE contracts.

### 3.3 Terms (versioned JSON, Pydantic `TermsV1`)

```json
{
  "schema": 1,
  "scope": "LISTING_PRODUCTS",
  "basis": "PERCENT",
  "rate_bps": 1000,
  "fixed_paisa_per_unit": null,
  "tiers": [{"min_delivered_in_month": 20, "rate_bps": 1200}],
  "cap_paisa_per_order": null,
  "new_customer_bonus_paisa": 0,
  "customer_discount_bps": 0,
  "attribution_window_days": 7,
  "hold_days_override": null,
  "samples_allowed": false,
  "valid_from": "2026-12-10T00:00:00+06:00",
  "valid_until": null,
  "eligibility": {"min_level": 1, "districts": null}
}
```

Bounds (config, §9): `rate_bps` 500–5000; `fixed_paisa_per_unit` ≥ 3000 (৳30); the
commission at the listing's display price must be ≥ `MARKET_MIN_COMMISSION_PAISA`;
`customer_discount_bps` 0–3000; tiers strictly increasing on both fields;
`hold_days_override` may only lengthen the computed hold; `scope` is
`LISTING_PRODUCTS` or `WHOLE_ORDER`.

**Versioning.** Any change writes a new `market_listing_terms` version. Existing
contracts keep their version. An improvement for the creator (higher rate, bonus) may
be pushed to existing contracts at once; a reduction applies to existing contracts
only after the creator accepts, or after `MARKET_TERMS_NOTICE_DAYS` (7) and only to
attributions created after that date. Commission always uses the contract's terms
version **at attribution time**.

### 3.4 Attribution

**Sources** (`AttributionMethod`):
- `CODE` — an ACTIVE promo code of **this seller** found in: the composer's "Creator
  code" field, the landing form, or the customer's chat text. Matching: normalise
  (uppercase, Bangla digits → ASCII, strip spaces/dashes) and match whole tokens
  against this tenant's active codes only (no free-text guessing, no LLM).
- `LANDING` — order placed on `/o/{slug}?r={link}`; the draft carries the link code.
- `REF_LINK` — Messenger `ref` (new thread: `messaging_postbacks` after Get Started;
  existing thread: `messaging_referrals`) stored on `ChatIdentity.ref_token/ref_at`;
  a draft from that identity inside the window inherits it. Flag
  `market_messenger_ref_enabled`; `BLOCKED: META_OFFICIAL_PATH_REQUIRED` until live.
- `SELLER_TAG` — seller picks the creator in the composer/editor (before booking).
- `CLAIM` — creator claims an order (seller's order number + note); seller approves.

**Rule `attribution.rules.decide` v1** (stored as `rule_version=1`):
1. Any `CODE` → that contract (several codes: first in text order; composer field wins
   over text).
2. Else a `LANDING`/`REF_LINK` token whose click is inside the window → that contract.
3. Else `SELLER_TAG`.
4. Else none. A `CLAIM` is only considered for an order with no attribution.

**Eligibility:** contract ACTIVE at click/order time (a click made while ACTIVE stays
valid for the window even if the contract ends); order belongs to the listing's
seller; not a self-purchase (§3.10). The attribution is decided when the order is
created/confirmed and **locks** when the consignment is BOOKED. After that only
support/dispute can `REVOKE` and re-attribute.

### 3.5 Commission computation (`commissions.engine.compute`)

Pure function, no I/O. Inputs: `TermsV1`, order snapshot (lines: product, variant,
unit price, qty, order discount), delivered quantities per line (from
`ConsignmentItem`; `DELIVERED` with no items = all delivered), creator's delivered
count under this contract in the current BDT calendar month (before this one),
`is_new_customer`, `fee_bps`, `tds_bps`.

1. Eligible lines by `scope`.
2. Allocate `order.discount_paisa` across all lines by line value with the
   largest-remainder method (allocations sum exactly).
3. `base_line = unit_price × qty_delivered − floor(allocation × qty_delivered / qty)`;
   `base = Σ base_line` over eligible lines (delivery fee and COD fee never included).
4. Rate: the highest tier whose `min_delivered_in_month` ≤ count; else `rate_bps`.
   Tiers are never retroactive.
5. `commission = floor(base × rate_bps / 10000)` (PERCENT) or
   `fixed_paisa_per_unit × Σ eligible delivered units` (FIXED).
6. `+ new_customer_bonus_paisa` if the customer had no earlier DELIVERED order with
   this seller.
7. Apply `cap_paisa_per_order`.
8. `fee = floor(commission × fee_bps / 10000)`; `tds = floor(commission × tds_bps / 10000)`.
9. `net_to_creator = commission − tds`; `seller_cost = commission + fee`.

Returns `CommissionQuote{base, rate_bps, commission, bonus, fee, tds, net_to_creator,
seller_cost, explain[]}`. Zero eligible base → state `VOID`, reason `NO_ELIGIBLE_ITEMS`.
`PARTIAL_DELIVERED` without item quantities → stays `PENDING`, reason
`PARTIAL_ITEMS_UNKNOWN`, and the seller gets a task; no guessing.

### 3.6 Commission state machine

| From | Trigger | To | Notes |
|---|---|---|---|
| — | attribution created | `TRACKED` | expected quote stored, labelled estimate |
| `TRACKED` | consignment BOOKED or later | `PENDING` | |
| `TRACKED`/`PENDING` | order cancelled; consignment CANCELLED/RETURNED/LOST/DAMAGED/FAILED | `VOID` | reason code from status |
| `PENDING` | DELIVERED or PARTIAL_DELIVERED with items | `EARNED` | `compute()`; `hold_until = delivered_at + H` |
| `EARNED` | return/refund recorded before release | `VOID` | `POST_DELIVERY_RETURN` |
| `EARNED` | `now ≥ hold_until` ∧ not frozen ∧ no integrity hold | `RELEASABLE` | release job, every 15 min |
| `RELEASABLE` | ESCROW: release journal posted | `RELEASED` | |
| `RELEASABLE` | DIRECT: added to a weekly statement | `STATEMENTED` | |
| `STATEMENTED` | statement settled | `SETTLED` | terminal |
| `RELEASED` | payout confirmed by rail | `PAID_OUT` | terminal |
| `RELEASED`/`STATEMENTED`/`SETTLED`/`PAID_OUT` | return/refund after release | unchanged + **clawback adjustment row** | deducted from creator's next money (never pulled from the creator's bank) |
| any non-terminal | dispute opened | `frozen = true` | release stops; resumes on resolution |
| any | dispute outcome | `VOID` / partial adjustment / unchanged | always a new transition + ledger entry |

Every transition is a row in `market_commission_transitions` (append-only) with
`reason_code`, actor (`SYSTEM`/user id/`SUPPORT`) and timestamp. Transitions use
optimistic locking (`version`) and unique business keys, so a replayed outbox event is
a no-op.

### 3.7 Hold period

`H(segment)` for segment = (category, delivery zone). Event of interest: a
post-delivery return/refund (RETURN_REQUESTED after DELIVERED, or a seller-recorded
refund). Estimate the survival function with **Kaplan–Meier** over delivered parcels
(censored at "today" when no return), take the **95th percentile** of the return time
among parcels that do return, clamp to `[MARKET_HOLD_MIN_DAYS=7,
MARKET_HOLD_MAX_DAYS=21]`. Until a segment has ≥ 200 delivered parcels **and** ≥ 30
post-delivery returns, use `MARKET_HOLD_DEFAULT_DAYS=10`. Weekly job writes
`market_hold_segments` (method `DEFAULT` or `KM`, n, value). Most BD returns happen
**before** delivery (RTO), and those never reach `EARNED`, so this hold protects
against the rarer post-delivery returns and courier settlement lag.

### 3.8 Fees and pricing (defaults, all config; operator confirms in §12)

| Item | Default | Notes |
|---|---|---|
| Platform fee, charged to the seller on top of commission | FREE 20% · STARTER 15% · PRO 10% of commission | the SaaS upsell; resolved from the plan at `EARNED` time |
| Launch promo | `MARKET_PROMO_FEE_BPS=0` until `MARKET_PROMO_FEE_UNTIL` | first 90 days recommended |
| Creator fee | 0% | supply side stays free |
| Commission floor/ceiling | 5%–50%, and ≥ ৳30 per delivered order | |
| Minimum payout (ESCROW) | ৳500 | rail cost passed through as shown in the manifest |
| Minimum wallet to publish (ESCROW) | ৳1,000 | auto-pause when below the 3-day reserve forecast |
| TDS on creator commission | `MARKET_CREATOR_TDS_BPS=0` | `BLOCKED: TAX_ADVICE_REQUIRED` until the operator sets it |

Worked example (Appendix A.1): price ৳1,000, cost ৳550, delivery ৳90, COD fee ৳10,
return loss ৳110, commission 10% (৳100), fee 20% of commission (৳20) → seller keeps
**৳230 per delivered order**, break-even delivery rate **32.4%**, and at a 75% delivery
rate earns **৳145 per shipped order** after returns.

### 3.9 Settlement modes

- **`DIRECT` (launch default).** ecomsbd holds no money. Releasable commissions roll
  into a weekly statement per (seller, creator) every Friday 10:00 BDT. The seller
  pays the creator (bKash/Nagad/bank, outside ecomsbd) and taps **Mark paid** (optional
  TrxID). The creator taps **Received**, or it auto-confirms after 7 days unless
  disputed. Unpaid after `MARKET_STATEMENT_DUE_DAYS=7` → `OVERDUE`: the seller's
  listings stop accepting new contracts, trust score drops, both parties are notified.
  Platform fees are billed monthly as a fee invoice paid through the existing manual
  payment (TrxID) flow with purpose `MARKET_FEE`.
- **`ESCROW` (when a licensed bank/PSP partner is live).** Seller deposits to a wallet
  at the partner; at `PENDING` the expected seller cost is reserved; release moves
  money to the creator's available balance and the fee to platform revenue; creators
  withdraw through the rail. Under-funded reserve → the commission is still tracked,
  the listing auto-pauses, the creator sees "seller funding pending".
- Mode is global config `MARKET_SETTLEMENT_MODE` with a per-seller override (pilot
  escrow sellers). Switching mode affects only commissions that become `RELEASABLE`
  after the switch.

### 3.10 Integrity rules (deterministic; reason codes; no ML)

| Code | Rule | Effect |
|---|---|---|
| `SELF_DEAL` | seller and creator tenants share an owner (`_share_an_owner`) | contract refused |
| `SELF_PURCHASE` | order customer phone HMAC equals a creator-tenant member's phone (same keyed HMAC; if keys differ, derive in memory from `phone_enc`, never log) | commission `VOID` |
| `CUSTOMER_BURST` | > 3 attributed orders from one customer to one creator in 7 days | integrity hold + review |
| `RETURN_ANOMALY` | n ≥ 10 and P(creator's failure rate on this seller > seller baseline + 15 pp) ≥ 0.95 (Beta–Binomial, Appendix A.6) | integrity hold on new `EARNED` + review |
| `CLICK_FLOOD` | > 20 clicks/hour from one hashed IP on one link, or known bot UA, or link-preview crawler | click marked bot, never counted |
| `UNPAID_STATEMENT` | DIRECT statement overdue | seller listings paused for new contracts |
| `MODERATION` | listing flagged | not public until approved |

The support review queue is ordered by a documented logistic **review score**
(Appendix A.7). The score orders the queue only; it changes no state.

### 3.11 Disputes

Types: `ATTRIBUTION`, `COMMISSION_AMOUNT`, `NON_PAYMENT`, `CONTENT_BREACH`,
`FRAUD`. Lifecycle: `OPEN → RESPONDED → IN_MEDIATION → RESOLVED{UPHELD|REJECTED|PARTIAL}`
or `WITHDRAWN`. The other party has 72 h to respond, else auto-escalates to mediation.
Opening freezes linked commissions/statements. Evidence: text + up to 5 images (R2
via existing uploads). Outcomes are applied only as new transitions, attribution
revoke/re-attribute and balanced ledger entries. A party may open at most 3 disputes
per 30 days without a support override.

### 3.12 Reviews, levels, badges

- **Reviews:** after a contract ends, or 14 days after its first released/settled
  commission. 1–5 stars + tags. **Double-blind**: both revealed when both submit or
  after 14 days. Displayed rating = Bayesian average `(C·m + Σr)/(C + n)`, `C=5`,
  `m` = platform mean.

  > **2026-12-25, ratings and reviews (deals and V6 hires; where it differs from the
  > bullet above, this wins).**
  > - **Opens:** a deal as above. A hire when it is settled or decided, and when it is
  >   cancelled after work started (14 days from `ended_at`). Never for an offer that
  >   was declined, expired, withdrawn or cancelled before work started.
  > - **Counts** (one rule, `app/reviews/counted.py`, for every rating, list, bar, badge
  >   and report): revealed, not removed by staff, no test workspace on either side, and
  >   among the 3 newest from that author about that workspace.
  > - **Shown:** the plain mean, one decimal, always with the count (`rating_avg`,
  >   `reviews`). The Bayesian `rating` stays for sorting, `min_rating` and `TOP_RATED`.
  >   Signed-in people see the average from the first review, with "New" below 5; public
  >   pages stay at 5 or more, with stars, tags and month and no text (§1.2).
  > - **Author:** readers see the kind of author and the month, never a name or a job.
  >   The two sides see each other's name.
  > - **Reply:** the reviewed side, once, at most 300 characters, contacts masked, final,
  >   within 30 days of the reveal.
  > - **Report:** the reviewed side, once: `ABUSE`, `PRIVATE_INFO`, `FAKE`, `WRONG_DEAL`.
  >   Staff keep it, hide the text (the stars still count) or remove it (nothing counts),
  >   with a written, audited reason, and can undo it. A low rating is not a reason.
  > - **Requests:** at most 3 per side and job (when it opens, day 3, day 11), only while
  >   that side has not written; then one notice when a review can be read and one for a
  >   reply. No notice carries the stars or the text.
- **Creator levels** (recomputed nightly; visibility multipliers deliberately small):

| Level | Rule | Visibility × | Access |
|---|---|---|---|
| 1 New | default | 1.00 | OPEN deals |
| 2 Rising | ≥ 5 delivered, Wilson LB(delivered rate) ≥ 0.50 | 1.05 | + APPROVAL auto-approve |
| 3 Pro | ≥ 50 delivered, LB ≥ 0.65, ≤ 1 upheld dispute against | 1.10 | + premium deals (`min_level` 3) |
| 4 Star | ≥ 300 delivered, LB ≥ 0.70 | 1.15 | + featured storefront slot |

- **Seller badges:** "Pays on time" (≥ 3 statements settled within 3 days, or ESCROW
  funded), "High delivery" (Wilson LB ≥ 0.75 over ≥ 50 parcels), "Fast reply" (median
  first reply < 2 h over ≥ 10 threads).

### 3.13 Who sees what

| Data | Seller | Creator | Public |
|---|---|---|---|
| Customer name/phone/address | yes (own orders) | **never** | never |
| Attributed order | full order | order number, date, district, item names + qty, item revenue, status, commission | never |
| Product cost / margin | yes | never | never |
| Creator payout method | DIRECT: the receive number on that seller's statements only (needed to pay); ESCROW: never | yes | never |
| Creator stats | delivered count, delivered rate band, level, reviews | own full stats | level, delivered band (k ≥ 5), rating |
| Seller stats | own full | delivered rate band, pays-on-time, rating | same as creator view |
| Deal chat | parties only | parties only | never |

Bands: delivered rate shown as `<60% · 60–70% · 70–80% · 80–90% · 90%+`; counts shown
only when ≥ 5 (`analytics/network_privacy.py` style thresholds).

### 3.14 Anti-bypass

Before an ACTIVE contract exists between the two parties, message text is masked:
BD phone numbers in Bangla or ASCII digits with any spacing (`(+?88)?0?1[3-9]\d{8}`
after digit normalisation), 11-digit bKash/Nagad style numbers, emails, and
`wa.me`/`m.me`/`t.me`/`facebook.com/messages` links → `••••` with a one-line Bangla
notice ("Deal shuru howar por number share kora jabe — payment protection er jonno").
Masking happens on write (stored masked, `body_masked=true`); the original is not
kept. After the contract, contact sharing is allowed but the protection copy
(hold, dispute, verified stats only on-platform) stays visible.

### 3.15 Notification catalogue (existing notifications module; both kinds are tenants)

Creator: new matching deals digest, invite received, application approved/declined,
offer received, first click on a link, order attributed, order delivered ("৳120
earned"), commission released/settled, statement overdue (seller late), level up,
dispute updates. Seller: application received, creator joined deal, first sale by a
creator, low wallet (ESCROW), statement due/overdue, claim submitted, dispute updates,
weekly creator ROI (added to the existing Friday summary). Every kind has EN + BN
copy, a category for opt-out, quiet hours 21:00–09:00 BDT, and a daily push cap
`MARKET_PUSH_DAILY_CAP=3` per user (excess goes to the in-app centre and digest).

---

## 4. Discovery engine — the matching "algorithm"

### 4.1 Objective and value model

Like Facebook's feed, the engine predicts several outcome probabilities and combines
them into one value. Unlike an attention feed, the value is **delivered money**:

```
For creator u and listing l at a feed slot:
  V(u,l) = p_open(u,l) · p_take(u,l) · s(u,l) · e(l)          creator earnings per impression
  W(u,l) =               p_take(u,l) · s(u,l) · Md(l)         seller contribution per impression
  where s = expected delivered orders in 30 days after a take,
        e = expected commission per delivered order, Md = seller's margin after commission and fee.

  Score(u,l) = V^1.0 · W_norm^0.3 · p_accept^γ · Q_seller · F_fresh · G_sat · H_fatigue · L_level
```

`p_accept` (γ = 1) only applies to APPROVAL deals (reciprocal recommendation: both
sides must want the match). `W_norm = W / median(W of candidates)`. Multipliers:
`Q_seller ∈ [0.5, 1.2]` (trust), `F_fresh = 1 + 0.5·e^(−age_days/3)`,
`G_sat = 1/(1 + (active_contracts/capacity)²)` (congestion: a full deal stops hogging
the feed), `H_fatigue = 0.7^(views_without_action − 1)` for views ≥ 1, `L_level` from
§3.12. Integrity demotion: moderation/overdue/flagged items get × 0 (removed) or × 0.3.

### 4.2 Pipeline (per request)

1. **Candidates (≤ 400)**, union of generators, each tagged with its source:
   embedding retrieval (creator interest vector → nearest clusters → listings),
   category/niche match, co-take neighbours of the creator's recent takes ("creators
   who took X also took Y"), following (sellers the creator follows), trending, fresh
   (age < 7 days), geo (seller ships to the creator's audience districts).
2. **Filters:** eligibility (ACTIVE, approved moderation, in stock, valid dates,
   `min_level`, districts, capacity not full, seller not paused/overdue, wallet funded
   in ESCROW), not already contracted, not hidden by the user, not self-deal.
3. **Scoring:** the active ranker (Stage A or B) returns p's and the score.
4. **Re-ranking:** greedy MMR diversity
   `pick argmax [ Score_i/max Score − μ·max_{j∈picked} sim(i,j) ]`, `μ = 0.3`,
   `sim = 1` same seller, else `0.5·[same category] + 0.5·cos_sketch(i,j)`; hard caps
   ≤ 2 per seller and ≤ 4 per category in the top 10; **exploration slots** at
   positions 3, 6, 10, 15, 20 filled by Thompson sampling among uncertain candidates.
5. **Serve + log:** response carries `model_version`, `request_id`, per item
   `position`, `source`, `reason_chips[]` ("Apnar audience: fashion", "Delivered rate
   80%+", "New"). Sampled impressions are logged with propensity.
6. **Cache:** top 100 per (viewer, surface) in Redis for `DISCOVERY_FEED_CACHE_SECONDS`
   (600); cursor pagination over the cached list; invalidated on take/hide/save/apply.

### 4.3 Signals (event taxonomy)

Client events (batched `POST /v1/discovery/events`, every 15 s or 20 events or on
app background; idempotent by `client_event_id`, dedupe set in Redis 24 h):
`impression` (≥ 50% visible for ≥ 1 s, once per item per session), `open`,
`dwell` (bucketed seconds), `save`, `unsave`, `share_click`, `copy_link`,
`copy_caption`, `take`, `apply`, `hide{reason}`, `follow_seller`, `search{query_hash}`.
Server events (emitted by services): `link_click`, `order_attributed`, `delivered`,
`returned`, `commission_released`, `review_submitted`. Anonymous public visitors get
a random first-party `vid` cookie (no PII); their events only feed aggregate counters.

**Storage (budget-driven):** raw events → Redis list → rollup job every 5 min:
counters into `discovery_item_daily`; meaningful events (save, hide, take, apply,
share, follow) into `discovery_interactions` (180-day retention); training rows into
`discovery_samples` = **all positives + negatives kept at rate w = 0.05** with weight
1/w (45-day retention). Impressions are never stored one row each. At 1,000 daily
creators × 60 impressions, raw rows would be ≈ 288 MB/month; the sampled design is
≈ 18 MB/month.

### 4.4 Stage A ranker (day 0, no training data) — Bayesian and explainable

- `p_open`: listing open-rate posterior mean `(α_c + opens)/(α_c + β_c + impressions)`
  with category prior `(α_c, β_c)` from method of moments over listings with ≥ 100
  impressions (fallback prior Beta(2, 38) ≈ 5%), multiplied by affinity
  `a(u,l) = clamp(0.5 + cos(u_interest, l), 0.2, 1.5)`.
- `p_take`: posterior of takes/opens per listing (fallback Beta(1, 9)), × affinity.
- `s(u,l)`: **Gamma–Poisson**. Creator rate `λ_u = (α0 + delivered_u)/(β0 + exposure_u)`,
  exposure in units of 30 contract-days, prior `α0 = 1, β0 = 2` (mean 0.5 delivered per
  30 contract-days, deliberately pessimistic); listing multiplier
  `κ_l = clamp(posterior_l / global, 0.3, 3)` from the same update per listing;
  `s = λ_u · κ_l` (expected delivered orders in the next 30 days).
- `e(l)`: commission at the listing's average item revenue (or fixed × avg units).
- `Q_seller = 0.5 + 0.7·WilsonLB(seller delivered rate)` clamped to `[0.5, 1.2]`.
- `p_accept`: 0.95 if the creator meets the listing's auto-approve rule, else the
  seller's approval-rate posterior Beta(1 + approved, 1 + declined).
- Creator interest vector (cold start): mean of embeddings of the niches picked at
  onboarding + the profile text embedding; updated online by an EMA
  `v ← normalise((1−η)·v + η·w_a·v_item)`, `η = 0.1`, weights open 1, save 2, share 2,
  take 4, delivered sale 8, hide −2.
- **Thompson sampling** for exploration slots: sample p_open and p_take from their Beta
  posteriors instead of using the mean.

### 4.5 Stage B ranker (learned) — when data exists

Turn on per head when it has ≥ 2,000 positive labels and ≥ 14 days of samples.

- **Heads:** `open` (impression → open), `take` (open → take): logistic regression;
  `sales` (take → delivered orders in 30 days): **Poisson regression with offset
  `log(days_active)`** so contracts younger than 30 days count correctly.
- **Features** (hashed into 2^18 buckets with `blake2b(digest_size=8)` — never
  Python's randomised `hash()`): context (surface, hour bucket, weekday, platform);
  creator (level, top niches, audience-size bucket, channel types, account-age
  bucket, delivered-30d bucket, EPC bucket, top audience district); listing (category,
  log-price bucket, rate bucket, commission-per-order bucket, seller trust bucket,
  delivered-rate LB bucket, age bucket, saturation bucket, has customer discount, deal
  type); crosses (niche × category, audience × price, level × deal type, district
  overlap, embedding-cosine decile, co-take decile, took-from-this-seller-before).
  Position is a training feature and is set to 1 at serving (position-bias correction).
- **Training:** pure Python, AdaGrad SGD, L2 1e-6, learning rate 0.05, 3 epochs,
  chronological split (train ≤ D−2, validate D−1), streaming in chunks, weights in
  `array('d')` (2^18 doubles = 2 MB). Runs nightly 03:00 BDT, ≤ 15 min, ≤ 200 MB.
- **Recalibration** for negative downsampling (He et al., *Practical Lessons from
  Predicting Clicks on Ads at Facebook*, ADKDD 2014): `q = p / (p + (1 − p)/w)`.
- **Metrics:** Normalised Entropy `NE = logloss / H(base rate)` (lower is better),
  AUC, calibration `Σp/Σy ∈ [0.9, 1.1]`.
- **Promotion:** `TRAINING → SHADOW` (scores logged, not served) for 7 days; promote
  to `INTERLEAVE` if NE ≥ 1% better than ACTIVE on ≥ 5 of 7 days and calibration in
  range; team-draft interleaving on 10% of feed requests; promote to `ACTIVE` when
  the candidate wins takes with a one-sided sign test p < 0.05, or (low traffic) after
  14 days with no loss and operator approval in the admin endpoint.
- **Auto-rollback:** if ACTIVE's NE is > 2% worse than Stage A's on 2 consecutive days,
  or calibration leaves `[0.8, 1.25]`, the job flips `market_learned_ranker_enabled`
  off for that head and raises an ops alert. Stage A is always available.

### 4.6 Stage C (scale path, same port)

Two-tower embeddings learned from interactions, or a GBDT ranker, only when Stage B
saturates. Requires an ADR to add `numpy` (or a separate Northflank job, paid plan
check per `infra/northflank/README.md`). `pgvector` only via a guarded
PostgreSQL-only migration branch per ADR 0004. The `Ranker`, `VectorIndex` and
`EmbeddingClient` ports do not change.

### 4.7 Embeddings and vector index

- `EmbeddingClient` port; `CloudflareEmbeddingClient` (httpx, Workers AI REST,
  model `@cf/baai/bge-m3`, multilingual incl. Bangla); `FakeEmbeddingClient` for
  tests. Daily neuron budget counter in Redis; over budget or provider down →
  category-centroid vectors, `DISCOVERY_EMBED_DEGRADED` metric, feeds keep working.
- Text: listing = title (bn + en) + category + tags + first 400 chars of description;
  creator = bio + niches + channel names. Seller/creator text is data (invariant 9).
- Store full 1024-d as float16 bytes and a **128-d sketch** (fixed-seed Gaussian random
  projection, `sketch_version`, L2-normalised) used for all in-Python similarity. At
  10,000 listings: ≈ 20 MB full + ≈ 2.5 MB sketches.
- `VectorIndex` port; `PyIvfIndex`: nightly k-means over sketches,
  `k = clamp(n/50, 8, 64)`; query = nearest 3 centroids → their members → exact
  sketch cosine. Rebuilt nightly and on demand when > 10% of listings changed.
- Query embeddings for search cached in Redis 7 days by normalised query hash.

### 4.8 Exploration, fairness, congestion

- Every newly approved listing is guaranteed `MARKET_NEW_LISTING_MIN_IMPRESSIONS`
  (150) eligible impressions within 72 h if an eligible audience exists; the
  exploration boost grows until met, then stops.
- Exposure caps for creators on the seller side: at most
  `MARKET_INVITES_PER_CREATOR_DAILY` (10) invites per creator per day across sellers,
  so top creators are not flooded and newer creators get chances.
- `G_sat` congestion multiplier and seller capacity prevent everyone piling onto one
  deal (matching-market congestion).
- Monitor exposure Gini daily for listings and creators; alert if > 0.7.

### 4.9 Surfaces served by the engine

| Surface | Ranking |
|---|---|
| Creator **For You** | full pipeline |
| **Trending** | `z = (takes_24h + 3·delivered_7d/7 − μ_7d)/σ_7d`, Bayesian-smoothed, eligibility filters |
| **New** | age < 7 days ordered by Stage A score |
| **Following** | followed sellers' listings, newest first, Stage A tie-break |
| **Search** | keyword match (normalised bn/en + Banglish synonym file `discovery/synonyms.yaml`) ∪ semantic (query embedding) → re-ranked by Score |
| **Similar deals** | co-take neighbours ∪ sketch neighbours |
| **Seller: Recommended creators** (per listing) | `R(u\|l) = p_take · s · Md · Q_creator · G_load · L_level`, `Q_creator = 0.6 + 0.4·WilsonLB`, `G_load = 1/(1+(open_invites_u/10)²)`, MMR across niches |
| **Seller: Lookalike creators** | sketch neighbours of the seller's best creator (by delivered value) |
| **Storefront `/@handle`** | creator's active contracts ordered by shopper conversion (orders per click posterior) |
| **Notifications/digest** | push if expected value ≥ θ and caps allow; θ tuned so ≤ 2 pushes/user/day; else digest 10:00 BDT (top 3 new matches) |

### 4.10 Experiments and monitoring

`discovery_experiments` (key, variants, traffic %, status). Assignment =
`blake2b(experiment_key + viewer_tenant_id) mod 10000` (stable, no table writes). The
daily monitor writes per model/variant: impressions, opens, takes, delivered value per
1,000 impressions, NE, AUC, calibration, PSI of the top 10 features, exposure Gini,
coverage (% eligible listings shown at least once). Admin endpoint lists models,
metrics and allows promote/rollback (SUPPORT role, audited).

### 4.11 Simulation benchmark (the proof gate before real traffic)

`python -m app.discovery.sim` builds a synthetic market with known ground truth: 500
creators, 800 listings, 12 categories, 16-d latent vectors,
`p_take = σ(a·⟨u,l⟩ + b_l)`, seller delivery rates ~ Beta(8, 3), 30 simulated days
with feedback (models retrain on simulated logs). Compares `RANDOM`, `POPULAR`,
`STAGE_A`, `STAGE_B`. Metrics: expected delivered commission per 1,000 impressions
(EDCI), NDCG@10 against ground truth, exposure Gini, share of new listings that reach
the minimum impressions. Fixed seed. A small config runs in CI in < 60 s.

**Gate:** `STAGE_A ≥ 1.15 × POPULAR` on EDCI; `STAGE_B ≥ 1.05 × STAGE_A` after
simulated day 14; exposure Gini ≤ 0.6; ≥ 95% of new listings reach the minimum within
72 simulated hours. This proves the algorithm behaves as designed on a market with
known truth; real-world lift is then measured by the online experiments in §4.10.

### 4.12 Compute targets

Feed p95 ≤ 400 ms on cache miss, ≤ 80 ms on cache hit, with ≤ 400 candidates scored in
pure Python (features pre-joined in Redis hashes `mkt:f:l:{id}`, `mkt:f:u:{id}`).
Nightly jobs (stats, neighbours, clusters, training, eval) finish by 05:00 BDT.

---

## 5. UX specification

### 5.1 Principles

1. **Bangla-first, Banglish-friendly.** Every string EN + BN; Bangla numerals in BN;
   search understands "panjabi / পাঞ্জাবি / punjabi".
2. **Money is always explained.** Every amount shows its state (estimate, pending, on
   hold until a date, available, paid) and a one-tap "keno?" explainer from the quote's
   `explain[]`.
3. **One-thumb, low-end Android first.** 360×800, skeleton loaders, cached lists
   (Drift) so feed and earnings open offline, images ≤ 100 KB thumbnails, TalkBack
   labels on every action, contrast from the existing design tokens.
4. **Reward outcomes, not attention.** Celebrations on delivered sales and releases,
   never on time spent. No infinite-scroll bait in notifications; weekly (not daily)
   streaks.
5. **Explain the algorithm.** Every recommended card shows 1–2 reason chips.
6. **Safety by default.** Masking notice, hold countdown, dispute button on every
   money row.

### 5.2 Public network — ecomsbd.com (flag `market_public_enabled`)

- **Home (`/`, existing page):** add two CTAs ("Creator hishebe income korun" → `/earn`,
  "Creator diye bikri baran" → sign-up as seller) and a top-deals strip (SSR).
- **`/deals`:** category chips, filters (commission ≥, price range, district), sort
  (Recommended, New, Highest commission, Top delivered), search bar. Card: image,
  title, price, **"৳120 / delivered order"**, seller badges, "32 creators earning"
  (only if ≥ 5), CTA **Take deal** → `app.ecomsbd.com/studio/deals/{id}?take=1`
  (sign-up/sign-in with return URL).
- **`/deals/{slug}`:** gallery, earnings simulator slider ("10 ta delivered = ৳1,200"),
  terms in plain words, seller card (delivered band, pays-on-time, rating), locked
  content-kit preview, similar deals, `Product` structured data, hreflang EN/BN.
- **`/@{handle}`:** creator storefront (avatar, bio, social links, level badge,
  products ranked for shoppers); each product's **Order** button → `/go/{code}`.
- **`/shop/{slug}`:** seller public page (opt-in): active deals and badges.
- **`/earn`:** creator landing + sign-up (benefits, how payment works, FAQ, examples).
- **`/o/{slug}?r={code}`:** one-screen order form (name, phone, address, district,
  variant, qty, note; honeypot; Bangla default). Success screen: "Seller apnake call
  kore confirm korbe". Creates an Intake capture (§3.4 `LANDING`).
- **`/go/{code}`:** route handler, one API call, 302 to the seller's chosen destination
  (order form, Messenger `m.me/{page}?ref=` when live, or WhatsApp `wa.me/{n}?text=`
  with the promo code prefilled). Unknown/disabled code → friendly page with the
  creator's storefront.
- Pages are SSR with `Cache-Control: public, s-maxage=60, stale-while-revalidate=300`;
  no client JS on grids except "load more"; LCP ≤ 2.5 s on a throttled 3G profile.

### 5.3 Creator Studio (web `/studio/*`, Flutter creator shell)

1. **Onboarding (≤ 60 s):** handle → pick ≥ 3 niches (chips) → paste channels
   (Facebook page/profile, Instagram, TikTok, YouTube, WhatsApp channel) with follower
   counts → audience districts → done. The first feed appears immediately (cold start
   from niches). Payout setup is asked only at the first earning.
2. **Feed:** tabs For You · Trending · New · Following. Card actions: **Take**, Save,
   Hide (reason sheet: "not my niche / commission low / seller trust / already
   promoted"), Share. Reason chips on every card.
3. **Deal detail:** commission and simulator, seller trust, terms in plain words,
   content kit, similar deals, **Take** (OPEN) / **Apply** (APPROVAL) / **Request
   sample**.
4. **Take flow:** one confirm sheet (terms summary + "commission shudhu delivered
   order e") → contract ACTIVE → **share sheet** with link + code + caption ready
   (Facebook, WhatsApp, copy).
5. **Content kit:** 3 captions (BN/EN), 5 hooks, hashtags, 20-s video script,
   product images to download; "Copy + Share".
6. **My deals:** active contracts with clicks, orders, delivered, earned; pause/end;
   add post URLs (proof of promotion).
7. **Earnings:** cards Tracked · Pending · On hold · Available (ESCROW) or Due from
   seller (DIRECT) · Paid; timeline per commission with hold countdown ("3 din por
   release"); monthly chart (CustomPainter); withdraw (ESCROW) or statements (DIRECT:
   Mark received / Not received → dispute).
8. **Inbox:** threads per seller, offers (accept / counter), masking notice.
9. **Profile & storefront editor:** bio, avatar, links, featured deals, handle.
10. **Level & badges, opt-in monthly leaderboard** (by delivered value).

Deep links: push taps and shared links open the right screen (`app.ecomsbd.com/studio/...`
and `/creators/...` as Android App Links through the app's existing link handling;
web fallback when the app is not installed).

### 5.4 Seller "Creators" section (web `/creators/*`, Flutter "Creators" tab)

1. **Overview:** attributed orders, delivered, return rate, commission cost, net
   contribution after commission (from profit snapshots), cost per delivered order vs
   the seller's ad cost; to-do list (applications, claims, statements due, wallet low).
2. **Deals:** list + **Create from product** wizard: (1) pick product/variants →
   (2) terms with **Commission Advisor** (suggested range from Appendix A.2, live
   profit-per-order and break-even delivery rate) → (3) AI copy + content kit review →
   (4) publish (moderation). Pause/resume/end, capacity, auto-approve rules,
   destination (form / Messenger / WhatsApp), samples on/off.
3. **Discover creators:** ranked list for a chosen deal with filters (niche, level,
   district, audience size), reason chips, **Invite top 10** (one tap, custom note,
   daily caps), lookalikes of the best creator.
4. **Applications:** approve/decline in one tap; rule editor.
5. **Contracts:** per creator: terms version history, stats, custom offer, pause/end.
6. **Orders from creators:** orders list filter "via creator", tag a creator, claims
   queue.
7. **Money:** DIRECT statements (Mark paid + TrxID) or ESCROW wallet (deposit,
   reserves, history); fee invoices.
8. **Disputes and reviews.**
9. **Settings:** defaults (commission, window, capacity, destination, auto-approve).

Existing surfaces gain: a **"Creator code"** field (with autocomplete of the shop's
active codes) in the web composer, phone quick-order, chat-draft review and the
extension's quick-order page; a creator badge on attributed order cards; a creator
section in the Friday summary.

### 5.5 Smart features (AI + math)

| Feature | How | Phase |
|---|---|---|
| Listing Copilot | LLM fills `ListingDraftV1` (title bn/en, description bn/en, category, tags) from product name/description/attributes | M1 |
| Commission Advisor | `c* = ε·M/((1+ε)(1+φ))` with ε prior 0.6 (learned per category later), shown as a range with profit simulator | M1 |
| Content Kit | LLM fills `ContentKitV1` (captions, hooks, hashtags, script) per listing; cached; creators can regenerate (entitlement-capped) | M1 |
| Moderation assist | keyword list + LLM classifier → `PENDING_REVIEW` | M1 |
| Auto-match & auto-invite | seller-side ranking + one-tap invite of top N | M5 |
| "Why this deal" chips | from ranker feature contributions | M5 |
| Smart digest | ranked daily digest + capped push | M5 |
| Earning moments | realtime + push on delivered and release | M3 |
| Smart replies in deal chat | LLM suggests 3 short replies; never sends by itself | M6 (flag) |
| Customer "share & earn" | after delivery the customer may become a micro-creator (opt-in link on the `/c/` page) | M6 (flag) |

All LLM calls: existing AI port pattern (httpx, strict JSON schema, Pydantic
validation, discard on violation), `ai_usage` purposes `MARKET_LISTING_COPILOT`,
`MARKET_CONTENT_KIT`, `MARKET_MODERATION`, `MARKET_SMART_REPLY`, 24 h cache per input
hash, entitlement `market_ai_monthly`.

### 5.6 Copy examples (BN)

- Card: "৳১২০ / delivered order · ২৩ জন creator আয় করছেন"
- Hold: "অর্ডার ডেলিভারি হয়েছে ✓ — ৩ দিন পর টাকা release হবে (return সুরক্ষা)"
- Masking: "ডিল শুরু হওয়ার পর নম্বর শেয়ার করা যাবে — এতে আপনার পেমেন্ট সুরক্ষিত থাকে"
- Seller advisor: "১০% কমিশনে প্রতি ডেলিভারিতে আপনার লাভ ৳২৩০ · ৩২% ডেলিভারি হলেও লস নেই"

---

## 6. Data model

All tables: `PrimaryKeyMixin`, `TimestampMixin`, portable types (`GUID`, `JSONColumn`,
`TZDateTime`, `Paisa`), RLS on, client grants revoked. **(T)** = `TenantOwned`,
**(P)** = `PartyOwned`, **(S)** = system (no tenant). Unique and partial-unique
constraints are written portably (PostgreSQL partial indexes only in guarded branches).

### 6.1 M0 — foundations (`a50001`)
- `tenants.kind` VARCHAR(16) NOT NULL DEFAULT 'SELLER', index; seed one `PLATFORM`
  row (id from config default constant).
- `PartyOwned` mixin (no table) + ADR 0007.

### 6.2 M1 — supply (`a51001`)
- `market_listings` (T seller): `product_id`, `variant_ids` JSON, `slug` (unique
  global), `title_en`, `title_bn`, `description_en`, `description_bn`, `category`,
  `tags` JSON, `display_price_paisa`, `images` JSON (storage keys), `deal_mode`
  (`OPEN`/`APPROVAL`), `current_terms_version`, `status`
  (`DRAFT`/`PENDING_REVIEW`/`ACTIVE`/`PAUSED`/`ENDED`/`REJECTED`), `pause_reason`,
  `max_creators`, `auto_approve` JSON, `destination` (`FORM`/`MESSENGER`/`WHATSAPP`),
  `moderation_state`, `moderation_reason`, `published_at`, `ends_at`.
- `market_listing_terms` (T seller, append-only): `listing_id`, `version`, `terms`
  JSON, `created_by_user_id`; unique (`listing_id`, `version`).
- `seller_market_settings` (T seller): defaults, `public_page_enabled`, `public_slug`
  (unique global), messenger page ref, WhatsApp number (enc), `max_auto_invites_daily`,
  `terms_accepted_version`, `terms_accepted_at` (marketplace seller terms).
- `creator_profiles` (T creator, one per tenant): `handle` (unique global),
  `display_name`, `bio_en`, `bio_bn`, `avatar_key`, `niches` JSON, `audience_districts`
  JSON, `languages` JSON, `level`, `level_changed_at`, `storefront_enabled`,
  `onboarding_completed_at`, `terms_accepted_version`, `terms_accepted_at`,
  `receive_method` (DIRECT: bKash/Nagad/bank, encrypted like `phone_enc`).
- `creator_channels` (T creator): `platform`, `url`, `followers_declared`,
  `followers_verified`, `verified_at`.
- `market_handle_redirects` (S): `old_handle`, `tenant_id`, `expires_at` (90 days).
- `market_follows` (T follower): `followee_tenant_id`; unique pair.
- Public projections (S, whitelisted columns only):
  `market_public_listings` (listing id, slug, seller public slug/name, titles,
  category, tags, display price, commission display, images, badges, creators-earning
  band, status, published_at), `market_public_creators` (handle, names, bio, avatar,
  niches, level, delivered band, rating, storefront items), `market_public_sellers`.

### 6.3 M2 — deals (`a52001`)
- `market_contracts` (P): `listing_id`, `terms_version`, `terms_snapshot` JSON,
  `source` (`OPEN_TAKE`/`APPLICATION`/`INVITE`/`CUSTOM_OFFER`), `status`
  (`ACTIVE`/`PAUSED`/`ENDED`), `started_at`, `paused_at`, `ended_at`, `end_reason`,
  `version`; at most one ACTIVE/PAUSED per (listing, creator) — enforced in service
  under a row lock on the listing + test.
- `market_applications` (P): `listing_id`, `note`, `state`
  (`PENDING`/`APPROVED`/`DECLINED`/`WITHDRAWN`/`EXPIRED`), `decided_by`, `rule`.
- `market_invites` (P): `listing_id`, `terms` JSON (optional private), `note`,
  `state`, `expires_at`.
- `market_threads` (P): `listing_id`, `contract_id`, `last_message_at`,
  `seller_unread`, `creator_unread`.
- `market_messages` (P): `thread_id`, `sender_tenant_id`, `sender_user_id`, `kind`
  (`TEXT`/`OFFER`/`SYSTEM`/`ATTACHMENT`), `body`, `body_masked`, `offer_terms` JSON,
  `offer_state`, `attachments` JSON.
- `market_tracking_links` (P): `contract_id`, `code` (unique global, 7-char Crockford
  base32, random), `channel_tag`, `disabled_at`.
- `market_promo_codes` (P): `contract_id`, `code`; unique (`seller_tenant_id`, `code`).
- `market_link_clicks` (P): `link_id`, `clicked_at`, `ip_hash` (HMAC with daily
  rotating salt), `ua_family`, `is_bot`, `referrer_host`, `vid_hash`; 90-day retention.
- `market_contract_posts` (P): `contract_id`, `url`, `platform`, `posted_at`.
- `market_sample_requests` (P): `listing_id`, `contract_id`, `state`, `order_id`.
- `orders.channel` gains value `SEEDING` (excluded from revenue, funnel and profit
  revenue; cost still counted).

### 6.4 M3 — attribution and commissions (`a53001`)
- `chat_order_drafts`: + `attribution_code`, `attribution_link_code`, `promo_code`.
- `chat_identities`: + `ref_token`, `ref_at`.
- Capture source constant `MARKET_LANDING` added to `CAPTURE_SOURCES`.
- `market_order_attributions` (P): `order_id` (unique), `contract_id`, `method`,
  `evidence` JSON (click id / code / ref), `rule_version`, `status`
  (`ACTIVE`/`REVOKED`), `revoked_reason`, `locked_at`, creator-safe snapshot
  (`order_number`, `district`, `items_summary` JSON, `item_revenue_paisa`,
  `last_consignment_status`).
- `market_attribution_claims` (P): `order_number`, `note`, `state`, `decided_by`.
- `market_commissions` (P): `attribution_id`, `consignment_id`, `state`, `base_paisa`,
  `rate_bps`, `commission_paisa`, `bonus_paisa`, `fee_bps`, `fee_paisa`, `tds_paisa`,
  `net_to_creator_paisa`, `seller_cost_paisa`, `expected_quote` JSON, `hold_until`,
  `frozen`, `frozen_reason`, `integrity_hold`, `integrity_reason`, `terms_version`,
  `version`, `earned_at`, `releasable_at`, `released_at`, `settled_at`, `void_reason`.
- `market_commission_transitions` (P, append-only).
- `market_commission_adjustments` (P): clawbacks and dispute adjustments (signed
  amount stored as `direction` + non-negative `amount_paisa`), `state`
  (`OPEN`/`APPLIED`).
- `profit_snapshots`: + `creator_commission_paisa`, `market_fee_paisa` (default 0),
  included in `total_cost_paisa`; a new profit revision is written when a commission
  becomes EARNED/VOID or is adjusted.
- `market_hold_segments` (S).

### 6.5 M4 — money (`a54001`)
- `market_accounts` (T owner, incl. PLATFORM tenant): `kind` (`SELLER_WALLET`,
  `SELLER_RESERVE`, `SELLER_PAYABLE` (DIRECT), `CREATOR_PENDING`, `CREATOR_AVAILABLE`,
  `CREATOR_RECEIVABLE`, `CREATOR_DUE` (DIRECT), `PLATFORM_FEES`, `PLATFORM_CLEARING`,
  `TDS_PAYABLE`); unique (`tenant_id`, `kind`).
- `market_journal_entries` (S, append-only): `business_key` (unique), `kind`,
  `occurred_at`, `memo`, `created_by`.
- `market_journal_lines` (T account owner, append-only): `entry_id`, `account_id`,
  `direction`, `amount_paisa ≥ 0`. Posting service writes all lines of an entry in one
  transaction under `system_session("market.ledger.post")`, asserts balance, and a
  nightly invariant job re-checks every entry and every account balance.
- `market_statements` (P): `period_start`, `period_end`, `amount_paisa`, `state`
  (`OPEN`/`PAID_MARKED`/`SETTLED`/`OVERDUE`/`DISPUTED`), `trx_ref`, `marked_at`,
  `confirmed_at`, `due_at`.
- `market_fee_invoices` (T seller): month, amount, state, linked manual payment id.
- `market_rail_operations` (T wallet owner): `kind` (`DEPOSIT`/`PAYOUT`/`REFUND`),
  `rail`, `status`, `provider_ref`, `amount_paisa`, `idempotency_key` (unique).
- `market_recon_runs` (S).
- `market_disputes` (P), `market_dispute_events` (P, append-only).

### 6.6 M5 — discovery (`a55001`)
- `discovery_item_daily` (S): `day`, `entity_type`, `entity_id`, `surface`,
  counters (`impressions`, `opens`, `saves`, `shares`, `takes`, `applies`, `hides`,
  `clicks`, `orders`, `delivered`, `returns`, `delivered_value_paisa`); unique key.
- `discovery_samples` (S): `head`, `viewer_tenant_id`, `listing_id`, `feature_ids`
  JSON (int list), `label`, `weight`, `position`, `model_version`, `propensity`,
  `served_at`; 45-day retention.
- `discovery_interactions` (T viewer): meaningful events; 180-day retention.
- `discovery_entity_stats` (S): `entity_type`, `entity_id`, posterior params and
  windows JSON, `updated_at`.
- `discovery_embeddings` (S): `entity_type` (`LISTING`/`CREATOR_PROFILE`/
  `CREATOR_INTEREST`/`CATEGORY`), `entity_id`, `model`, `dim`, `vector` (bytes),
  `sketch` (bytes), `sketch_version`, `text_hash`.
- `discovery_neighbors` (S), `discovery_clusters` (S).
- `discovery_models` (S): `head`, `version`, `status`, `params` (bytes), `metrics`
  JSON, `trained_from`, `trained_to`.
- `discovery_experiments` (S).

### 6.7 M6 — trust and growth (`a56001`)
- `market_reviews` (P): `author_side`, `stars`, `tags` JSON, `text`, `revealed_at`.
- `creator_level_history` (T creator).
- `market_referrals` (T referrer creator): referred creator tenant, state, reward kind
  (`BOOST` at launch; money only in ESCROW).

---

## 7. API surface (all under `/v1`)

Public (no auth; rate-limited per IP hash; cache headers):

| Method | Path | Notes |
|---|---|---|
| GET | `/public/market/deals` | cursor, category, q, sort, district |
| GET | `/public/market/deals/{slug}` | projection only |
| GET | `/public/market/creators/{handle}` | storefront; handle redirects |
| GET | `/public/market/sellers/{slug}` | opt-in only |
| POST | `/public/market/go/{code}` | called by the web route with `X-Market-Signature` (HMAC, `MARKET_LINK_HMAC_KEY`); records click, returns destination |
| POST | `/public/market/landing-orders` | `{listing_slug, link_code, name, phone, address, district, items[], note, hp}` → Intake capture; 5/hour per IP hash |
| POST | `/public/discovery/events` | anonymous aggregate counters only |

Creator (`kind=CREATOR`):

| Method | Path |
|---|---|
| POST | `/creators` (create creator workspace + switch session; refuses if the user already owns one) |
| GET/PATCH | `/market/creator/profile`, `/market/creator/channels` |
| GET | `/discovery/feed?surface=for_you\|trending\|new\|following&cursor=` |
| GET | `/discovery/search?q=` · `/discovery/similar/{listing_id}` |
| POST | `/discovery/events` (batch) |
| GET | `/market/listings/{id}` (creator view) · `/market/listings/{id}/content-kit` |
| POST | `/market/listings/{id}/take` · `/apply` · `/save` · `/hide` · `/sample-requests` |
| POST | `/market/follows` · DELETE `/market/follows/{seller}` |
| GET | `/market/contracts` · `/market/contracts/{id}` |
| POST | `/market/contracts/{id}/links` · `/posts` · `/pause` · `/end` |
| GET | `/market/earnings/summary` · `/market/commissions?state=` |
| POST | `/market/attribution-claims` |
| POST | `/market/payout-requests` (ESCROW) · `/market/statements/{id}/received` (DIRECT) |

Seller (`kind=SELLER`, permissions in brackets):

| Method | Path |
|---|---|
| GET/POST/PATCH | `/market/listings` (+ `POST /market/listings/from-product`) [manage] |
| POST | `/market/listings/{id}/publish` · `/pause` · `/resume` · `/end` [manage] |
| POST | `/market/listings/{id}/copilot` · GET `/market/listings/{id}/commission-advice` [manage] |
| GET | `/discovery/creators/recommended?listing_id=` · `/discovery/creators/lookalike?creator=` [view] |
| POST | `/market/invites` · `/market/invites/bulk` [manage] |
| GET/POST | `/market/applications` · `/{id}/approve` · `/{id}/decline` [manage] |
| GET/PATCH | `/market/contracts` · `/{id}` (pause/end/offer) [manage] |
| POST | `/market/attributions` (seller tag) · `/market/attribution-claims/{id}/decide` [manage] |
| GET | `/market/commissions` · `/market/statements` · `/market/wallet` [money] |
| POST | `/market/statements/{id}/mark-paid` · `/market/deposits` (ESCROW) [money] |
| GET/PATCH | `/market/settings` [manage] |
| GET | `/market/analytics/creators?from=&to=` [view] |

Both parties: `GET/POST /market/threads`, `/market/threads/{id}/messages`,
`POST /market/messages/{id}/offer/accept|decline|counter`, `GET/POST /market/disputes`,
`POST /market/disputes/{id}/events`, `POST /market/reviews`.

Admin (`market_admin.py`, SUPPORT/ADMIN, audited): moderation queue, integrity review
queue, disputes mediation, ledger recon, statements overview, models (list, promote,
rollback), experiments, budgets.

Webhooks: `POST /webhooks/payment-rails/{rail}/{token}` (verifier refuses when its
secret is missing). Public API webhook topics (`public_api/webhooks.py` + samples):
`market.contract.started`, `market.contract.ended`, `market.order.attributed`,
`market.commission.earned`, `market.commission.released`, `market.commission.voided`.

New outbox topics (each with its handler in the same commit): `market.listing.changed`,
`market.contract.changed`, `market.order_outcome`, `market.commission.changed`,
`market.statement.changed`, `market.message.created`, `market.dispute.changed`,
`discovery.embed_requested`.

---

## 8. Jobs (ARQ; BDT times; all idempotent, chunked, budgeted)

| Job | Schedule | Does |
|---|---|---|
| `market_projection_sync` | outbox-driven + nightly full | public projections |
| `discovery_rollup` | every 5 min | Redis → daily counters, interactions, samples |
| `discovery_embed` | outbox-driven, batched every 2 min | embeddings within budget |
| `commissions_release` | every 15 min | EARNED → RELEASABLE (+ ESCROW release) |
| `market_statements_weekly` | Fri 10:00 | DIRECT statements; overdue marking daily 10:30 |
| `discovery_stats_nightly` | 02:00 | posteriors, levels, badges, seller trust, Gini |
| `discovery_neighbors_nightly` | 02:30 | co-take, sketch neighbours, k-means clusters |
| `discovery_train` | 03:00 | Stage B heads (when enabled) |
| `discovery_eval` | 04:00 | metrics, promotion/rollback checks |
| `market_hold_estimator` | Sun 04:15 | KM hold per segment |
| `market_ledger_invariants` | 04:30 | balance + entry checks; alert on any failure |
| `market_retention_prune` | 04:45 | clicks 90 d, samples 45 d, interactions 180 d |
| `market_db_size_guard` | hourly | `pg_database_size` vs soft/hard limits |
| `market_digest` | 10:00 | creator digest, seller to-dos |
| `market_integrity_scan` | hourly | CUSTOMER_BURST, RETURN_ANOMALY, CLICK_FLOOD |
| `market_ledger_recon` | 06:00 (ESCROW) | rail statement vs ledger |

Every job has a runbook in `docs/runbooks/market_<job>.md` (detection, containment,
flag, recovery, verification).

---

## 9. Configuration and flags

Flags (`app/common/feature_flags.py`, default off): `market_enabled` (TENANT),
`market_public_enabled`, `market_creator_signup_enabled`,
`market_landing_orders_enabled`, `market_ai_copilot_enabled`,
`market_embeddings_enabled`, `market_learned_ranker_enabled`,
`market_escrow_enabled`, `market_messenger_ref_enabled`, `market_digest_enabled`,
`market_disputes_enabled`, `market_reviews_enabled`, `market_smart_replies_enabled`,
`market_customer_share_enabled`.

Environment (`.env.example` + `.env.production.example`, `# REQUIRED WHEN ...`):

```dotenv
MARKET_PLATFORM_TENANT_ID=00000000-0000-0000-0000-00000000e0b5
MARKET_SETTLEMENT_MODE=DIRECT
MARKET_FEE_BPS_FREE=2000
MARKET_FEE_BPS_STARTER=1500
MARKET_FEE_BPS_PRO=1000
MARKET_PROMO_FEE_BPS=0
MARKET_PROMO_FEE_UNTIL=
MARKET_MIN_COMMISSION_BPS=500
MARKET_MAX_COMMISSION_BPS=5000
MARKET_MIN_COMMISSION_PAISA=3000
MARKET_TERMS_NOTICE_DAYS=7
MARKET_ATTRIBUTION_WINDOW_DAYS=7
MARKET_HOLD_DEFAULT_DAYS=10
MARKET_HOLD_MIN_DAYS=7
MARKET_HOLD_MAX_DAYS=21
MARKET_STATEMENT_DUE_DAYS=7
MARKET_MIN_PAYOUT_PAISA=50000
MARKET_MIN_WALLET_TO_PUBLISH_PAISA=100000
MARKET_CREATOR_TDS_BPS=0
MARKET_PUSH_DAILY_CAP=3
MARKET_INVITES_PER_CREATOR_DAILY=10
MARKET_AUTO_INVITES_PER_LISTING_DAILY=20
MARKET_NEW_LISTING_MIN_IMPRESSIONS=150
MARKET_SELLER_TAB=TAB
MARKET_LINK_HMAC_KEY=                # REQUIRED WHEN market_public_enabled
MARKET_IP_HASH_KEY=                  # REQUIRED WHEN market_public_enabled
EMBEDDINGS_PROVIDER=cloudflare
EMBEDDINGS_MODEL=@cf/baai/bge-m3
CLOUDFLARE_ACCOUNT_ID=               # REQUIRED WHEN market_embeddings_enabled
CLOUDFLARE_AI_API_TOKEN=             # REQUIRED WHEN market_embeddings_enabled
MARKET_EMBED_DAILY_NEURON_BUDGET=8000
DISCOVERY_NEG_SAMPLE_RATE=0.05
DISCOVERY_SAMPLE_RETENTION_DAYS=45
DISCOVERY_FEED_CACHE_SECONDS=600
DISCOVERY_JOB_MAX_RSS_MB=200
DISCOVERY_DB_SOFT_LIMIT_MB=350
DISCOVERY_DB_HARD_LIMIT_MB=450
AI_MARKET_MODEL=                     # defaults to AI_PARSE_MODEL
```

Entitlements (`entitlements/catalog.py`; FREE_LAUNCH_MODE makes limits unlimited as
today; the fee is a price, not a limit, and follows §3.8): `market_active_listings`
(FREE 3 · STARTER 20 · PRO unlimited), `market_active_contracts` (FREE 30 · STARTER
300 · PRO unlimited), `market_auto_invite` (STARTER+), `market_creator_analytics_advanced`
(PRO), `market_ai_monthly` (FREE 20 · STARTER 200 · PRO 1,000 calls).

---

## 10. Phases and work packages

MVP launch = M0, M1, M2, M3, M4 (DIRECT + basic disputes), M5.1–M5.5, M5.7, M5.8
and M7. Stage B (M5.6) runs in shadow from launch and goes live when it passes its
gates. M6 follows launch.

### Phase M0 — Foundations

Migration `a50001`. Branch `v5/m0`.

### WP-M0.1 — Docs and ADRs

**Must**
- Spec at `docs/V5_CREATOR_MARKETPLACE_SPEC.md`; ledger `docs/build/PROGRESS_V5.md`
  from §11; a V5 row in `docs/IMPLEMENTATION_STATUS.md`.
- ADR 0006 "Tenant kinds: sellers, creators, platform" (M1, the audit rule).
- ADR 0007 "Party-owned rows" (guard semantics, RLS, realtime to both parties,
  alternatives rejected: projection copies, platform-only tables with manual filters).
- ADR 0008 "ML ranks, rules move money; free-tier budgets" (M8–M10, §1.7).

### WP-M0.2 — Tenant kind + "all shops" audit

**Must**
- `TenantKind` StrEnum (`SELLER`, `CREATOR`, `PLATFORM`); column `tenants.kind`
  NOT NULL default `SELLER`; migration seeds the `PLATFORM` row; downgrade removes it.
- `GET /v1/me` returns `kind` per membership; web and Flutter read it (no UI
  change yet).
- Audit: run `rg "select\(Tenant"`, `rg "Tenant.status =="`, `rg "TenantStatus.ACTIVE"`,
  `rg "for .* in .*tenant"` in `backend/app`; every "all shops" query adds
  `Tenant.kind == TenantKind.SELLER`; record each site and decision in the ledger.
  Known: `notifications/jobs.py`, `analytics/network.py`, `admin/service.py`.
- Seller-only endpoints (orders, couriers, money, billing purchase…) refuse a CREATOR
  or PLATFORM active tenant with 403 `MARKET_WRONG_WORKSPACE` through one dependency
  (`require_kind(SELLER)`) added to the seller routers — not per endpoint.
- Tests: a CREATOR tenant is skipped by every shop job; existing suites green.

### WP-M0.3 — `PartyOwned` guard

**Must**
- Mixin `PartyOwned` in `app/db/base.py` (`seller_tenant_id`, `creator_tenant_id`,
  both GUID NOT NULL, indexed) and guard rules in `app/db/tenancy.py` (§2.3): loader
  criteria `or_(seller == t, creator == t)`, materialisation check, flush guard
  (party columns immutable, active tenant must be a party unless system session),
  raw-SQL guard covers the new table names.
- `party_owned_table_names()`; isolation suite extended with a test model: seller sees,
  creator sees, third tenant gets nothing and 404 through a sample endpoint, update of
  a party column refused, system session can write.
- Realtime: `PartyOwned` changes publish the table's topic to both tenants.
- RLS migration helper for party tables (copy the `a48001` pattern).

### WP-M0.4 — Outbox hardening + market fan-out

**Must**
- `register_handler` raises at import if a **different** function is registered for a
  topic that already has one. If the guard finds an existing duplicate, keep today's
  effective winner explicitly and record it in the ledger.
- `app/market/hooks.schedule_event(session, event)` called from `common/outbox.enqueue`
  after the public-webhook and automation hooks. For `consignment.status_changed`,
  `order.status_changed` and `order.created`, if `market_enabled` for the tenant and
  the order has an ACTIVE attribution (one indexed lookup), enqueue
  `market.order_outcome` with dedupe key `mkt:{order_id}:{consignment_id}:{new_status}`.
  Everything else returns immediately (no query).
- New topics from §7 declared in `OutboxTopic`, each with a handler (no-op handlers are
  not allowed: a topic is added in the WP that consumes it).
- Test: enqueueing a consignment change for a non-attributed order adds zero rows;
  for an attributed order adds exactly one; replay adds none.

### WP-M0.5 — Flags, permissions, entitlements, config, shells

**Must**
- Flags (§9), permissions (§3.1) with role mapping, entitlements (§9), settings (§9)
  with validation, error codes (`MARKET_*`, `DISCOVERY_*`) with BN messages,
  `RealtimeTopic.MARKET`.
- Web: navigation by tenant kind (seller nav gets "Creators" when `market_enabled`;
  creator nav = Studio items); public-route collision test.
- Flutter: shell chooses destinations by active tenant kind and flag (§2.5),
  `MARKET_SELLER_TAB` honoured; tab placeholders with EN/BN strings; 360×800 tests.

**Gate G-M0:** SQLite + PostgreSQL suites green; isolation incl. `PartyOwned`; audit
recorded; no visible change for existing sellers with flags off.

### Phase M1 — Supply: creators, listings, public network

Migration `a51001`. Branch `v5/m1`.

### WP-M1.1 — Creator workspace, profile, channels, handles

**Must**
- `POST /v1/creators` (flag `market_creator_signup_enabled`): creates `kind=CREATOR`
  tenant + OWNER membership, switches the session (reuse the shop switch service),
  idempotent per user (one creator workspace per user; agencies join as MANAGER).
- Profile + channels CRUD (§6.2); handle rules `^[a-z0-9_.]{3,24}$`, reserved list
  (`admin`, `ecomsbd`, `support`, `help`, `api`, `app`, `deals`, `shop`, `go`…),
  case-insensitive unique, change at most once per 30 days with a 90-day redirect.
- Onboarding API returns the next missing step; niches validated against taxonomy;
  creator terms accepted (version stored).
- Channel follower counts are "declared" until verified by support review (or later
  the Meta Graph API after app review); never scraped.
- Web Studio onboarding + Flutter onboarding (≤ 60 s path), EN/BN.

### WP-M1.2 — Taxonomy, listings, terms, moderation

**Must**
- `app/market/taxonomy.yaml`: categories (slug, parent, `name_en`, `name_bn`,
  Banglish synonyms, `prohibited`), seeded with BD F-commerce categories (women's
  fashion, men's fashion, kids, beauty & skincare, health & personal care (no
  medicines), gadgets & accessories, home & kitchen, food & groceries, books &
  stationery, sports & fitness, jewellery & watches, crafts & local).
  Prohibited: weapons, drugs, tobacco/vapes, adult, prescription medicines,
  counterfeit/replica, gambling, financial schemes, live animals, hazardous goods.
- `POST /market/listings/from-product`: copies name/description/images/price from the
  product (variants selectable); cost never leaves the seller tenant. Up to 6 images
  through the existing uploads module (client-compressed to ≤ 1600 px).
- Terms validation (§3.3), versions append-only, improvement vs reduction rule.
- Publish → moderation: prohibited keywords (bn/en/Banglish) + category flag + (flag
  `market_ai_copilot_enabled`) LLM classifier → `ACTIVE` or `PENDING_REVIEW`; admin
  queue approve/reject with reason.
- Entitlement `market_active_listings`; `market.listing.changed` topic + handler.

### WP-M1.3 — AI copilot, commission advisor, content kit

**Must**
- `ListingDraftV1`, `ContentKitV1` Pydantic schemas; AI port reuse (fake in tests);
  untrusted-text wrapping; discard on schema violation; `ai_usage` purposes; 24 h cache;
  entitlement `market_ai_monthly`; outage → manual fields, never blocks publishing.
- Commission advisor endpoint: inputs from product price/cost, the shop's delivery
  rules (zone charges) and its delivered/return history (or BD defaults labelled
  estimate) → `{suggested_low_bps, suggested_bps, suggested_high_bps,
  profit_per_delivered_paisa, break_even_delivery_rate, explain[]}` (Appendix A.1–A.2).
- Content kit endpoint for creators with an ACTIVE contract or on a public listing
  (preview limited).

### WP-M1.4 — Public projections, public API, public pages

**Must**
- Projection handlers for listings/creators/sellers (system session, whitelisted
  columns), nightly full rebuild, whitelist test (§1.5 item 10).
- Public API (§7) with rate limits, cache headers, handle redirects, k ≥ 5 bands.
- Web pages (§5.2): `/deals`, `/deals/[slug]`, `/u/[handle]` with rewrite
  `/@:handle → /u/:handle` (`beforeFiles`, host = apex), `/shop/[slug]`, `/earn`,
  `/bn/...` variants, `sitemap.ts` entries, metadata + structured data; collision test.

### WP-M1.5 — Seller deals UI

**Must**
- Seller opt-in: Settings → Creators → "Join ecomsbd Network" (accept marketplace
  terms, version stored); only shops with `market_enabled` see it.
- Web `/creators/deals` list + 4-step wizard (§5.4.2) with the advisor and simulator;
  Flutter "Creators" tab: overview placeholder + deals list + wizard (compact).
- EN/BN, 360×800, empty states ("Prothom deal toiri korun — 2 minute").

**Gate G-M1:** listing from product published end to end on web and phone; the public
page shows no private field (test + manual check); creator onboarding ≤ 60 s on
360×800; storefront renders for a creator with no contracts.

### Phase M2 — Deals, chat, links

Migration `a52001`. Branch `v5/m2`.

### WP-M2.1 — Contracts

**Must**
- Take (OPEN), apply/approve/decline/auto-approve (APPROVAL), invite/accept,
  custom offers → contract with frozen `terms_snapshot`; capacity under a row lock;
  eligibility (`min_level`, districts); `SELF_DEAL` refusal (reuse `_share_an_owner`);
  entitlement `market_active_contracts`; pause/resume/end by either side with reason.
- Seller overdue (DIRECT) or paused listing → no new contracts (`MARKET_LISTING_NOT_ACTIVE`).
- `market.contract.changed` → notifications + realtime + public webhooks.

### WP-M2.2 — Threads, messages, offers, masking

**Must**
- Thread per (listing, creator); messages with masking (§3.14) on write, tests with
  Bangla digits, spaced digits, `+88`, links; offers with accept/decline/counter that
  create or update a contract version; attachments via existing uploads (images ≤ 5 MB).
- Unread counters per side; realtime to both; push respects caps and quiet hours.

### WP-M2.3 — Tracking links, promo codes, `/go`

**Must**
- On contract start: one link (7-char Crockford base32, random, unique) and one promo
  code (default from handle, uppercase, 4–12 chars, unique per seller, editable once).
- `POST /public/market/go/{code}` (HMAC from the web route): resolve under
  `system_session("market.link_resolve")`, record click (bot/preview detection incl.
  `facebookexternalhit`, rate rule `CLICK_FLOOD`), return destination; disabled →
  storefront fallback.
- Web `app/go/[code]/route.ts`: one API call (forwards `CF-Connecting-IP` and the
  user agent inside the HMAC-signed request), 302, `Cache-Control: no-store`; p95
  target ≤ 400 ms. The HMAC key is a Worker secret (`wrangler secret put`), never a
  `NEXT_PUBLIC_*` value.

### WP-M2.4 — Samples and posts

**Must**
- Sample request → seller approves → zero-value order with channel `SEEDING`
  (creator gives the shipping address with consent; excluded from revenue and funnel
  counts; costs still counted); contract posts (URL + platform) listed for the seller.

### WP-M2.5 — Deals UI (both personas)

**Must**
- Studio: deal detail, take/apply flow, share sheet (link + code + caption), my deals,
  inbox with offers; interim feed = New + category filter (replaced in M5.8).
- Seller: applications, invites, contracts, inbox; badges on order cards.

**Gate G-M2:** take → contract → link → `/go` redirect works on staging (p95 ≤ 400 ms);
masking tests pass; self-deal refused; both parties see the thread in realtime.

### Phase M3 — Attribution and commissions

Migration `a53001`. Branch `v5/m3`.

### WP-M3.1 — Attribution sources and rule v1

**Must**
- Landing order form → Intake capture source `MARKET_LANDING` → draft carries
  `attribution_link_code`; on confirm, `AttributionService.attach_from_draft` in the
  same transaction (flag `market_landing_orders_enabled`).
- Code detection: deterministic token match against the tenant's active codes in chat
  text (capture), the composer field (web, phone, quick-order, extension page) and
  the form; `promo_code` on drafts; customer discount from terms applied through the
  existing COD rule (items + delivery − discount).
- Website integrations (WooCommerce/Shopify external orders): a coupon code equal to an
  active promo code counts as `CODE` if the integration already receives the coupon;
  otherwise record "not available" in the ledger (no new provider call).
- Seller tag; claims (create, decide); Messenger ref capture on `ChatIdentity` behind
  `market_messenger_ref_enabled` (`BLOCKED: META_OFFICIAL_PATH_REQUIRED` for live).
- `rules.decide` v1 (§3.4) with table-driven tests for every precedence and window
  case; lock at BOOKED; revoke only by support/dispute.

### WP-M3.2 — Commission engine

**Must**
- `commissions/engine.py` pure `compute()` (§3.5) with ≥ 200 table-driven cases:
  partial delivery, discount allocation (sums exact), tiers, caps, bonus, FIXED basis,
  zero base, rounding never creates or loses a paisa across lines, fee and TDS.

### WP-M3.3 — State machine + outcome handling + profit

**Must**
- `market.order_outcome` handler: maps consignment status to transitions (§3.6) via
  the existing `ConsignmentStatus` properties (`is_terminal`, `produces_collectible`);
  optimistic locking; idempotent replays.
- Transitions table, adjustments, `market.commission.changed` → notifications
  (both), realtime, public webhooks, discovery server events.
- `ProfitSnapshot.creator_commission_paisa` and `market_fee_paisa`; a new profit
  revision on EARNED/VOID/adjustment; Insights and order profit views show the line.

### WP-M3.4 — Hold, release, integrity

**Must**
- KM estimator job (§3.7, Appendix A.8) with tests on synthetic survival data
  (censoring included); `market_hold_segments`.
- Release job every 15 min; integrity rules (§3.10) with reason codes; support review
  queue ordered by the review score (Appendix A.7).

### WP-M3.5 — Earnings and attribution UI

**Must**
- Studio earnings (§5.3.7) with hold countdowns and explainers; attributed orders
  list (creator-safe fields only); claim form.
- Seller: "Creator code" field everywhere orders are entered; "via creator" filter;
  claims queue; commission line on the order detail.
- Earning-moment push + in-app celebration on DELIVERED and release.

**Gate G-M3:** with the fake courier: landing order → delivered → EARNED → hold →
RELEASABLE; return before and after release; partial delivery; profit snapshot shows
commission; engine cases green.

### Phase M4 — Money

Migration `a54001`. Branch `v5/m4`.

### WP-M4.1 — Market ledger

**Must**
- Accounts, entries, lines (§6.5); `post(entry_kind, business_key, lines)` refuses an
  unbalanced entry and a reused key with different lines (same key + same lines =
  idempotent no-op); balances as Σ lines; nightly invariant job.
- Property test: 1,000 random sequences of deposit/reserve/release/void/clawback/
  payout/refund keep every entry balanced and no available balance negative
  (receivable used instead).

### WP-M4.2 — DIRECT settlement

**Must**
- Weekly statements (§3.9), mark paid (TrxID optional), received / auto-confirm 7 days,
  overdue rules, notifications; journal entries for `CREATOR_DUE`/`SELLER_PAYABLE`
  (memo accounts) so reports are uniform across modes.
- Monthly fee invoice per seller; payment via existing manual payments with purpose
  `MARKET_FEE`; unpaid fee invoice after 15 days → listings paused for new contracts.

### WP-M4.3 — Payment rail port + ESCROW

**Must**
- `PaymentRail` port + YAML capability manifest (deposit, hold, release, refund,
  payout, statement, webhook signature) mirroring courier manifests; `FakeRail` with
  failure injection; webhook route with verifier that refuses when unconfigured.
- ESCROW flows (deposit, reserve at PENDING, release, payout request ≥ minimum,
  payout result, refund) and daily recon; flag `market_escrow_enabled`. Payouts
  require the rail's KYC status when its manifest declares one.
- Real partner: `BLOCKED: PAYMENT_PARTNER_CONTRACT_REQUIRED` until
  `docs/providers/payment_rails/<partner>/CONTRACT.md` exists from operator-supplied docs.

### WP-M4.4 — Disputes (basic)

**Must**
- Lifecycle, SLA auto-escalation, freeze, evidence uploads, outcomes → transitions,
  revoke/re-attribute, adjustments and balanced entries; admin mediation endpoints;
  rate limit per party.

### WP-M4.5 — Money UI

**Must**
- Creator: statements (DIRECT) or balance + withdraw (ESCROW); seller: statements with
  Mark paid, wallet (ESCROW), fee invoices; dispute entry points on every money row.

**Gate G-M4:** ledger property test green; DIRECT statement flow on web and phone;
ESCROW flow with the fake rail; disputes freeze and resolve correctly.

### Phase M5 — Discovery engine

Migration `a55001`. Branch `v5/m5`.

### WP-M5.1 — Events, rollups, samples, budgets

**Must**
- `POST /discovery/events` (auth) and public aggregate endpoint; Redis buffers; rollup
  job; negative downsampling with weights; retention job; DB size guard with soft/hard
  actions; test that a 60,000-impression day writes ≤ 3,300 negative sample rows at w = 0.05 (plus every positive).

### WP-M5.2 — Embeddings and vector index

**Must**
- `EmbeddingClient` port, Cloudflare implementation (httpx), fake; neuron budget;
  degraded mode; fp16 storage + 128-d sketch; `PyIvfIndex` (k-means, nearest
  centroids); co-take and sketch neighbours job; memory test (10,000 synthetic
  listings ≤ 200 MB, ≤ 10 min).
- Live calls need `CLOUDFLARE_*` secrets → else `BLOCKED: CLOUDFLARE_AI_TOKEN_REQUIRED`
  with category vectors active.

### WP-M5.3 — Stage A ranker and feeds

**Must**
- `Ranker` port; `BayesianRanker` (§4.4); candidate generators; filters; MMR re-rank,
  caps, exploration slots with Thompson sampling and logged propensities; feed API for
  four surfaces; Redis cache and invalidation; reason chips; `model_version` in every
  response; p95 test with 400 candidates.

### WP-M5.4 — Search, similar, seller recommendations, auto-invite

**Must**
- Search (keyword + synonyms + semantic), similar deals, recommended creators,
  lookalikes, bulk/auto invite with caps (§4.8), entitlement `market_auto_invite`.

### WP-M5.5 — Simulator and offline evaluation

**Must**
- `python -m app.discovery.sim` (§4.11) with CI config (< 60 s) and full config; report
  table in the ledger. **Gate thresholds must pass before Stage A is turned on for real
  users.**

### WP-M5.6 — Stage B learned ranker

**Must**
- Feature hashing, heads, training job, recalibration, NE/AUC/calibration, model
  registry, SHADOW logging, team-draft interleaving, promotion rules, auto-rollback,
  admin endpoints (§4.5). Ships with `market_learned_ranker_enabled` off.

### WP-M5.7 — Notification ranking and digest

**Must**
- Value threshold, caps, quiet hours, digest job, per-category opt-out; tests for caps
  across both personas of the same user.

### WP-M5.8 — Discovery UI

**Must**
- Studio feed tabs, search, hide reasons, reason chips, similar deals; seller
  Discover creators with Invite top 10; impression tracking (visibility ≥ 50% ≥ 1 s)
  in web (IntersectionObserver) and Flutter (visibility detector already in the app, or
  a small `RenderObject`-based helper — no new package without checking).

**Gate G-M5 (discovery launch gate):** simulation thresholds pass; §1.7 budgets
measured on staging; feed p95 met; Stage A ACTIVE, Stage B SHADOW.

### Phase M6 — Trust and growth

Migration `a56001`. Branch `v5/m6`.

### WP-M6.1 — Reviews, levels, badges, leaderboard
### WP-M6.2 — Public webhooks, Friday summary, funnel events
Webhook topics + `sample_event` entries, `docs/PUBLIC_API.md`, and the Python/PHP/JS
SDK event types updated together.
Funnel: `first_listing`, `first_contract`, `first_attributed_order`,
`first_delivered_commission`, `first_settlement` (seller) and the creator equivalents,
via `product_events` (both kinds are tenants).
### WP-M6.3 — Creator referrals (boost), customer share & earn (flag), smart replies (flag)
### WP-M6.4 — Sponsored deals (ESCROW only; may stay BLOCKED)

Each follows §3.12/§5.5; every Must is a rule already written in §3–§5.

### Phase M7 — Launch hardening (no migration)

### WP-M7.1 — Load and budget tests
Feed, `/go`, landing form, public pages under staged load; job RSS and duration; DB
growth projection for 1k/5k/10k daily creators; Workers request-per-day projection.

### WP-M7.2 — Runbooks, kill switches, security and privacy review
Runbooks for every job/webhook; kill switch list (each flag's effect); public endpoint
abuse review (rate limits, HMAC, honeypot); privacy policy and creator terms drafts
(EN/BN) marked "pending legal review"; data export/delete covers creator tenants.

### WP-M7.3 — Pilot plan
Flags flip order (test shop + test creator → 10 pilot sellers → public pages → creator
sign-up open); watch metrics and stop rules written in the ledger.

**Gate G-M7 (go-live):** operator checklist items done or explicitly deferred; pilot
reached ≥ 10 sellers, ≥ 50 creators and ≥ 1 commission delivered and settled end to end.

---

## 11. Ledger template — `docs/build/PROGRESS_V5.md`

```markdown
# V5 build ledger (Creator Marketplace)
Spec: docs/V5_CREATOR_MARKETPLACE_SPEC.md · Started: <date> · Branch: <current>

## Now
WP: <id> — <one line>   Step: <next, specific>

## Status
| WP | Status | Commit | Verified | Notes |
|---|---|---|---|---|
| WP-M0.1 | TODO | | | |
| WP-M0.2 | TODO | | | |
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

## Simulation results (WP-M5.5)
| Ranker | EDCI | NDCG@10 | Gini | New-listing min reached |
|---|---|---|---|---|

## Operator actions waiting (things only Rabbi can do)
- [ ] ...

## Decisions made during build (spec was silent)
- <date> <WP>: <decision> — <why>

## Session log (newest first, one line each)
- <date> <WP> <what got done> <commit>
```

---

## 12. Operator checklist (Rabbi, in parallel — the build stops at these)

Defaults are already in config, so coding never waits; confirm or change them:
- [ ] Fees: 20/15/10% of commission by plan, 0% launch promo for 90 days, creator fee 0%.
- [ ] Commission floor 5% / ৳30, ceiling 50%; hold default 10 days (7–21).
- [ ] `MARKET_SELLER_TAB`: Creators as a bottom tab (Money into More) or inside More.
- [ ] Category list and prohibited list (WP-M1.2).
- [ ] Settlement: launch in DIRECT; name the bank/PSP/MFS escrow partner and put its
      API docs in `docs/providers/payment_rails/<partner>/` (unblocks WP-M4.3).
- [ ] Cloudflare account id + API token with Workers AI permission in the Northflank
      secret group (unblocks live embeddings; free allocation only).
- [ ] Tax advice on TDS for creator commissions → `MARKET_CREATOR_TDS_BPS`.
- [ ] Legal review: creator terms, seller marketplace terms, privacy policy update
      (PDPO 2025: what creators/sellers see, tracking cookie on public pages).
- [ ] Meta official path (App Review) for Messenger `ref` attribution.
- [ ] Pilot: 10 sellers from current shops (fashion + beauty first) and 50 creators.
- [x] Generate `MARKET_LINK_HMAC_KEY` and `MARKET_IP_HASH_KEY` (32 random bytes each) **DONE (checked 2026-12-22).**
      in the Northflank secret group; put `MARKET_LINK_HMAC_KEY` also in the web
      Worker with `wrangler secret put`; never in `NEXT_PUBLIC_*`.
- [ ] Flag flips, in the order of WP-M7.3, by you only.

---

## 13. Run prompts

**Before Prompt A:** copy this file into the repo as
`docs/V5_CREATOR_MARKETPLACE_SPEC.md` and commit it on `main`.

### Prompt A — first session (paste once)

```text
You are building ecomsbd V5 (Creator Marketplace) in this repo. The spec is
docs/V5_CREATOR_MARKETPLACE_SPEC.md. Work autonomously, work package (WP) by WP,
until every WP is DONE or BLOCKED.

STARTUP — do exactly this:
1. Read §1 of docs/V5_CREATOR_MARKETPLACE_SPEC.md (1.1–1.7 only). Also read §1.2 and
   §1.6 of docs/V4_MASTER_BUILD_SPEC.md (search the headings; read only those).
2. If docs/build/PROGRESS_V5.md does not exist, create it from §11 of the V5 spec.
3. Read docs/build/PROGRESS_V5.md. Take the first WP whose status is TODO,
   IN_PROGRESS or PARTIAL, in table order. Read ONLY that WP's section, plus the §3/§4/
   §6/§7 subsections it names.
4. Run `alembic heads` before writing any migration; chain from the real head.
5. Check out that phase's branch (create it from main if missing).

Follow V4 §1.6 exactly (per-WP loop, hard rules, credit discipline) with the V5 ledger.
V5 §1.2 invariants and §1.3 locked decisions are final — do not re-decide them.
Never invent a provider contract; build port + fake + tests, mark BLOCKED, move on.
Never touch production, secrets, flags in production, or main.
Checkpoint and stop after 2 WPs or before context gets long. Chat output: 3 lines per WP.

Start with STARTUP step 1.
```

### Prompt B — every next session

```text
Continue ecomsbd V5. Read §1 (1.1–1.7) of docs/V5_CREATOR_MARKETPLACE_SPEC.md and
docs/build/PROGRESS_V5.md. Resume the "Now" WP at its recorded step; read only that
WP's section and the subsections it names. Follow V4 §1.6 exactly. Checkpoint and stop
after 2 WPs or before context gets long. Chat output: 3 lines per WP.
```

Add one line at the end of Prompt B when you have new input, for example:
`Operator: Cloudflare token is in the secret group — set WP-M5.2 to TODO.`

---

## Appendix A — Mathematics (formulas the code implements, with checked numbers)

**A.1 Seller unit economics.** Per shipped order with delivery probability `d`:
`E[π] = d·Md − (1 − d)·r`, where
`Md = (P − cost) − c·P·(1 + φ) − k − s` (k delivery charge, s COD fee, φ platform
fee as a share of commission, r loss on a return). Break-even delivery rate
`d* = r / (Md + r)`.
Example P=1000, cost=550, k=90, s=10, r=110, c=10%, φ=20% → Md = 450 − 100 − 20 − 90 −
10 = **৳230**, `d* = 110/340 = 32.4%`; at d = 0.6/0.7/0.75/0.8 → E[π] = ৳94/128/145/162.

**A.2 Commission advisor.** If delivered sales respond to commission as
`Q(c) ∝ c^ε` and the seller earns `Q(c)·(M − c(1+φ))` with
`M = (P − cost − k − s)/P`, then `dπ/dc = 0` gives
`c* = ε·M / ((1 + ε)(1 + φ))`. Example M = 0.35, φ = 0.2: ε = 0.4 → 8.3%,
ε = 0.6 → 10.9%, ε = 1.0 → 14.6%. Show `[c*(0.4), c*(0.6), c*(1.0)]` as low/suggested/
high, clamped to the bounds. ε per category is learned later from listings whose rate
changed (log–log regression with seller and category effects, shrunk toward 0.6) once
≥ 30 such listings exist.

**A.3 ESCROW wallet sizing.** `B_min = c·P·(1+φ) × orders_per_day × (days_to_delivery + H)`.
Example ৳120 × 5 × (4 + 10) = **৳8,400**; the low-wallet alert uses the 3-day version.

**A.4 Wilson lower bound** (z = 1.96):
`LB = (p̂ + z²/2n − z·√(p̂(1−p̂)/n + z²/4n²)) / (1 + z²/n)`.
9/10 → 0.596; 80/100 → 0.711 (small samples are not over-trusted).

**A.5 Conjugate updates.** Rates (open, take, approve): Beta(α + successes,
β + failures), mean `(α + x)/(α + β + n)`. Delivered-order rate per creator:
Gamma–Poisson with exposure in units of 30 contract-days, prior α0 = 1, β0 = 2
(mean 0.5, pessimistic): `λ = (α0 + delivered)/(β0 + exposure)`. Example: 12 delivered
over 90 contract-days (exposure 3) → (1 + 12)/(2 + 3) = **2.6 per 30 days**.

**A.6 Return anomaly.** Creator's post-ship failure rate on a seller θ ~ Beta(1 + f,
1 + n − f); seller baseline b = posterior mean over ≥ 50 of the seller's parcels.
Flag when n ≥ 10 and `P(θ > b + 0.15) ≥ 0.95`, computed by Monte Carlo with 4,000
`random.betavariate` draws from a seeded `random.Random` (pure Python, deterministic).

**A.7 Review-queue score** (orders the queue only):
`z = −3 + 1.2·burst + 1.5·return_anomaly + 0.8·ln(1 + orders_24h) + 1.0·new_creator
+ 0.7·[bot_click_share > 0.3]`, `score = 1/(1 + e^(−z))`.

**A.8 Hold (Kaplan–Meier).** `Ŝ(t) = Π_{t_i ≤ t} (1 − d_i/n_i)`, `F(t) = 1 − Ŝ(t)`;
`H = min{ t : F(t) ≥ 0.95·F(t_max) }`, clamped to [7, 21] days.

**A.9 Recalibration after negative downsampling** (keep rate w):
`q = p / (p + (1 − p)/w)`. Example w = 0.05, p = 0.30 → q ≈ **0.021**.

**A.10 Normalised entropy.** `NE = [−(1/N) Σ (y·ln p + (1−y)·ln(1−p))] /
[−(b·ln b + (1−b)·ln(1−b))]`, b = base rate. Lower is better; < 1 beats predicting b.

**A.11 Re-ranking and exploration.** MMR and Thompson sampling as in §4.2/§4.4;
interest EMA `v ← normalise((1−η)v + η·w_a·v_item)`, η = 0.1.

**A.12 Multipliers (checked values).** Congestion `G = 1/(1 + x²)`, x = active/
capacity: x = 0 → 1.0, 0.5 → 0.8, 1 → 0.5, 2 → 0.2. Freshness `F = 1 + 0.5·e^(−t/3)`:
t = 0 → 1.5, 1 → 1.358, 3 → 1.184, 7 → 1.048, 14 → 1.005.

**A.13 Bayesian rating.** `(C·m + Σr)/(C + n)`, C = 5.

**A.14 Storage and AI budget arithmetic.** Raw impressions at 1,000 creators × 60/day
× 160 B ≈ 9.6 MB/day ≈ 288 MB/month (not allowed); sampled at w = 0.05 with ~200 B rows
≈ 18 MB/month. Embeddings fp16 1024-d = 2,048 B/item → 10,000 listings ≈ 20 MB.
Workers AI free 10,000 neurons/day ÷ 1,075 neurons per M tokens (bge-m3) ≈ 9.3 M
tokens/day; our 8,000-neuron budget ≈ 7.4 M tokens ≈ 29,000 listings at 250 tokens.

**What is proven and what is not.** The formulas above are derivations or standard
estimators, and the simulator (§4.11) checks the ranker on a market with known truth.
Whether real sellers and creators behave like the model is measured, not proven: by
the online experiments (§4.10) and the pilot gate (G-M7).

---

## Appendix B — Glossary

| Term | Meaning |
|---|---|
| Deal / listing | A seller's product offered to creators with terms |
| Contract | One creator's active agreement on one listing, with frozen terms |
| Attribution | The link between one order and one contract |
| Delivered value | Commission (creator) and margin (seller) from delivered units |
| Hold | Days between delivery and release that absorb post-delivery returns |
| DIRECT / ESCROW | Seller pays creator directly vs money held by a licensed partner |
| Party-owned | A row visible to exactly two tenants: its seller and its creator |
| Stage A / Stage B | Bayesian day-0 ranker / learned ranker |
| EDCI | Expected delivered commission per 1,000 impressions |
| NE | Normalised entropy (model quality metric) |
