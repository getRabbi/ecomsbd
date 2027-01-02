"""Embeddings (V5 spec §4.7, WP-M5.2): the port, Cloudflare Workers AI, a fake,
the daily neuron budget and degraded mode.

* :class:`CloudflareEmbeddingClient`: ``POST /client/v4/accounts/{account}/ai/run/
  @cf/baai/bge-m3`` with ``{"text": [...]}`` and a Bearer token; the answer's
  ``result.data`` is one vector per text. Contract read from Cloudflare's public
  docs (2026-12); it stays unverified against a live answer until the operator
  sets ``CLOUDFLARE_ACCOUNT_ID`` / ``CLOUDFLARE_AI_API_TOKEN``
  (``BLOCKED: CLOUDFLARE_AI_TOKEN_REQUIRED``). Any other shape is "unavailable".
* Budget: ``MARKET_EMBED_DAILY_NEURON_BUDGET`` neurons per BDT day (bge-m3 ≈
  1,075 neurons per million input tokens; tokens estimated as UTF-8 bytes / 3,
  pessimistic for Bangla). Over budget, flag off, no client or provider down →
  **degraded**: a listing takes its category's vector, a creator the mean of
  their niches, and ``DISCOVERY_EMBED_DEGRADED`` is counted. Feeds keep working.
* Seller and creator text is data, never instructions (invariant 9): it is only
  ever embedded, never sent to a model that acts on it.
"""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections.abc import Sequence
from datetime import date
from typing import Any, Protocol

import httpx
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import get_cache
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import business_date
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.discovery.models import DiscoveryEmbedding, EmbeddingEntity
from app.discovery.vectors import (
    SKETCH_DIM,
    SKETCH_VERSION,
    fallback_sketch,
    mean,
    pack_f16,
    sketch_of,
    unpack_f16,
)

__all__ = [
    "FALLBACK_MODEL",
    "NEURONS_PER_M_TOKENS",
    "CloudflareEmbeddingClient",
    "EmbeddingClient",
    "EmbeddingUnavailableError",
    "FakeEmbeddingClient",
    "build_embedding_client",
    "embed_entities",
    "estimate_tokens",
    "listing_text",
    "request_embedding",
    "set_embedding_client",
]

log = get_logger(__name__)

FALLBACK_MODEL = "fallback:category"
NEURONS_PER_M_TOKENS = 1075
BATCH = 50
#: Public video titles in a creator's text (V6 H5: similar creators, matching).
CREATOR_TITLES = 8
QUEUE_KEY = "disc:embq"
DEGRADED_KEY = "disc:metric:embed_degraded:{}"


class EmbeddingUnavailableError(RuntimeError):
    """The provider could not embed now (network, quota, shape): degrade."""


