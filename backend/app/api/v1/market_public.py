"""The public network's API (WP-M1.4, spec §7 "Public").

No session. Reads only the public projections (locked decision M3), never a
tenant id from the client (invariant 8). Every route:

* answers 404 while ``market_public_enabled`` is off (the network does not
  exist yet);
* refuses (503) while ``MARKET_IP_HASH_KEY`` is unset: rate limits are keyed
  by an HMAC of the client address, never the address itself;
* is rate-limited per address hash and safe to cache
  (``Cache-Control: public, s-maxage=60, stale-while-revalidate=300``).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import DbSession, SettingsDep
from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import NotFoundError, RateLimitedError, ServiceUnavailableError
from app.creators.handles import normalize_handle
from app.creators.models import MarketHandleRedirect
from app.market.images import image_urls
from app.market.models import MarketPublicCreator, MarketPublicListing, MarketPublicSeller
from app.market.taxonomy import fold, get_taxonomy

router = APIRouter(prefix="/public/market", tags=["market-public"])

CACHE_CONTROL = "public, s-maxage=60, stale-while-revalidate=300"
#: Requests per minute per address hash.
RATE_PER_MINUTE = 120
PAGE_SIZE = 24
MAX_OFFSET = 960


def client_hash(settings: Settings, request: Request) -> str:
    key = settings.market_ip_hash_key
    assert key is not None  # noqa: S101 - checked by the guard
    address = request.client.host if request.client else "unknown"
    return hmac.new(key.get_secret_value().encode(), address.encode(), hashlib.sha256).hexdigest()[
        :32
    ]


async def public_guard(
    request: Request, response: Response, db: DbSession, settings: SettingsDep
) -> None:
    if not await FeatureFlagService(db).is_enabled(FlagKey.MARKET_PUBLIC_ENABLED):
        raise NotFoundError("Not found")
    if settings.market_ip_hash_key is None:
        raise ServiceUnavailableError("The public network is not configured")
    result = await RateLimiter().hit(
        "market_public", client_hash(settings, request), limit=RATE_PER_MINUTE, window_seconds=60
    )
    if not result.allowed:
        raise RateLimitedError(retry_after_seconds=result.retry_after_seconds)
    response.headers["Cache-Control"] = CACHE_CONTROL


Guarded = Annotated[None, Depends(public_guard)]


def _cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode().rstrip("=")


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        value = int(base64.urlsafe_b64decode(padded.encode()).decode())
    except (ValueError, UnicodeDecodeError):
        return 0
    return max(0, min(value, MAX_OFFSET))


async def _card(row: MarketPublicListing, settings: Settings, *, images: int = 1) -> dict[str, Any]:
    return {
        "slug": row.slug,
        "title_en": row.title_en,
        "title_bn": row.title_bn,
        "category": row.category,
        "tags": list(row.tags or []),
        "display_price_paisa": row.display_price_paisa,
        "per_delivered_paisa": row.per_delivered_paisa,
        "commission": row.commission_display or {},
        "image_urls": await image_urls(settings, row.images, limit=images),
        "seller_name": row.seller_name,
        "seller_slug": row.seller_slug,
        "badges": list(row.badges or []),
        "creators_earning_band": row.creators_earning_band,
        "deal_mode": row.deal_mode,
        "published_at": row.published_at,
    }


@router.get("/categories", summary="Categories for the deal filters")
async def categories(_guard: Guarded) -> dict[str, Any]:
    return {"items": [c.as_dict() for c in get_taxonomy().listable()]}


@router.get("/deals", summary="Live deals")
async def deals(
    _guard: Guarded,
    db: DbSession,
    settings: SettingsDep,
    cursor: str | None = None,
    category: str | None = Query(default=None, max_length=60),
    q: str | None = Query(default=None, max_length=80),
    sort: Literal["recommended", "new", "commission"] = "recommended",
    min_per_delivered_paisa: int | None = Query(default=None, ge=0),
    max_price_paisa: int | None = Query(default=None, ge=0),
    limit: int = Query(default=PAGE_SIZE, ge=1, le=PAGE_SIZE),
) -> dict[str, Any]:
    offset = _offset(cursor)
    stmt = sa.select(MarketPublicListing)
    if category:
        stmt = stmt.where(MarketPublicListing.category == category)
    if q and (needle := fold(q)):
        for word in needle.split()[:5]:
            stmt = stmt.where(MarketPublicListing.search_text.contains(word, autoescape=True))
    if min_per_delivered_paisa is not None:
        stmt = stmt.where(MarketPublicListing.per_delivered_paisa >= min_per_delivered_paisa)
    if max_price_paisa is not None:
        stmt = stmt.where(MarketPublicListing.display_price_paisa <= max_price_paisa)
    if sort == "commission":
        stmt = stmt.order_by(MarketPublicListing.per_delivered_paisa.desc(), MarketPublicListing.id)
    else:
        # "Recommended" is newest first until the M5 ranker serves this list.
        stmt = stmt.order_by(
            MarketPublicListing.published_at.desc().nulls_last(), MarketPublicListing.id
        )
    rows = (await db.scalars(stmt.offset(offset).limit(limit + 1))).all()
    more = len(rows) > limit and offset + limit <= MAX_OFFSET
    return {
        "items": [await _card(row, settings) for row in rows[:limit]],
        "next_cursor": _cursor(offset + limit) if more else None,
    }


@router.get("/deals/{slug}", summary="One live deal")
async def deal(slug: str, _guard: Guarded, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    row = await db.scalar(sa.select(MarketPublicListing).where(MarketPublicListing.slug == slug))
    if row is None:
        raise NotFoundError("Deal not found")
    similar = (
        await db.scalars(
            sa.select(MarketPublicListing)
            .where(MarketPublicListing.category == row.category, MarketPublicListing.id != row.id)
            .order_by(MarketPublicListing.published_at.desc().nulls_last())
            .limit(4)
        )
    ).all()
    return {
        **(await _card(row, settings, images=6)),
        "description_en": row.description_en,
        "description_bn": row.description_bn,
        "similar": [await _card(item, settings) for item in similar],
    }


@router.get("/creators/{handle}", summary="A creator storefront")
async def creator(
    handle: str, _guard: Guarded, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    wanted = normalize_handle(handle)
    row = await db.scalar(
        sa.select(MarketPublicCreator).where(MarketPublicCreator.handle == wanted)
    )
    if row is None:
        moved = await db.scalar(
            sa.select(MarketHandleRedirect).where(
                MarketHandleRedirect.old_handle == wanted,
                MarketHandleRedirect.expires_at > utc_now(),
            )
        )
        if moved is not None:
            from app.creators.models import CreatorProfile
            from app.db.tenancy import allow_cross_tenant

            with allow_cross_tenant("public storefront: where an old handle moved"):
                current = await db.scalar(
                    sa.select(CreatorProfile.handle).where(
                        CreatorProfile.tenant_id == moved.tenant_id
                    )
                )
            if current:
                return {"redirect_to": current}
        raise NotFoundError("Creator not found")
    items = []
    if row.storefront_items:
        listings = (
            await db.scalars(
                sa.select(MarketPublicListing).where(
                    MarketPublicListing.slug.in_(list(row.storefront_items))
                )
            )
        ).all()
        items = [await _card(item, settings) for item in listings]
    return {
        "handle": row.handle,
        "display_name": row.display_name,
        "bio_en": row.bio_en,
        "bio_bn": row.bio_bn,
        "avatar_urls": await image_urls(settings, [row.avatar_key] if row.avatar_key else []),
        "niches": list(row.niches or []),
        "links": list(row.links or []),
        "level": row.level,
        "delivered_band": row.delivered_band,
        "rating": row.rating,
        "items": items,
    }


@router.get("/sellers/{slug}", summary="A seller's public page (opt-in)")
async def seller(
    slug: str, _guard: Guarded, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    row = await db.scalar(sa.select(MarketPublicSeller).where(MarketPublicSeller.slug == slug))
    if row is None:
        raise NotFoundError("Seller not found")
    deals_rows = (
        await db.scalars(
            sa.select(MarketPublicListing)
            .where(MarketPublicListing.seller_slug == row.slug)
            .order_by(MarketPublicListing.published_at.desc().nulls_last())
            .limit(PAGE_SIZE)
        )
    ).all()
    return {
        "slug": row.slug,
        "name": row.name,
        "badges": list(row.badges or []),
        "delivered_band": row.delivered_band,
        "deals": [await _card(item, settings) for item in deals_rows],
    }


__all__ = ["CACHE_CONTROL", "public_guard", "router"]
