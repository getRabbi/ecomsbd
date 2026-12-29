# Runbook: `market_projection_sync` (V5 WP-M1.4)

Nightly at 02:15 BDT (`cron(hour=20, minute=15)` UTC, 20-minute timeout).
Rebuilds every public projection from its source rows, in chunks:
`market_public_listings` (live listings), `market_public_creators`
(storefronts with a handle and `storefront_enabled`) and `market_public_sellers`
(opted-in seller pages). During the day the outbox handlers of
`market.listing.changed` and `market.public_profile.changed` keep them fresh;
this job repairs anything a failed handler left behind and drops rows whose
source is gone (ended listing, deleted workspace, storefront turned off).

Public pages read only these tables (locked decision M3), so a stale row means
ecomsbd.com shows something the seller or creator already changed.

## Detection
- Worker log `market projections rebuilt` with `listings`, `creators`, `sellers`,
  `removed`. A night with `listings: 0` while deals are live is wrong.
- A seller or creator reports that the public page still shows an old price,
  terms or a storefront they turned off.
- `outbox_dead_letters` in `GET /v1/admin/ops/counts`, on
  `market.listing.changed` / `market.public_profile.changed`.
- Worker log `market_projection_sync failed, TimeoutError`: it stopped part way and the
  rows after that point are old. It takes about 4 seconds a row in production.

## Containment
- Turn `market_public_enabled` off: every public page and the public API answer
  404 at once. The projections stay as they are; nothing is lost.
- A single bad listing: pause it (seller app or `POST /v1/market/listings/{id}/pause`
  as the seller), or reject it from the admin moderation queue; the handler
  removes its projection.

## Flag
None of its own. The public network behind it is `market_public_enabled`.

## Recovery
- Re-run it by hand from the worker shell:
  `python -c "import asyncio; from app.market.jobs import market_projection_sync as j; print(asyncio.run(j({})))"`.
  It is idempotent: each row is rewritten from its source.
- Replay the DEAD outbox rows of the two topics with the `retry_outbox_event`
  admin repair after the cause is fixed (`market_outbox_topics.md`).

## Verification
- `SELECT count(*) FROM market_public_listings` equals
  `SELECT count(*) FROM market_listings WHERE status = 'ACTIVE'` with current terms.
- Open `ecomsbd.com/deals` and one storefront `ecomsbd.com/u/<handle>`: no
  cost, margin, customer data or count below 5 (the whitelist test guards the
  columns; this checks the content).
- WP-M7.1 bench (1,000 creators, 500 live listings, SQLite): 6–8 s, peak 117 MB.
