"""Marketplace routes for signed-in workspaces (V5 §7, Phase M1).

Three routers, each mounted with its workspace kind (ADR 0006):

* ``seller_router`` (SELLER): marketplace settings and "Join ecomsbd Network",
  listings from products, terms versions, publish / pause / resume / end,
  images, the AI copilot and the commission advisor. Needs ``market_enabled``
  for the shop (403 ``MARKET_DISABLED``) and the §3.1 permission.
* ``creator_router`` (CREATOR): profile, handle, channels, onboarding, terms.
* ``shared_router`` (SELLER or CREATOR): categories, one listing (the seller's
  own, or the public projection for a creator) and its content kit.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from datetime import datetime
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from pydantic import ValidationError as PydanticValidationError

from app.api.deps import DbSession, Principal, SettingsDep, get_tenant_principal
from app.api.v1.network_access import viewer_is_test
from app.commissions.estimate import per_delivered_paisa
from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.outbox import OutboxTopic, enqueue
from app.core.errors import (
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    RateLimitedError,
    ValidationError,
)
from app.creator_profiles import intro
from app.creators.models import CreatorChannel, profile_snapshot
from app.creators.service import CREATOR_TERMS_VERSION, CreatorService
from app.market.advisor import commission_advice
from app.market.ai import MarketAi
from app.market.images import image_urls
from app.market.links import preview_token
from app.market.listings import (
    MAX_IMAGE_BYTES,
    MAX_IMAGES,
    SELLER_TERMS_VERSION,
    ListingService,
    store_image,
)
from app.market.models import MarketListing, MarketPublicListing, SellerMarketSettings
from app.market.seller_home import setup as shop_setup
from app.market.taxonomy import get_taxonomy
from app.market.terms import TermsV1
from app.market.together import product_results
from app.market.video import video_url
from app.market.visibility import hidden_listing_ids
from app.products.models import Product, ProductVariant
from app.tenants.models import Tenant, TenantKind
from app.tenants.roles import Permission

seller_router = APIRouter(prefix="/market", tags=["market"])
creator_router = APIRouter(prefix="/market/creator", tags=["market"])
shared_router = APIRouter(prefix="/market", tags=["market"])


def market_access(
    permission: Permission,
) -> Callable[..., Coroutine[Any, Any, Principal]]:
    """The §3.1 permission and, for a shop, its ``market_enabled`` flag."""

    async def _dependency(
        principal: Annotated[Principal, Depends(get_tenant_principal)], db: DbSession
    ) -> Principal:
        if not principal.can(permission):
            raise ForbiddenError(f"Your role does not allow {permission}")
        if principal.tenant_kind != str(TenantKind.CREATOR) and not await FeatureFlagService(
            db
        ).is_enabled(FlagKey.MARKET_ENABLED, tenant_id=principal.tenant_id):
            raise ForbiddenError(code=ErrorCode.MARKET_DISABLED)
        return principal

    return _dependency


Viewer = Annotated[Principal, Depends(market_access(Permission.MARKET_VIEW))]
Manager = Annotated[Principal, Depends(market_access(Permission.MARKET_MANAGE))]


def profile_access(permission: Permission) -> Callable[..., Coroutine[Any, Any, Principal]]:
    """R2 R3: a shop builds its profile before it is verified (the profile feeds the
    verification checklist), so the shop-profile routes need only the permission,
    not the ``market_enabled`` flag that verification turns on."""

    async def _dependency(
        principal: Annotated[Principal, Depends(get_tenant_principal)],
    ) -> Principal:
        if not principal.can(permission):
            raise ForbiddenError(f"Your role does not allow {permission}")
        return principal

    return _dependency


ProfileViewer = Annotated[Principal, Depends(profile_access(Permission.MARKET_VIEW))]
ProfileEditor = Annotated[Principal, Depends(profile_access(Permission.MARKET_MANAGE))]


async def _creator_approved(
    principal: Annotated[Principal, Depends(get_tenant_principal)], db: DbSession
) -> None:
    """WP "Two personas": a Studio support has not approved builds its profile
    but does not take deals, apply or message (brief B2)."""
    from app.network.service import creator_waiting

    if await creator_waiting(db, principal.tenant_kind, principal.tenant_id):
        raise ForbiddenError(
            "Support has not approved this Studio yet", code=ErrorCode.MARKET_DISABLED
        )


#: On the routes where a creator acts towards a shop.
CreatorApproved = Depends(_creator_approved)


def _service(db: DbSession, settings: SettingsDep) -> ListingService:
    return ListingService(db, settings, ai=MarketAi(db, settings))


Listings = Annotated[ListingService, Depends(_service)]


# ----------------------------------------------------------------- views ---


def _settings_view(row: SellerMarketSettings) -> dict[str, Any]:
    return {
        "joined": row.terms_accepted_version == SELLER_TERMS_VERSION,
        "terms_version": SELLER_TERMS_VERSION,
        "terms_accepted_version": row.terms_accepted_version,
        "terms_accepted_at": row.terms_accepted_at,
        "default_terms": row.default_terms or {},
        "default_destination": row.default_destination,
        "default_max_creators": row.default_max_creators,
        "public_page_enabled": row.public_page_enabled,
        "public_slug": row.public_slug,
        "public_name": row.public_name,
        # The number itself is never sent back, only that one is set.
        "whatsapp_set": row.whatsapp_number_enc is not None,
        "messenger_page_ref": row.messenger_page_ref,
        "about_en": row.about_en,
        "about_bn": row.about_bn,
        "shop_category": row.shop_category,
        "facebook_page": row.facebook_page,
        "website": row.website,
        "city": row.city,
        "default_deal_mode": row.default_deal_mode or "OPEN",
        "payout_note": row.payout_note,
        "logo_set": row.logo_key is not None,
        "cover_set": row.cover_key is not None,
    }


async def _with_images(
    view: dict[str, Any], row: SellerMarketSettings, settings: Any
) -> dict[str, Any]:
    """The settings view plus short-lived logo and cover links (P5)."""
    view["logo_url"] = next(
        iter(await image_urls(settings, [row.logo_key] if row.logo_key else [])), None
    )
    view["cover_url"] = next(
        iter(await image_urls(settings, [row.cover_key] if row.cover_key else [])), None
    )
    return view


async def _with_setup(
    db: DbSession, view: dict[str, Any], row: SellerMarketSettings
) -> dict[str, Any]:
    """How ready the shop page is, by the rule of Seller Home (``GET /market/seller-home``)."""
    tenant = await db.get(Tenant, row.tenant_id)
    return view | ({"setup": shop_setup(tenant, row)} if tenant else {})


async def _listing_view(
    listing: MarketListing,
    service: ListingService,
    settings: Any,
    *,
    detail: bool = False,
    known_terms: dict[uuid.UUID, TermsV1] | None = None,
) -> dict[str, Any]:
    """``known_terms``: a list's terms read together (:meth:`ListingService.terms_of`)."""
    if known_terms is None:
        terms = await service.terms(listing)
    else:
        terms = known_terms.get(listing.id)
    view: dict[str, Any] = {
        "id": listing.id,
        "slug": listing.slug,
        "product_id": listing.product_id,
        "variant_ids": list(listing.variant_ids or []),
        "title_en": listing.title_en,
        "title_bn": listing.title_bn,
        "description_en": listing.description_en,
        "description_bn": listing.description_bn,
        "category": listing.category,
        "tags": list(listing.tags or []),
        "display_price_paisa": listing.display_price_paisa,
        "images": list(listing.images or []),
        "image_urls": await image_urls(settings, listing.images, limit=6 if detail else 1),
        "video_seconds": listing.video_seconds,
        "deal_mode": listing.deal_mode,
        "status": listing.status,
        "pause_reason": listing.pause_reason,
        "max_creators": listing.max_creators,
        "auto_approve": listing.auto_approve or {},
        "destination": listing.destination,
        "destination_url": listing.destination_url,
        "brief": listing.brief,
        "moderation_state": listing.moderation_state,
        "moderation_reason": listing.moderation_reason,
        "published_at": listing.published_at,
        "ends_at": listing.ends_at,
        "terms_version": listing.current_terms_version,
        "terms": terms.dump() if terms else None,
        # What one delivered unit pays the creator (QA-02): the settlement
        # engine's own answer, so no screen has to work it out again.
        "per_delivered_paisa": (
            per_delivered_paisa(terms, listing.display_price_paisa) if terms else 0
        ),
        "created_at": listing.created_at,
    }
    if detail:
        view["notice_days"] = settings.market_terms_notice_days
        view["video_url"] = await video_url(settings, listing.video_key)
        view["terms_history"] = [
            {"version": row.version, "change": row.change, "created_at": row.created_at}
            for row in await service.terms_history(listing)
        ]
    return view


