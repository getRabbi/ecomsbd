"""V6 AI helpers (spec §4.6, §6.4): ``POST /v1/ai/brief`` and ``/v1/ai/review-notes``
for a shop, ``POST /v1/ai/pitch`` and ``/v1/ai/script`` for a creator (WP-H2.4, H3.5).
Off, out of allowance or down: ``available`` is false and the person writes it
themselves (like the V5 copilot)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.deps import DbSession, Principal, SettingsDep
from app.api.v1.hire_access import hire_access
from app.core.errors import ConflictError, ErrorCode, ValidationError
from app.creator_profiles.models import PortfolioItem
from app.creators.models import CreatorProfile
from app.hire_campaigns.bids import BidService
from app.hire_campaigns.service import creator_view
from app.hires.ai import HireAi
from app.hires.formats import get_formats
from app.hires.models import HireDeliverable, HireState
from app.hires.service import HireService
from app.market.models import MarketListing
from app.products.models import Product
from app.social.models import ChannelStatus, SocialChannel
from app.tenants.roles import Permission

__all__ = ["creator_router", "seller_router"]

seller_router = APIRouter(prefix="/ai", tags=["hire-ai"])
creator_router = APIRouter(prefix="/ai", tags=["hire-ai"])

Manager = Annotated[Principal, Depends(hire_access(Permission.HIRE_MANAGE))]
_VIDEOS = 8


class BriefAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID | None = None
    listing_id: uuid.UUID | None = None
    objective: Literal["AWARENESS", "TRAFFIC", "SALES"]
    formats: list[str] = Field(default_factory=list, max_length=6)
    platforms: list[str] = Field(default_factory=list, max_length=7)
    notes: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def _one_product(self) -> BriefAsk:
        if (self.product_id is None) == (self.listing_id is None):
            raise ValueError("send a product_id or a listing_id")
        unknown = [f for f in self.formats if get_formats().get(f) is None]
        if unknown:
            raise ValueError(f"unknown format {unknown[0]}")
        return self


async def _product(db: DbSession, tenant_id: uuid.UUID, body: BriefAsk) -> dict[str, Any]:
    """The shop's own product or deal only; another shop's id is "unknown"."""
    if body.listing_id is not None:
        listing = await db.scalar(
            sa.select(MarketListing).where(
                MarketListing.id == body.listing_id, MarketListing.tenant_id == tenant_id
            )
        )
        if listing is not None:
            return {
                "name": listing.title_en,
                "name_bn": listing.title_bn,
                "category": listing.category,
                "price_taka": listing.display_price_paisa / 100,
            }
    else:
        product = await db.scalar(
            sa.select(Product).where(Product.id == body.product_id, Product.tenant_id == tenant_id)
        )
        if product is not None:
            return {
                "name": product.name,
                "description": product.description or "",
                "attributes": product.attributes or {},
                "price_taka": product.default_selling_price_paisa / 100,
            }
    raise ValidationError("Unknown product", details={"field": "product_id", "reason": "unknown"})


@seller_router.post("/brief", summary="AI draft of a campaign brief")
async def brief(
    body: BriefAsk, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    product = await _product(db, tenant_id, body)
    draft = await HireAi(db, settings).brief_draft(
        tenant_id,
        product=product,
        objective=body.objective,
        formats=body.formats,
        platforms=body.platforms,
        notes=body.notes,
    )
    if draft is None:
        return {"available": False}
    return {"available": True, "draft": draft.model_dump()}


class PitchAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: uuid.UUID
    item_id: uuid.UUID | None = None
    notes: str = Field(default="", max_length=300)


async def _me(db: DbSession, tenant_id: uuid.UUID) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """What the creator published about themselves: proven channels, recent videos.
    Exclude TikTok and YouTube data from the AI request."""
    profile = await db.scalar(
        sa.select(CreatorProfile).where(CreatorProfile.tenant_id == tenant_id)
    )
    channels = (
        await db.scalars(
            sa.select(SocialChannel).where(
                SocialChannel.status == ChannelStatus.VERIFIED,
                SocialChannel.platform.not_in(("tiktok", "youtube")),
            )
        )
    ).all()
    videos = (
        await db.scalars(
            sa.select(PortfolioItem)
            .where(
                PortfolioItem.available,
                PortfolioItem.hidden.is_(False),
                PortfolioItem.platform.not_in(("tiktok", "youtube")),
            )
            .order_by(PortfolioItem.featured.desc(), PortfolioItem.published_at.desc())
            .limit(_VIDEOS)
        )
    ).all()
    me = {
        "name": profile.display_name if profile else "",
        "niches": list(profile.niches or []) if profile else [],
        "languages": list(profile.languages or []) if profile else [],
        "channels": [
            {"platform": c.platform, "title": c.title, "followers": c.followers} for c in channels
        ],
    }
    return me, [
        {"url": v.url, "platform": v.platform, "title": v.title, "views": v.views} for v in videos
    ]


@creator_router.post("/pitch", summary="AI draft of my bid's pitch")
async def pitch(
    body: PitchAsk, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    campaign, items = await BidService(db, settings).campaign_for_creator(
        body.campaign_id, tenant_id
    )
    item = next((i for i in items if i.id == body.item_id), None)
    if body.item_id is not None and item is None:
        raise ValidationError("Unknown item", details={"field": "item_id", "reason": "unknown"})
    asked = creator_view(campaign)["brief"]
    if item is not None:
        asked = {**asked, "items": [{"format": item.format, "platforms": list(item.platforms)}]}
    me, videos = await _me(db, tenant_id)
    draft = await HireAi(db, settings).pitch_draft(
        tenant_id, brief=asked, creator=me, videos=videos, notes=body.notes
    )
    if draft is None:
        return {"available": False}
    return {"available": True, "draft": draft.model_dump()}


_SCRIPT_STATES = (
    HireState.FUNDED,
    HireState.CONFIRMED,
    HireState.IN_PROGRESS,
    HireState.REVISION_REQUESTED,
)


class ScriptAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hire_id: uuid.UUID
    duration_s: Literal[30, 60, 90] = 60
    notes: str = Field(default="", max_length=300)


@creator_router.post("/script", summary="AI draft of a script for one of my hires")
async def script(
    body: ScriptAsk, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    hire = await HireService(db, settings).get(body.hire_id)
    if hire.state not in _SCRIPT_STATES:
        raise ConflictError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": hire.state})
    fmt = get_formats().require(hire.format)
    draft = await HireAi(db, settings).script_draft(
        tenant_id,
        brief=hire.brief,
        hire={
            "title": hire.title,
            "format": fmt.name_en,
            "platform": hire.platform,
            "segment_seconds": list(fmt.segment_seconds) if fmt.segment_seconds else None,
        },
        duration_s=body.duration_s,
        notes=body.notes,
    )
    if draft is None:
        return {"available": False}
    return {"available": True, "draft": draft.model_dump()}


class ReviewAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hire_id: uuid.UUID
    feedback: str = Field(min_length=5, max_length=1000)


@seller_router.post("/review-notes", summary="AI: my rough feedback as clear revision notes")
async def review_notes(
    body: ReviewAsk, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    hire = await HireService(db, settings).get(body.hire_id)
    work = await db.scalar(sa.select(HireDeliverable).where(HireDeliverable.hire_id == hire.id))
    if hire.state != HireState.DRAFT_SUBMITTED or work is None:
        raise ConflictError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": hire.state})
    draft = await HireAi(db, settings).review_notes(
        tenant_id,
        brief=hire.brief,
        draft={
            "note": work.draft_note,
            "timestamps": work.timestamps,
            "round": work.revision_count + 1,
        },
        feedback=body.feedback,
    )
    if draft is None:
        return {"available": False}
    return {"available": True, "draft": draft.model_dump()}
