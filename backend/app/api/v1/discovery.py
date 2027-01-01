"""Discovery routes (V5 §7, Phase M5): feeds, search, similar deals, events,
save / hide / follow, discovery preferences; the seller's recommended and
lookalike creators and "Invite top 10"; the public anonymous counters; and the
admin model registry, experiments and budgets.

Mounted like ``market.py`` (ADR 0006): creator routers with ``CREATOR_ONLY``,
the seller router with ``SELLER_ONLY`` (plus ``market_enabled``), the public
router behind the public network's guard, the admin router behind
``X-Admin-Token``. Every response carries ``model_version`` and ``request_id``
where a ranker decided the order.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import DbSession, SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.api.v1.market import Manager, Viewer, _public_view
from app.api.v1.market_public import Guarded
from app.common.audit import AuditAction, record_audit
from app.common.cache import RateLimiter, get_cache
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, RateLimitedError, ValidationError
from app.db.tenancy import allow_cross_tenant
from app.discovery.actions import record_action
from app.discovery.events import HIDE_REASONS, push_client_events
from app.discovery.feed import FeedPage, FeedService, chip_text, invalidate_viewer
from app.discovery.models import DiscoveryExperiment, DiscoveryModel, ModelStatus
from app.market.deal_models import Party
from app.market.models import MarketPublicListing
from app.market.visibility import hidden_listing_ids
from app.reviews.summary import NO_NUMBERS, card_numbers

creator_router = APIRouter(prefix="/discovery", tags=["discovery"])
creator_market_router = APIRouter(prefix="/market", tags=["discovery"])
seller_router = APIRouter(prefix="/discovery", tags=["discovery"])
public_router = APIRouter(prefix="/public/discovery", tags=["market-public"])
admin_router = APIRouter(prefix="/admin/market/discovery", tags=["admin"], include_in_schema=False)

#: Client event batches per creator per minute (a batch is ≤ 50 events).
EVENT_BATCHES_PER_MINUTE = 30
_VID_NAMESPACE = uuid.UUID("6d1f5a3e-6f0b-4a8e-9a77-5b7b0c2de5a1")


# ------------------------------------------------------------------ views ---


async def deal_rows(
    db: DbSession, ids: list[uuid.UUID]
) -> dict[str, tuple[MarketPublicListing, dict[str, Any] | None]]:
    """The deals a creator is shown, each with its shop: the id its profile opens with, the
    city and what it sells. No shop where the profile is closed to creators."""
    from app.market.models import MarketListing, SellerMarketSettings
    from app.tenants.models import NetworkStatus, Tenant

    if not ids:
        return {}
    with allow_cross_tenant("discovery: the shop of a public deal"):
        rows = await db.execute(
            sa.select(
                MarketPublicListing,
                Tenant.id,
                Tenant.network_status,
                SellerMarketSettings.city,
                sa.func.coalesce(SellerMarketSettings.shop_category, Tenant.business_category),
            )
            .join(MarketListing, MarketListing.id == MarketPublicListing.id)
            .join(Tenant, Tenant.id == MarketListing.tenant_id)
            .outerjoin(SellerMarketSettings, SellerMarketSettings.tenant_id == Tenant.id)
            .where(MarketPublicListing.id.in_(ids))
        )
        found = rows.tuples().all()
    return {
        str(row.id): (
            row,
            {"id": shop, "city": city, "category": category}
            if status == NetworkStatus.APPROVED
            else None,
        )
        for row, shop, status, city, category in found
    }


async def _page_view(
    db: DbSession, settings: Settings, page: FeedPage, viewer: uuid.UUID | None
) -> dict[str, Any]:
    hidden = await hidden_listing_ids(db, viewer)
    listing_kinds = ("listing", "new_from_followed")
    ids = [
        uuid.UUID(entry.listing_id)
        for entry in page.entries
        if getattr(entry, "item_kind", "listing") in listing_kinds
    ]
    ids = [i for i in ids if i not in hidden]
    shops = await _shop_views(
        db,
        settings,
        viewer,
        {sid for e in page.entries if e.item_kind == "shop" for sid in e.entity_ids},
    )
    briefs = await _brief_views(
        db, {bid for e in page.entries if e.item_kind == "paid_work" for bid in e.entity_ids}
    )
    rows = await deal_rows(db, ids)
    numbers = await card_numbers(db, Party.SELLER, {s["id"] for _, s in rows.values() if s})
    items: list[dict[str, Any]] = []
    for entry in page.entries:
        if entry.item_kind == "shop":
            cards = [shops[i] for i in entry.entity_ids if i in shops]
            if cards:
                items.append({"item_kind": "shop", "position": entry.position, "shops": cards})
            continue
        if entry.item_kind == "paid_work":
            state = entry.params.get("state", "EARLY_ACCESS")
            found = [briefs[i] for i in entry.entity_ids if i in briefs]
            if state == "OPEN" and not found:
                continue
            items.append(
                {
                    "item_kind": "paid_work",
                    "position": entry.position,
                    "state": state,
                    "briefs": found,
                    "chips": entry.params.get("chips", []),
                }
            )
            continue
        if entry.listing_id not in rows:  # went offline after the feed was cached
            continue
        row, shop = rows[entry.listing_id]
        items.append(
            {
                **(await _public_view(row, settings)),
                "shop": {**shop, **numbers.get(shop["id"], NO_NUMBERS)} if shop else None,
                "item_kind": entry.item_kind,
                "position": entry.position,
                "source": entry.source,
                "reason_chips": [chip_text(code, row.category) for code in entry.chips],
                "explore": entry.explore,
                "saved": entry.listing_id in page.saved,
            }
        )
    return {
        "request_id": page.request_id,
        "model_version": page.model_version,
        "surface": page.surface,
        "items": items,
        "next_cursor": page.next_cursor,
        "cached": page.cached,
    }


async def _with_deals(
    db: DbSession,
    settings: Settings,
    viewer: uuid.UUID | None,
    load: Callable[[str | None], Awaitable[FeedPage]],
    cursor: str | None,
) -> dict[str, Any]:
    """A page with at least one deal, or the last one. What went offline, and what this
    viewer must not see, is taken out after the cut, so a page could be empty while there is
    a next one: "Load more" would then show nothing."""
    view = await _page_view(db, settings, await load(cursor), viewer)
    while view["next_cursor"] and not any("id" in item for item in view["items"]):
        more = await _page_view(db, settings, await load(view["next_cursor"]), viewer)
        if more["request_id"] == view["request_id"]:
            more["items"] = view["items"] + more["items"]
        view = more
    return view


async def _shop_views(
    db: DbSession,
    settings: Settings,
    viewer: uuid.UUID | None,
    ids: set[str],
    *,
    verified: bool = False,
) -> dict[str, dict[str, Any]]:
    """Analytics M2 shop cards: name, link, logo, category and live deals; test shops
    only for test viewers. ``verified``: only shops whose profile a creator can open."""
    from app.market.images import image_urls
    from app.market.models import MarketListing, SellerMarketSettings
    from app.tenants.models import NetworkStatus, Tenant

    if not ids:
        return {}
    uuids = [uuid.UUID(i) for i in ids]
    viewer_test = sa.select(Tenant.is_test).where(Tenant.id == viewer).scalar_subquery()
    out: dict[str, dict[str, Any]] = {}
    with allow_cross_tenant("discovery: shops a creator may like"):
        rows = (
            await db.execute(
                sa.select(
                    MarketListing.tenant_id,
                    MarketPublicListing.seller_slug,
                    MarketPublicListing.seller_name,
                    MarketPublicListing.category,
                    SellerMarketSettings.logo_key,
                )
                .join(MarketListing, MarketListing.id == MarketPublicListing.id)
                .join(Tenant, Tenant.id == MarketListing.tenant_id)
                .outerjoin(
                    SellerMarketSettings, SellerMarketSettings.tenant_id == MarketListing.tenant_id
                )
                .where(
                    MarketListing.tenant_id.in_(uuids),
                    sa.or_(
                        Tenant.is_test.is_(False), sa.func.coalesce(viewer_test, False).is_(True)
                    ),
                    *([Tenant.network_status == NetworkStatus.APPROVED] if verified else []),
                )
            )
        ).all()
    logos: dict[uuid.UUID, str | None] = {}
    for tid, slug, name, category, logo in rows:
        logos[tid] = logo
        card = out.setdefault(
            str(tid),
            {
                "seller_tenant_id": str(tid),
                "slug": slug,
                "name": name,
                "category": category,
                "live_deals": 0,
                "logo_url": None,
            },
        )
        card["live_deals"] += 1
    for tid, key in logos.items():
        if str(tid) in out and key:
            urls = await image_urls(settings, [key], limit=1)
            out[str(tid)]["logo_url"] = urls[0] if urls else None
    return out


async def suggested_shops(
    db: DbSession, settings: Settings, creator: uuid.UUID, *, limit: int = 6
) -> list[dict[str, Any]]:
    """ "Shops you may like" of the creator's own feed, best first."""
    ids: list[str] = []
    cursor: str | None = None
    while len(ids) < limit:
        page = await FeedService(db, settings).feed(creator, "for_you", cursor=cursor)
        ids += [i for e in page.entries if e.item_kind == "shop" for i in e.entity_ids]
        cursor = page.next_cursor
        if cursor is None:
            break
    shops = await _shop_views(db, settings, creator, set(ids), verified=True)
    return [shops[i] for i in dict.fromkeys(ids) if i in shops][:limit]