async def _public_view(
    row: MarketPublicListing, settings: Any, *, detail: bool = False
) -> dict[str, Any]:
    """A list says with ``video_seconds`` that there is a video; one deal has its link too."""
    return {
        "id": row.id,
        "slug": row.slug,
        "seller_name": row.seller_name,
        "seller_slug": row.seller_slug,
        "title_en": row.title_en,
        "title_bn": row.title_bn,
        "description_en": row.description_en,
        "description_bn": row.description_bn,
        "category": row.category,
        "tags": list(row.tags or []),
        "display_price_paisa": row.display_price_paisa,
        "commission": row.commission_display or {},
        "per_delivered_paisa": row.per_delivered_paisa,
        "image_urls": await image_urls(settings, row.images),
        "video_seconds": row.video_seconds,
        **({"video_url": await video_url(settings, row.video_key)} if detail else {}),
        "badges": list(row.badges or []),
        "creators_earning_band": row.creators_earning_band,
        "deal_mode": row.deal_mode,
        "published_at": row.published_at,
        "shop_first_published_at": row.shop_first_published_at,
    }


# --------------------------------------------------------- seller routes ---


class JoinPayload(BaseModel):
    version: str = Field(max_length=32)


class SettingsPayload(BaseModel):
    public_page_enabled: bool | None = None
    public_slug: str | None = Field(default=None, max_length=60)
    public_name: str | None = Field(default=None, max_length=120)
    default_destination: str | None = None
    default_max_creators: int | None = None
    default_terms: dict[str, Any] | None = None
    whatsapp_number: str | None = Field(default=None, max_length=20)
    messenger_page_ref: str | None = Field(default=None, max_length=80)
    # Network-first P5: the shop profile creators see.
    about_en: str | None = Field(default=None, max_length=1000)
    about_bn: str | None = Field(default=None, max_length=1000)
    shop_category: str | None = Field(default=None, max_length=60)
    facebook_page: str | None = Field(default=None, max_length=200)
    website: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=80)
    # Q-1: who approves applications on new listings, and the note on creator statements.
    default_deal_mode: str | None = Field(default=None, max_length=16)
    payout_note: str | None = Field(default=None, max_length=300)