class EmbeddingClient(Protocol):
    model: str
    dim: int

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class CloudflareEmbeddingClient:
    """Workers AI REST, ``@cf/baai/bge-m3`` (1024-d, multilingual incl. Bangla)."""

    dim = 1024

    def __init__(
        self,
        *,
        account_id: str,
        api_token: str,
        model: str = "@cf/baai/bge-m3",
        timeout_seconds: float = 20.0,
        base_url: str = "https://api.cloudflare.com/client/v4",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not account_id or not api_token:
            raise EmbeddingUnavailableError("not_configured")
        if not re.fullmatch(r"[A-Za-z0-9]{8,64}", account_id):
            raise EmbeddingUnavailableError("bad_account_id")
        self.model = model
        self._account = account_id
        self._token = api_token
        self._timeout = timeout_seconds
        self._base = base_url.rstrip("/")
        self._transport = transport

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        url = f"/accounts/{self._account}/ai/run/{self.model}"
        try:
            async with httpx.AsyncClient(
                base_url=self._base, timeout=self._timeout, transport=self._transport
            ) as http:
                response = await http.post(
                    url,
                    headers={"Authorization": f"Bearer {self._token}"},
                    json={"text": list(texts)},
                )
        except httpx.TimeoutException as exc:
            raise EmbeddingUnavailableError("timeout") from exc
        except httpx.HTTPError as exc:
            raise EmbeddingUnavailableError("network") from exc
        if response.status_code == 429:
            raise EmbeddingUnavailableError("rate_limited")
        if response.status_code >= 400:
            raise EmbeddingUnavailableError(f"http_{response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise EmbeddingUnavailableError("bad_response") from exc
        result = payload.get("result") if isinstance(payload, dict) else None
        data = result.get("data") if isinstance(result, dict) else None
        if not isinstance(data, list) or len(data) != len(texts):
            raise EmbeddingUnavailableError("bad_shape")
        vectors: list[list[float]] = []
        for row in data:
            if not isinstance(row, list) or len(row) != self.dim:
                raise EmbeddingUnavailableError("bad_dimension")
            try:
                vectors.append([float(x) for x in row])
            except (TypeError, ValueError) as exc:
                raise EmbeddingUnavailableError("bad_value") from exc
        return vectors


class FakeEmbeddingClient:
    """Deterministic bag-of-words vectors: shared words → similar vectors. Tests only."""

    def __init__(self, *, dim: int = 1024, error: str | None = None) -> None:
        self.model = "fake-embed"
        self.dim = dim
        self.error = error
        self.calls: list[list[str]] = []

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        if self.error:
            raise EmbeddingUnavailableError(self.error)
        out: list[list[float]] = []
        for text in texts:
            vector = [0.0] * self.dim
            for word in re.findall(r"\w+", text.casefold()):
                digest = hashlib.blake2b(word.encode(), digest_size=8).digest()
                index = int.from_bytes(digest[:4], "big") % self.dim
                vector[index] += 1.0 if digest[4] & 1 else -1.0
            norm = math.sqrt(sum(x * x for x in vector)) or 1.0
            out.append([x / norm for x in vector])
        return out


_client_override: EmbeddingClient | None = None
_override_set = False


def set_embedding_client(client: EmbeddingClient | None) -> None:
    """Tests install a fake (or ``None`` = no provider)."""
    global _client_override, _override_set
    _client_override = client
    _override_set = True


def reset_embedding_client() -> None:
    global _client_override, _override_set
    _client_override = None
    _override_set = False


def build_embedding_client(settings: Settings) -> EmbeddingClient | None:
    if _override_set:
        return _client_override
    if settings.embeddings_provider == "fake":
        return FakeEmbeddingClient()
    token = (
        settings.cloudflare_ai_api_token.get_secret_value()
        if settings.cloudflare_ai_api_token
        else ""
    )
    if settings.embeddings_provider != "cloudflare" or not settings.cloudflare_account_id:
        return None
    try:
        return CloudflareEmbeddingClient(
            account_id=settings.cloudflare_account_id,
            api_token=token,
            model=settings.embeddings_model,
        )
    except EmbeddingUnavailableError:
        return None


# ------------------------------------------------------------------ text ---


def _clip(text: str | None, limit: int) -> str:
    return " ".join((text or "").split())[:limit]


def listing_text(listing: Any) -> str:
    """Title (bn + en) + category + tags + the first 400 characters of the description."""
    from app.market.taxonomy import get_taxonomy

    category = get_taxonomy().get(listing.category)
    parts = [
        _clip(listing.title_bn, 120),
        _clip(listing.title_en, 120),
        category.name_en if category else listing.category,
        category.name_bn if category else "",
        " ".join(str(t) for t in (listing.tags or [])[:12]),
        _clip(listing.description_bn or listing.description_en, 400),
    ]
    return "\n".join(p for p in parts if p)


def creator_text(profile: Any, channels: Sequence[Any], titles: Sequence[str] = ()) -> str:
    """Bio, niches, platforms and (V6 H5) what they film: a few public video titles."""
    from app.market.taxonomy import get_taxonomy

    taxonomy = get_taxonomy()
    niches = [taxonomy.get(n) for n in (profile.niches or [])]
    parts = [
        _clip(profile.bio_bn, 500),
        _clip(profile.bio_en, 500),
        " ".join(f"{c.name_en} {c.name_bn}" for c in niches if c),
        " ".join(sorted({str(ch.platform) for ch in channels})),
        _clip(" · ".join(sorted(titles)), 600),
    ]
    return "\n".join(p for p in parts if p)


#: Analytics M9: product names and descriptions read for a shop's text.
SHOP_PRODUCTS = 30


def shop_text(settings_row: Any, products: Sequence[tuple[str, str | None]]) -> str:
    """About (bn + en), category and the names and descriptions of the shop's products.
    Only ever embedded: never sent to a model that acts on it (invariant 9)."""
    from app.market.taxonomy import get_taxonomy

    slug = getattr(settings_row, "shop_category", None) if settings_row is not None else None
    category = get_taxonomy().get(slug) if slug else None
    parts = [
        _clip(getattr(settings_row, "about_bn", None), 500),
        _clip(getattr(settings_row, "about_en", None), 500),
        f"{category.name_en} {category.name_bn}" if category else (slug or ""),
        _clip(" · ".join(name for name, _d in products), 900),
        _clip(" ".join(d or "" for _n, d in products[:10]), 900),
    ]
    return "\n".join(p for p in parts if p)


def category_text(slug: str) -> str:
    from app.market.taxonomy import get_taxonomy

    category = get_taxonomy().get(slug)
    if category is None:
        return slug
    return "\n".join([category.name_en, category.name_bn, " ".join(category.synonyms)])


def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text.encode("utf-8")) / 3))


def _neurons(tokens: int) -> float:
    return tokens * NEURONS_PER_M_TOKENS / 1_000_000