async def _brief_views(db: DbSession, ids: set[str]) -> dict[str, dict[str, Any]]:
    if not ids:
        return {}
    from app.hire_campaigns.models import HireCampaign

    with allow_cross_tenant("discovery: open briefs for a creator"):
        rows = (
            await db.execute(
                sa.select(HireCampaign.id, HireCampaign.title).where(
                    HireCampaign.id.in_([uuid.UUID(i) for i in ids])
                )
            )
        ).all()
    return {str(i): {"campaign_id": str(i), "title": t} for i, t in rows}


async def _live_listing(db: DbSession, listing_id: uuid.UUID) -> MarketPublicListing:
    row = await db.scalar(
        sa.select(MarketPublicListing).where(MarketPublicListing.id == listing_id)
    )
    if row is None:
        raise NotFoundError("Deal not found")
    return row


async def _seller_of(db: DbSession, listing_id: uuid.UUID) -> uuid.UUID:
    from app.market.models import MarketListing

    with allow_cross_tenant("discovery: the seller behind a live deal"):
        seller = await db.scalar(
            sa.select(MarketListing.tenant_id).where(MarketListing.id == listing_id)
        )
    if seller is None:
        raise NotFoundError("Deal not found")
    return seller


# ------------------------------------------------------------- creator ---


