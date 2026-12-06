# ADR 0007 — Party-owned rows

Status: Accepted · 2026-12-03 · V5 WP-M0.1

## Context

ADR 0001 makes every business row belong to one tenant and installs the guards on
the SQLAlchemy session. The V5 marketplace has rows that belong to **two** tenants at
once: one seller and one creator. A contract, an application, a chat thread and its
messages, tracking links and promo codes, clicks, attributions, commissions,
statements, disputes and reviews must be visible to both parties and to nobody else.

`TenantOwned` cannot express that: whichever side the row is stamped with, the other
side would need `allow_cross_tenant` on every read, which is exactly the
discipline-dependent filtering ADR 0001 rejected.

## Decision

A new mixin **`PartyOwned`** in `app/db/base.py` with two columns,
`seller_tenant_id` and `creator_tenant_id`, both GUID, NOT NULL and indexed
(V5 locked decision M2). The guards in `app/db/tenancy.py` treat it as a sibling of
`TenantOwned`:

1. **Read filter** — every ORM SELECT gets loader criteria
   `or_(seller_tenant_id == active, creator_tenant_id == active)`.
2. **Materialisation check** — an object that reaches the identity map must have the
   active tenant as one of its parties.
3. **Write guard** — insert and update are allowed only when the active tenant is a
   party, or under `system_session(reason)`. `seller_tenant_id` and
   `creator_tenant_id` can never change after insert, not even under a system
   session.
4. **Raw-SQL guard** — `party_owned_table_names()` joins `tenant_owned_table_names()`
   in the Core SELECT check; a raw query must declare `TENANT_CHECKED`.

Outsider access behaves as in ADR 0001: 404 to the caller, ERROR in the log.

**RLS.** Every party table's migration revokes client-role grants and enables row
level security, with the same helper pattern as `a48001` (the application connects
as the owner; RLS with no policy shuts out the `anon` / `authenticated` roles).

**Realtime.** A change to a party row publishes its table's topic to **both**
tenants' channels. Every party table is listed in `TABLE_TOPICS` or `SILENT_TABLES`
(`tests/test_realtime.py` enforces it).

**Self-deal.** A seller and a creator tenant that share an owner cannot be the two
parties of a contract (locked decision M16); that is a service rule, not a guard rule.

## Alternatives considered

**Projection copies** — each side keeps its own `TenantOwned` copy of the shared row,
synchronised by outbox handlers. Rejected: two copies of a contract or a commission
can disagree, and money rows must have one truth (V5 invariants 2–5). Chat and
status changes would also arrive late on one side.

**Platform-only tables with manual filters** — store shared rows with no tenant and
filter by party in every repository or endpoint. Rejected: it is the per-query
filtering ADR 0001 forbids; one missing filter exposes another seller's commissions
or a creator's earnings.

**Stamping the seller as `tenant_id` and granting the creator via
`allow_cross_tenant`.** Rejected: every creator read becomes an exemption, so the
exemption log stops meaning anything.

## Consequences

- A new two-party table is protected the moment it inherits `PartyOwned`.
- Party columns are immutable; a correction (for example a changed attribution) is a
  revoke plus a new row (V5 invariant 3), never an update.
- Ad-hoc cross-tenant joins outside `system_session(reason)` stay forbidden.
- The isolation suite gains a party test model: the seller sees it, the creator sees
  it, a third tenant gets nothing and 404, an update of a party column is refused,
  a system session can write.
- The party-column check fails closed: a set whose old value was never loaded
  (an expired attribute) is refused, because an async session cannot load it on
  set and the guard cannot tell a no-op from a move.
- Known limit, shared with ADR 0001: ORM bulk `update()`/`delete()` statements do
  not pass through the flush guard. Party services write through the unit of work;
  `migrations/` and `system_session` code that issues bulk statements on party
  tables must never touch the party columns.
- `app/db/rls.py` holds the migration side: `protect_tables()` (the `a48001`
  revoke + RLS block) and `party_columns()` (the two columns exactly as the mixin
  declares them).

## Migration / rollback

WP-M0.3 adds the mixin and guards with no table; the first party tables arrive in
`a51001`/`a52001`. Removing the guards would silently disable isolation for those
tables, so they are covered by the isolation suite, which fails closed.
