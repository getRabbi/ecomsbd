"""The seller feed and what a seller does with a creator card (Analytics B6, M3-M8).

* ``GET  /v1/discovery/seller/feed?surface=for_you|following|new|saved|home&cursor=``
* ``POST /v1/discovery/seller/events``: impressions, opens and dwell on creator cards.
* ``POST /v1/discovery/seller/actions``: invite (through the ordinary invite path, so
  every invite rule holds), save / unsave, follow / unfollow, hide (with a reason) /
  unhide. Each is recorded as the creator side's actions are (an interaction row and
  an action event), so it feeds learning.

Creator cards show what the invite card shows (name, handle, level, niches, audience
districts, channels): never money, contact or private data.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.api.deps import DbSession, SettingsDep
from app.api.v1.market import Manager, Viewer
from app.api.v1.market_deals import Contracts
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import NotFoundError, ValidationError
from app.db.tenancy import allow_cross_tenant
from app.discovery.completeness import shop_completeness
from app.discovery.events import (
    SELLER_HIDE_REASONS,
    SELLER_SURFACES,
    emit_action,
    push_client_events,
)
from app.discovery.models import DiscoveryInteraction, InteractionKind
from app.discovery.seller_feed import SellerCard, SellerFeedService, invalidate_seller

router = APIRouter(prefix="/discovery/seller", tags=["discovery"])

#: ``message`` only records that the seller opened a chat from the card (M5).
ACTIONS = ("invite", "message", "save", "unsave", "follow", "unfollow", "hide", "unhide")
_INTERACTION = {
    "invite": InteractionKind.INVITE_CREATOR,
    "message": InteractionKind.MESSAGE_CREATOR,
    "save": InteractionKind.SAVE_CREATOR,
    "unsave": InteractionKind.UNSAVE_CREATOR,
    "hide": InteractionKind.HIDE_CREATOR,
    "unhide": InteractionKind.UNHIDE_CREATOR,
}
_EVENT = {
    "invite": "invite_creator",
    "message": "message_creator",
    "save": "save_creator",
    "unsave": "unsave_creator",
    "follow": "follow_creator",
    "unfollow": "unfollow_creator",
    "hide": "hide_creator",
    "unhide": "unhide_creator",
}


async def _creator_views(
    db: DbSession, settings: Settings, ids: list[str]
) -> dict[str, dict[str, Any]]:
    from app.creators.models import CreatorChannel, CreatorProfile
    from app.market.images import image_urls

    if not ids:
        return {}
    uuids = [uuid.UUID(i) for i in ids]
    out: dict[str, dict[str, Any]] = {}
    with allow_cross_tenant("seller feed: creator cards"):
        for row in (
            await db.scalars(sa.select(CreatorProfile).where(CreatorProfile.tenant_id.in_(uuids)))
        ).all():
            urls = await image_urls(settings, [row.avatar_key] if row.avatar_key else [], limit=1)
            out[str(row.tenant_id)] = {
                "creator_tenant_id": str(row.tenant_id),
                "handle": row.handle,
                "name": row.display_name,
                "avatar_url": urls[0] if urls else None,
                "level": row.level,
                "niches": list(row.niches or []),
                "audience_districts": list(row.audience_districts or []),
                "channels": [],
            }
        for tid, platform, declared, verified in (
            await db.execute(
                sa.select(
                    CreatorChannel.tenant_id,
                    CreatorChannel.platform,
                    CreatorChannel.followers_declared,
                    CreatorChannel.followers_verified,
                ).where(CreatorChannel.tenant_id.in_(uuids))
            )
        ).all():
            if str(tid) in out:
                out[str(tid)]["channels"].append(
                    {
                        "platform": platform,
                        "followers": int(verified or declared or 0),
                        "verified": verified is not None,
                    }
                )
    return out


async def _followers(db: DbSession, tenant_id: uuid.UUID) -> int:
    from app.creators.models import MarketFollow

    with allow_cross_tenant("follows: how many follow you"):
        return int(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketFollow)
                .where(MarketFollow.followee_tenant_id == tenant_id)
            )
            or 0
        )


async def _states(db: DbSession, seller: uuid.UUID) -> tuple[set[str], set[str]]:
    """(saved, following) creator ids for the card buttons."""
    from app.creators.models import MarketFollow

    saved: set[str] = set()
    for kind, target in (
        await db.execute(
            sa.select(DiscoveryInteraction.kind, DiscoveryInteraction.target_tenant_id)
            .where(
                DiscoveryInteraction.tenant_id == seller,
                DiscoveryInteraction.kind.in_(
                    [str(InteractionKind.SAVE_CREATOR), str(InteractionKind.UNSAVE_CREATOR)]
                ),
            )
            .order_by(DiscoveryInteraction.occurred_at)
        )
    ).all():
        if kind == InteractionKind.SAVE_CREATOR:
            saved.add(str(target))
        else:
            saved.discard(str(target))
    following = {
        str(t)
        for t in (
            await db.scalars(
                sa.select(MarketFollow.followee_tenant_id).where(MarketFollow.tenant_id == seller)
            )
        ).all()
    }
    return saved, following


@router.get("/feed", summary="Creators matched to what you sell, as a feed")
async def seller_feed(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    surface: str = Query(default="for_you", max_length=16),
    cursor: str | None = Query(default=None, max_length=24),
) -> dict[str, Any]:
    seller = principal.require_tenant()
    page = await SellerFeedService(db, settings).feed(seller, surface, cursor=cursor)
    cards: list[SellerCard] = page["cards"]
    views = await _creator_views(
        db, settings, [c.creator_tenant_id for c in cards if c.creator_tenant_id]
    )
    saved, following = await _states(db, seller)
    items: list[dict[str, Any]] = []
    for card in cards:
        if card.kind == "BENCHMARK":
            items.append({"kind": "BENCHMARK", "position": card.position, "params": card.params})
            continue
        view = views.get(card.creator_tenant_id or "")
        if view is None:
            continue
        items.append(
            {
                "kind": card.kind,
                "position": card.position,
                "creator": view,
                "invite_listing_id": card.listing_id,
                "params": card.params,
                "chips": card.chips,
                "why": card.reasons,
                "explore": card.explore,
                "saved": card.creator_tenant_id in saved,
                "following": card.creator_tenant_id in following,
            }
        )
    first = cursor is None
    return {
        "request_id": page["request_id"],
        "model_version": page["model_version"],
        "surface": surface,
        "event_surface": page["event_surface"],
        "items": items,
        "next_cursor": page["next_cursor"],
        "cached": page["cached"],
        "has_listing": any(c.listing_id for c in cards) or await _has_listing(db, seller),
        **(
            {
                "completeness": await shop_completeness(db, seller),
                "followers": await _followers(db, seller),
            }
            if first
            else {}
        ),
    }


async def _has_listing(db: DbSession, seller: uuid.UUID) -> bool:
    from app.market.models import ListingStatus, MarketListing

    return (
        await db.scalar(
            sa.select(MarketListing.id)
            .where(
                MarketListing.tenant_id == seller,
                MarketListing.status == ListingStatus.ACTIVE.value,
            )
            .limit(1)
        )
    ) is not None


class SellerEventsPayload(BaseModel):
    events: list[dict[str, Any]] = Field(max_length=50)


@router.post("/events", summary="Impressions, opens and dwell on creator cards (batched)")
async def seller_events(payload: SellerEventsPayload, principal: Viewer) -> dict[str, int]:
    raw = []
    for event in payload.events:
        if not isinstance(event, dict):
            continue
        surface = str(event.get("surface") or "")
        raw.append(
            {
                **event,
                "item_kind": "creator",
                "entity_id": event.get("creator_tenant_id"),
                "surface": surface if surface in SELLER_SURFACES else "other",
            }
        )
    return await push_client_events(principal.require_tenant(), raw)


class SellerAction(BaseModel):
    action: str = Field(max_length=12)
    creator_tenant_id: uuid.UUID
    listing_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=24)
    note: str | None = Field(default=None, max_length=500)
    surface: str | None = Field(default=None, max_length=16)
    request_id: str | None = Field(default=None, max_length=40)
    position: int | None = None


async def _handle_of(db: DbSession, creator: uuid.UUID) -> str:
    from app.creators.models import CreatorProfile

    with allow_cross_tenant("seller feed: the handle behind a card"):
        handle = await db.scalar(
            sa.select(CreatorProfile.handle).where(CreatorProfile.tenant_id == creator)
        )
    if not handle:
        raise NotFoundError("Creator not found")
    return str(handle)


@router.post("/actions", summary="Invite, save, follow or pass on a creator (with Undo)")
async def seller_action(
    payload: SellerAction,
    principal: Manager,
    db: DbSession,
    service: Contracts,
) -> dict[str, Any]:
    from app.creators.models import MarketFollow

    seller = principal.require_tenant()
    action = payload.action
    if action not in ACTIONS:
        raise ValidationError(
            "Unknown action",
            details={"field": "action", "reason": "unknown", "allowed": list(ACTIONS)},
            message_bn="অজানা কাজ",
        )
    if (
        action == "hide"
        and payload.reason is not None
        and payload.reason not in SELLER_HIDE_REASONS
    ):
        raise ValidationError(
            "Pick a reason",
            details={
                "field": "reason",
                "reason": "unknown",
                "allowed": sorted(SELLER_HIDE_REASONS),
            },
            message_bn="একটি কারণ বেছে নিন",
        )
    creator = payload.creator_tenant_id
    surface = payload.surface if payload.surface in SELLER_SURFACES else None
    result: dict[str, Any] = {"action": action, "creator_tenant_id": str(creator)}
    if action == "invite":
        if payload.listing_id is None:
            raise ValidationError(
                "Post a listing to invite",
                details={"field": "listing_id", "reason": "required"},
                message_bn="আমন্ত্রণ জানাতে একটি লিস্টিং দিন",
            )
        invite = await service.invite(
            seller,
            payload.listing_id,
            handle=await _handle_of(db, creator),
            terms_raw=None,
            note=payload.note,
            user_id=principal.user_id,
        )
        result["invite_id"] = str(invite.id)
    elif action in ("follow", "unfollow"):
        if creator == seller:
            raise ValidationError("You cannot follow yourself", message_bn="নিজেকে ফলো করা যায় না")
        existing = await db.scalar(
            sa.select(MarketFollow).where(
                MarketFollow.tenant_id == seller, MarketFollow.followee_tenant_id == creator
            )
        )
        if action == "follow" and existing is None:
            await _handle_of(db, creator)  # only creators with a profile
            db.add(MarketFollow(tenant_id=seller, followee_tenant_id=creator))
        elif action == "unfollow" and existing is not None:
            await db.delete(existing)
        result["following"] = action == "follow"
    if action in _INTERACTION:
        db.add(
            DiscoveryInteraction(
                tenant_id=seller,
                user_id=principal.user_id,
                kind=str(_INTERACTION[action]),
                listing_id=payload.listing_id if action == "invite" else None,
                target_tenant_id=creator,
                reason=payload.reason if action == "hide" else None,
                surface=surface,
                occurred_at=utc_now(),
            )
        )
    await db.flush()
    await emit_action(
        _EVENT[action],
        viewer=seller,
        surface=surface,
        request_id=payload.request_id,
        position=payload.position
        if isinstance(payload.position, int) and 0 < payload.position <= 500
        else None,
        extra=payload.reason if action == "hide" else None,
        entity="CREATOR",
        entity_id=creator,
    )
    await invalidate_seller(seller)
    return result