@creator_router.get("/feed", summary="Ranked deals for you (For You, Trending, New, Following)")
async def feed(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    surface: str = Query(default="for_you", max_length=16),
    cursor: str | None = Query(default=None, max_length=24),
    platform: str | None = Query(default=None, max_length=8),
) -> dict[str, Any]:
    tenant = principal.require_tenant()
    service = FeedService(db, settings)
    view = await _with_deals(
        db,
        settings,
        tenant,
        lambda at: service.feed(tenant, surface, cursor=at, platform=platform),
        cursor,
    )
    if cursor is None:
        if not any("id" in item for item in view["items"]):
            view["empty_reason"] = await service.why_empty(
                tenant, surface, unseen=await hidden_listing_ids(db, tenant)
            )
        # Analytics M7/M8: "N follow you" and "Matches get better when…".
        from app.discovery.completeness import creator_completeness

        view["completeness"], view["followers"] = await creator_completeness(db, tenant)
    return view


@creator_router.get("/search", summary="Search deals (keyword, Banglish synonyms, meaning)")
async def search(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    q: str = Query(min_length=1, max_length=120),
    cursor: str | None = Query(default=None, max_length=24),
) -> dict[str, Any]:
    tenant, service = principal.require_tenant(), FeedService(db, settings)
    return await _with_deals(
        db, settings, tenant, lambda at: service.search(tenant, q, cursor=at), cursor
    )


