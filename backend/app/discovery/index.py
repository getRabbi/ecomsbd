"""The vector index and neighbours (V5 spec §4.7, WP-M5.2).

``PyIvfIndex`` (the ``VectorIndex`` port's day-one implementation): a nightly
k-means over listing sketches with ``k = clamp(n/50, 8, 64)``; a query probes
the 3 nearest centroids and ranks their members by exact sketch cosine. The
centroids are a few KB and cached in-process for 10 minutes; members are read
by cluster from ``discovery_embeddings``.

``discovery_neighbors_nightly`` (02:30 BDT) rebuilds the clusters, the SKETCH
neighbours (top 20 per listing through the index) and the CO_TAKE neighbours
("creators who took X also took Y", cosine of co-take counts) in bounded
chunks, and queues missing or stale listing embeddings.
"""

from __future__ import annotations

import math
import random
import time
import uuid
from array import array
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.discovery.budget import CHUNK_ROWS, JobBudget
from app.discovery.models import (
    DiscoveryCluster,
    DiscoveryEmbedding,
    DiscoveryNeighbor,
    EmbeddingEntity,
    NeighborKind,
)
from app.discovery.vectors import SKETCH_VERSION, Vector, pack_f16, unit_cosine, unpack_f16

__all__ = [
    "NEIGHBORS_PER_ITEM",
    "PyIvfIndex",
    "VectorIndex",
    "co_take_neighbours",
    "discovery_neighbors_nightly",
    "kmeans",
    "rebuild_index",
    "sketch_neighbours",
    "store_index",
]

log = get_logger(__name__)

NEIGHBORS_PER_ITEM = 20
N_PROBE = 3
CACHE_SECONDS = 600
KMEANS_ITERATIONS = 8


class VectorIndex(Protocol):
    async def query(
        self, db: AsyncSession, sketch: Vector, *, limit: int
    ) -> list[tuple[str, float]]: ...


