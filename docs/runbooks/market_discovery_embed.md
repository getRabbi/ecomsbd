# Runbook: `discovery_embed` (V5 WP-M5.2)

Every 2 minutes (second 50, `app/worker/main.py`, timeout 10 min). Pops up to
200 entities from the embed queue (`disc:embq`: listings, creator profiles,
categories; one entry per entity per hour) and embeds them with Cloudflare
Workers AI `@cf/baai/bge-m3` in batches of 50 within the daily neuron budget
(`MARKET_EMBED_DAILY_NEURON_BUDGET`). Each vector is stored as fp16 plus a
128-d sketch. Over budget, provider down, no token or the flag off: the
entity gets its category-centroid sketch (`fallback:category`, degraded mode)
and feeds keep working. Once a day it queues every listable category without
an embedding.

## Detection
- Worker log `discovery embeddings` (`embedded`, `fallback`, `unchanged`).
- Warning `DISCOVERY_EMBED_DEGRADED` and `embeddings.degraded_today` in
  `GET /v1/admin/market/discovery/budgets`; `neurons_today` near the budget.
- `embedding provider unavailable` warnings (HTTP status in `reason`).

## Containment
- Degraded mode is the containment: search falls back to keywords and
  synonyms, feeds to category sketches. Nothing user-facing breaks.
- Turn `market_embeddings_enabled` off to stop provider calls entirely.

## Flag
`market_embeddings_enabled` (default off). Needs `CLOUDFLARE_ACCOUNT_ID` and
`CLOUDFLARE_AI_API_TOKEN` (Workers AI: Read) in the worker's environment.

## Recovery
When the provider is back (or the next day's budget starts), re-queue what fell
back: a fallback row is re-embedded the next time its entity is queued (a
listing edit, a profile edit, or the daily category seed). To force it, push
`LISTING:<id>` members onto `disc:embq`.

## Verification
`SELECT model, count(*) FROM discovery_embeddings GROUP BY model` shows
`@cf/baai/bge-m3` growing and `fallback:category` not growing.
