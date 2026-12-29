"""The public network's API (WP-M1.4, spec §7 "Public").

No session. Reads only the public projections (locked decision M3), never a
tenant id from the client (invariant 8). Every route:

* answers 404 while ``market_public_enabled`` is off (the network does not
  exist yet);
* refuses (503) while ``MARKET_IP_HASH_KEY`` is unset: rate limits are keyed
  by an HMAC of the client address, never the address itself;
* is rate-limited per address hash and safe to cache
  (``Cache-Control: public, s-maxage=60, stale-while-revalidate=300``).

The web server renders these pages, so the API sees Cloudflare's address. When
the web sends the visitor's address signed with ``MARKET_LINK_HMAC_KEY``
(``X-Market-Client-IP`` + ``X-Market-Client-Signature``), that address keys
the rate limit instead (WP-M2.3).

``POST /go/{code}`` (WP-M2.3) is the one write: the web route's signed call for
a tracking-link click. It records the click and answers where to send the
visitor; never cached.

``POST /landing-orders`` takes only the web Worker's signed post (WP-M7.1
follow-up D3): the order form posts to ``ecomsbd.com/o/{slug}/order``, which
signs the body with ``MARKET_LINK_HMAC_KEY`` and puts ``CF-Connecting-IP``
inside it, so the per-visitor limit never depends on how a proxy handles
``X-Forwarded-For``. An unsigned post is refused (403).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import DbSession, SettingsDep
from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import (
    AuthenticationError,
    ForbiddenError,
    NotFoundError,
    RateLimitedError,
    ServiceUnavailableError,
    ValidationError,
)
from app.creator_profiles.public import channel_view, hidden_stats, public_channel_view, strip_stats
from app.creators.handles import normalize_handle
from app.creators.models import MarketHandleRedirect
from app.hires.models import STARTED, Hire
from app.market.images import image_urls
from app.market.links import ip_hash, preview_ok, resolve_go, verify_signature
from app.market.models import MarketPublicCreator, MarketPublicListing, MarketPublicSeller
from app.market.taxonomy import fold, get_taxonomy
from app.market.video import video_url
from app.market.visibility import hidden_listing_ids, test_creator_ids, test_seller_ids

router = APIRouter(prefix="/public/market", tags=["market-public"])

CACHE_CONTROL = "public, s-maxage=60, stale-while-revalidate=300"
#: Requests per minute per address hash.
RATE_PER_MINUTE = 120
PAGE_SIZE = 24
MAX_OFFSET = 960


def client_address(settings: Settings, request: Request) -> str:
    """The visitor's address: the web's signed forward, else the caller's as the
    rest of the API sees it (``client_ip``: the ``X-Forwarded-For`` entry the
    nearest trusted proxy appended, ``TRUSTED_PROXY_HOPS`` from the right, never
    the leftmost; else the peer).

    WP-M7.2: the peer alone is the ingress proxy in production, so every
    browser call (the landing form, anonymous feed events) shared one rate
    limit bucket: five landing orders an hour for the whole network."""
    from app.api.deps import client_ip

    forwarded = request.headers.get("x-market-client-ip")
    if forwarded and verify_signature(
        settings, request.headers.get("x-market-client-signature"), f"client.{forwarded}"
    ):
        return forwarded[:64]
    return (client_ip(request) or "unknown")[:64]


def address_hash(settings: Settings, address: str) -> str:
    """The rate-limit key of one address (never the address itself)."""
    key = settings.market_ip_hash_key
    assert key is not None  # noqa: S101 - checked by the guard
    return hmac.new(
        key.get_secret_value().encode(), address[:64].encode(), hashlib.sha256
    ).hexdigest()[:32]


def client_hash(settings: Settings, request: Request) -> str:
    return address_hash(settings, client_address(settings, request))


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
        "video_seconds": row.video_seconds,
        "seller_name": row.seller_name,
        "seller_slug": row.seller_slug,
        "badges": list(row.badges or []),
        "creators_earning_band": row.creators_earning_band,
        "deal_mode": row.deal_mode,
        "published_at": row.published_at,
        "shop_first_published_at": row.shop_first_published_at,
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
    if hidden := await hidden_listing_ids(db, None):
        stmt = stmt.where(MarketPublicListing.id.not_in(hidden))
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
async def deal(
    slug: str,
    _guard: Guarded,
    db: DbSession,
    settings: SettingsDep,
    response: Response,
    preview: str | None = Query(default=None, max_length=100),
) -> dict[str, Any]:
    """``preview``: a test shop's deal opens only with the signed token its links carry."""
    row = await db.scalar(sa.select(MarketPublicListing).where(MarketPublicListing.slug == slug))
    hidden = await hidden_listing_ids(db, None)
    if row is None or (row.id in hidden and not preview_ok(settings, preview, row.slug)):
        raise NotFoundError("Deal not found")
    if row.id in hidden:
        response.headers["Cache-Control"] = "private, no-store"
    similar = (
        await db.scalars(
            sa.select(MarketPublicListing)
            .where(
                MarketPublicListing.category == row.category,
                MarketPublicListing.id != row.id,
                MarketPublicListing.id.not_in(hidden),
            )
            .order_by(MarketPublicListing.published_at.desc().nulls_last())
            .limit(4)
        )
    ).all()
    from app.db.tenancy import allow_cross_tenant
    from app.market.models import Destination, MarketListing
    from app.market.projections import _public_rating, _trust

    # Listings B6: a WEBSITE deal is ordered on the shop's own page, with the code.
    with allow_cross_tenant("public deal: where a WEBSITE deal's buyers order"):
        where = (
            await db.execute(
                sa.select(
                    MarketListing.destination,
                    MarketListing.destination_url,
                    MarketListing.tenant_id,
                ).where(MarketListing.id == row.id)
            )
        ).first()
    website = where is not None and where[0] == Destination.WEBSITE and bool(where[1])
    # L9 trust line (Q-1 item 6): the shop's review average, public only from k = 5.
    trust = await _trust(db, "SELLER", where[2]) if where is not None else {}
    rating = _public_rating(trust)
    return {
        **(await _card(row, settings, images=6)),
        "video_url": await video_url(settings, row.video_key),
        "test_shop": row.id in hidden,
        "description_en": row.description_en,
        "description_bn": row.description_bn,
        "order_on": {"kind": "WEBSITE", "url": where[1]} if website and where else None,
        "seller_rating": (
            {
                "rating": rating,
                "rating_avg": _public_rating(trust, "rating_avg"),
                "reviews": int(trust.get("reviews") or 0),
            }
            if rating
            else None
        ),
        "similar": [await _card(item, settings) for item in similar],
    }