def cluster_count(n: int) -> int:
    return max(8, min(64, n // 50))


def kmeans(
    vectors: Sequence[Vector], k: int, *, iterations: int = KMEANS_ITERATIONS, seed: int = 7
) -> tuple[list[array[float]], list[int]]:
    """Spherical k-means (cosine) with k-means++ seeding; deterministic for a seed."""
    n = len(vectors)
    if n == 0:
        return [], []
    k = max(1, min(k, n))
    rng = random.Random(seed)  # noqa: S311 - seeded, not security
    centroids: list[array[float]] = [array("d", vectors[rng.randrange(n)])]
    nearest = [1.0 - unit_cosine(v, centroids[0]) for v in vectors]
    while len(centroids) < k:
        total = sum(nearest)
        if total <= 0:
            break
        target = rng.random() * total
        cumulative = 0.0
        choice = n - 1
        for i, distance in enumerate(nearest):
            cumulative += distance
            if cumulative >= target:
                choice = i
                break
        centroids.append(array("d", vectors[choice]))
        for i, v in enumerate(vectors):
            d = 1.0 - unit_cosine(v, centroids[-1])
            if d < nearest[i]:
                nearest[i] = d
    assignment = [0] * n
    dim = len(vectors[0])
    for _ in range(iterations):
        moved = 0
        for i, v in enumerate(vectors):
            best, best_sim = 0, -2.0
            for c, centroid in enumerate(centroids):
                sim = unit_cosine(v, centroid)
                if sim > best_sim:
                    best, best_sim = c, sim
            if assignment[i] != best:
                moved += 1
                assignment[i] = best
        sums = [array("d", [0.0]) * dim for _ in centroids]
        sizes = [0] * len(centroids)
        for i, v in enumerate(vectors):
            target_sum = sums[assignment[i]]
            for j, x in enumerate(v):
                target_sum[j] += x
            sizes[assignment[i]] += 1
        for c, total_vector in enumerate(sums):
            if sizes[c]:
                norm = math.sqrt(sum(x * x for x in total_vector)) or 1.0
                centroids[c] = array("d", (x / norm for x in total_vector))
        if moved == 0:
            break
    return centroids, assignment


async def _listing_sketches(db: AsyncSession) -> tuple[list[str], list[array[float]]]:
    """Sketches of live listings, read in chunks."""
    from app.market.models import MarketPublicListing

    live = {str(i) for i in (await db.scalars(sa.select(MarketPublicListing.id))).all()}
    ids: list[str] = []
    vectors: list[array[float]] = []
    last = ""
    while True:
        rows = (
            await db.execute(
                sa.select(DiscoveryEmbedding.entity_id, DiscoveryEmbedding.sketch)
                .where(
                    DiscoveryEmbedding.entity_type == str(EmbeddingEntity.LISTING),
                    DiscoveryEmbedding.entity_id > last,
                )
                .order_by(DiscoveryEmbedding.entity_id)
                .limit(CHUNK_ROWS)
            )
        ).all()
        if not rows:
            break
        for entity_id, raw in rows:
            vector = unpack_f16(raw)
            if vector is not None and entity_id in live:
                ids.append(entity_id)
                vectors.append(vector)
        last = rows[-1][0]
        if len(rows) < CHUNK_ROWS:
            break
    return ids, vectors


async def rebuild_index(db: AsyncSession) -> dict[str, int]:
    """k-means over live listing sketches → ``discovery_clusters`` + each row's cluster."""
    ids, vectors = await _listing_sketches(db)
    centroids, assignment = kmeans(vectors, cluster_count(len(vectors)))
    return await store_index(db, ids, centroids, assignment)


async def store_index(
    db: AsyncSession,
    ids: Sequence[str],
    centroids: Sequence[Vector],
    assignment: Sequence[int],
) -> dict[str, int]:
    await db.execute(sa.delete(DiscoveryCluster))
    sizes = Counter(assignment)
    version = int(time.time())
    for number, centroid in enumerate(centroids):
        db.add(
            DiscoveryCluster(
                cluster_no=number,
                centroid=pack_f16(centroid),
                size=sizes.get(number, 0),
                index_version=version,
                sketch_version=SKETCH_VERSION,
            )
        )
    by_cluster: dict[int, list[str]] = defaultdict(list)
    for entity_id, cluster in zip(ids, assignment, strict=True):
        by_cluster[cluster].append(entity_id)
    for cluster, members in by_cluster.items():
        for start in range(0, len(members), CHUNK_ROWS):
            await db.execute(
                sa.update(DiscoveryEmbedding)
                .where(
                    DiscoveryEmbedding.entity_type == str(EmbeddingEntity.LISTING),
                    DiscoveryEmbedding.entity_id.in_(members[start : start + CHUNK_ROWS]),
                )
                .values(cluster=cluster)
            )
    await db.flush()
    _CENTROIDS.clear()
    return {"clusters": len(centroids), "listings": len(ids)}


@dataclass(slots=True)
class _Centroids:
    loaded: float
    vectors: list[tuple[int, array[float]]]


_CENTROIDS: dict[str, _Centroids] = {}


class PyIvfIndex:
    """Nearest 3 centroids → their members → exact sketch cosine."""

    async def _centroids(self, db: AsyncSession) -> list[tuple[int, array[float]]]:
        cached = _CENTROIDS.get("listing")
        if cached is not None and time.monotonic() - cached.loaded < CACHE_SECONDS:
            return cached.vectors
        rows = (
            await db.execute(sa.select(DiscoveryCluster.cluster_no, DiscoveryCluster.centroid))
        ).all()
        vectors = [(number, vec) for number, raw in rows if (vec := unpack_f16(raw)) is not None]
        _CENTROIDS["listing"] = _Centroids(time.monotonic(), vectors)
        return vectors

    async def query(
        self, db: AsyncSession, sketch: Vector, *, limit: int = 150
    ) -> list[tuple[str, float]]:
        centroids = await self._centroids(db)
        if not centroids or sketch is None:
            return []
        nearest = sorted(centroids, key=lambda c: unit_cosine(sketch, c[1]), reverse=True)
        probe = [number for number, _ in nearest[:N_PROBE]]
        rows = (
            await db.execute(
                sa.select(DiscoveryEmbedding.entity_id, DiscoveryEmbedding.sketch)
                .where(
                    DiscoveryEmbedding.entity_type == str(EmbeddingEntity.LISTING),
                    DiscoveryEmbedding.cluster.in_(probe),
                )
                .limit(CHUNK_ROWS)
            )
        ).all()
        scored = [
            (entity_id, unit_cosine(sketch, vec))
            for entity_id, raw in rows
            if (vec := unpack_f16(raw)) is not None
        ]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:limit]


def sketch_neighbours(
    ids: Sequence[str],
    vectors: Sequence[Vector],
    assignment: Sequence[int],
    centroids: Sequence[Vector],
    *,
    per_item: int = NEIGHBORS_PER_ITEM,
) -> dict[str, list[tuple[str, float]]]:
    """Top ``per_item`` neighbours of every listing through the clusters (in memory)."""
    members: dict[int, list[int]] = defaultdict(list)
    for i, cluster in enumerate(assignment):
        members[cluster].append(i)
    out: dict[str, list[tuple[str, float]]] = {}
    for i, vector in enumerate(vectors):
        nearest = sorted(
            range(len(centroids)), key=lambda c: unit_cosine(vector, centroids[c]), reverse=True
        )[:N_PROBE]
        candidates = [j for c in nearest for j in members[c] if j != i]
        scored = sorted(
            ((ids[j], unit_cosine(vector, vectors[j])) for j in candidates),
            key=lambda pair: pair[1],
            reverse=True,
        )
        out[ids[i]] = scored[:per_item]
    return out


def co_take_neighbours(
    takes: Sequence[tuple[str, str]], *, per_item: int = NEIGHBORS_PER_ITEM, cap: int = 50
) -> dict[str, list[tuple[str, float]]]:
    """``(creator, listing)`` pairs → top co-taken listings by count cosine."""
    by_creator: dict[str, list[str]] = defaultdict(list)
    for creator, listing in takes:
        listings = by_creator[creator]
        if len(listings) < cap and listing not in listings:
            listings.append(listing)
    counts: Counter[str] = Counter()
    pairs: dict[str, Counter[str]] = defaultdict(Counter)
    for listings in by_creator.values():
        for listing in listings:
            counts[listing] += 1
        for a in listings:
            for b in listings:
                if a != b:
                    pairs[a][b] += 1
    out: dict[str, list[tuple[str, float]]] = {}
    for a, partners in pairs.items():
        scored = [
            (b, together / math.sqrt(counts[a] * counts[b])) for b, together in partners.items()
        ]
        scored.sort(key=lambda pair: (-pair[1], pair[0]))
        out[a] = scored[:per_item]
    return out


async def _write_neighbours(
    db: AsyncSession, kind: NeighborKind, neighbours: dict[str, list[tuple[str, float]]]
) -> int:
    await db.execute(sa.delete(DiscoveryNeighbor).where(DiscoveryNeighbor.kind == str(kind)))
    written = 0
    for entity_id, items in neighbours.items():
        for rank, (neighbour, score) in enumerate(items, start=1):
            db.add(
                DiscoveryNeighbor(
                    kind=str(kind),
                    entity_id=uuid.UUID(entity_id),
                    neighbor_id=uuid.UUID(neighbour),
                    score_e4=max(-10_000, min(10_000, round(score * 10_000))),
                    rank=rank,
                )
            )
            written += 1
        if written and written % CHUNK_ROWS == 0:
            await db.flush()
    await db.flush()
    return written


async def neighbours_of(
    db: AsyncSession, kind: NeighborKind, entity_ids: Sequence[uuid.UUID], *, limit: int = 20
) -> list[tuple[str, float, str]]:
    """``(neighbour, score, of)`` rows for some entities, best first."""
    if not entity_ids:
        return []
    rows = (
        await db.execute(
            sa.select(
                DiscoveryNeighbor.neighbor_id,
                DiscoveryNeighbor.score_e4,
                DiscoveryNeighbor.entity_id,
            )
            .where(
                DiscoveryNeighbor.kind == str(kind),
                DiscoveryNeighbor.entity_id.in_(list(entity_ids)),
                DiscoveryNeighbor.rank <= limit,
            )
            .order_by(DiscoveryNeighbor.score_e4.desc())
        )
    ).all()
    return [(str(n), score / 10_000, str(of)) for n, score, of in rows]


async def discovery_neighbors_nightly(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 (02:30 BDT): clusters, sketch and co-take neighbours, embedding sweep."""
    from datetime import timedelta

    from app.core.clock import utc_now
    from app.db.session import system_session
    from app.discovery.embeddings import queue_embedding
    from app.market.deal_models import MarketContract
    from app.market.models import MarketPublicListing

    budget = JobBudget.for_job("discovery_neighbors_nightly")
    report: dict[str, Any] = {}
    async with system_session("discovery: listing embeddings sweep") as db:
        live = [str(i) for i in (await db.scalars(sa.select(MarketPublicListing.id))).all()]
        have = set(
            (
                await db.scalars(
                    sa.select(DiscoveryEmbedding.entity_id).where(
                        DiscoveryEmbedding.entity_type == str(EmbeddingEntity.LISTING)
                    )
                )
            ).all()
        )
    missing = [lid for lid in live if lid not in have]
    for listing_id in missing[:2000]:
        await queue_embedding(str(EmbeddingEntity.LISTING), listing_id)
    report["queued"] = min(len(missing), 2000)
    if budget.exhausted():
        return {**report, **budget.report()}
    async with system_session("discovery: k-means index") as db:
        ids, vectors = await _listing_sketches(db)
        centroids, assignment = kmeans(vectors, cluster_count(len(vectors)))
        report["index"] = await store_index(db, ids, centroids, assignment)
    if budget.exhausted():
        return {**report, **budget.report()}
    sketch = sketch_neighbours(ids, vectors, assignment, centroids)
    del vectors
    async with system_session("discovery: sketch neighbours") as db:
        report["sketch"] = await _write_neighbours(db, NeighborKind.SKETCH, sketch)
    del sketch
    if budget.exhausted():
        return {**report, **budget.report()}
    since = utc_now() - timedelta(days=180)
    takes: list[tuple[str, str]] = []
    async with system_session("discovery: co-take pairs") as db:
        last_id = uuid.UUID(int=0)
        while True:
            rows = (
                await db.execute(
                    sa.select(
                        MarketContract.id,
                        MarketContract.creator_tenant_id,
                        MarketContract.listing_id,
                    )
                    .where(MarketContract.created_at >= since, MarketContract.id > last_id)
                    .order_by(MarketContract.id)
                    .limit(CHUNK_ROWS)
                )
            ).all()
            if not rows:
                break
            takes.extend((str(creator), str(listing)) for _, creator, listing in rows)
            last_id = rows[-1][0]
            if len(rows) < CHUNK_ROWS or budget.exhausted():
                break
    co_take = co_take_neighbours(takes)
    async with system_session("discovery: co-take neighbours") as db:
        report["co_take"] = await _write_neighbours(db, NeighborKind.CO_TAKE, co_take)
    report.update(budget.report())
    log.info(
        "discovery neighbours rebuilt",
        extra={k: v for k, v in report.items() if not isinstance(v, dict)},
    )
    return report