def _text_hash(text: str, model: str) -> str:
    return hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()


async def _reserve(settings: Settings, tokens: int, today: date) -> bool:
    """Take ``tokens`` worth of neurons from today's budget (milli-neurons in Redis)."""
    key = f"disc:neurons:{today.isoformat()}"
    cache = get_cache()
    cost = math.ceil(_neurons(tokens) * 1000)
    raw = await cache.get(key)
    used = int(raw or 0)
    if used + cost > settings.market_embed_daily_neuron_budget * 1000:
        return False
    await cache.set(key, str(used + cost), ttl_seconds=2 * 86_400)
    return True


async def neurons_used(today: date | None = None) -> float:
    raw = await get_cache().get(f"disc:neurons:{(today or business_date()).isoformat()}")
    return int(raw or 0) / 1000


async def _degraded(count: int = 1) -> None:
    try:
        await get_cache().incr_with_ttl(
            DEGRADED_KEY.format(business_date().isoformat()), ttl_seconds=3 * 86_400
        )
    except Exception:
        return
    log.warning("DISCOVERY_EMBED_DEGRADED", extra={"count": count})


# ----------------------------------------------------------------- store ---


async def request_embedding(db: AsyncSession, entity_type: str, entity_id: object) -> None:
    """Producer side: ask for an entity's embedding (handled by the batched job)."""
    from app.common.outbox import OutboxTopic, enqueue

    await enqueue(
        db,
        OutboxTopic.DISCOVERY_EMBED_REQUESTED,
        {"entity_type": str(entity_type), "entity_id": str(entity_id)},
    )


async def queue_embedding(entity_type: str, entity_id: str) -> None:
    """Handler side: one queue entry per entity per hour."""
    cache = get_cache()
    member = f"{entity_type}:{entity_id}"
    if await cache.set_if_absent(f"disc:embq:{member}", "1", ttl_seconds=3600):
        await cache.list_push(QUEUE_KEY, [member], ttl_seconds=2 * 86_400)


async def _upsert(
    db: AsyncSession,
    entity_type: str,
    entity_id: str,
    *,
    model: str,
    vector: Sequence[float] | None,
    sketch: Sequence[float],
    text_hash: str,
) -> None:
    row = await db.scalar(
        sa.select(DiscoveryEmbedding).where(
            DiscoveryEmbedding.entity_type == entity_type,
            DiscoveryEmbedding.entity_id == entity_id,
        )
    )
    if row is None:
        row = DiscoveryEmbedding(entity_type=entity_type, entity_id=entity_id)
        db.add(row)
    row.model = model
    row.dim = len(vector) if vector is not None else SKETCH_DIM
    row.vector = pack_f16(vector) if vector is not None else None
    row.sketch = pack_f16(sketch)
    row.sketch_version = SKETCH_VERSION
    row.text_hash = text_hash


async def _category_sketch(db: AsyncSession, slug: str) -> Any:
    raw = await db.scalar(
        sa.select(DiscoveryEmbedding.sketch).where(
            DiscoveryEmbedding.entity_type == str(EmbeddingEntity.CATEGORY),
            DiscoveryEmbedding.entity_id == slug,
        )
    )
    return unpack_f16(raw) if raw else fallback_sketch(slug)


