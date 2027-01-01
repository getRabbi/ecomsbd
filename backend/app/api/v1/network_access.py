"""WP "Two personas, one key": network access, browsing and the invite link.

``GET /network/access``, ``POST /network/verification/submit`` (and the old
``POST /network/access/request``)
    The workspace's status (NONE, REQUESTED, APPROVED, DECLINED) and, since R2 R3,
    ``verification: {state, missing[], reason}``; the creator's profile strength;
    submitting for verification once the checklist is done. Needs
    ``settings.manage`` (a shop) or ``market.manage``.
``POST /network/invite-link``
    A shop's personal link for creators it already works with: a creator who signs
    up through it is tagged as invited by this shop (fast track in the queue).
``POST /network/creators/{handle}/intro/report``
    A shop reports a creator's intro video, and no longer sees it.
``GET /network/creators/{handle}`` and ``GET /network/founding``
    The in-app creator profile for a signed-in shop (rate card details and
    availability are for signed-in shops only), and the "Founding creators" rail
    with the approved count that decides the invite panel.
``GET /network/brands``, ``GET /network/brands/{shop_id}``, ``POST``/``DELETE``
``/network/brands/{shop_id}/follow``
    A creator browses approved shops: cards and a shop profile (active deals and
    campaigns, delivered-rate band from k = 5, pays-on-time badge, rating).
``GET /network/creators/{handle}/reviews``, ``GET /network/brands/{shop_id}/reviews``
    The review summary and the reviews that count, ten a page: what kind of shop or
    creator wrote and in which month, never who.
``GET /network/profile-views``
    How many shops opened the creator's profile in seven days, from five on; else shops
    the creator may like.
``PUT /network/public-stats``
    A creator chooses which channel numbers the public pages show.

Browsing needs no approval; the global ``creator_explore_enabled`` row, when off,
closes it (:func:`app.network.service.browse_open`). Nothing here invites, hires
or messages: those routes keep their own checks (the approval's flag rows).
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import DbSession, Principal, SettingsDep, get_tenant_principal
from app.common.cache import RateLimiter
from app.core.clock import business_date, utc_now
from app.core.errors import ErrorCode, ForbiddenError, NotFoundError, RateLimitedError
from app.creator_profiles.public import lowest_prices
from app.creators.handles import normalize_handle
from app.db.tenancy import allow_cross_tenant
from app.market.deal_models import Party
from app.market.images import image_urls
from app.market.models import MarketPublicCreator
from app.market.visibility import shown_to_shops, test_creator_ids
from app.network.service import (
    INVITE_PANEL_BELOW,
    browse_open,
    invite_token,
    network_view,
    request_access,
    submit_verification,
)
from app.product_events.models import ProductEventName
from app.product_events.service import ProductEventService
from app.reviews.summary import month_of, numbers_of, page, summary, with_numbers
from app.tenants.models import NetworkStatus, Tenant, TenantKind
from app.tenants.roles import Permission

__all__ = ["creator_browse", "router", "seller_browse", "viewer_is_test"]

router = APIRouter(prefix="/network", tags=["network-access"])

#: Requests for access per workspace per hour.
REQUESTS_PER_HOUR = 10
#: In-app creator profiles a shop opens per minute (Explore's own limit is 60).
PROFILES_PER_MINUTE = 60
INTRO_REPORTS_PER_HOUR = 20
#: Shop cards one Brands page returns.
BRANDS_LIMIT = 60


async def viewer_is_test(db: DbSession, principal: Principal) -> bool:
    if principal.tenant_id is None:
        return False
    mine = next((m for m in principal.memberships if m.id == principal.tenant_id), None)
    if mine is not None:
        return mine.is_test
    return bool(await db.scalar(sa.select(Tenant.is_test).where(Tenant.id == principal.tenant_id)))


def _can_view(principal: Principal) -> bool:
    return principal.can(Permission.MARKET_VIEW) or principal.can(Permission.HIRE_MANAGE)


async def shop_member(
    principal: Annotated[Principal, Depends(get_tenant_principal)],
) -> Principal:
    """A shop member who may view the network. Enough for the shop's own page, which stays
    readable while browsing creators is turned off."""
    if principal.tenant_kind not in (None, str(TenantKind.SELLER)):
        raise ForbiddenError(code=ErrorCode.MARKET_WRONG_WORKSPACE)
    if not _can_view(principal):
        raise ForbiddenError("Your role does not allow market.view")
    return principal


async def seller_browse(
    principal: Annotated[Principal, Depends(shop_member)], db: DbSession
) -> Principal:
    """The same, while browsing is open; no approval needed."""
    if not await browse_open(db):
        raise ForbiddenError(code=ErrorCode.HIRE_DISABLED)
    return principal


async def creator_browse(
    principal: Annotated[Principal, Depends(get_tenant_principal)], db: DbSession
) -> Principal:
    if principal.tenant_kind != str(TenantKind.CREATOR):
        raise ForbiddenError(code=ErrorCode.MARKET_WRONG_WORKSPACE)
    if not principal.can(Permission.MARKET_VIEW):
        raise ForbiddenError("Your role does not allow market.view")
    if not await browse_open(db):
        raise ForbiddenError(code=ErrorCode.HIRE_DISABLED)
    return principal


async def network_viewer(
    principal: Annotated[Principal, Depends(get_tenant_principal)], db: DbSession
) -> Principal:
    """Either persona, while browsing is open: reading a list needs no approval, so
    reporting what it showed (``POST /hire/events``) needs none either."""
    if principal.tenant_kind == str(TenantKind.CREATOR):
        return await creator_browse(principal, db)
    return await seller_browse(await shop_member(principal), db)


SellerBrowse = Annotated[Principal, Depends(seller_browse)]
CreatorBrowse = Annotated[Principal, Depends(creator_browse)]
NetworkViewer = Annotated[Principal, Depends(network_viewer)]
Member = Annotated[Principal, Depends(get_tenant_principal)]
Cursor = Annotated[str | None, Query(pattern=r"^[0-9a-f]{24}$")]


async def _tenant(db: DbSession, principal: Principal) -> Tenant:
    tenant = await db.get(Tenant, principal.require_tenant())
    if tenant is None:
        raise NotFoundError("Workspace not found")
    return tenant


# --------------------------------------------------------------- status ---


@router.get("/access", summary="This workspace's network access")
async def access(principal: Member, db: DbSession) -> dict[str, Any]:
    tenant = await _tenant(db, principal)
    view = await network_view(db, tenant)
    strength = view.get("strength")
    if strength:
        # One event per bucket a creator reaches (B5 ``profile_strength{bucket}``).
        await ProductEventService(db).record(
            ProductEventName.PROFILE_STRENGTH,
            tenant_id=tenant.id,
            user_id=principal.user_id,
            props={"bucket": strength["bucket"]},
            dedupe_key=f"bucket:{strength['bucket']}",
        )
    return view


class RequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=300)


@router.post("/access/request", summary="Ask support for network access")
async def ask(
    body: RequestBody, principal: Member, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    if not (principal.can(Permission.SETTINGS_MANAGE) or principal.can(Permission.MARKET_MANAGE)):
        raise ForbiddenError("Only the owner or a manager can ask for access")
    limit = await RateLimiter().hit(
        "network_access", str(principal.tenant_id), limit=REQUESTS_PER_HOUR, window_seconds=3600
    )
    if not limit.allowed:
        raise RateLimitedError(retry_after_seconds=limit.retry_after_seconds)
    tenant = await _tenant(db, principal)
    await request_access(
        db,
        tenant,
        user_id=principal.user_id,
        note=body.note,
        platform_tenant_id=settings.market_platform_tenant_id,
    )
    return await network_view(db, tenant)


@router.post("/verification/submit", summary="Submit this account for verification")
async def submit(principal: Member, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    """R2 R3: the checklist must be done (422 names the missing items); then the
    account is in review. Staff verify or ask for changes in the admin queue.
    ``POST /network/access/request`` stays for old app builds."""
    if not (principal.can(Permission.SETTINGS_MANAGE) or principal.can(Permission.MARKET_MANAGE)):
        raise ForbiddenError("Only the owner or a manager can submit for verification")
    limit = await RateLimiter().hit(
        "network_access", str(principal.tenant_id), limit=REQUESTS_PER_HOUR, window_seconds=3600
    )
    if not limit.allowed:
        raise RateLimitedError(retry_after_seconds=limit.retry_after_seconds)
    tenant = await _tenant(db, principal)
    await submit_verification(
        db, tenant, user_id=principal.user_id, platform_tenant_id=settings.market_platform_tenant_id
    )
    return await network_view(db, tenant)


@router.post("/invite-link", summary="My shop's link for creators I work with")
async def invite_link(
    principal: SellerBrowse, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    shop = principal.require_tenant()
    token = invite_token(settings, shop)
    base = (settings.public_web_url or "https://app.ecomsbd.com").rstrip("/")
    await ProductEventService(db).record(
        ProductEventName.INVITE_LINK_CREATED,
        tenant_id=shop,
        user_id=principal.user_id,
        dedupe_key=f"day:{business_date().isoformat()}",
    )
    return {"token": token, "url": f"{base}/studio?invite={token}"}


# ------------------------------------------------------------- creators ---


async def _card(row: MarketPublicCreator, settings: SettingsDep) -> dict[str, Any]:
    return {
        "handle": row.handle,
        "display_name": row.display_name,
        "avatar_urls": await image_urls(settings, [row.avatar_key] if row.avatar_key else []),
        "niches": list(row.niches or []),
        "level": row.level,
        "rating": row.rating,
        "delivered_band": row.delivered_band,
        "stats": list(row.channel_stats or []),
        "rate_from_paisa": row.rate_from_paisa,
        "prices": lowest_prices((row.rate_card or {}).get("packages") or []),
        "availability": row.availability,
        "badges": list(row.badges or []),
    }


async def _public_rows(
    db: DbSession, principal: Principal
) -> sa.Select[tuple[MarketPublicCreator]]:
    stmt = sa.select(MarketPublicCreator)
    if not await viewer_is_test(db, principal) and (test_ids := await test_creator_ids(db)):
        stmt = stmt.where(MarketPublicCreator.id.not_in(test_ids))
    return stmt


@router.get("/creators/{handle}", summary="A creator's full profile (signed-in shops)")
async def creator_profile(
    handle: str, principal: SellerBrowse, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    from app.api.v1 import market_public
    from app.creator_profiles.public import channel_card

    limited = await RateLimiter().hit(
        "network_profile", str(principal.tenant_id), limit=PROFILES_PER_MINUTE, window_seconds=60
    )
    if not limited.allowed:
        raise RateLimitedError(retry_after_seconds=limited.retry_after_seconds)
    stmt = with_numbers(await _public_rows(db, principal))
    with allow_cross_tenant("network: a public creator row and its review numbers"):
        found = (
            await db.execute(stmt.where(MarketPublicCreator.handle == normalize_handle(handle)))
        ).first()
    if found is None:
        raise NotFoundError("Creator not found")
    row, rating_avg, reviews = found
    answer = await market_public.creator_answer(
        row, db, settings, viewer=principal.require_tenant()
    )
    # ``channel``, null while hiring is off for the creator, is what installed phone apps
    # read. ``profile`` is the same and always there: a shop compares and invites without
    # hiring too (Marketplace V2, D3).
    answer |= {"profile": channel_card(row), "hire_open": answer["channel"] is not None}
    answer["videos"] = list(row.videos or [])
    # From the first review, for signed-in shops; the public page waits for 5.
    answer |= {"rating_avg": rating_avg, "reviews": reviews}
    # Seller final: what their work measured, and what they and this shop did together.
    from app.creator_profiles.proof import proof_view
    from app.market.together import open_job, results

    answer |= proof_view(row.proof, row.hire_record)
    who = await _whose(db, row)
    shop = principal.require_tenant()
    mine = await results(db, shop, [who]) if who is not None else {}
    answer["with_you"] = mine.get(who) if who is not None else None
    answer["job"] = await open_job(db, shop, who) if who is not None else None
    # A test creator's page stays closed to the public site. Only a signed-in test shop gets
    # this far with one, and its screen must not offer a link that opens nothing (QA-11).
    answer["public_page"] = not (
        await viewer_is_test(db, principal) and row.id in await test_creator_ids(db)
    )
    await ProductEventService(db).record(
        ProductEventName.EXPLORE_PROFILE_VIEWED,
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        props={"handle": row.handle},
        dedupe_key=f"{row.handle}:{business_date().isoformat()}"[:64],
    )
    return answer


class IntroReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(max_length=16)


@router.post(
    "/creators/{handle}/intro/report", status_code=204, summary="Report a creator's intro video"
)
async def report_intro(
    handle: str, body: IntroReport, principal: SellerBrowse, db: DbSession
) -> Response:
    from app.creator_profiles import intro

    limited = await RateLimiter().hit(
        "creator_intro_report",
        str(principal.tenant_id),
        limit=INTRO_REPORTS_PER_HOUR,
        window_seconds=3600,
    )
    if not limited.allowed:
        raise RateLimitedError(retry_after_seconds=limited.retry_after_seconds)
    await intro.report(
        db,
        principal.require_tenant(),
        normalize_handle(handle),
        body.reason,
        is_test=await viewer_is_test(db, principal),
    )
    return Response(status_code=204)


async def _reviews_page(
    db: DbSession, principal: Principal, about: Party, tenant_id: uuid.UUID, cursor: str | None
) -> dict[str, Any]:
    """The numbers and ten reviews. A test reader also counts reviews of test workspaces."""
    now, include_test = utc_now(), await viewer_is_test(db, principal)
    items, following = await page(
        db, now, about, tenant_id, cursor=cursor, include_test=include_test
    )
    return {
        "summary": await summary(db, now, about, tenant_id, include_test=include_test),
        "items": items,
        "next_cursor": following,
    }


async def _reviews_limit(principal: Principal) -> None:
    limited = await RateLimiter().hit(
        "network_reviews", str(principal.tenant_id), limit=PROFILES_PER_MINUTE, window_seconds=60
    )
    if not limited.allowed:
        raise RateLimitedError(retry_after_seconds=limited.retry_after_seconds)


async def _whose(db: DbSession, row: MarketPublicCreator) -> uuid.UUID | None:
    from app.creators.models import CreatorProfile

    with allow_cross_tenant("network: whose public creator row this is"):
        found: uuid.UUID | None = await db.scalar(
            sa.select(CreatorProfile.tenant_id).where(CreatorProfile.id == row.id)
        )
    return found


@router.get("/creators/{handle}/reviews", summary="What shops say about a creator")
async def creator_reviews(
    handle: str, principal: SellerBrowse, db: DbSession, cursor: Cursor = None
) -> dict[str, Any]:
    await _reviews_limit(principal)
    stmt = await _public_rows(db, principal)
    row = await db.scalar(stmt.where(MarketPublicCreator.handle == normalize_handle(handle)))
    if row is None:
        raise NotFoundError("Creator not found")
    tenant_id = await _whose(db, row)
    if tenant_id is None:
        raise NotFoundError("Creator not found")
    return await _reviews_page(db, principal, Party.CREATOR, tenant_id, cursor)


@router.get("/founding", summary="Founding creators and the approved count")
async def founding(principal: SellerBrowse, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    stmt = with_numbers((await _public_rows(db, principal)).where(shown_to_shops()))
    with allow_cross_tenant("network: public creator rows and their review numbers"):
        rows = (await db.execute(stmt.order_by(MarketPublicCreator.created_at).limit(200))).all()
    shown = [r for r in rows if r[0].availability]
    return {
        "approved_creators": len(shown),
        "invite_panel": len(shown) < INVITE_PANEL_BELOW,
        "items": [
            {**(await _card(row, settings)), "rating_avg": rating_avg, "reviews": reviews}
            for row, rating_avg, reviews in shown[:8]
        ],
    }


# --------------------------------------------------------------- brands ---


async def _brand_rows(db: DbSession, principal: Principal, shop_id: uuid.UUID | None) -> list[Any]:
    stmt = sa.select(Tenant).where(
        Tenant.kind == str(TenantKind.SELLER),
        Tenant.network_status == str(NetworkStatus.APPROVED),
        Tenant.deleted_at.is_(None),
    )
    if not await viewer_is_test(db, principal):
        stmt = stmt.where(Tenant.is_test.is_(False))
    if shop_id is not None:
        stmt = stmt.where(Tenant.id == shop_id)
    return list((await db.scalars(stmt.order_by(Tenant.created_at).limit(BRANDS_LIMIT))).all())


async def _brand_trust(db: DbSession, rows: list[Tenant]) -> dict[str, dict[str, Any]]:
    """The nightly numbers of a page of shops, in one read."""
    from app.discovery.models import DiscoveryEntityStats

    found = await db.execute(
        sa.select(DiscoveryEntityStats.entity_id, DiscoveryEntityStats.params).where(
            DiscoveryEntityStats.entity_type == "SELLER",
            DiscoveryEntityStats.entity_id.in_([str(row.id) for row in rows]),
        )
    )
    return {key: dict(params or {}) for key, params in found.tuples()}


async def _brand_card(
    db: DbSession, tenant: Tenant, mine: set[uuid.UUID], settings: Any, trust: dict[str, Any]
) -> dict[str, Any]:
    from app.hire_campaigns.models import ACTIVE_STATES, HireCampaign, Visibility
    from app.market.models import ListingStatus, MarketListing, SellerMarketSettings
    from app.reviews.trust import PUBLIC_MIN_REVIEWS

    with allow_cross_tenant("brands: a shop's public face for creators"):
        profile = await db.scalar(
            sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == tenant.id)
        )
        public_name = profile.public_name if profile else None
        deals = await db.scalar(
            sa.select(sa.func.count())
            .select_from(MarketListing)
            .where(
                MarketListing.tenant_id == tenant.id, MarketListing.status == ListingStatus.ACTIVE
            )
        )
        campaigns = await db.scalar(
            sa.select(sa.func.count())
            .select_from(HireCampaign)
            .where(
                HireCampaign.tenant_id == tenant.id,
                HireCampaign.state.in_([str(s) for s in ACTIVE_STATES]),
                HireCampaign.visibility == str(Visibility.PUBLIC),
            )
        )
    numbers = numbers_of(trust)
    return {
        "id": tenant.id,
        "name": public_name or tenant.name,
        "category": tenant.business_category,
        "initial": (public_name or tenant.name or "?")[:1].upper(),
        "active_deals": int(deals or 0),
        "active_campaigns": int(campaigns or 0),
        # The band is written only from k = 5 parcels (WP-M6.1); null below that.
        "delivered_band": trust.get("delivered_rate_band"),
        # Marketplace V2: "On ecomsbd since September 2026"; the month, never the day.
        "since": month_of(tenant.created_at),
        "pays_on_time": "PAYS_ON_TIME" in (trust.get("badges") or []),
        "badges": list(trust.get("badges") or []),
        # The last statements, oldest first: paid in time or late; from five on, no amounts.
        "payment_strip": trust.get("payment_strip"),
        "rating": str(trust.get("rating"))
        if numbers["reviews"] >= PUBLIC_MIN_REVIEWS and trust.get("rating")
        else None,
        **numbers,
        "following": tenant.id in mine,
        # Network-first P5: the shop profile (a70001).
        "about_en": profile.about_en if profile else None,
        "about_bn": profile.about_bn if profile else None,
        "shop_category": profile.shop_category if profile else None,
        "city": profile.city if profile else None,
        "facebook_page": profile.facebook_page if profile else None,
        "website": profile.website if profile else None,
        "logo_url": await _image(settings, profile.logo_key if profile else None),
        "cover_url": await _image(settings, profile.cover_key if profile else None),
    }


async def _image(settings: Any, key: str | None) -> str | None:
    from app.market.images import image_urls

    return next(iter(await image_urls(settings, [key] if key else [])), None)


async def _following(db: DbSession, principal: Principal) -> set[uuid.UUID]:
    from app.creators.models import MarketFollow

    return set(
        (
            await db.scalars(
                sa.select(MarketFollow.followee_tenant_id).where(
                    MarketFollow.tenant_id == principal.require_tenant()
                )
            )
        ).all()
    )


@router.get("/brands", summary="Shops in the network (creators)")
async def brands(principal: CreatorBrowse, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    mine = await _following(db, principal)
    rows = await _brand_rows(db, principal, None)
    trust = await _brand_trust(db, rows)
    return {
        "items": [await _brand_card(db, t, mine, settings, trust.get(str(t.id), {})) for t in rows]
    }


@router.get("/brands/{shop_id}/reviews", summary="What creators say about a shop")
async def brand_reviews(
    shop_id: uuid.UUID, principal: CreatorBrowse, db: DbSession, cursor: Cursor = None
) -> dict[str, Any]:
    await _reviews_limit(principal)
    if not await _brand_rows(db, principal, shop_id):
        raise NotFoundError("Shop not found")
    return await _reviews_page(db, principal, Party.SELLER, shop_id, cursor)


@router.get("/brands/{shop_id}", summary="A shop's profile (creators)")
async def brand(
    shop_id: uuid.UUID, principal: CreatorBrowse, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    rows = await _brand_rows(db, principal, shop_id)
    if not rows:
        raise NotFoundError("Shop not found")
    return await _brand_page(db, rows[0], await _following(db, principal), settings)


@router.get("/my-shop", summary="My shop as creators see it (shops)")
async def my_shop(
    principal: Annotated[Principal, Depends(shop_member)], db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    """The same answer as a creator's, for the caller's own shop only and before it is
    verified too."""
    tenant = await db.get(Tenant, principal.require_tenant())
    if tenant is None:
        raise NotFoundError("Shop not found")
    return await _brand_page(db, tenant, set(), settings)


async def _brand_page(
    db: DbSession, tenant: Tenant, mine: set[uuid.UUID], settings: Any
) -> dict[str, Any]:
    from app.hire_campaigns.models import HireCampaign, HireCampaignState, Visibility
    from app.market.models import ListingStatus, MarketListing, MarketPublicListing

    shop_id = tenant.id
    trust = (await _brand_trust(db, [tenant])).get(str(shop_id), {})
    card = await _brand_card(db, tenant, mine, settings, trust)
    with allow_cross_tenant("brands: a shop's open deals and campaigns"):
        deals = (
            await db.execute(
                sa.select(MarketListing, MarketPublicListing)
                .outerjoin(MarketPublicListing, MarketPublicListing.id == MarketListing.id)
                .where(
                    MarketListing.tenant_id == shop_id, MarketListing.status == ListingStatus.ACTIVE
                )
                .order_by(MarketListing.created_at.desc())
                .limit(12)
            )
        ).all()
        campaigns = (
            await db.scalars(
                sa.select(HireCampaign)
                .where(
                    HireCampaign.tenant_id == shop_id,
                    HireCampaign.state == str(HireCampaignState.OPEN),
                    HireCampaign.visibility == str(Visibility.PUBLIC),
                )
                .order_by(HireCampaign.created_at.desc())
                .limit(12)
            )
        ).all()
    card["deals"] = [
        {
            "id": d.id,
            "slug": d.slug,
            "title_en": d.title_en,
            "title_bn": d.title_bn,
            "category": d.category,
            "image_url": await _image(settings, next(iter(d.images or []), None)),
            "display_price_paisa": d.display_price_paisa,
            # What a creator gets per delivered order; null until the deal is public.
            "per_delivered_paisa": public.per_delivered_paisa if public else None,
            "commission": public.commission_display if public else None,
            "deal_mode": d.deal_mode,
        }
        for d, public in deals
    ]
    card["campaigns"] = [{"id": c.id, "title": c.title, "category": c.category} for c in campaigns]
    return card


#: A creator learns how many shops looked, never which, and only from this many on.
VIEWS_DAYS = 7


@router.get("/profile-views", summary="How many shops opened my profile (creators)")
async def profile_views(
    principal: CreatorBrowse, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    """The last seven Dhaka days, each shop once. Under five shops ``shops`` is null and
    ``suggested`` has shops the creator may like instead."""
    from app.creators.models import CreatorProfile
    from app.market.projections import K_MIN
    from app.product_events.models import ProductEvent
    from app.tenants.models import test_tenant_ids

    me = principal.require_tenant()
    handle = await db.scalar(sa.select(CreatorProfile.handle).where(CreatorProfile.tenant_id == me))
    today = business_date()
    # The event's key names profile and day; its props drop a handle with a dot or a number.
    keys = [f"{handle}:{(today - timedelta(days=n)).isoformat()}"[:64] for n in range(VIEWS_DAYS)]
    stmt = sa.select(sa.func.count(sa.distinct(ProductEvent.tenant_id))).where(
        ProductEvent.name == str(ProductEventName.EXPLORE_PROFILE_VIEWED),
        ProductEvent.occurred_at >= utc_now() - timedelta(days=VIEWS_DAYS + 1),
        ProductEvent.dedupe_key.in_(keys),
    )
    if not await viewer_is_test(db, principal):
        stmt = stmt.where(ProductEvent.tenant_id.not_in(test_tenant_ids()))
    with allow_cross_tenant("profile views: how many shops opened this profile, counted"):
        shops = int(await db.scalar(stmt) or 0) if handle else 0
    if shops >= K_MIN:
        return {"days": VIEWS_DAYS, "shops": shops, "suggested": []}
    from app.api.v1.discovery import suggested_shops

    return {
        "days": VIEWS_DAYS,
        "shops": None,
        "suggested": await suggested_shops(db, settings, me),
    }


@router.post("/brands/{shop_id}/follow", status_code=204, summary="Follow a shop")
async def follow(shop_id: uuid.UUID, principal: CreatorBrowse, db: DbSession) -> Response:
    from app.creators.models import MarketFollow

    if not await _brand_rows(db, principal, shop_id):
        raise NotFoundError("Shop not found")
    if shop_id not in await _following(db, principal):
        db.add(MarketFollow(tenant_id=principal.require_tenant(), followee_tenant_id=shop_id))
        await db.flush()
    return Response(status_code=204)


@router.delete("/brands/{shop_id}/follow", status_code=204, summary="Stop following a shop")
async def unfollow(shop_id: uuid.UUID, principal: CreatorBrowse, db: DbSession) -> Response:
    from app.creators.models import MarketFollow

    await db.execute(
        sa.delete(MarketFollow).where(
            MarketFollow.tenant_id == principal.require_tenant(),
            MarketFollow.followee_tenant_id == shop_id,
        )
    )
    await db.flush()
    return Response(status_code=204)


# --------------------------------------------------------- public stats ---


class PublicStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    followers: bool = True
    median_views: bool = True


@router.put("/public-stats", summary="Which channel numbers public pages show")
async def public_stats(body: PublicStats, principal: Member, db: DbSession) -> dict[str, Any]:
    if principal.tenant_kind != str(TenantKind.CREATOR) or not principal.can(
        Permission.MARKET_MANAGE
    ):
        raise ForbiddenError(code=ErrorCode.MARKET_WRONG_WORKSPACE)
    tenant = await _tenant(db, principal)
    tenant.settings = {**(tenant.settings or {}), "public_stats": body.model_dump()}
    await db.flush()
    return {"public_stats": body.model_dump()}