@creator_router.get("/similar/{listing_id}", summary="Deals like this one")
async def similar(
    listing_id: uuid.UUID, principal: Viewer, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    page = await FeedService(db, settings).similar(principal.require_tenant(), listing_id)
    return await _page_view(db, settings, page, principal.tenant_id)


class EventsPayload(BaseModel):
    events: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


@creator_router.post("/events", summary="Impressions, opens, dwell, shares, searches (batched)")
async def events(payload: EventsPayload, principal: Viewer) -> dict[str, int]:
    tenant_id = principal.require_tenant()
    limited = await RateLimiter().hit(
        "discovery_events", str(tenant_id), limit=EVENT_BATCHES_PER_MINUTE, window_seconds=60
    )
    if not limited.allowed:
        raise RateLimitedError(retry_after_seconds=limited.retry_after_seconds)
    return await push_client_events(tenant_id, payload.events)


class PreferencesPayload(BaseModel):
    muted_categories: list[str] | None = Field(default=None, max_length=40)
    digest_off: bool | None = None


async def _preferences(db: DbSession, tenant_id: uuid.UUID) -> dict[str, Any]:
    from app.discovery.notify import DIGEST_OFF_KEY, MUTED_KEY
    from app.tenants.models import Tenant

    tenant = await db.get(Tenant, tenant_id)
    settings = dict(tenant.settings or {}) if tenant else {}
    return {
        "muted_categories": list(settings.get(MUTED_KEY) or []),
        "digest_off": bool(settings.get(DIGEST_OFF_KEY)),
    }


@creator_router.get("/preferences", summary="Deal categories you muted; the morning digest")
async def get_preferences(principal: Viewer, db: DbSession) -> dict[str, Any]:
    return await _preferences(db, principal.require_tenant())


@creator_router.patch("/preferences", summary="Mute deal categories; turn the digest off or on")
async def patch_preferences(
    payload: PreferencesPayload, principal: Manager, db: DbSession
) -> dict[str, Any]:
    from app.discovery.notify import DIGEST_OFF_KEY, MUTED_KEY
    from app.market.taxonomy import get_taxonomy
    from app.tenants.models import Tenant

    tenant_id = principal.require_tenant()
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise NotFoundError("Workspace not found")
    settings = dict(tenant.settings or {})
    if payload.muted_categories is not None:
        taxonomy = get_taxonomy()
        unknown = [c for c in payload.muted_categories if taxonomy.get(c) is None]
        if unknown:
            raise ValidationError(
                "Unknown category",
                details={"field": "muted_categories", "reason": "unknown", "values": unknown[:5]},
                message_bn="অজানা ক্যাটাগরি",
            )
        settings[MUTED_KEY] = sorted(set(payload.muted_categories))
    if payload.digest_off is not None:
        settings[DIGEST_OFF_KEY] = payload.digest_off
    tenant.settings = settings
    await db.flush()
    return await _preferences(db, tenant_id)


class HidePayload(BaseModel):
    #: None: "Skip" in the five deals of the day, which asks nothing.
    reason: str | None = Field(default=None, max_length=24)
    surface: str | None = Field(default=None, max_length=16)
    request_id: str | None = Field(default=None, max_length=40)
    position: int | None = Field(default=None, ge=1, le=500)


class WherePayload(BaseModel):
    surface: str | None = Field(default=None, max_length=16)
    request_id: str | None = Field(default=None, max_length=40)
    position: int | None = Field(default=None, ge=1, le=500)


@creator_market_router.post("/listings/{listing_id}/save", summary="Save a deal for later")
async def save(
    listing_id: uuid.UUID, principal: Manager, db: DbSession, where: WherePayload | None = None
) -> dict[str, Any]:
    await _live_listing(db, listing_id)
    await record_action(
        db,
        "save",
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        listing_id=listing_id,
        surface=where.surface if where else None,
        request_id=where.request_id if where else None,
        position=where.position if where else None,
    )
    return {"listing_id": listing_id, "saved": True}


@creator_market_router.delete("/listings/{listing_id}/save", summary="Remove a saved deal")
async def unsave(listing_id: uuid.UUID, principal: Manager, db: DbSession) -> dict[str, Any]:
    await record_action(
        db,
        "unsave",
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        listing_id=listing_id,
    )
    return {"listing_id": listing_id, "saved": False}


@creator_market_router.get("/saved", summary="Deals you saved (still live)")
async def saved(principal: Viewer, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    from app.discovery.features import viewer_context

    context = await viewer_context(db, principal.require_tenant())
    ids = [uuid.UUID(i) for i in sorted(context.saved)][:100]
    rows = (
        (
            await db.scalars(
                sa.select(MarketPublicListing)
                .where(MarketPublicListing.id.in_(ids))
                .order_by(MarketPublicListing.published_at.desc().nulls_last())
            )
        ).all()
        if ids
        else []
    )
    return {"items": [{**(await _public_view(row, settings)), "saved": True} for row in rows]}


@creator_market_router.post(
    "/listings/{listing_id}/hide", summary="Not for me (with a reason): hidden from your feeds"
)
async def hide(
    listing_id: uuid.UUID, payload: HidePayload, principal: Manager, db: DbSession
) -> dict[str, Any]:
    if payload.reason is not None and payload.reason not in HIDE_REASONS:
        raise ValidationError(
            "Pick a reason",
            details={"field": "reason", "reason": "unknown", "allowed": sorted(HIDE_REASONS)},
            message_bn="একটি কারণ বেছে নিন",
        )
    await record_action(
        db,
        "hide",
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        listing_id=listing_id,
        surface=payload.surface,
        request_id=payload.request_id,
        position=payload.position,
        reason=payload.reason,
    )
    return {"listing_id": listing_id, "hidden": True, "reason": payload.reason}


@creator_market_router.delete(
    "/listings/{listing_id}/hide", summary='Undo "Not interested": the deal can come back'
)
async def unhide(listing_id: uuid.UUID, principal: Manager, db: DbSession) -> dict[str, Any]:
    await record_action(
        db,
        "unhide",
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        listing_id=listing_id,
    )
    return {"listing_id": listing_id, "hidden": False}


class InterestPayload(BaseModel):
    campaign_id: uuid.UUID | None = None
    surface: str | None = Field(default=None, max_length=16)


@creator_market_router.post(
    "/paid-work/interest", summary="I want paid work (recorded; never an error while V6 is off)"
)
async def paid_interest(
    payload: InterestPayload, principal: Manager, db: DbSession
) -> dict[str, Any]:
    """Analytics M2: the "Early access" paid-work card's button. It only records interest
    (an interaction and an action event)."""
    await record_action(
        db,
        "paid_interest",
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        surface=payload.surface or "paid_work",
    )
    return {"recorded": True}


class FollowPayload(BaseModel):
    listing_id: uuid.UUID | None = None
    seller_slug: str | None = Field(default=None, max_length=60)


async def _follow_views(db: DbSession, rows: list[Any]) -> list[dict[str, Any]]:
    from app.market.models import SellerMarketSettings
    from app.tenants.models import Tenant

    ids = [row.followee_tenant_id for row in rows]
    if not ids:
        return []
    with allow_cross_tenant("discovery: followed sellers' public names"):
        settings = {
            row.tenant_id: row
            for row in (
                await db.scalars(
                    sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id.in_(ids))
                )
            ).all()
        }
        names = dict(
            (await db.execute(sa.select(Tenant.id, Tenant.name).where(Tenant.id.in_(ids))))
            .tuples()
            .all()
        )
    out = []
    for row in rows:
        seller = settings.get(row.followee_tenant_id)
        out.append(
            {
                "id": row.id,
                "seller_name": (seller.public_name if seller else None)
                or names.get(row.followee_tenant_id)
                or "",
                "seller_slug": seller.public_slug
                if seller and seller.public_page_enabled
                else None,
                "created_at": row.created_at,
            }
        )
    return out


@creator_market_router.get("/follows", summary="Sellers you follow")
async def follows(principal: Viewer, db: DbSession) -> dict[str, Any]:
    from app.creators.models import MarketFollow

    rows = list(
        (
            await db.scalars(
                sa.select(MarketFollow).order_by(MarketFollow.created_at.desc()).limit(200)
            )
        ).all()
    )
    return {"items": await _follow_views(db, rows)}


@creator_market_router.post("/follows", status_code=201, summary="Follow a deal's seller")
async def follow(payload: FollowPayload, principal: Manager, db: DbSession) -> dict[str, Any]:
    from app.creators.models import MarketFollow
    from app.discovery.features import viewer_context
    from app.market.models import SellerMarketSettings

    tenant_id = principal.require_tenant()
    seller: uuid.UUID | None
    if payload.listing_id is not None:
        await _live_listing(db, payload.listing_id)
        seller = await _seller_of(db, payload.listing_id)
    elif payload.seller_slug:
        with allow_cross_tenant("discovery: a seller's public page by slug"):
            seller = await db.scalar(
                sa.select(SellerMarketSettings.tenant_id).where(
                    SellerMarketSettings.public_slug == payload.seller_slug.strip().lower(),
                    SellerMarketSettings.public_page_enabled.is_(True),
                )
            )
        if seller is None:
            raise NotFoundError("Seller not found")
    else:
        raise ValidationError(
            "Say which seller",
            details={"field": "listing_id", "reason": "missing"},
            message_bn="কোন সেলার তা বলুন",
        )
    context = await viewer_context(db, tenant_id)
    if str(seller) in context.self_sellers:
        raise ConflictError(
            "That is your own shop", details={"reason": "self"}, message_bn="এটি আপনার নিজের শপ"
        )
    row = await db.scalar(sa.select(MarketFollow).where(MarketFollow.followee_tenant_id == seller))
    if row is None:
        row = MarketFollow(tenant_id=tenant_id, followee_tenant_id=seller)
        db.add(row)
        await db.flush()
        await record_action(
            db,
            "follow_seller",
            tenant_id=tenant_id,
            user_id=principal.user_id,
            listing_id=payload.listing_id,
            seller_id=seller,
        )
    return (await _follow_views(db, [row]))[0]


@creator_market_router.delete("/follows/{follow_id}", status_code=204, summary="Unfollow a seller")
async def unfollow(follow_id: uuid.UUID, principal: Manager, db: DbSession) -> None:
    from app.creators.models import MarketFollow

    row = await db.scalar(sa.select(MarketFollow).where(MarketFollow.id == follow_id))
    if row is None:
        raise NotFoundError("Not following")
    await db.delete(row)
    await db.flush()
    await invalidate_viewer(principal.require_tenant())


# ---------------------------------------------------------------- seller ---


@seller_router.get("/creators/recommended", summary="Creators most likely to sell this deal")
async def recommended(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    listing_id: uuid.UUID | None = Query(default=None, description="Default: the newest live deal"),
) -> dict[str, Any]:
    """Without ``listing_id`` Seller Home need not wait for the shop's listings first."""
    from app.discovery.recommend import newest_live_listing, recommended_creators

    seller = principal.require_tenant()
    if listing_id is None:
        newest = await newest_live_listing(db, seller)
        if newest is None:
            return {"listing_id": None, "model_version": "stage_a_v1:creators", "items": []}
        listing_id = newest.id
    item, picks = await recommended_creators(db, settings, seller, listing_id)
    return {
        "listing_id": listing_id,
        "model_version": "stage_a_v1:creators",
        "items": [pick.view(item.category) for pick in picks],
    }


@seller_router.get("/creators/lookalike", summary="Creators like your best creator")
async def lookalike(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    creator: str | None = Query(default=None, max_length=30),
) -> dict[str, Any]:
    from app.discovery.recommend import lookalike_creators

    seed, picks = await lookalike_creators(db, settings, principal.require_tenant(), handle=creator)
    return {
        "seed": seed.view() if seed else None,
        "items": [pick.view() for pick in picks],
    }


class InviteTopPayload(BaseModel):
    listing_id: uuid.UUID
    count: int = Field(default=10, ge=1, le=10)
    terms: dict[str, Any] | None = None
    note: str | None = Field(default=None, max_length=500)


@seller_router.post("/creators/invite-top", summary="Invite the top recommended creators")
async def invite_top(
    payload: InviteTopPayload, principal: Manager, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    from app.discovery.recommend import invite_top as send

    return await send(
        db,
        settings,
        principal.require_tenant(),
        payload.listing_id,
        count=payload.count,
        user_id=principal.user_id,
        terms=payload.terms,
        note=payload.note,
    )


# ---------------------------------------------------------------- public ---


class PublicEventsPayload(BaseModel):
    #: A random first-party visitor id (cookie); never personal data.
    vid: str = Field(min_length=8, max_length=64)
    events: list[dict[str, Any]] = Field(default_factory=list, max_length=20)


@public_router.post("/events", summary="Anonymous impressions and opens (aggregate counters only)")
async def public_events(payload: PublicEventsPayload, _guard: Guarded) -> dict[str, int]:
    viewer = uuid.uuid5(_VID_NAMESPACE, payload.vid)
    return await push_client_events(viewer, payload.events, anonymous=True)


# ----------------------------------------------------------------- admin ---


def _model_view(row: DiscoveryModel) -> dict[str, Any]:
    return {
        "id": row.id,
        "head": row.head,
        "version": row.version,
        "status": row.status,
        "metrics": row.metrics or {},
        "trained_from": row.trained_from,
        "trained_to": row.trained_to,
        "status_changed_at": row.status_changed_at,
        "history": row.history or [],
        "created_at": row.created_at,
    }


@admin_router.get("/models", summary="Ranker heads, their metrics and history")
async def models(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    from app.common.feature_flags import FeatureFlagService, FlagKey

    admin.require(AdminPermission.MARKET_MODERATE)
    rows = (
        await db.scalars(
            sa.select(DiscoveryModel).order_by(DiscoveryModel.created_at.desc()).limit(60)
        )
    ).all()
    return {
        "learned_ranker_enabled": await FeatureFlagService(db).is_enabled(
            FlagKey.MARKET_LEARNED_RANKER_ENABLED
        ),
        "items": [_model_view(row) for row in rows],
    }


class MovePayload(BaseModel):
    to: str = Field(max_length=16)
    reason: str = Field(min_length=3, max_length=200)


_ALLOWED_MOVES = {
    ModelStatus.SHADOW: {ModelStatus.INTERLEAVE, ModelStatus.RETIRED},
    ModelStatus.INTERLEAVE: {ModelStatus.ACTIVE, ModelStatus.RETIRED, ModelStatus.SHADOW},
    ModelStatus.ACTIVE: {ModelStatus.ROLLED_BACK, ModelStatus.RETIRED},
    ModelStatus.ROLLED_BACK: {ModelStatus.SHADOW, ModelStatus.RETIRED},
}


@admin_router.post("/models/{model_id}/move", summary="Promote or roll back a head (audited)")
async def move(
    model_id: uuid.UUID, payload: MovePayload, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    from app.discovery.train import move_model

    admin.require(AdminPermission.MARKET_MODERATE)
    row = await db.get(DiscoveryModel, model_id)
    if row is None:
        raise NotFoundError("Model not found")
    try:
        target = ModelStatus(payload.to)
    except ValueError as exc:
        raise ValidationError("Unknown status", details={"field": "to"}) from exc
    if target not in _ALLOWED_MOVES.get(ModelStatus(row.status), set()):
        raise ConflictError(
            "That move is not allowed", details={"reason": "move", "from": row.status, "to": target}
        )
    previous = row.status
    await move_model(db, row, target, by=f"admin:{admin.label}", reason=payload.reason)
    await record_audit(
        db,
        AuditAction.ADMIN_DISCOVERY_MODEL_MOVED,
        entity_type="discovery_models",
        entity_id=row.id,
        reason=payload.reason,
        context={"admin": admin.label, "head": row.head, "from": previous, "to": str(target)},
    )
    return _model_view(row)


class ExperimentPayload(BaseModel):
    variants: list[dict[str, Any]] = Field(min_length=1, max_length=6)
    traffic_bps: int = Field(ge=0, le=10_000)
    status: str = Field(pattern="^(DRAFT|RUNNING|STOPPED)$")


@admin_router.get("/funnel", summary="Feed funnel per surface, creator and seller sides (M12)")
async def feed_funnel(
    admin: CurrentAdmin, db: AdminDb, days: int = Query(default=7, ge=1, le=90)
) -> dict[str, Any]:
    """Impressions → opens → take or invite → accepted → delivered, and delivered per
    1,000 impressions, per surface (the weekly ledger line)."""
    from app.discovery.funnel import feed_funnel as build

    admin.require(AdminPermission.MARKET_MODERATE)
    return {"days": days, "surfaces": await build(db, days=days)}


@admin_router.get("/experiments", summary="Discovery experiments")
async def experiments(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    rows = (
        await db.scalars(sa.select(DiscoveryExperiment).order_by(DiscoveryExperiment.key))
    ).all()
    return {
        "items": [
            {
                "key": row.key,
                "variants": row.variants,
                "traffic_bps": row.traffic_bps,
                "status": row.status,
                "started_at": row.started_at,
                "stopped_at": row.stopped_at,
            }
            for row in rows
        ]
    }


@admin_router.put("/experiments/{key}", summary="Create or change an experiment (audited)")
async def put_experiment(
    key: str, payload: ExperimentPayload, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    if not key.replace("_", "").replace("-", "").isalnum() or len(key) > 60:
        raise ValidationError("Bad key", details={"field": "key"})
    weights = [int(v.get("weight") or 0) for v in payload.variants]
    if sum(weights) != 10_000 or any(not str(v.get("name") or "") for v in payload.variants):
        raise ValidationError(
            "Variants need names and weights summing to 10000", details={"field": "variants"}
        )
    row = await db.scalar(sa.select(DiscoveryExperiment).where(DiscoveryExperiment.key == key))
    if row is None:
        row = DiscoveryExperiment(key=key)
        db.add(row)
    now = utc_now()
    if payload.status == "RUNNING" and row.status != "RUNNING":
        row.started_at = now
    if payload.status == "STOPPED" and row.status != "STOPPED":
        row.stopped_at = now
    row.variants = [
        {"name": str(v["name"])[:40], "weight": int(v["weight"])} for v in payload.variants
    ]
    row.traffic_bps = payload.traffic_bps
    row.status = payload.status
    await db.flush()
    await record_audit(
        db,
        AuditAction.ADMIN_DISCOVERY_EXPERIMENT_CHANGED,
        entity_type="discovery_experiments",
        entity_id=row.id,
        reason=f"{payload.status} {payload.traffic_bps} bps",
        context={"admin": admin.label, "key": key},
    )
    return {"key": row.key, "status": row.status, "traffic_bps": row.traffic_bps}


@admin_router.get("/budgets", summary="Free-tier budgets now (§1.7)")
async def budgets(admin: CurrentAdmin, db: AdminDb, settings: SettingsDep) -> dict[str, Any]:
    from datetime import timedelta

    from app.core.clock import business_date
    from app.discovery.budget import (
        current_db_state,
        database_size_mb,
        days_to_limit,
        size_trend,
    )
    from app.discovery.embeddings import DEGRADED_KEY, QUEUE_KEY, neurons_used
    from app.discovery.events import BUFFER_KEY
    from app.discovery.models import DiscoveryEntityStats, DiscoverySample
    from app.discovery.notify import QUEUE_KEY as MATCH_QUEUE

    admin.require(AdminPermission.MARKET_MODERATE)
    cache = get_cache()
    since = utc_now() - timedelta(days=1)
    samples = dict(
        (
            await db.execute(
                sa.select(DiscoverySample.head, sa.func.count())
                .where(DiscoverySample.created_at >= since)
                .group_by(DiscoverySample.head)
            )
        )
        .tuples()
        .all()
    )
    exposure = await db.scalar(
        sa.select(DiscoveryEntityStats.params).where(
            DiscoveryEntityStats.entity_type == "GLOBAL",
            DiscoveryEntityStats.entity_id == "exposure",
        )
    )
    size = await database_size_mb(db)
    trend = await size_trend()
    to_hard = (
        days_to_limit(size, settings.discovery_db_hard_limit_mb, trend["growth_mb_per_day"])
        if size is not None
        else None
    )
    return {
        "database": {
            "size_mb": round(size, 1) if size is not None else None,
            "state": str(await current_db_state()),
            "soft_mb": settings.discovery_db_soft_limit_mb,
            "hard_mb": settings.discovery_db_hard_limit_mb,
            # D2: the guard's measured growth (None until 3 days of readings).
            "growth_mb_per_day": trend["growth_mb_per_day"],
            "days_to_hard": round(to_hard, 1) if to_hard is not None else None,
            "alert_horizon_days": settings.discovery_db_alert_horizon_days,
        },
        "embeddings": {
            "neurons_today": await neurons_used(),
            "neuron_budget": settings.market_embed_daily_neuron_budget,
            "degraded_today": int(
                await cache.get(DEGRADED_KEY.format(business_date().isoformat())) or 0
            ),
            "queue": await cache.list_length(QUEUE_KEY),
        },
        "events_buffer": await cache.list_length(BUFFER_KEY),
        "new_match_queue": await cache.list_length(MATCH_QUEUE),
        "samples_24h": samples,
        "exposure": exposure,
    }