async def embed_entities(
    db: AsyncSession,
    settings: Settings,
    keys: Sequence[tuple[str, str]],
    *,
    client: EmbeddingClient | None = None,
) -> dict[str, int]:
    """Embed ``(entity_type, entity_id)`` pairs within budget; degrade the rest.

    Runs in a system session. Returns counts: embedded, fallback, unchanged, skipped.
    """
    from app.creator_profiles.models import PortfolioItem
    from app.creators.models import CreatorChannel, CreatorProfile
    from app.market.models import MarketListing

    counts = {"embedded": 0, "fallback": 0, "unchanged": 0, "skipped": 0}
    enabled = await FeatureFlagService(db).is_enabled(FlagKey.MARKET_EMBEDDINGS_ENABLED)
    client = (
        client if client is not None else (build_embedding_client(settings) if enabled else None)
    )
    texts: list[tuple[str, str, str, Any]] = []  # type, id, text, fallback sketch
    with allow_cross_tenant("discovery: texts to embed"):
        for entity_type, entity_id in keys:
            if entity_type == EmbeddingEntity.LISTING:
                listing = await db.get(MarketListing, uuid.UUID(entity_id))
                if listing is None:
                    counts["skipped"] += 1
                    continue
                fallback = await _category_sketch(db, listing.category)
                texts.append((entity_type, entity_id, listing_text(listing), fallback))
            elif entity_type == EmbeddingEntity.CREATOR_PROFILE:
                profile = await db.scalar(
                    sa.select(CreatorProfile).where(
                        CreatorProfile.tenant_id == uuid.UUID(entity_id)
                    )
                )
                if profile is None:
                    counts["skipped"] += 1
                    continue
                channels = (
                    await db.scalars(
                        sa.select(CreatorChannel).where(
                            CreatorChannel.tenant_id == profile.tenant_id
                        )
                    )
                ).all()
                # The most viewed, so the text (and its embedding) rarely changes.
                titles = (
                    await db.scalars(
                        sa.select(PortfolioItem.title)
                        .where(
                            PortfolioItem.tenant_id == profile.tenant_id,
                            PortfolioItem.hidden.is_(False),
                            PortfolioItem.available.is_(True),
                            PortfolioItem.title.is_not(None),
                            # Keep TikTok and YouTube titles out of embeddings.
                            PortfolioItem.platform.not_in(("tiktok", "youtube")),
                        )
                        .order_by(
                            sa.func.coalesce(PortfolioItem.views, 0).desc(),
                            PortfolioItem.content_id,
                        )
                        .limit(CREATOR_TITLES)
                    )
                ).all()
                fallback = mean([await _category_sketch(db, n) for n in profile.niches or []])
                texts.append(
                    (
                        entity_type,
                        entity_id,
                        creator_text(profile, channels, [t for t in titles if t]),
                        fallback if fallback is not None else fallback_sketch("creator"),
                    )
                )
            elif entity_type == EmbeddingEntity.SHOP:
                from app.market.models import SellerMarketSettings
                from app.products.models import Product

                shop_id = uuid.UUID(entity_id)
                shop_row = await db.scalar(
                    sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == shop_id)
                )
                products = list(
                    (
                        await db.execute(
                            sa.select(Product.name, Product.description)
                            .where(
                                Product.tenant_id == shop_id,
                                Product.is_active.is_(True),
                                Product.archived_at.is_(None),
                            )
                            .order_by(Product.updated_at.desc())
                            .limit(SHOP_PRODUCTS)
                        )
                    )
                    .tuples()
                    .all()
                )
                text = shop_text(shop_row, products)
                if not text:
                    counts["skipped"] += 1
                    continue
                slug = shop_row.shop_category if shop_row is not None else None
                fallback = (
                    await _category_sketch(db, slug) if slug else fallback_sketch(f"shop:{shop_id}")
                )
                texts.append((entity_type, entity_id, text, fallback))
            elif entity_type == EmbeddingEntity.CATEGORY:
                texts.append(
                    (entity_type, entity_id, category_text(entity_id), fallback_sketch(entity_id))
                )
            else:
                counts["skipped"] += 1
    model = client.model if client is not None else FALLBACK_MODEL
    existing: dict[tuple[str, str], DiscoveryEmbedding] = {}
    if texts:
        rows = (
            await db.scalars(
                sa.select(DiscoveryEmbedding).where(
                    DiscoveryEmbedding.entity_id.in_(sorted({i for _, i, _, _ in texts}))
                )
            )
        ).all()
        existing = {(row.entity_type, row.entity_id): row for row in rows}
    pending: list[tuple[str, str, str, Any]] = []
    for entity_type, entity_id, text, fallback in texts:
        row = existing.get((entity_type, entity_id))
        # A real vector of the same text is never downgraded to a fallback.
        if (
            row is not None
            and row.text_hash == _text_hash(text, row.model)
            and (row.model != FALLBACK_MODEL or client is None)
        ):
            counts["unchanged"] += 1
            continue
        pending.append((entity_type, entity_id, text, fallback))

    today = business_date()
    degraded = client is None
    for start in range(0, len(pending), BATCH):
        batch = pending[start : start + BATCH]
        vectors: list[list[float]] | None = None
        if not degraded and client is not None:
            tokens = sum(estimate_tokens(text) for _, _, text, _ in batch)
            if await _reserve(settings, tokens, today):
                try:
                    vectors = await client.embed([text for _, _, text, _ in batch])
                except EmbeddingUnavailableError as exc:
                    log.warning("embedding provider unavailable", extra={"reason": str(exc)})
                    degraded = True
            else:
                degraded = True
        for index, (entity_type, entity_id, text, fallback) in enumerate(batch):
            if vectors is not None:
                vector = vectors[index]
                await _upsert(
                    db,
                    entity_type,
                    entity_id,
                    model=model,
                    vector=vector,
                    sketch=sketch_of(vector),
                    text_hash=_text_hash(text, model),
                )
                counts["embedded"] += 1
            else:
                await _upsert(
                    db,
                    entity_type,
                    entity_id,
                    model=FALLBACK_MODEL,
                    vector=None,
                    sketch=fallback,
                    text_hash=_text_hash(text, FALLBACK_MODEL),
                )
                counts["fallback"] += 1
        await db.flush()
    if counts["fallback"]:
        await _degraded(counts["fallback"])
    return counts