#: Platforms the directory can filter on.
DIRECTORY_PLATFORMS = ("youtube", "facebook", "instagram", "tiktok")
#: Source levels that are only a creator's own claim or a support check, not an API reading.
_UNVERIFIED_SOURCES = frozenset({"L0", "SUPPORT"})


async def _hiring(db: DbSession, profile_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Profiles whose workspace has hires on: only they show channel numbers and a price."""
    if not profile_ids:
        return set()
    from app.creators.models import CreatorProfile
    from app.db.tenancy import allow_cross_tenant

    with allow_cross_tenant("public directory: which creators have hires on"):
        pairs = (
            await db.execute(
                sa.select(CreatorProfile.id, CreatorProfile.tenant_id).where(
                    CreatorProfile.id.in_(profile_ids)
                )
            )
        ).all()
    flags = FeatureFlagService(db)
    return {
        profile_id
        for profile_id, tenant_id in pairs
        if await flags.is_enabled(FlagKey.HIRE_ENABLED, tenant_id=tenant_id)
    }


@router.get("/creators", summary="The public creator directory (WP-S2)")
async def creators(
    _guard: Guarded,
    db: DbSession,
    settings: SettingsDep,
    sort: Literal["level", "rising"] = "level",
    niche: Annotated[str | None, Query(max_length=40)] = None,
    platform: Literal["youtube", "facebook", "instagram", "tiktok"] | None = None,
    limit: Annotated[int, Query(ge=1, le=PAGE_SIZE)] = PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> dict[str, Any]:
    """Published storefronts only (the public projection), never a tenant id.

    ``level``: highest level first; ``rising``: newest public creators first.
    Channel numbers and "from" prices appear only while the creator's hires are
    on, exactly as on the storefront, each with its source label."""
    order = (
        (MarketPublicCreator.created_at.desc(),)
        if sort == "rising"
        else (MarketPublicCreator.level.desc(), MarketPublicCreator.created_at.desc())
    )
    rows = (
        await db.scalars(
            sa.select(MarketPublicCreator)
            .where(MarketPublicCreator.id.not_in(await test_creator_ids(db)))
            .order_by(*order, MarketPublicCreator.handle)
            .limit(MAX_OFFSET + PAGE_SIZE)
        )
    ).all()
    hiring = await _hiring(db, [row.id for row in rows])
    wanted = fold(niche) if niche else None
    matches: list[MarketPublicCreator] = []
    for row in rows:
        if wanted and wanted not in {fold(n) for n in row.niches or []}:
            continue
        stats = list(row.channel_stats or []) if row.id in hiring else []
        if platform:
            named = {s.get("platform") for s in stats} | {
                link.get("platform") for link in row.links or [] if isinstance(link, dict)
            }
            if platform not in named:
                continue
        matches.append(row)
    page = matches[offset : offset + limit]
    hidden = await hidden_stats(db, [row.id for row in page])
    items = []
    for row in page:
        on = row.id in hiring
        items.append(
            {
                "handle": row.handle,
                "display_name": row.display_name,
                "avatar_urls": await image_urls(
                    settings, [row.avatar_key] if row.avatar_key else []
                ),
                "niches": list(row.niches or []),
                "level": row.level,
                "stats": strip_stats(
                    [
                        {
                            "platform": s.get("platform"),
                            "followers": s.get("followers"),
                            "median_views": s.get("median_views"),
                            "source": s.get("source"),
                            "verified": s.get("source") not in _UNVERIFIED_SOURCES,
                        }
                        for s in (row.channel_stats or [] if on else [])
                        if s.get("platform") in DIRECTORY_PLATFORMS
                    ],
                    hidden.get(row.id, set()),
                ),
                "rate_from_paisa": row.rate_from_paisa if on else None,
                "badges": list(row.badges or []) if on else [],
            }
        )
    more = len(matches) > offset + limit
    return {"items": items, "next_offset": offset + limit if more else None}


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
    if row is None or row.id in await test_creator_ids(db):
        raise NotFoundError("Creator not found")
    return await creator_answer(row, db, settings, public=True)


async def creator_answer(
    row: MarketPublicCreator,
    db: DbSession,
    settings: SettingsDep,
    *,
    public: bool = False,
    viewer: uuid.UUID | None = None,
) -> dict[str, Any]:
    """The storefront answer. ``public``: for anyone without a session (WP "Two
    personas", B4: rate card packages and availability for signed-in shops only,
    and only the channel numbers the creator shows). ``viewer``: the signed-in shop,
    which does not see an intro video it reported."""
    from app.creator_profiles.intro import shown

    items = []
    if row.storefront_items:
        # ``{slug, code}``: the Order button goes through the creator's link.
        codes = {
            entry["slug"]: entry.get("code")
            for entry in row.storefront_items
            if isinstance(entry, dict) and entry.get("slug")
        }
        listings = (
            await db.scalars(
                sa.select(MarketPublicListing).where(MarketPublicListing.slug.in_(list(codes)))
            )
        ).all()
        hidden = await hidden_listing_ids(db, None)
        by_slug = {item.slug: item for item in listings if item.id not in hidden}
        for slug, code in codes.items():
            if slug in by_slug:
                items.append({**(await _card(by_slug[slug], settings)), "order_code": code})
    return {
        "handle": row.handle,
        "display_name": row.display_name,
        "bio_en": row.bio_en,
        "bio_bn": row.bio_bn,
        "avatar_urls": await image_urls(settings, [row.avatar_key] if row.avatar_key else []),
        # Never inside ``channel``, which is null while hiring is off for the creator.
        "intro": await shown(db, settings, row, viewer=viewer),
        "niches": list(row.niches or []),
        "links": list(row.links or []),
        "level": row.level,
        "delivered_band": row.delivered_band,
        "rating": row.rating,
        "rating_avg": row.rating_avg,
        "items": items,
        # V6 (§3.1): the channel profile, or null while hires are off for the creator.
        "channel": await (public_channel_view if public else channel_view)(db, row),
    }


@router.get("/sellers/{slug}", summary="A seller's public page (opt-in)")
async def seller(
    slug: str, _guard: Guarded, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    row = await db.scalar(sa.select(MarketPublicSeller).where(MarketPublicSeller.slug == slug))
    if row is None or row.id in await test_seller_ids(db):
        raise NotFoundError("Seller not found")
    deals_rows = (
        await db.scalars(
            sa.select(MarketPublicListing)
            .where(
                MarketPublicListing.seller_slug == row.slug,
                MarketPublicListing.id.not_in(await hidden_listing_ids(db, None)),
            )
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


class GoPayload(BaseModel):
    """What the web route forwards about one click (signed, never stored raw)."""

    ip: str = Field(min_length=1, max_length=64)
    ua: str | None = Field(default=None, max_length=512)
    referrer: str | None = Field(default=None, max_length=512)
    vid: str | None = Field(default=None, max_length=80)


#: ``/go`` calls per minute per visitor address hash.
GO_RATE_PER_MINUTE = 60


@router.post("/go/{code}", summary="Resolve a tracking link (signed call from the web route)")
async def go(
    code: str, request: Request, response: Response, settings: SettingsDep
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    from app.db.session import system_session

    raw = (await request.body()).decode("utf-8", errors="replace")
    async with system_session("market.link_resolve") as db:
        if not await FeatureFlagService(db).is_enabled(FlagKey.MARKET_PUBLIC_ENABLED):
            raise NotFoundError("Not found")
        if settings.market_link_hmac_key is None or settings.market_ip_hash_key is None:
            raise ServiceUnavailableError("The public network is not configured")
        if not verify_signature(
            settings, request.headers.get("x-market-signature"), f"go.{code}.{raw}"
        ):
            raise AuthenticationError("Bad signature")
        try:
            payload = GoPayload.model_validate_json(raw)
        except ValueError as exc:
            raise AuthenticationError("Bad request body") from exc
        limited = await RateLimiter().hit(
            "market_go", ip_hash(settings, payload.ip), limit=GO_RATE_PER_MINUTE, window_seconds=60
        )
        if not limited.allowed:
            raise RateLimitedError(retry_after_seconds=limited.retry_after_seconds)
        result = await resolve_go(
            db,
            settings,
            code=code,
            address=payload.ip,
            user_agent=payload.ua,
            referrer=payload.referrer,
            vid=payload.vid,
        )
        if result.click_id is not None:
            from app.discovery.actions import click_signal

            await click_signal(db, result.click_id)
    return result.as_dict()


class LandingItem(BaseModel):
    variant_id: uuid.UUID | None = None
    quantity: int = Field(default=1, ge=1, le=20)


class LandingOrderPayload(BaseModel):
    """The one-screen order form (§5.2 ``/o/{slug}?r={code}``)."""

    listing_slug: str = Field(min_length=3, max_length=80)
    link_code: str | None = Field(default=None, max_length=16)
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=10, max_length=20)
    address: str = Field(min_length=8, max_length=300)
    district: str = Field(min_length=2, max_length=40)
    items: list[LandingItem] = Field(default_factory=lambda: [LandingItem()], max_length=5)
    note: str | None = Field(default=None, max_length=300)
    #: Honeypot: a person never fills it.
    hp: str | None = Field(default=None, max_length=200)


class SignedLandingOrder(LandingOrderPayload):
    """What the web route sends: the form plus the visitor's ``CF-Connecting-IP``,
    all inside the signature (``X-Market-Signature`` over ``landing.{body}``)."""

    ip: str = Field(min_length=1, max_length=64)


#: Landing orders per hour per visitor address hash (§7).
LANDING_RATE_PER_HOUR = 5


@router.post(
    "/landing-orders",
    status_code=201,
    summary="Place an order from a creator's link (signed call from the web route)",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": SignedLandingOrder.model_json_schema()}},
        }
    },
)
async def landing_order(
    request: Request, response: Response, settings: SettingsDep
) -> dict[str, Any]:
    """Every order source enters Intake (decision M14): the form becomes one
    ``MARKET_LANDING`` capture in the seller's shop; the chat-order worker makes
    the draft, the seller reviews and confirms, and the link the shopper came
    through travels on the sender identity to the draft (``LANDING``).

    Only the web route's signed post is taken (D3); the limit keys on the
    signed address, so no header a visitor sends can buy a fresh bucket."""
    from pydantic import ValidationError as PydanticValidationError

    from app.attribution.service import MARKET_LANDING_ACCOUNT
    from app.chat_orders.models import DEVICE, MARKET_LANDING, ChatIdentity
    from app.common.phone import try_normalize_bd_phone
    from app.core.context import use_context
    from app.core.ids import new_id
    from app.db.session import session_scope, system_session
    from app.intake.service import CapturedMessage, capture, landing_connection
    from app.market.deal_models import ContractStatus, MarketContract, MarketTrackingLink
    from app.market.links import normalize_link_code
    from app.market.models import ListingStatus, MarketListing
    from app.orders.parser.deterministic import literal_item
    from app.orders.parser.districts import DISTRICTS
    from app.products.models import Product, ProductVariant
    from app.tenants.models import TenantUser
    from app.tenants.roles import TenantRole

    response.headers["Cache-Control"] = "no-store"
    async with system_session("market.landing_order") as db:
        flags = FeatureFlagService(db)
        if not await flags.is_enabled(FlagKey.MARKET_PUBLIC_ENABLED) or not await flags.is_enabled(
            FlagKey.MARKET_LANDING_ORDERS_ENABLED
        ):
            raise NotFoundError("Not found")
        if settings.market_ip_hash_key is None or settings.market_link_hmac_key is None:
            raise ServiceUnavailableError("The public network is not configured")
        raw = (await request.body()).decode("utf-8", errors="replace")
        if not verify_signature(
            settings, request.headers.get("x-market-signature"), f"landing.{raw}"
        ):
            raise ForbiddenError("Landing orders come only through the web form")
        try:
            payload = SignedLandingOrder.model_validate_json(raw)
        except PydanticValidationError as exc:
            raise ValidationError(
                "Check the order form",
                details={"fields": sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]})},
            ) from exc
        limited = await RateLimiter().hit(
            "market_landing",
            address_hash(settings, payload.ip),
            limit=LANDING_RATE_PER_HOUR,
            window_seconds=3600,
        )
        if not limited.allowed:
            raise RateLimitedError(retry_after_seconds=limited.retry_after_seconds)
        if payload.hp:
            # A bot filled the hidden field: answer like a success, keep nothing.
            return {"ok": True}
        listing = await db.scalar(
            sa.select(MarketListing).where(
                MarketListing.slug == payload.listing_slug,
                MarketListing.status == ListingStatus.ACTIVE,
            )
        )
        if listing is None:
            raise NotFoundError("Deal not found")
        phone = try_normalize_bd_phone(payload.phone)
        if phone is None:
            raise ValidationError(
                "A valid Bangladeshi mobile number is required",
                details={"field": "phone", "reason": "format"},
                message_bn="সঠিক মোবাইল নম্বর দিন",
            )
        if payload.district not in DISTRICTS:
            raise ValidationError(
                "Pick a district", details={"field": "district", "reason": "unknown"}
            )
        product = await db.get(Product, listing.product_id)
        allowed = set(listing.variant_ids or [])
        lines: list[str] = []
        for item in payload.items:
            label = ""
            if item.variant_id is not None:
                if allowed and str(item.variant_id) not in allowed:
                    raise ValidationError("Pick a listed option", details={"field": "items"})
                variant = await db.get(ProductVariant, item.variant_id)
                if variant is None or variant.product_id != listing.product_id:
                    raise ValidationError("Pick a listed option", details={"field": "items"})
                label = variant.name
            name = product.name if product is not None else listing.title_en
            # Read back word for word: a number in the name is not the quantity.
            lines.append(literal_item(name, item.quantity, label))
        link_code: str | None = None
        code = normalize_link_code(payload.link_code) if payload.link_code else None
        if code is not None:
            found = await db.scalar(
                sa.select(MarketTrackingLink.code)
                .join(MarketContract, MarketContract.id == MarketTrackingLink.contract_id)
                .where(
                    MarketTrackingLink.code == code,
                    MarketTrackingLink.disabled_at.is_(None),
                    MarketContract.listing_id == listing.id,
                    MarketContract.status == ContractStatus.ACTIVE,
                )
            )
            if found is None:
                # V6: a hire's own link on this deal (no commission contract).
                found = await db.scalar(
                    sa.select(MarketTrackingLink.code)
                    .join(Hire, Hire.id == MarketTrackingLink.hire_id)
                    .where(
                        MarketTrackingLink.code == code,
                        MarketTrackingLink.disabled_at.is_(None),
                        Hire.listing_id == listing.id,
                        Hire.state.in_(STARTED),
                    )
                )
            link_code = found
        owner = await db.scalar(
            sa.select(TenantUser.user_id).where(
                TenantUser.tenant_id == listing.tenant_id,
                TenantUser.role == str(TenantRole.OWNER),
                TenantUser.is_active.is_(True),
            )
        )
        tenant_id = listing.tenant_id
    if owner is None:
        raise NotFoundError("Deal not found")
    text = "\n".join(
        [
            f"Name: {' '.join(payload.name.split())}",
            f"Phone: {phone.national}",
            f"Address: {' '.join(payload.address.split())}, {payload.district}",
            *lines,
            *([f"Note: {' '.join(payload.note.split())}"] if payload.note else []),
        ]
    )
    now = utc_now()
    with use_context(tenant_id=tenant_id):
        async with session_scope() as db:
            connection = await landing_connection(db, tenant_id=tenant_id, user_id=owner)
            result = await capture(
                db,
                tenant_id=tenant_id,
                connection=connection,
                source=MARKET_LANDING,
                provider=DEVICE,
                account_ref=MARKET_LANDING_ACCOUNT,
                conversation_key=f"landing:{new_id()}",
                sender_display=" ".join(payload.name.split()),
                messages=[CapturedMessage(text=text, at=now)],
            )
            if link_code is not None and result.identity_id is not None:
                identity = await db.get(ChatIdentity, result.identity_id)
                if identity is not None:
                    # The click that brought the shopper here: the draft inherits it.
                    identity.ref_token = link_code
                    identity.ref_at = now
    return {"ok": True}


__all__ = [
    "CACHE_CONTROL",
    "address_hash",
    "client_address",
    "go",
    "landing_order",
    "public_guard",
    "router",
]
