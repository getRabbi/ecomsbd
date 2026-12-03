# ADR 0006 — Tenant kinds: sellers, creators, platform

Status: Accepted · 2026-12-03 · V5 WP-M0.1

## Context

V5 (`docs/V5_CREATOR_MARKETPLACE_SPEC.md`) adds creators: people who promote a
seller's products for a commission. A creator needs everything a shop already has —
members and roles, sessions, a workspace switch, notifications, entitlements, its own
ledger accounts — but none of a shop's operations (orders, couriers, COD money,
billing purchase). The marketplace also needs one place to hold platform money
accounts (fees, escrow) that belongs to no seller and no creator.

Today every `tenants` row is a shop, and a number of jobs and admin lists mean
"every shop" when they select `Tenant` rows.

## Decision

A workspace is a `tenants` row with a **kind** (V5 locked decision M1):

- `SELLER` — every existing row and the default for a new one.
- `CREATOR` — a creator workspace. Same membership, session and tenant-switch
  machinery as a shop; switching persona is the existing session tenant switch.
- `PLATFORM` — exactly one row, seeded by migration, id in
  `MARKET_PLATFORM_TENANT_ID`, no members. It owns platform ledger accounts only.

`tenants.kind` is NOT NULL with default `SELLER`, so existing rows and existing
code paths keep their meaning without a backfill. One user may own a workspace of
each kind.

**The "all shops" audit rule.** Any query that means "every shop" (scheduled scans,
cohorts, renewals, digests, admin shop lists, funnel events) must add
`Tenant.kind == TenantKind.SELLER`. WP-M0.2 finds the sites with
`rg "select\(Tenant"`, `rg "Tenant.status =="`, `rg "TenantStatus.ACTIVE"` and
`rg "for .* in .*tenant"` in `backend/app`, and records every site and its decision
in `docs/build/PROGRESS_V5.md`. New code that iterates tenants states its kind.

Seller-only routers (orders, couriers, money, billing purchase, …) refuse a CREATOR
or PLATFORM active tenant with 403 `MARKET_WRONG_WORKSPACE` through one router-level
dependency (`require_kind(SELLER)`), not per endpoint.

## Alternatives considered

**A separate `creators` table with its own membership.** Rejected: it duplicates
membership, roles, sessions, tenant switching, notifications, entitlements and the
tenancy guards (ADR 0001), and every one of those copies would drift.

**A boolean `is_creator` on `tenants`.** Rejected: it cannot express the platform
row, and a third kind later would mean a second migration of the same column.

**Creators as members of a seller tenant.** Rejected: a creator works with many
sellers and must own its own data (profile, listings it promotes, earnings) without
any seller seeing it.

## Consequences

- Every existing seller is `SELLER` and sees no change while the market flags are off.
- A job that forgets the kind filter would treat a creator as a shop (for example,
  send it a smart alert about orders). The WP-M0.2 audit and its test ("a CREATOR
  tenant is skipped by every shop job") are the guard; reviewers check new tenant
  loops for the filter.
- The PLATFORM row has no members, so no session can ever be active in it; platform
  rows are written only under `system_session(reason)`.

## Migration / rollback

`a50001` adds `tenants.kind` (default `SELLER`) and seeds the PLATFORM row.
Downgrade deletes the PLATFORM row and drops the column. With the column gone every
row is a shop again, which is exactly the pre-V5 behaviour.
