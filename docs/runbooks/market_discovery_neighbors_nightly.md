# Runbook: `discovery_neighbors_nightly` (V5 WP-M5.2)

Daily at 02:30 BDT (`cron(hour=20, minute=30)` UTC, timeout 20 min). Rebuilds
the in-database IVF index (spherical k-means over listing sketches, 8–64
clusters) and writes the top 20 neighbours per listing for "similar deals"
(by sketch) and "creators who took X also took Y" (co-take cosine over the
last 90 days of contracts). Pure Python; no `pgvector` (ADR 0004).

## Detection
- Worker log `discovery neighbours rebuilt` with `clusters`, `similar`,
  `co_take`, `peak_rss_mb`.
- "Similar deals" empty on a deal that has peers in its category.

## Containment
- A failed night keeps yesterday's neighbours. A deal with no neighbours yet
  shows live deals of its own category as "similar".

## Flag
None (works on fallback sketches too when embeddings are off).

## Recovery
Run by hand in a worker shell:
`python -c "import asyncio; from app.discovery.index import discovery_neighbors_nightly as j; print(asyncio.run(j()))"`.

## Verification
`SELECT kind, count(DISTINCT entity_id) FROM discovery_neighbors GROUP BY kind`
covers the live listings that have embeddings (`discovery_clusters` holds the
centroids).