@seller_router.get("/settings", summary="The shop's marketplace settings")
async def get_settings(
    principal: ProfileViewer, listings: Listings, settings: SettingsDep, db: DbSession
) -> dict[str, Any]:
    row = await listings.settings_row(principal.require_tenant())
    return await _with_setup(db, await _with_images(_settings_view(row), row, settings), row)


@seller_router.post("/settings/join", summary="Join ecomsbd Network (accept the seller terms)")
async def join_network(
    payload: JoinPayload,
    principal: Annotated[Principal, Depends(market_access(Permission.MARKET_MANAGE))],
    listings: Listings,
) -> dict[str, Any]:
    if not principal.can(Permission.SETTINGS_MANAGE):
        raise ForbiddenError("Only the owner can accept the marketplace terms")
    return _settings_view(await listings.join_network(principal.require_tenant(), payload.version))


@seller_router.patch("/settings", summary="Change the shop's marketplace settings")
async def patch_settings(
    payload: SettingsPayload, principal: ProfileEditor, listings: Listings, db: DbSession
) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)
    # A public shop page is "appearing" in the network: verified shops only (R2 R3).
    if changes.get("public_page_enabled") and not await FeatureFlagService(db).is_enabled(
        FlagKey.MARKET_ENABLED, tenant_id=principal.tenant_id
    ):
        raise ForbiddenError(code=ErrorCode.MARKET_DISABLED)
    row = await listings.update_settings(principal.require_tenant(), changes)
    return await _committed(db, await _with_setup(db, _settings_view(row), row))


