"""Discovery outbox handler and the batched embedding job (V5 spec §8, WP-M5.2).

* ``discovery.embed_requested`` (outbox): puts one ``(entity_type, id)`` on the
  Redis embed queue (one entry per entity per hour). Listing and creator
  profile changes reach the queue straight from the market handlers.
* ``discovery_embed`` (every 2 minutes): pops up to 200 queued entities and
  embeds them in batches of 50 within the daily neuron budget; over budget,
  provider down or ``market_embeddings_enabled`` off, entities get their
  category-centroid sketch (degraded mode) and feeds keep working. Once a day
  it also queues every listable category that has no embedding yet (the cold
  start of a creator's interest vector).

Imported by the worker so the handler registers.
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import RateLimiter, get_cache
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import business_date
from app.core.config import get_settings
from app.core.logging import get_logger
from app.discovery.budget import JobBudget
from app.discovery.embeddings import QUEUE_KEY, embed_entities, queue_embedding
from app.discovery.models import DiscoveryEmbedding, EmbeddingEntity
from app.worker.jobs import register_handler

__all__ = ["EMBED_PER_RUN", "discovery_embed", "on_embed_requested"]

log = get_logger(__name__)

EMBED_PER_RUN = 200
_ENTITIES = frozenset(str(e) for e in EmbeddingEntity) - {str(EmbeddingEntity.CREATOR_INTEREST)}


@register_handler(OutboxTopic.DISCOVERY_EMBED_REQUESTED)
async def on_embed_requested(session: AsyncSession, event: OutboxEvent) -> None:
    payload = event.payload or {}
    entity_type = str(payload.get("entity_type") or "")
    entity_id = str(payload.get("entity_id") or "")
    if entity_type not in _ENTITIES or not entity_id:
        log.error(
            "discovery embed request without a valid entity",
            extra={"outbox_event_id": str(event.id), "entity_type": entity_type},
        )
        return
    await queue_embedding(entity_type, entity_id)


async def _seed_categories() -> int:
    """Queue every listable category without an embedding (once a day)."""
    from app.db.session import system_session
    from app.market.taxonomy import get_taxonomy

    cache = get_cache()
    if not await cache.set_if_absent(
        f"disc:catseed:{business_date().isoformat()}", "1", ttl_seconds=2 * 86_400
    ):
        return 0
    slugs = [category.slug for category in get_taxonomy().listable()]
    async with system_session("discovery: category embeddings present") as db:
        have = set(
            (
                await db.scalars(
                    sa.select(DiscoveryEmbedding.entity_id).where(
                        DiscoveryEmbedding.entity_type == str(EmbeddingEntity.CATEGORY),
                        DiscoveryEmbedding.model != "fallback:category",
                    )
                )
            ).all()
        )
    missing = [slug for slug in slugs if slug not in have]
    for slug in missing:
        await queue_embedding(str(EmbeddingEntity.CATEGORY), slug)
    return len(missing)


async def discovery_embed(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 (outbox-driven, batched every 2 minutes)."""
    from app.db.session import system_session

    settings = get_settings()
    budget = JobBudget.for_job("discovery_embed", settings)
    totals: dict[str, int] = {"embedded": 0, "fallback": 0, "unchanged": 0, "skipped": 0}
    async with RateLimiter().lock("discovery_embed", ttl_seconds=600) as acquired:
        if not acquired:
            return {"skipped": "locked"}
        seeded = await _seed_categories()
        members = await get_cache().list_pop(QUEUE_KEY, EMBED_PER_RUN)
        keys: list[tuple[str, str]] = []
        for member in dict.fromkeys(members):
            entity_type, _, entity_id = member.partition(":")
            if entity_type in _ENTITIES and entity_id:
                keys.append((entity_type, entity_id))
        for start in range(0, len(keys), 50):
            async with system_session("discovery: embeddings") as db:
                counts = await embed_entities(db, settings, keys[start : start + 50])
            for key, value in counts.items():
                totals[key] = totals.get(key, 0) + value
            if budget.exhausted():
                # Put the rest back: nothing is lost, it waits for the next run.
                rest = [f"{t}:{i}" for t, i in keys[start + 50 :]]
                if rest:
                    await get_cache().list_push(QUEUE_KEY, rest, ttl_seconds=2 * 86_400)
                break
    report = {**totals, "categories_queued": seeded, **budget.report()}
    if any(totals.values()):
        log.info("discovery embeddings", extra=report)
    return report
