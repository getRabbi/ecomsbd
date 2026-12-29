"""V6 channel profile routes (spec §3.1, §6.4, WP-H1.3).

* ``creator_router`` (CREATOR, ``hire_enabled``): hire settings (capacity,
  availability, 18+), rate card, media kit, portfolio.
* ``public_router``: ``/public/creators/{handle}`` (the V5 storefront answer plus
  the channel profile), ``/videos``, ``/media-kit``. Same guard, limits and cache
  headers as the V5 public API; reads the projection only (M3).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import DbSession, Principal, SettingsDep
from app.api.v1 import market_public
from app.api.v1.hire_access import hire_access, social_errors
from app.core.clock import utc_now
from app.core.errors import NotFoundError
from app.creator_profiles.models import MediaKit, PortfolioItem, RateCard, RateCardPackage
from app.creator_profiles.public import (
    hires_on,
    package_view,
    public_channel_view,
)
from app.creator_profiles.service import MAX_PACKAGES, ProfileService
from app.creators.models import CreatorProfile
from app.hires.formats import get_formats
from app.market.models import MarketPublicCreator
from app.tenants.roles import Permission

creator_router = APIRouter(tags=["creator-profile"])
public_router = APIRouter(prefix="/public/creators", tags=["market-public"])
#: Mounted under both ``/public/creators`` (§6.4) and V5's ``/public/market/creators``,
#: the one base the web's server-side reads use.
public_parts = APIRouter(tags=["market-public"])

#: WP "Two personas": a creator builds this before approval (``building``).
Viewer = Annotated[
    Principal,
    Depends(hire_access(Permission.HIRE_MANAGE, Permission.MARKET_VIEW, building=True)),
]
Manager = Annotated[Principal, Depends(hire_access(Permission.HIRE_MANAGE, building=True))]


def _service(principal: Principal, db: DbSession, settings: SettingsDep) -> ProfileService:
    return ProfileService(db, settings, principal.require_tenant())


# -------------------------------------------------------- hire settings ---


class HireSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_active_hires: int | None = Field(default=None, ge=1, le=20)
    availability_status: Literal["OPEN", "BUSY", "CLOSED"] | None = None
    available_from: datetime | None = None
    #: Only ``true`` is accepted: an attestation is made, not withdrawn.
    adult_attested: Literal[True] | None = None


def _settings_view(row: CreatorProfile) -> dict[str, Any]:
    return {
        "max_active_hires": row.max_active_hires,
        "availability_status": row.availability_status,
        "available_from": row.available_from,
        "adult_attested_at": row.adult_attested_at,
    }


@creator_router.get("/hire-settings", summary="Capacity, availability, 18+")
async def get_hire_settings(
    principal: Viewer, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    return _settings_view(await _service(principal, db, settings).profile())


@creator_router.patch("/hire-settings", summary="Change capacity or availability")
async def patch_hire_settings(
    body: HireSettings, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    row = await _service(principal, db, settings).update_settings(
        **body.model_dump(exclude_unset=True)
    )
    return _settings_view(row)


# ------------------------------------------------------------ rate card ---


class Extras(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rush_days: int | None = Field(default=None, ge=1, le=30)
    rush_paisa: int | None = Field(default=None, ge=0, le=100_000_000)


class PackageBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID | None = None
    format: str = Field(max_length=24)
    platform: str | None = Field(default=None, max_length=24)
    title: str | None = Field(default=None, max_length=120)
    terms: dict[str, Any]
    delivery_days: int = Field(ge=1, le=60)
    revisions: int = Field(default=2, ge=0, le=5)
    extras: Extras = Field(default_factory=Extras)


class RateCardBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    published: bool = False
    note_en: str | None = Field(default=None, max_length=300)
    note_bn: str | None = Field(default=None, max_length=300)
    packages: list[PackageBody] = Field(default_factory=list, max_length=MAX_PACKAGES)


def _card_view(card: RateCard, packages: list[RateCardPackage]) -> dict[str, Any]:
    return {
        "published": card.published,
        "note_en": card.note_en,
        "note_bn": card.note_bn,
        "version": card.version,
        "packages": [package_view(p) for p in packages],
    }


@creator_router.get("/hire-formats", summary="The placement formats catalogue")
async def formats(principal: Viewer) -> dict[str, Any]:
    return {"items": [f.as_dict() for f in get_formats().formats]}


@creator_router.get("/rate-card", summary="My rate card")
async def get_rate_card(principal: Viewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    return _card_view(*await _service(principal, db, settings).rate_card())


@creator_router.put("/rate-card", summary="Replace my rate card")
async def put_rate_card(
    body: RateCardBody, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    packages = [
        {**p.model_dump(exclude={"extras"}), "extras": p.extras.model_dump(exclude_none=True)}
        for p in body.packages
    ]
    card = await _service(principal, db, settings).put_rate_card(
        published=body.published, note_en=body.note_en, note_bn=body.note_bn, packages=packages
    )
    return _card_view(*card)


# ------------------------------------------------------------ media kit ---


class MediaKitBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    published: bool = False
    headline_en: str | None = Field(default=None, max_length=160)
    headline_bn: str | None = Field(default=None, max_length=160)
    brands: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(
        default_factory=list, max_length=20
    )
    show_brands: bool = False
    style_tags: list[Annotated[str, Field(min_length=1, max_length=40)]] = Field(
        default_factory=list, max_length=12
    )


def _kit_view(row: MediaKit) -> dict[str, Any]:
    return {
        "published": row.published,
        "headline_en": row.headline_en,
        "headline_bn": row.headline_bn,
        "brands": list(row.brands or []),
        "show_brands": row.show_brands,
        "style_tags": list(row.style_tags or []),
    }


@creator_router.get("/media-kit", summary="My media kit choices")
async def get_media_kit(principal: Viewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    return _kit_view(await _service(principal, db, settings).media_kit())


@creator_router.put("/media-kit", summary="Save my media kit")
async def put_media_kit(
    body: MediaKitBody, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    return _kit_view(await _service(principal, db, settings).put_media_kit(body.model_dump()))


# ------------------------------------------------------------ portfolio ---


class PortfolioLink(BaseModel):
    platform: Literal["youtube", "facebook_page", "instagram", "tiktok"]
    url: str = Field(min_length=8, max_length=300)


class PortfolioChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hidden: bool | None = None
    featured: bool | None = None


def _item_view(row: PortfolioItem) -> dict[str, Any]:
    from app.hires.performance import cover

    return {
        "id": row.id,
        "platform": row.platform,
        "content_id": row.content_id,
        "kind": row.kind,
        "url": row.url,
        "title": row.title,
        "published_at": row.published_at,
        "views": row.views,
        "likes": row.likes,
        "comments": row.comments,
        "shares": row.shares,
        "duration_seconds": row.duration_seconds,
        "cover_url": cover(row, utc_now()),
        "source_level": row.source_level,
        "stats_read_at": row.stats_read_at,
        "source": row.source,
        "available": row.available,
        "hidden": row.hidden,
        "featured": row.featured,
        "sponsored": row.sponsored,
    }


@creator_router.get("/portfolio", summary="My portfolio")
async def get_portfolio(principal: Viewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    rows = await _service(principal, db, settings).portfolio()
    return {"items": [_item_view(r) for r in rows]}


@creator_router.post("/portfolio", status_code=201, summary="Add one of my videos by link")
async def add_portfolio(
    body: PortfolioLink, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    with social_errors():
        row = await _service(principal, db, settings).add_link(body.platform, body.url)
    return _item_view(row)


@creator_router.patch("/portfolio/{item_id}", summary="Hide or feature an item")
async def patch_portfolio(
    item_id: uuid.UUID,
    body: PortfolioChange,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
) -> dict[str, Any]:
    row = await _service(principal, db, settings).update_item(
        item_id, hidden=body.hidden, featured=body.featured
    )
    return _item_view(row)


@creator_router.delete(
    "/portfolio/{item_id}", status_code=204, summary="Take a TikTok video out of my portfolio"
)
async def delete_portfolio(
    item_id: uuid.UUID, principal: Manager, db: DbSession, settings: SettingsDep
) -> Response:
    await _service(principal, db, settings).remove_item(item_id)
    return Response(status_code=204)


@creator_router.get(
    "/portfolio/{item_id}/performance", summary="A TikTok video's numbers over time"
)
async def portfolio_performance(
    item_id: uuid.UUID, principal: Viewer, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    from app.hires.performance import item_performance

    row = await _service(principal, db, settings).item(item_id)
    if row.platform != "tiktok":
        raise NotFoundError()
    return await item_performance(db, settings, row)


# --------------------------------------------------------------- public ---


async def _public_row(db: DbSession, handle: str) -> MarketPublicCreator | None:
    from app.creators.handles import normalize_handle
    from app.market.visibility import test_creator_ids

    row: MarketPublicCreator | None = await db.scalar(
        sa.select(MarketPublicCreator).where(MarketPublicCreator.handle == normalize_handle(handle))
    )
    return None if row is not None and row.id in await test_creator_ids(db) else row


@public_router.get("/{handle}", summary="A creator's channel profile")
async def public_profile(
    handle: str, _guard: market_public.Guarded, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    return await market_public.creator(handle, None, db, settings)


@public_parts.get("/{handle}/videos", summary="Portfolio videos")
async def public_videos(
    handle: str, _guard: market_public.Guarded, db: DbSession
) -> dict[str, Any]:
    row = await _public_row(db, handle)
    if row is None or not await hires_on(db, row.id):
        raise NotFoundError("Creator not found")
    return {"items": list(row.videos or [])}


@public_parts.get("/{handle}/media-kit", summary="The published media kit")
async def public_media_kit(
    handle: str, _guard: market_public.Guarded, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    row = await _public_row(db, handle)
    if row is None or row.about is None or not await hires_on(db, row.id):
        raise NotFoundError("Media kit not found")
    top = sorted(row.videos or [], key=lambda v: int(v.get("views") or 0), reverse=True)[:6]
    return {
        "handle": row.handle,
        "display_name": row.display_name,
        "bio_en": row.bio_en,
        "bio_bn": row.bio_bn,
        "niches": list(row.niches or []),
        "level": row.level,
        "delivered_band": row.delivered_band,
        "rating": row.rating,
        "rating_avg": row.rating_avg,
        # B4: no packages or availability without a session; hidden numbers stay hidden.
        **(await public_channel_view(db, row) or {}),
        "videos": top,
    }


public_router.include_router(public_parts)