@seller_router.post(
    "/settings/images/{kind}", summary="Set the shop's logo or cover (JPEG/PNG/WebP, ≤ 1 MB)"
)
async def set_profile_image(
    kind: str,
    principal: ProfileEditor,
    listings: Listings,
    db: DbSession,
    settings: SettingsDep,
    image: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    content = await image.read(MAX_IMAGE_BYTES + 1)
    row = await listings.set_profile_image(principal.require_tenant(), kind, content)
    view = await _with_images(_settings_view(row), row, settings)
    return await _committed(db, await _with_setup(db, view, row))


class FromProductPayload(BaseModel):
    product_id: uuid.UUID
    variant_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    category: str | None = Field(default=None, max_length=60)


@seller_router.get("/listings", summary="The shop's listings")
async def list_listings(
    principal: Viewer,
    db: DbSession,
    listings: Listings,
    settings: SettingsDep,
    status: str | None = None,
    results: bool = False,
) -> dict[str, Any]:
    """``results``: also who sells each product, what they brought in 30 days, and its stock."""
    tenant_id = principal.require_tenant()
    rows = await listings.listings(tenant_id, status=status)
    terms = await listings.terms_of(rows)
    items = [await _listing_view(row, listings, settings, known_terms=terms) for row in rows]
    if results and items:
        brought = await product_results(db, settings, tenant_id, rows)
        for item in items:
            item["results"] = brought[item["id"]]
    return {"items": items}


@seller_router.post(
    "/listings/from-product", status_code=201, summary="Make a listing from a product"
)
async def create_listing(
    payload: FromProductPayload,
    principal: Manager,
    listings: Listings,
    settings: SettingsDep,
    db: DbSession,
) -> dict[str, Any]:
    row = await listings.create_from_product(
        principal.require_tenant(),
        user_id=principal.user_id,
        product_id=payload.product_id,
        variant_ids=payload.variant_ids,
        category=payload.category,
    )
    # The wizard edits the new listing in its next call: it must exist by then.
    return await _committed(db, await _listing_view(row, listings, settings, detail=True))


class WithProductPayload(BaseModel):
    """Listings B1: the new product's fields (the photos come as ``images``)."""

    name: str = Field(min_length=3, max_length=120)
    name_bn: str | None = Field(default=None, max_length=120)
    price_paisa: int = Field(gt=0, le=100_000_000)
    category: str = Field(max_length=60)
    description_en: str | None = Field(default=None, max_length=4000)
    description_bn: str | None = Field(default=None, max_length=4000)
    stock_tracking_enabled: bool = False


@seller_router.post(
    "/listings/with-product",
    status_code=201,
    summary="Make a new product (and photos) and its listing in one step",
)
async def create_with_product(
    principal: Manager,
    listings: Listings,
    settings: SettingsDep,
    db: DbSession,
    data: Annotated[str, Form(max_length=20_000)],
    images: Annotated[list[UploadFile] | None, File()] = None,
) -> dict[str, Any]:
    try:
        payload = WithProductPayload.model_validate_json(data)
    except PydanticValidationError as exc:
        errors = exc.errors()
        field = str(errors[0]["loc"][0]) if errors and errors[0]["loc"] else "data"
        raise ValidationError(
            "Check the product details",
            details={"field": field, "reason": "invalid"},
            message_bn="পণ্যের তথ্য দেখে নিন",
        ) from exc
    files = list(images or [])
    if len(files) > MAX_IMAGES:
        raise ValidationError(
            "Up to 6 photos",
            details={"field": "images", "reason": "count"},
            message_bn="সর্বোচ্চ ৬টি ছবি",
        )
    contents = [await f.read(MAX_IMAGE_BYTES + 1) for f in files]
    row = await listings.create_with_product(
        principal.require_tenant(),
        user_id=principal.user_id,
        name=payload.name,
        name_bn=payload.name_bn,
        price_paisa=payload.price_paisa,
        category=payload.category,
        description_en=payload.description_en,
        description_bn=payload.description_bn,
        stock_tracking_enabled=payload.stock_tracking_enabled,
        images=contents,
    )
    return await _committed(db, await _listing_view(row, listings, settings, detail=True))


class ListingPatch(BaseModel):
    title_en: str | None = Field(default=None, max_length=200)
    title_bn: str | None = Field(default=None, max_length=200)
    description_en: str | None = Field(default=None, max_length=5000)
    description_bn: str | None = Field(default=None, max_length=5000)
    category: str | None = Field(default=None, max_length=60)
    tags: list[str] | None = Field(default=None, max_length=20)
    deal_mode: str | None = None
    destination: str | None = None
    #: Listings B2: the https page buyers order on (WEBSITE); the brief.
    destination_url: str | None = Field(default=None, max_length=300)
    brief: dict[str, Any] | None = None
    max_creators: int | None = None
    auto_approve: dict[str, Any] | None = None
    images: list[str] | None = Field(default=None, max_length=6)
    ends_at: datetime | None = None


@seller_router.patch("/listings/{listing_id}", summary="Edit a listing")
async def patch_listing(
    listing_id: uuid.UUID,
    payload: ListingPatch,
    principal: Manager,
    listings: Listings,
    settings: SettingsDep,
) -> dict[str, Any]:
    row = await listings.update(
        principal.require_tenant(), listing_id, payload.model_dump(exclude_unset=True)
    )
    return await _listing_view(row, listings, settings, detail=True)


@seller_router.put("/listings/{listing_id}/terms", summary="Write a new terms version")
async def put_terms(
    listing_id: uuid.UUID,
    payload: dict[str, Any],
    principal: Manager,
    listings: Listings,
    settings: SettingsDep,
) -> dict[str, Any]:
    """The same terms again change nothing: no version, no notice (QA-03).
    ``terms_change`` says what this edit did, in the shape of the preview."""
    tenant_id = principal.require_tenant()
    plan = await listings.set_terms(tenant_id, listing_id, payload, user_id=principal.user_id)
    view = await _listing_view(
        await listings.get(tenant_id, listing_id), listings, settings, detail=True
    )
    return {**view, "terms_change": plan.as_dict()}


@seller_router.post(
    "/listings/{listing_id}/terms/preview", summary="What a terms edit would do (saves nothing)"
)
async def preview_terms(
    listing_id: uuid.UUID,
    payload: dict[str, Any],
    principal: Manager,
    listings: Listings,
) -> dict[str, Any]:
    """QA-04: better or worse for creators, in what, and from when, by the rule
    that :func:`put_terms` applies. ``problems`` are the limits it would refuse."""
    listing, terms, plan, problems = await listings.plan_terms(
        principal.require_tenant(), listing_id, payload
    )
    now = await listings.terms(listing)
    price = listing.display_price_paisa
    return {
        **plan.as_dict(),
        "problems": problems,
        "per_delivered_paisa": per_delivered_paisa(terms, price),
        "current_per_delivered_paisa": per_delivered_paisa(now, price) if now else 0,
    }


class PausePayload(BaseModel):
    reason: str | None = Field(default=None, max_length=120)


async def _act(
    action: str,
    listing_id: uuid.UUID,
    principal: Principal,
    listings: ListingService,
    settings: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    row = await getattr(listings, action)(tenant_id, listing_id, **kwargs)
    return await _listing_view(row, listings, settings, detail=True)


@seller_router.post("/listings/{listing_id}/publish", summary="Publish (moderation decides)")
async def publish_listing(
    listing_id: uuid.UUID, principal: Manager, listings: Listings, settings: SettingsDep
) -> dict[str, Any]:
    return await _act("publish", listing_id, principal, listings, settings)


@seller_router.post("/listings/{listing_id}/pause", summary="Pause a live listing")
async def pause_listing(
    listing_id: uuid.UUID,
    principal: Manager,
    listings: Listings,
    settings: SettingsDep,
    payload: PausePayload | None = None,
) -> dict[str, Any]:
    return await _act(
        "pause",
        listing_id,
        principal,
        listings,
        settings,
        reason=payload.reason if payload else None,
    )


@seller_router.post("/listings/{listing_id}/resume", summary="Resume a paused listing")
async def resume_listing(
    listing_id: uuid.UUID, principal: Manager, listings: Listings, settings: SettingsDep
) -> dict[str, Any]:
    return await _act("resume", listing_id, principal, listings, settings)


@seller_router.post("/listings/{listing_id}/end", summary="End a listing")
async def end_listing(
    listing_id: uuid.UUID, principal: Manager, listings: Listings, settings: SettingsDep
) -> dict[str, Any]:
    return await _act("end", listing_id, principal, listings, settings)


@seller_router.post("/listings/{listing_id}/images", summary="Add an image (JPEG/PNG/WebP, ≤ 1 MB)")
async def add_image(
    listing_id: uuid.UUID,
    principal: Manager,
    listings: Listings,
    settings: SettingsDep,
    image: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    content = await image.read(MAX_IMAGE_BYTES + 1)
    row = await listings.add_image(principal.require_tenant(), listing_id, content)
    return await _listing_view(row, listings, settings, detail=True)


#: Each start may leave 30 MB in the bucket for a day.
VIDEO_STARTS_PER_HOUR = 20


class VideoStart(BaseModel):
    size: int = Field(ge=1)
    content_type: str = Field(max_length=60)


class VideoConfirm(BaseModel):
    upload_id: uuid.UUID


@seller_router.post(
    "/listings/{listing_id}/video", summary="A link to upload the video to (MP4, ≤ 30 MB, ≤ 60 s)"
)
async def start_video(
    listing_id: uuid.UUID, payload: VideoStart, principal: Manager, listings: Listings
) -> dict[str, Any]:
    turn = await RateLimiter().hit(
        "market_video",
        str(principal.require_tenant()),
        limit=VIDEO_STARTS_PER_HOUR,
        window_seconds=3600,
    )
    if not turn.allowed:
        raise RateLimitedError(retry_after_seconds=turn.retry_after_seconds)
    return await listings.start_video(
        principal.require_tenant(),
        listing_id,
        size=payload.size,
        content_type=payload.content_type,
    )


@seller_router.post(
    "/listings/{listing_id}/video/confirm", summary="Check the uploaded video and show it"
)
async def confirm_video(
    listing_id: uuid.UUID,
    payload: VideoConfirm,
    principal: Manager,
    listings: Listings,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await _act(
        "confirm_video", listing_id, principal, listings, settings, upload_id=payload.upload_id
    )


@seller_router.delete("/listings/{listing_id}/video", summary="Remove the video")
async def remove_video(
    listing_id: uuid.UUID, principal: Manager, listings: Listings, settings: SettingsDep
) -> dict[str, Any]:
    return await _act("remove_video", listing_id, principal, listings, settings)


async def _product_fields(
    listings: ListingService, db: DbSession, tenant_id: uuid.UUID, listing: MarketListing
) -> tuple[Product, int]:
    product = await db.scalar(
        sa.select(Product).where(Product.id == listing.product_id, Product.tenant_id == tenant_id)
    )
    if product is None:
        raise NotFoundError("Product not found")
    cost = product.cost_paisa
    if listing.variant_ids:
        variants = (
            await db.scalars(
                sa.select(ProductVariant).where(
                    ProductVariant.id.in_([uuid.UUID(v) for v in listing.variant_ids])
                )
            )
        ).all()
        priced = [v for v in variants if v.price_paisa == listing.display_price_paisa]
        if priced and priced[0].cost_paisa is not None:
            cost = priced[0].cost_paisa
    return product, cost


@seller_router.post("/listings/{listing_id}/copilot", summary="AI draft of the listing's words")
async def copilot(
    listing_id: uuid.UUID,
    principal: Manager,
    listings: Listings,
    db: DbSession,
    settings: SettingsDep,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    listing = await listings.get(tenant_id, listing_id)
    product, _cost = await _product_fields(listings, db, tenant_id, listing)
    draft = await MarketAi(db, settings).listing_draft(
        tenant_id,
        product={
            "name": product.name,
            "description": product.description,
            "attributes": product.attributes or {},
            "price_taka": listing.display_price_paisa / 100,
        },
    )
    if draft is None:
        return {"available": False}
    return {"available": True, "draft": draft.model_dump()}


@seller_router.get(
    "/listings/{listing_id}/commission-advice", summary="Suggested commission and profit"
)
async def advice(
    listing_id: uuid.UUID,
    principal: Manager,
    listings: Listings,
    db: DbSession,
    settings: SettingsDep,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    listing = await listings.get(tenant_id, listing_id)
    _product, cost = await _product_fields(listings, db, tenant_id, listing)
    result = await commission_advice(
        db, settings, tenant_id=tenant_id, price_paisa=listing.display_price_paisa, cost_paisa=cost
    )
    return result.as_dict()


# -------------------------------------------------------- creator routes ---


class ProfilePatch(BaseModel):
    handle: str | None = Field(default=None, max_length=30)
    display_name: str | None = Field(default=None, max_length=120)
    bio_en: str | None = Field(default=None, max_length=600)
    bio_bn: str | None = Field(default=None, max_length=600)
    niches: list[str] | None = Field(default=None, max_length=20)
    audience_districts: list[str] | None = Field(default=None, max_length=70)
    languages: list[str] | None = Field(default=None, max_length=4)
    storefront_enabled: bool | None = None
    leaderboard_opt_in: bool | None = None


async def _profile_view(
    db: DbSession, service: CreatorService, principal: Principal, settings: Any
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    row = await service.profile(tenant_id)
    avatar = await image_urls(settings, [row.avatar_key] if row.avatar_key else [], limit=1)
    return {
        **profile_snapshot(row),
        # The public site never shows a test account's page: the Studio then says so
        # instead of offering a link that opens nothing (QA-11).
        "public_page": not await viewer_is_test(db, principal),
        "avatar_url": avatar[0] if avatar else None,
        "intro": await intro.own_view(db, tenant_id),
        "intro_enabled": await intro.enabled(db, tenant_id),
        "next_step": await service.next_step(tenant_id),
        "terms_version": CREATOR_TERMS_VERSION,
    }


async def _profile_changed(db: DbSession, tenant_id: uuid.UUID) -> None:
    await enqueue(
        db,
        OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED,
        {"kind": "CREATOR", "tenant_id": str(tenant_id)},
        tenant_id=tenant_id,
    )


async def _committed(db: DbSession, answer: dict[str, Any]) -> dict[str, Any]:
    """Commit before answering. The Studio's onboarding reads the next step (and the
    approval checklist) right after each write; the request session otherwise commits
    after the response, so that read could still see the step before."""
    await db.commit()
    return answer


@creator_router.get("/profile", summary="Your creator profile")
async def get_profile(principal: Viewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    return await _profile_view(db, CreatorService(db), principal, settings)


@creator_router.patch("/profile", summary="Edit your creator profile")
async def patch_profile(
    payload: ProfilePatch, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    service = CreatorService(db)
    await service.update_profile(tenant_id, payload.model_dump(exclude_unset=True))
    await _profile_changed(db, tenant_id)
    return await _committed(db, await _profile_view(db, service, principal, settings))


@creator_router.post("/profile/photo", summary="Set your profile photo (JPEG/PNG/WebP, ≤ 1 MB)")
async def set_profile_photo(
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    image: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    service = CreatorService(db)
    content = await image.read(MAX_IMAGE_BYTES + 1)
    row = await service.profile(tenant_id)
    row.avatar_key = await store_image(settings, f"market/{tenant_id}/profile/photo-", content)
    await db.flush()
    await _profile_changed(db, tenant_id)
    return await _committed(db, await _profile_view(db, service, principal, settings))


class IntroLink(BaseModel):
    url: str = Field(min_length=1, max_length=500)


@creator_router.put("/profile/intro", summary="Show a YouTube video (≤ 3 minutes) as your intro")
async def save_intro(
    payload: IntroLink, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    turn = await RateLimiter().hit(
        "creator_intro_video",
        str(principal.require_tenant()),
        limit=VIDEO_STARTS_PER_HOUR,
        window_seconds=3600,
    )
    if not turn.allowed:
        raise RateLimitedError(retry_after_seconds=turn.retry_after_seconds)
    await intro.save_link(db, settings, principal.require_tenant(), payload.url)
    return await _committed(db, await _profile_view(db, CreatorService(db), principal, settings))


@creator_router.delete("/profile/intro", summary="Remove your intro video")
async def remove_intro(principal: Manager, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    await intro.remove(db, principal.require_tenant())
    return await _committed(db, await _profile_view(db, CreatorService(db), principal, settings))


@creator_router.get("/onboarding", summary="The next onboarding step")
async def onboarding(principal: Viewer, db: DbSession) -> dict[str, Any]:
    service = CreatorService(db)
    tenant_id = principal.require_tenant()
    return {
        "next_step": await service.next_step(tenant_id),
        "terms_version": CREATOR_TERMS_VERSION,
        "niches": [c.as_dict() for c in get_taxonomy().listable()],
    }


@creator_router.post("/terms", summary="Accept the creator terms")
async def accept_terms(
    payload: JoinPayload, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    service = CreatorService(db)
    await service.accept_terms(tenant_id, payload.version)
    await _profile_changed(db, tenant_id)
    return await _committed(db, await _profile_view(db, service, principal, settings))


def _channel_view(row: CreatorChannel) -> dict[str, Any]:
    return {
        "id": row.id,
        "platform": row.platform,
        "url": row.url,
        "followers_declared": row.followers_declared,
        "followers_verified": row.followers_verified,
        "verified": row.verified_at is not None,
    }


class ChannelPayload(BaseModel):
    platform: str = Field(max_length=24)
    url: str = Field(max_length=300)
    followers_declared: int = Field(ge=0, le=100_000_000)


class ChannelPatch(BaseModel):
    followers_declared: int | None = Field(default=None, ge=0, le=100_000_000)


@creator_router.get("/channels", summary="Your channels")
async def list_channels(principal: Viewer, db: DbSession) -> dict[str, Any]:
    rows = await CreatorService(db).channels(principal.require_tenant())
    return {"items": [_channel_view(row) for row in rows]}


@creator_router.post("/channels", status_code=201, summary="Add a channel")
async def add_channel(payload: ChannelPayload, principal: Manager, db: DbSession) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    row = await CreatorService(db).add_channel(
        tenant_id,
        platform=payload.platform,
        url=payload.url,
        followers_declared=payload.followers_declared,
    )
    await _profile_changed(db, tenant_id)
    return await _committed(db, _channel_view(row))


@creator_router.patch("/channels/{channel_id}", summary="Change a channel's follower count")
async def patch_channel(
    channel_id: uuid.UUID, payload: ChannelPatch, principal: Manager, db: DbSession
) -> dict[str, Any]:
    row = await CreatorService(db).update_channel(
        principal.require_tenant(), channel_id, followers_declared=payload.followers_declared
    )
    return _channel_view(row)


@creator_router.delete("/channels/{channel_id}", status_code=204, summary="Remove a channel")
async def delete_channel(channel_id: uuid.UUID, principal: Manager, db: DbSession) -> None:
    tenant_id = principal.require_tenant()
    await CreatorService(db).remove_channel(tenant_id, channel_id)
    await _profile_changed(db, tenant_id)
    await db.commit()


# --------------------------------------------------------- shared routes ---


@shared_router.get("/categories", summary="Listing categories and creator niches")
async def categories(
    principal: Annotated[Principal, Depends(get_tenant_principal)],
) -> dict[str, Any]:
    # WP "Two personas": the taxonomy is no secret; Explore's niche filter and the
    # Studio read it before the workspace is approved (no market flag needed).
    taxonomy = get_taxonomy()
    return {"version": taxonomy.version, "items": [c.as_dict() for c in taxonomy.listable()]}


@shared_router.get("/listings/{listing_id}", summary="One listing (yours, or a live deal)")
async def get_listing(
    listing_id: uuid.UUID,
    principal: Viewer,
    db: DbSession,
    listings: Listings,
    settings: SettingsDep,
) -> dict[str, Any]:
    if principal.tenant_kind == str(TenantKind.CREATOR):
        row = await db.get(MarketPublicListing, listing_id)
        if row is None or row.id in await hidden_listing_ids(db, principal.tenant_id):
            raise NotFoundError("Deal not found")
        return await _public_view(row, settings, detail=True)
    listing = await listings.get(principal.require_tenant(), listing_id)
    view = await _listing_view(listing, listings, settings, detail=True)
    # "Open it as a buyer": a test shop's page is hidden and needs its key.
    mine = next((m for m in principal.memberships if m.id == principal.tenant_id), None)
    if mine is not None and mine.is_test:
        view["preview"] = preview_token(settings, listing.slug)
    return view


@shared_router.get("/listings/{listing_id}/content-kit", summary="Captions, hooks and a script")
async def content_kit(
    listing_id: uuid.UUID,
    principal: Viewer,
    db: DbSession,
    listings: Listings,
    settings: SettingsDep,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    creator = principal.tenant_kind == str(TenantKind.CREATOR)
    if creator:
        public = await db.get(MarketPublicListing, listing_id)
        if public is None:
            raise NotFoundError("Deal not found")
        source = {
            "title_en": public.title_en,
            "title_bn": public.title_bn,
            "description_en": public.description_en,
            "description_bn": public.description_bn,
            "category": public.category,
            "price_taka": public.display_price_paisa / 100,
            "per_delivered_taka": public.per_delivered_paisa / 100,
        }
    else:
        listing = await listings.get(tenant_id, listing_id)
        terms = await listings.terms(listing)
        source = {
            "title_en": listing.title_en,
            "title_bn": listing.title_bn,
            "description_en": listing.description_en,
            "description_bn": listing.description_bn,
            "category": listing.category,
            "price_taka": listing.display_price_paisa / 100,
            "customer_discount_bps": terms.customer_discount_bps
            if isinstance(terms, TermsV1)
            else 0,
        }
    kit = await MarketAi(db, settings).content_kit(tenant_id, listing=source)
    if kit is None:
        return {"available": False}
    full = kit.model_dump()
    if creator:
        from app.market.deal_models import ContractStatus, MarketContract

        active = await db.scalar(
            sa.select(MarketContract.id).where(
                MarketContract.listing_id == listing_id,
                MarketContract.creator_tenant_id == tenant_id,
                MarketContract.status == ContractStatus.ACTIVE,
            )
        )
        if active is not None:
            return {"available": True, "locked": False, "kit": full}
        # Before a contract a creator sees a preview; the rest unlocks with an
        # ACTIVE contract on this deal (WP-M2.1).
        return {
            "available": True,
            "locked": True,
            "kit": {
                "captions": full["captions"][:1],
                "hooks": full["hooks"][:1],
                "hashtags": full["hashtags"][:3],
                "video_script_20s": None,
            },
        }
    return {"available": True, "locked": False, "kit": full}


__all__ = ["creator_router", "market_access", "seller_router", "shared_router"]
