"""Deal routes (V5 §7, Phase M2): contracts, applications, invites, deal chat,
tracking links, promo codes, posts and samples.

Three routers, mounted like ``market.py`` (ADR 0006):

* ``creator_router`` (CREATOR): the interim feed, take / apply / sample on a
  deal, invites, terms consent, links, the promo code, posts.
* ``seller_router`` (SELLER, ``market_enabled``): approve / decline, invites,
  sample decisions, a creator's card for inviting.
* ``shared_router`` (both): contracts and their lifecycle, applications,
  invites and sample lists, threads, messages and offers, sponsored posts
  (WP-M6.4). Party rows are read through the ``PartyOwned`` guard: a third
  workspace gets 404.

Views never carry a customer, a payout detail or the other side's private data:
a creator sees the seller's public name; a seller sees the creator's name,
handle, level, niches and audience districts.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import DbSession, Principal, SettingsDep
from app.api.v1.market import CreatorApproved, _public_view, market_access
from app.commissions.estimate import per_delivered_paisa
from app.core.clock import DHAKA, utc_now
from app.core.config import Settings
from app.core.errors import ErrorCode, ForbiddenError
from app.creator_profiles.proof import proof_view
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.market.ai import MarketAi
from app.market.contracts import ContractService, eligibility_problem
from app.market.deal_models import (
    ApplicationState,
    ContractStatus,
    InviteState,
    MarketApplication,
    MarketContract,
    MarketContractPost,
    MarketInvite,
    MarketLinkClick,
    MarketMessage,
    MarketSampleRequest,
    MarketThread,
    MarketTrackingLink,
    MessageKind,
    Party,
    SampleState,
)
from app.market.images import image_urls
from app.market.listing_extras import is_requirement_rule, unmet
from app.market.listings import ListingService
from app.market.masking import NOTICE_BN, NOTICE_EN, masked_note
from app.market.models import (
    MarketListing,
    MarketPublicCreator,
    MarketPublicListing,
    SellerMarketSettings,
)
from app.market.samples import SampleService
from app.market.sponsor_models import MarketSponsorship
from app.market.sponsorships import SponsorshipService
from app.market.terms import TermsV1
from app.market.threads import MAX_ATTACHMENT_BYTES, ThreadService
from app.market.visibility import hidden_listing_ids
from app.orders.models import Order
from app.reviews.summary import NO_NUMBERS, card_numbers
from app.tenants.models import Tenant, TenantKind
from app.tenants.roles import Permission

seller_router = APIRouter(prefix="/market", tags=["market-deals"])
creator_router = APIRouter(prefix="/market", tags=["market-deals"])
shared_router = APIRouter(prefix="/market", tags=["market-deals"])

Viewer = Annotated[Principal, Depends(market_access(Permission.MARKET_VIEW))]
Manager = Annotated[Principal, Depends(market_access(Permission.MARKET_MANAGE))]

FEED_PAGE = 24


def _side(principal: Principal) -> Party:
    return Party.CREATOR if principal.tenant_kind == str(TenantKind.CREATOR) else Party.SELLER


# ----------------------------------------------------------------- names ---


async def _listing_cards(
    db: DbSession, settings: Settings, ids: set[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The few listing fields both parties may see, for any seller's listings."""
    if not ids:
        return {}
    with allow_cross_tenant("market deals: the listings both parties' rows point at"):
        rows = (await db.scalars(sa.select(MarketListing).where(MarketListing.id.in_(ids)))).all()
    return {
        row.id: {
            "id": row.id,
            "slug": row.slug,
            "title_en": row.title_en,
            "title_bn": row.title_bn,
            "display_price_paisa": row.display_price_paisa,
            "status": row.status,
            "deal_mode": row.deal_mode,
            "image_urls": await image_urls(settings, row.images, limit=1),
            "video_seconds": row.video_seconds,
        }
        for row in rows
    }


async def _seller_names(db: DbSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    with allow_cross_tenant("market deals: a seller's public name"):
        public: dict[uuid.UUID, str | None] = dict(
            (
                await db.execute(
                    sa.select(
                        SellerMarketSettings.tenant_id, SellerMarketSettings.public_name
                    ).where(SellerMarketSettings.tenant_id.in_(ids))
                )
            )
            .tuples()
            .all()
        )
        names: dict[uuid.UUID, str] = dict(
            (await db.execute(sa.select(Tenant.id, Tenant.name).where(Tenant.id.in_(ids))))
            .tuples()
            .all()
        )
    return {tenant_id: public.get(tenant_id) or names.get(tenant_id) or "" for tenant_id in ids}


async def _creator_cards(
    db: DbSession, ids: set[uuid.UUID], settings: Settings | None = None
) -> dict[uuid.UUID, dict[str, Any]]:
    """``settings``: also what a shop reads before it says yes (seller final): the photo, the
    biggest channel with its numbers, and the share of orders that arrive."""
    if not ids:
        return {}
    public = MarketPublicCreator
    with allow_cross_tenant("market deals: a creator's public card"):
        found = (
            await db.execute(
                sa.select(CreatorProfile, public.channel_stats, public.proof, public.hire_record)
                .outerjoin(public, public.id == CreatorProfile.id)
                .where(CreatorProfile.tenant_id.in_(ids))
            )
        ).all()
        numbers = await card_numbers(db, Party.CREATOR, ids)
    rows = [row[0] for row in found]
    more: dict[uuid.UUID, dict[str, Any]] = {}
    if settings is not None:
        for row, stats, proof, record in found:
            photo = await image_urls(settings, [row.avatar_key] if row.avatar_key else [])
            lead = max(stats or [{}], key=lambda stat: stat.get("followers") or 0)
            shown = proof_view(proof, record)
            more[row.tenant_id] = {
                "avatar_url": photo[0] if photo else None,
                "platform": lead.get("platform"),
                "followers": lead.get("followers"),
                "median_views": lead.get("median_views"),
                "arrive_bps": shown["arrive_bps"],
                "arrive_of": shown["arrive_of"],
            }
    return {
        row.tenant_id: {
            "name": row.display_name,
            "handle": row.handle,
            "level": row.level,
            "niches": list(row.niches or []),
            "audience_districts": list(row.audience_districts or []),
            **numbers.get(row.tenant_id, NO_NUMBERS),
            **more.get(row.tenant_id, {}),
        }
        for row in rows
    }


async def _counterparts(
    db: DbSession, side: Party, rows: list[Any], settings: Settings | None = None
) -> dict[uuid.UUID, dict[str, Any]]:
    """For each row, the other party's card keyed by its tenant id."""
    if side is Party.CREATOR:
        names = await _seller_names(db, {row.seller_tenant_id for row in rows})
        return {tenant_id: {"name": name} for tenant_id, name in names.items()}
    return await _creator_cards(db, {row.creator_tenant_id for row in rows}, settings)


def _other(side: Party, row: Any) -> uuid.UUID:
    return row.seller_tenant_id if side is Party.CREATOR else row.creator_tenant_id


# ------------------------------------------------------------- contracts ---


async def _click_counts(
    db: DbSession, contract_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, int]]:
    if not contract_ids:
        return {}
    # The links' counters, not the click rows: clicks are pruned after
    # MARKET_RETENTION_CLICK_DAYS and these totals must not shrink (D1).
    rows = (
        await db.execute(
            sa.select(
                MarketTrackingLink.contract_id,
                sa.func.sum(MarketTrackingLink.clicks_total),
                sa.func.sum(MarketTrackingLink.clicks_human),
            )
            .where(MarketTrackingLink.contract_id.in_(contract_ids))
            .group_by(MarketTrackingLink.contract_id)
        )
    ).all()
    return {row[0]: {"total": int(row[1] or 0), "human": int(row[2] or 0)} for row in rows}


async def _brought(
    db: DbSession, contracts: list[MarketContract]
) -> dict[uuid.UUID, tuple[int, int]]:
    """Per contract the orders the creator's link and code brought, and how many arrived."""
    from app.attribution.models import AttributionStatus, MarketOrderAttribution
    from app.market.analytics import DELIVERED

    if not contracts:
        return {}
    order = MarketOrderAttribution
    rows = await db.execute(
        sa.select(
            order.contract_id,
            sa.func.count(),
            sa.func.sum(sa.case((order.last_consignment_status.in_(DELIVERED), 1), else_=0)),
        )
        .where(
            order.creator_tenant_id == contracts[0].creator_tenant_id,
            order.contract_id.in_([c.id for c in contracts]),
            order.status == AttributionStatus.ACTIVE.value,
        )
        .group_by(order.contract_id)
    )
    return {cid: (int(n), int(done or 0)) for cid, n, done in rows.tuples()}


async def _contract_views(
    db: DbSession,
    settings: Settings,
    service: ContractService,
    side: Party,
    contracts: list[MarketContract],
    *,
    detail: bool = False,
) -> list[dict[str, Any]]:
    listings = await _listing_cards(db, settings, {c.listing_id for c in contracts})
    others = await _counterparts(db, side, contracts, settings)
    ids = [c.id for c in contracts]
    clicks = await _click_counts(db, ids)
    all_links = await service.links_of(ids)
    codes = await service.promo_codes_of(ids)
    brought = await _brought(db, contracts) if side is Party.CREATOR else {}
    views = []
    for contract in contracts:
        terms = TermsV1.model_validate(contract.terms_snapshot)
        listing = listings.get(contract.listing_id, {})
        price = int(listing.get("display_price_paisa") or 0)
        links = all_links.get(contract.id, [])
        promo = codes.get(contract.id)
        view: dict[str, Any] = {
            "id": contract.id,
            "listing_id": contract.listing_id,
            "listing": listing,
            "counterpart": others.get(_other(side, contract), {}),
            "source": contract.source,
            "status": contract.status,
            "started_at": contract.started_at,
            "paused_at": contract.paused_at,
            "paused_by": contract.paused_by,
            "pause_reason": contract.pause_reason,
            "ended_at": contract.ended_at,
            "ended_by": contract.ended_by,
            "end_reason": contract.end_reason,
            "version": contract.version,
            "terms_version": contract.terms_version,
            "terms_origin": contract.terms_origin,
            "terms": contract.terms_snapshot,
            "per_delivered_paisa": per_delivered_paisa(terms, price),
            "pending_terms": contract.pending_terms_snapshot,
            "pending_effective_at": contract.pending_effective_at,
            "pending_per_delivered_paisa": (
                per_delivered_paisa(TermsV1.model_validate(contract.pending_terms_snapshot), price)
                if contract.pending_terms_snapshot
                else None
            ),
            "links": [
                {
                    "id": link.id,
                    "code": link.code,
                    "path": f"/go/{link.code}",
                    "channel_tag": link.channel_tag,
                    "active": link.disabled_at is None,
                }
                for link in links
            ],
            "promo_code": (
                {
                    "code": promo.code,
                    "editable": promo.edited_at is None and promo.disabled_at is None,
                    "active": promo.disabled_at is None,
                }
                if promo is not None
                else None
            ),
            "clicks": clicks.get(contract.id, {"total": 0, "human": 0}),
        }
        if side is Party.CREATOR:
            view["orders"], view["delivered"] = brought.get(contract.id, (0, 0))
        if detail:
            view["posts"] = [_post_view(post) for post in await service.posts(contract.id)]
            view["thread_id"] = await db.scalar(
                sa.select(MarketThread.id).where(
                    MarketThread.listing_id == contract.listing_id,
                    MarketThread.creator_tenant_id == contract.creator_tenant_id,
                )
            )
        views.append(view)
    return views


def _post_view(post: MarketContractPost) -> dict[str, Any]:
    return {"id": post.id, "platform": post.platform, "url": post.url, "posted_at": post.posted_at}


def _contracts(db: DbSession, settings: SettingsDep) -> ContractService:
    return ContractService(db, settings)


Contracts = Annotated[ContractService, Depends(_contracts)]


class ReasonPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=200)


@shared_router.get("/contracts", summary="Your contracts (either side)")
async def list_contracts(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
    status: str | None = None,
    listing_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    rows = await service.contracts(status=status, listing_id=listing_id)
    return {"items": await _contract_views(db, settings, service, _side(principal), rows)}


# --------------------------------------------- Listings: the seller's page ---


async def _own_listing(db: DbSession, principal: Principal, listing_id: uuid.UUID) -> MarketListing:
    from app.core.errors import NotFoundError

    row = await db.scalar(
        sa.select(MarketListing).where(
            MarketListing.id == listing_id, MarketListing.tenant_id == principal.require_tenant()
        )
    )
    if row is None:
        raise NotFoundError("Listing not found")
    return row


async def _contract_stats(
    db: DbSession, seller: uuid.UUID, contract_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, int]]:
    """Per contract: orders, delivered and earned (commission on the delivered orders), with
    the Analytics A2 definitions (:mod:`app.market.analytics`)."""
    from app.attribution.models import MarketOrderAttribution
    from app.market import analytics as an

    stats = {cid: {"orders": 0, "delivered": 0, "earned_paisa": 0} for cid in contract_ids}
    if not contract_ids:
        return stats
    for (cid,), t in await an.aggregate(
        db,
        seller,
        an.ALL_TIME,
        utc_now() + timedelta(days=1),
        [MarketOrderAttribution.contract_id],
        contract_ids=contract_ids,
    ):
        stats[cid] = {
            "orders": t.orders,
            "delivered": t.delivered,
            "earned_paisa": t.commission_paisa,
        }
    return stats


@seller_router.get("/listings/{listing_id}/creators", summary="Each creator on one of your deals")
async def listing_creators(
    listing_id: uuid.UUID,
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    """Listings B4: per contract the creator card, code, links, clicks, orders,
    delivered, earned and status, in one call."""
    listing = await _own_listing(db, principal, listing_id)
    contracts = await service.contracts(listing_id=listing.id)
    views = await _contract_views(db, settings, service, Party.SELLER, contracts)
    stats = await _contract_stats(db, listing.tenant_id, [c.id for c in contracts])
    for view in views:
        view["stats"] = stats.get(view["id"], {"orders": 0, "delivered": 0, "earned_paisa": 0})
    return {"items": views}


@seller_router.get("/listings/{listing_id}/performance", summary="Weekly orders and order times")
async def listing_performance(
    listing_id: uuid.UUID,
    principal: Viewer,
    db: DbSession,
    weeks: int = Query(default=4, ge=1, le=26),
) -> dict[str, Any]:
    """Listings B5: totals, orders and delivered by week (Dhaka weeks from Monday, by the
    order's date, Analytics A2) and the hours of the day real orders came in."""
    from app.attribution.models import MarketOrderAttribution
    from app.market import analytics as an

    listing = await _own_listing(db, principal, listing_id)
    now = utc_now()
    today = now.astimezone(DHAKA).date()
    first_monday = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
    series = {
        (first_monday + timedelta(weeks=i)).isoformat(): {"orders": 0, "delivered": 0}
        for i in range(weeks)
    }
    dialect = an.dialect_of(db)
    since = an.window(1, now).start - timedelta(days=(today - first_monday).days)
    day = an.dhaka_day(MarketOrderAttribution.order_created_at, dialect)
    for (number,), t in await an.aggregate(
        db, listing.tenant_id, since, now + timedelta(days=1), [day], listing_id=listing.id
    ):
        d = an.day_from_number(int(number))
        key = (d - timedelta(days=d.weekday())).isoformat()
        if key in series:
            series[key]["orders"] += t.orders
            series[key]["delivered"] += t.delivered
    hours = [0] * 24
    counted = 0
    hour = an.dhaka_hour(MarketOrderAttribution.order_created_at, dialect)
    for (h,), t in await an.aggregate(
        db, listing.tenant_id, an.ALL_TIME, now + timedelta(days=1), [hour], listing_id=listing.id
    ):
        hours[int(h)] += t.orders
        counted += t.orders
    contract_ids = list(
        (
            await db.scalars(
                sa.select(MarketContract.id).where(MarketContract.listing_id == listing.id)
            )
        ).all()
    )
    stats = await _contract_stats(db, listing.tenant_id, contract_ids)
    clicks_30d = 0
    if contract_ids:
        clicks_30d = int(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketLinkClick)
                .join(MarketTrackingLink, MarketTrackingLink.id == MarketLinkClick.link_id)
                .where(
                    MarketTrackingLink.contract_id.in_(contract_ids),
                    MarketLinkClick.is_bot.is_(False),
                    MarketLinkClick.clicked_at >= now - timedelta(days=30),
                )
            )
            or 0
        )
    return {
        "listing_id": listing.id,
        "totals": {
            "clicks_30d": clicks_30d,
            "orders": sum(s["orders"] for s in stats.values()),
            "delivered": sum(s["delivered"] for s in stats.values()),
            "earned_paisa": sum(s["earned_paisa"] for s in stats.values()),
        },
        "weeks": [{"week_start": k, **v} for k, v in series.items()],
        "order_hours": hours,
        "orders_counted": counted,
    }


@shared_router.get("/contracts/{contract_id}", summary="One contract")
async def get_contract(
    contract_id: uuid.UUID,
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    contract = await service.get(contract_id)
    return (
        await _contract_views(db, settings, service, _side(principal), [contract], detail=True)
    )[0]


@shared_router.get(
    "/contracts/{contract_id}/media", summary="The deal's photos and video, to save and post"
)
async def contract_media(
    contract_id: uuid.UUID,
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    """Asked for when somebody wants the files: a list of contracts signs no such links."""
    from app.market.images import download_urls

    contract = await service.get(contract_id)
    with allow_cross_tenant("market deals: the files of the deal both parties share"):
        row = (
            await db.execute(
                sa.select(MarketListing.slug, MarketListing.images, MarketListing.video_key).where(
                    MarketListing.id == contract.listing_id
                )
            )
        ).one()
    return {
        "photos": await download_urls(settings, list(row.images or []), name=row.slug),
        "video": next(
            iter(
                await download_urls(
                    settings, [row.video_key] if row.video_key else [], name=f"{row.slug}-video"
                )
            ),
            None,
        ),
    }


async def _one(
    db: DbSession,
    settings: Settings,
    service: ContractService,
    principal: Principal,
    contract: MarketContract,
) -> dict[str, Any]:
    return (
        await _contract_views(db, settings, service, _side(principal), [contract], detail=True)
    )[0]


@shared_router.post("/contracts/{contract_id}/pause", summary="Pause a contract (with a reason)")
async def pause_contract(
    contract_id: uuid.UUID,
    payload: ReasonPayload,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    contract = await service.pause(contract_id, side=_side(principal), reason=payload.reason)
    return await _one(db, settings, service, principal, contract)


@shared_router.post("/contracts/{contract_id}/resume", summary="Resume a paused contract")
async def resume_contract(
    contract_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    contract = await service.resume(contract_id, side=_side(principal))
    return await _one(db, settings, service, principal, contract)


@shared_router.post("/contracts/{contract_id}/end", summary="End a contract (with a reason)")
async def end_contract(
    contract_id: uuid.UUID,
    payload: ReasonPayload,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    contract = await service.end(contract_id, side=_side(principal), reason=payload.reason)
    return await _one(db, settings, service, principal, contract)


# ---------------------------------------------- applications and invites ---


async def _requirement_matches(
    db: DbSession, service: ContractService, rows: list[MarketApplication]
) -> dict[uuid.UUID, dict[str, Any]]:
    """Listings B3: for the seller, whether each applicant meets the deal's requirements."""
    listing_ids = {row.listing_id for row in rows}
    if not listing_ids:
        return {}
    listings = {
        row.id: row
        for row in (
            await db.scalars(sa.select(MarketListing).where(MarketListing.id.in_(listing_ids)))
        ).all()
    }
    wanted = {
        row.creator_tenant_id
        for row in rows
        if row.listing_id in listings and is_requirement_rule(listings[row.listing_id].auto_approve)
    }
    if not wanted:
        return {}
    with allow_cross_tenant("market deals: an applicant's profile against the deal's needs"):
        profiles = {
            p.tenant_id: p
            for p in (
                await db.scalars(
                    sa.select(CreatorProfile).where(CreatorProfile.tenant_id.in_(wanted))
                )
            ).all()
        }
    matches: dict[uuid.UUID, dict[str, Any]] = {}
    for row in rows:
        listing = listings.get(row.listing_id)
        if listing is None or row.creator_tenant_id not in wanted:
            continue
        checks = await service.requirement_checks(listing, profiles.get(row.creator_tenant_id))
        missing = unmet(checks)
        matches[row.id] = {"ok": not missing, "unmet": missing, "checks": checks}
    return matches


async def _application_views(
    db: DbSession,
    settings: Settings,
    side: Party,
    rows: list[MarketApplication],
    service: ContractService | None = None,
) -> list[dict[str, Any]]:
    listings = await _listing_cards(db, settings, {row.listing_id for row in rows})
    others = await _counterparts(db, side, rows, settings)
    matches = (
        await _requirement_matches(db, service, rows)
        if side is Party.SELLER and service is not None
        else {}
    )
    pays: dict[uuid.UUID, int] = {}
    if side is Party.SELLER and rows:
        mine = (
            await db.scalars(
                sa.select(MarketListing).where(
                    MarketListing.id.in_({row.listing_id for row in rows})
                )
            )
        ).all()
        terms = await ListingService(db, settings).terms_of(mine)
        pays = {
            listing.id: per_delivered_paisa(terms[listing.id], listing.display_price_paisa)
            for listing in mine
            if listing.id in terms
        }
    return [
        {
            "id": row.id,
            "listing": listings.get(row.listing_id, {}),
            "counterpart": others.get(_other(side, row), {}),
            "requirements": matches.get(row.id),
            "per_delivered_paisa": pays.get(row.listing_id),
            "note": masked_note(row.note, 500),
            "state": row.state,
            "rule": row.rule,
            "decided_at": row.decided_at,
            "decline_reason": masked_note(row.decline_reason, 200),
            "contract_id": row.contract_id,
            "created_at": row.created_at,
        }
        for row in rows
    ]


async def _invite_views(
    db: DbSession, settings: Settings, side: Party, rows: list[MarketInvite]
) -> list[dict[str, Any]]:
    """``terms``: the invite's own, else what accepting it gives now (the deal's terms)."""
    listings = await _listing_cards(db, settings, {row.listing_id for row in rows})
    others = await _counterparts(db, side, rows, settings)
    waiting = [r for r in rows if r.state == InviteState.PENDING]
    own_terms = {r.listing_id for r in waiting if not r.terms}
    current: dict[uuid.UUID, TermsV1] = {}
    full: set[uuid.UUID] = set()
    if waiting:
        with allow_cross_tenant("market invites: the terms and places an open invite offers"):
            deals = (
                await db.scalars(
                    sa.select(MarketListing).where(
                        MarketListing.id.in_({r.listing_id for r in waiting})
                    )
                )
            ).all()
            current = await ListingService(db, settings).terms_of(
                [d for d in deals if d.id in own_terms]
            )
        full = await ContractService(db, settings).full_listings(deals)
    views = []
    for row in rows:
        listing = listings.get(row.listing_id, {})
        terms = TermsV1.model_validate(row.terms) if row.terms else None
        if terms is None and row.state == InviteState.PENDING:
            terms = current.get(row.listing_id)
        views.append(
            {
                "id": row.id,
                "listing": listing,
                "counterpart": others.get(_other(side, row), {}),
                "terms": terms.dump() if terms else None,
                "per_delivered_paisa": (
                    per_delivered_paisa(terms, int(listing.get("display_price_paisa") or 0))
                    if terms
                    else None
                ),
                "note": masked_note(row.note, 500),
                "state": row.state,
                # A4: no place left now; it may open again while the invite waits.
                "deal_full": row.listing_id in full,
                "expires_at": row.expires_at,
                "contract_id": row.contract_id,
                "created_at": row.created_at,
            }
        )
    return views


@shared_router.get("/applications", summary="Applications (received, or yours)")
async def list_applications(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
    state: str | None = None,
) -> dict[str, Any]:
    rows = await service.applications(state=state)
    return {"items": await _application_views(db, settings, _side(principal), rows, service)}


@shared_router.get("/invites", summary="Invites (sent, or received)")
async def list_invites(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
    state: str | None = None,
) -> dict[str, Any]:
    rows = await service.invites(state=state)
    return {"items": await _invite_views(db, settings, _side(principal), rows)}


@seller_router.post("/applications/{application_id}/approve", summary="Approve an application")
async def approve_application(
    application_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    application, contract = await service.approve(
        principal.require_tenant(), application_id, user_id=principal.user_id
    )
    return {
        "application": (await _application_views(db, settings, Party.SELLER, [application]))[0],
        "contract_id": contract.id,
    }


@seller_router.post("/applications/{application_id}/decline", summary="Decline an application")
async def decline_application(
    application_id: uuid.UUID,
    payload: ReasonPayload,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    row = await service.decline(
        principal.require_tenant(), application_id, user_id=principal.user_id, reason=payload.reason
    )
    return (await _application_views(db, settings, Party.SELLER, [row]))[0]


class InvitePayload(BaseModel):
    listing_id: uuid.UUID
    handle: str = Field(min_length=3, max_length=30)
    #: A private commission; as in an offer, only that is taken from it.
    terms: dict[str, Any] | None = None
    note: str | None = Field(default=None, max_length=500)


class BulkInvitePayload(BaseModel):
    listing_id: uuid.UUID
    handles: list[str] = Field(min_length=1, max_length=10)
    terms: dict[str, Any] | None = None
    note: str | None = Field(default=None, max_length=500)


@seller_router.post("/invites", status_code=201, summary="Invite a creator to a deal")
async def create_invite(
    payload: InvitePayload,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    row = await service.invite(
        principal.require_tenant(),
        payload.listing_id,
        handle=payload.handle,
        terms_raw=payload.terms,
        note=payload.note,
        user_id=principal.user_id,
    )
    return (await _invite_views(db, settings, Party.SELLER, [row]))[0]


@seller_router.post("/invites/bulk", summary="Invite up to 10 creators at once")
async def bulk_invite(
    payload: BulkInvitePayload, principal: Manager, db: DbSession, service: Contracts
) -> dict[str, Any]:
    from app.core.errors import AppError

    results: list[dict[str, Any]] = []
    for handle in dict.fromkeys(h.strip().lower() for h in payload.handles):
        try:
            async with db.begin_nested():
                row = await service.invite(
                    principal.require_tenant(),
                    payload.listing_id,
                    handle=handle,
                    terms_raw=payload.terms,
                    note=payload.note,
                    user_id=principal.user_id,
                )
            results.append({"handle": handle, "ok": True, "invite_id": row.id})
        except AppError as error:
            results.append(
                {"handle": handle, "ok": False, "code": error.code, "details": error.details}
            )
    return {"items": results}


@seller_router.post("/invites/{invite_id}/withdraw", summary="Withdraw an invite")
async def withdraw_invite(
    invite_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    row = await service.withdraw_invite(principal.require_tenant(), invite_id)
    return (await _invite_views(db, settings, Party.SELLER, [row]))[0]


@seller_router.get("/creators/{handle}", summary="A creator's card (for inviting)")
async def creator_card(handle: str, principal: Viewer, service: Contracts) -> dict[str, Any]:
    profile = await service.creator_by_handle(handle)
    return {
        "handle": profile.handle,
        "name": profile.display_name,
        "level": profile.level,
        "niches": list(profile.niches or []),
        "audience_districts": list(profile.audience_districts or []),
    }


# --------------------------------------------------------- creator side ---


@creator_router.get("/deals", summary="Live deals, newest first (interim feed until M5)")
async def feed(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    category: str | None = Query(default=None, max_length=60),
    offset: int = Query(default=0, ge=0, le=960),
) -> dict[str, Any]:
    stmt = sa.select(MarketPublicListing)
    if hidden := await hidden_listing_ids(db, principal.tenant_id):
        stmt = stmt.where(MarketPublicListing.id.not_in(hidden))
    if category:
        stmt = stmt.where(MarketPublicListing.category == category)
    rows = (
        await db.scalars(
            stmt.order_by(
                MarketPublicListing.published_at.desc().nulls_last(), MarketPublicListing.id
            )
            .offset(offset)
            .limit(FEED_PAGE + 1)
        )
    ).all()
    mine: dict[uuid.UUID, str] = dict(
        (
            await db.execute(
                sa.select(MarketContract.listing_id, MarketContract.status).where(
                    MarketContract.listing_id.in_([row.id for row in rows]),
                    MarketContract.status.in_((ContractStatus.ACTIVE, ContractStatus.PAUSED)),
                )
            )
        )
        .tuples()
        .all()
    )
    items = []
    for row in rows[:FEED_PAGE]:
        items.append(
            {**(await _public_view(row, settings)), "my_contract_status": mine.get(row.id)}
        )
    return {"items": items, "next_offset": offset + FEED_PAGE if len(rows) > FEED_PAGE else None}


@creator_router.get("/deals/{slug}", summary="One live deal by its slug (the public site's links)")
async def deal_by_slug(
    slug: str, principal: Viewer, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    from app.core.errors import NotFoundError

    row = await db.scalar(sa.select(MarketPublicListing).where(MarketPublicListing.slug == slug))
    if row is None or row.id in await hidden_listing_ids(db, principal.tenant_id):
        raise NotFoundError("Deal not found")
    with allow_cross_tenant("market deals: whose deal this is"):
        seller = await db.scalar(
            sa.select(MarketListing.tenant_id).where(MarketListing.id == row.id)
        )
    numbers = await card_numbers(db, Party.SELLER, [seller])
    # From the first review, for signed-in creators; the public page waits for 5.
    return {
        **(await _public_view(row, settings, detail=True)),
        "seller_rating": next((n for n in numbers.values() if n["reviews"]), None),
    }


@creator_router.get("/listings/{listing_id}/me", summary="Where you stand on a deal")
async def my_standing(
    listing_id: uuid.UUID,
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    listing = await service.listing(listing_id)
    terms = await service.listing_terms(listing)
    profile = await service.profile(tenant_id)
    contract = await db.scalar(
        sa.select(MarketContract)
        .where(MarketContract.listing_id == listing.id)
        .order_by(MarketContract.started_at.desc())
        .limit(1)
    )
    application = await db.scalar(
        sa.select(MarketApplication)
        .where(MarketApplication.listing_id == listing.id)
        .order_by(MarketApplication.created_at.desc())
        .limit(1)
    )
    invite = await db.scalar(
        sa.select(MarketInvite)
        .where(MarketInvite.listing_id == listing.id, MarketInvite.state == InviteState.PENDING)
        .order_by(MarketInvite.created_at.desc())
        .limit(1)
    )
    sample = await db.scalar(
        sa.select(MarketSampleRequest)
        .where(MarketSampleRequest.listing_id == listing.id)
        .order_by(MarketSampleRequest.created_at.desc())
        .limit(1)
    )
    return {
        "listing_id": listing.id,
        "deal_mode": listing.deal_mode,
        "listing_status": listing.status,
        "samples_allowed": bool(terms and terms.samples_allowed),
        "terms": terms.dump() if terms else None,
        "eligibility_problem": eligibility_problem(terms, profile) if terms and profile else None,
        # Listings (L9): the brief, where buyers order, and "You qualify ✓ / ✗" (B3).
        "brief": listing.brief,
        "destination": listing.destination,
        "destination_url": listing.destination_url,
        "requirements": dict(listing.auto_approve or {})
        if is_requirement_rule(listing.auto_approve)
        else {},
        "qualify": await service.requirement_checks(listing, profile),
        "hold_days": (
            terms.hold_days_override
            if terms is not None and terms.hold_days_override is not None
            else settings.market_hold_default_days
        ),
        "notice_days": settings.market_terms_notice_days,
        "ready": bool(profile and profile.onboarding_completed_at),
        "contract": (
            (await _contract_views(db, settings, service, Party.CREATOR, [contract]))[0]
            if contract is not None
            else None
        ),
        "application": (
            {"id": application.id, "state": application.state} if application is not None else None
        ),
        "invite": (
            {
                "id": invite.id,
                "terms": invite.terms,
                "note": masked_note(invite.note, 500),
                "deal_full": bool(await service.full_listings([listing])),
                "expires_at": invite.expires_at,
            }
            if invite is not None
            else None
        ),
        "sample_request": {"id": sample.id, "state": sample.state} if sample is not None else None,
    }


class FeedPosition(BaseModel):
    """Where the creator found the deal (discovery counters and training samples)."""

    surface: str | None = Field(default=None, max_length=16)
    request_id: str | None = Field(default=None, max_length=40)
    position: int | None = Field(default=None, ge=1, le=500)


async def _discovery_action(
    db: DbSession,
    principal: Principal,
    action: str,
    listing_id: uuid.UUID,
    seller_id: uuid.UUID | None,
    where: FeedPosition | None,
) -> None:
    from app.discovery.actions import record_action

    await record_action(
        db,
        action,
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        listing_id=listing_id,
        seller_id=seller_id,
        surface=where.surface if where else None,
        request_id=where.request_id if where else None,
        position=where.position if where else None,
    )


@creator_router.post(
    "/listings/{listing_id}/take",
    status_code=201,
    summary="Take an OPEN deal",
    dependencies=[CreatorApproved],
)
async def take(
    listing_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
    where: FeedPosition | None = None,
) -> dict[str, Any]:
    contract = await service.take(principal.require_tenant(), listing_id)
    await _discovery_action(db, principal, "take", listing_id, contract.seller_tenant_id, where)
    return await _one(db, settings, service, principal, contract)


class ApplyPayload(FeedPosition):
    note: str | None = Field(default=None, max_length=500)


@creator_router.post(
    "/listings/{listing_id}/apply",
    status_code=201,
    summary="Apply to an APPROVAL deal",
    dependencies=[CreatorApproved],
)
async def apply(
    listing_id: uuid.UUID,
    payload: ApplyPayload,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    application, contract = await service.apply(
        principal.require_tenant(), listing_id, note=payload.note
    )
    await _discovery_action(
        db, principal, "apply", listing_id, application.seller_tenant_id, payload
    )
    return {
        "application": (await _application_views(db, settings, Party.CREATOR, [application]))[0],
        "contract": (await _one(db, settings, service, principal, contract)) if contract else None,
    }


@creator_router.post("/applications/{application_id}/withdraw", summary="Withdraw your application")
async def withdraw_application(
    application_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    row = await service.withdraw_application(principal.require_tenant(), application_id)
    return (await _application_views(db, settings, Party.CREATOR, [row]))[0]


@creator_router.post(
    "/invites/{invite_id}/accept",
    summary="Accept an invite (starts the contract)",
    dependencies=[CreatorApproved],
)
async def accept_invite(
    invite_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    contract = await service.accept_invite(principal.require_tenant(), invite_id)
    return await _one(db, settings, service, principal, contract)


@creator_router.post("/invites/{invite_id}/decline", summary="Decline an invite")
async def decline_invite(
    invite_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    row = await service.decline_invite(principal.require_tenant(), invite_id)
    return (await _invite_views(db, settings, Party.CREATOR, [row]))[0]


@creator_router.post(
    "/contracts/{contract_id}/accept-terms", summary="Accept a pending terms change now"
)
async def accept_terms(
    contract_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    contract = await service.accept_pending_terms(contract_id)
    return await _one(db, settings, service, principal, contract)


class LinkPayload(BaseModel):
    channel_tag: str | None = Field(default=None, max_length=24)


@creator_router.post(
    "/contracts/{contract_id}/links", status_code=201, summary="Another tracking link"
)
async def add_link(
    contract_id: uuid.UUID,
    payload: LinkPayload,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    await service.add_link(contract_id, channel_tag=payload.channel_tag)
    return await _one(db, settings, service, principal, await service.get(contract_id))


class PromoPayload(BaseModel):
    code: str = Field(min_length=4, max_length=20)


@creator_router.patch(
    "/contracts/{contract_id}/promo-code", summary="Change your promo code (once)"
)
async def edit_promo(
    contract_id: uuid.UUID,
    payload: PromoPayload,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    service: Contracts,
) -> dict[str, Any]:
    await service.edit_promo_code(contract_id, payload.code)
    return await _one(db, settings, service, principal, await service.get(contract_id))


class PostPayload(BaseModel):
    platform: str = Field(max_length=24)
    url: str = Field(max_length=300)


@creator_router.post(
    "/contracts/{contract_id}/posts", status_code=201, summary="Add a post (proof of promotion)"
)
async def add_post(
    contract_id: uuid.UUID, payload: PostPayload, principal: Manager, service: Contracts
) -> dict[str, Any]:
    return _post_view(
        await service.add_post(contract_id, platform=payload.platform, url=payload.url)
    )


@creator_router.delete("/posts/{post_id}", status_code=204, summary="Remove a post")
async def remove_post(post_id: uuid.UUID, principal: Manager, service: Contracts) -> None:
    await service.remove_post(post_id)


# ----------------------------------------------------------------- samples ---


async def _sample_views(
    db: DbSession, settings: Settings, side: Party, rows: list[MarketSampleRequest]
) -> list[dict[str, Any]]:
    listings = await _listing_cards(db, settings, {row.listing_id for row in rows})
    others = await _counterparts(db, side, rows, settings)
    numbers: dict[uuid.UUID, str] = {}
    order_ids = [row.order_id for row in rows if row.order_id is not None]
    if side is Party.SELLER and order_ids:
        numbers = dict(
            (
                await db.execute(
                    sa.select(Order.id, Order.order_number).where(Order.id.in_(order_ids))
                )
            )
            .tuples()
            .all()
        )
    return [
        {
            "id": row.id,
            "listing": listings.get(row.listing_id, {}),
            "counterpart": others.get(_other(side, row), {}),
            "state": row.state,
            "district": row.district,
            "note": masked_note(row.note, 300),
            "order_id": row.order_id if side is Party.SELLER else None,
            "order_number": numbers.get(row.order_id) if row.order_id else None,
            "decided_at": row.decided_at,
            "decline_reason": masked_note(row.decline_reason, 200),
            "created_at": row.created_at,
        }
        for row in rows
    ]


def _samples(db: DbSession, settings: SettingsDep) -> SampleService:
    return SampleService(db, settings)


Samples = Annotated[SampleService, Depends(_samples)]


class SamplePayload(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=10, max_length=20)
    address: str = Field(min_length=8, max_length=300)
    district: str = Field(max_length=40)
    consent: bool
    note: str | None = Field(default=None, max_length=300)


@shared_router.get("/sample-requests", summary="Sample requests (received, or yours)")
async def list_samples(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    samples: Samples,
    state: str | None = None,
) -> dict[str, Any]:
    rows = await samples.requests(state=state)
    return {"items": await _sample_views(db, settings, _side(principal), rows)}


@creator_router.post(
    "/listings/{listing_id}/sample-requests", status_code=201, summary="Ask for a free sample"
)
async def request_sample(
    listing_id: uuid.UUID,
    payload: SamplePayload,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    samples: Samples,
) -> dict[str, Any]:
    row = await samples.request(
        principal.require_tenant(),
        listing_id,
        name=payload.name,
        phone=payload.phone,
        address=payload.address,
        district=payload.district,
        consent=payload.consent,
        note=payload.note,
    )
    return (await _sample_views(db, settings, Party.CREATOR, [row]))[0]


@creator_router.post("/sample-requests/{request_id}/withdraw", summary="Withdraw a sample request")
async def withdraw_sample(
    request_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    samples: Samples,
) -> dict[str, Any]:
    row = await samples.withdraw(principal.require_tenant(), request_id)
    return (await _sample_views(db, settings, Party.CREATOR, [row]))[0]


@seller_router.post(
    "/sample-requests/{request_id}/approve", summary="Send the sample (a SEEDING order)"
)
async def approve_sample(
    request_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    samples: Samples,
) -> dict[str, Any]:
    row, _order = await samples.approve(
        principal.require_tenant(), request_id, user_id=principal.user_id
    )
    return (await _sample_views(db, settings, Party.SELLER, [row]))[0]


@seller_router.post("/sample-requests/{request_id}/decline", summary="Decline a sample request")
async def decline_sample(
    request_id: uuid.UUID,
    payload: ReasonPayload,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    samples: Samples,
) -> dict[str, Any]:
    row = await samples.decline(
        principal.require_tenant(), request_id, user_id=principal.user_id, reason=payload.reason
    )
    return (await _sample_views(db, settings, Party.SELLER, [row]))[0]


# ---------------------------------------------------------------- threads ---


def _threads(db: DbSession, settings: SettingsDep) -> ThreadService:
    return ThreadService(db, settings)


Threads = Annotated[ThreadService, Depends(_threads)]


def _sponsorship_view(row: MarketSponsorship, tenant_id: uuid.UUID) -> dict[str, Any]:
    """Both sides see the same numbers: the seller pays fee + platform fee, the
    creator receives the fee less TDS."""
    seller = tenant_id == row.seller_tenant_id
    return {
        "id": row.id,
        "state": row.state,
        "end_reason": row.end_reason,
        "side": Party.SELLER if seller else Party.CREATOR,
        "listing_id": row.listing_id,
        "thread_id": row.thread_id,
        "message_id": row.message_id,
        "contract_id": row.contract_id,
        "fee_paisa": row.fee_paisa,
        "platform_fee_paisa": row.platform_fee_paisa if seller else None,
        # Already taken off the platform fee.
        "fee_discount_paisa": row.fee_discount_paisa if seller else None,
        "promotion_id": row.promotion_id if seller else None,
        "seller_cost_paisa": row.fee_paisa + row.platform_fee_paisa if seller else None,
        "tds_paisa": row.tds_paisa,
        "creator_net_paisa": row.fee_paisa - row.tds_paisa,
        "reserved_paisa": row.reserved_paisa,
        "released_paisa": row.released_paisa,
        "refunded_paisa": row.refunded_paisa if seller else None,
        "terms": row.terms,
        "brief": row.brief,
        "brief_masked": row.brief_masked,
        "post_due_days": row.post_due_days,
        "offer_expires_at": row.offer_expires_at,
        "accepted_at": row.accepted_at,
        "post_due_at": row.post_due_at,
        "post": (
            {"id": row.post_id, "url": row.post_url, "platform": row.post_platform}
            if row.post_url
            else None
        ),
        "submitted_at": row.submitted_at,
        "review_due_at": row.review_due_at,
        "change_requests": row.change_requests,
        "change_note": row.change_note,
        "dispute_id": row.dispute_id,
        "ended_at": row.ended_at,
        "version": row.version,
    }


def _message_view(
    message: MarketMessage,
    tenant_id: uuid.UUID,
    urls: list[str],
    sponsorship: MarketSponsorship | None = None,
) -> dict[str, Any]:
    if message.kind == MessageKind.SYSTEM:
        sender = Party.SYSTEM
    elif message.sender_tenant_id == message.seller_tenant_id:
        sender = Party.SELLER
    else:
        sender = Party.CREATOR
    return {
        "id": message.id,
        "kind": message.kind,
        "body": message.body,
        "body_masked": message.body_masked,
        "from": sender,
        "mine": message.sender_tenant_id == tenant_id,
        "offer_terms": message.offer_terms,
        "offer_state": message.offer_state,
        "offer_reply_to": message.offer_reply_to,
        "attachment_urls": urls,
        "sponsorship": (
            _sponsorship_view(sponsorship, tenant_id) if sponsorship is not None else None
        ),
        "created_at": message.created_at,
    }


async def _thread_views(
    db: DbSession, settings: Settings, side: Party, threads: ThreadService, rows: list[MarketThread]
) -> list[dict[str, Any]]:
    from app.hires.threads import subjects

    listings = await _listing_cards(db, settings, {r.listing_id for r in rows if r.listing_id})
    titles = await subjects(db, [r for r in rows if r.listing_id is None])
    others = await _counterparts(db, side, rows, settings)
    last = await threads.last_messages([row.id for row in rows])
    views = []
    for row in rows:
        message = last.get(row.id)
        views.append(
            {
                "id": row.id,
                "listing": listings.get(row.listing_id, {}) if row.listing_id else {},
                # V6: what a hire's chat is about, without a deal.
                "subject": titles.get(row.id),
                "hire_id": row.hire_id,
                "campaign_id": row.campaign_id,
                "counterpart": others.get(_other(side, row), {}),
                "contract_id": row.contract_id,
                "last_message_at": row.last_message_at,
                "unread": row.seller_unread if side is Party.SELLER else row.creator_unread,
                "last_message": (
                    {"kind": message.kind, "body": message.body, "created_at": message.created_at}
                    if message is not None
                    else None
                ),
            }
        )
    return views


@shared_router.get("/threads", summary="Deal chats")
async def list_threads(
    principal: Viewer, db: DbSession, settings: SettingsDep, threads: Threads
) -> dict[str, Any]:
    rows = await threads.threads()
    return {"items": await _thread_views(db, settings, _side(principal), threads, rows)}


class OpenThreadPayload(BaseModel):
    listing_id: uuid.UUID
    creator_handle: str | None = Field(default=None, max_length=30)
    creator_tenant_id: uuid.UUID | None = None


@shared_router.post(
    "/threads", summary="Open (or find) the chat about a deal", dependencies=[CreatorApproved]
)
async def open_thread(
    payload: OpenThreadPayload,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    threads: Threads,
) -> dict[str, Any]:
    row = await threads.open(
        principal.require_tenant(),
        listing_id=payload.listing_id,
        creator_tenant_id=payload.creator_tenant_id,
        creator_handle=payload.creator_handle,
    )
    return (await _thread_views(db, settings, _side(principal), threads, [row]))[0]


async def _messages_view(
    db: DbSession,
    settings: Settings,
    principal: Principal,
    threads: ThreadService,
    thread_id: uuid.UUID,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    thread, rows = await threads.messages(thread_id, tenant_id)
    masking = not await threads.unmasked(thread)
    sponsors = SponsorshipService(db, settings)
    linked = await sponsors.for_messages(
        [row.id for row in rows if row.kind == MessageKind.SPONSORED]
    )
    return {
        "thread": (await _thread_views(db, settings, _side(principal), threads, [thread]))[0],
        "masking": masking,
        # WP-M6.3: clients offer "Suggest replies" only when this is true.
        "smart_replies": principal.can(Permission.MARKET_MANAGE)
        and await MarketAi(db, settings).smart_replies_enabled(tenant_id),
        # WP-M6.4: the seller's "Sponsored post" button (ESCROW + market.money).
        "sponsored_offers": tenant_id == thread.seller_tenant_id
        and principal.can(Permission.MARKET_MONEY)
        and await sponsors.available(tenant_id),
        # QA-06: the limits an offer's percentage is checked against, so the
        # box can say so before anything is sent.
        "offer_bounds": {
            "min_bps": settings.market_min_commission_bps,
            "max_bps": settings.market_max_commission_bps,
        },
        "mask_notice": {"en": NOTICE_EN, "bn": NOTICE_BN},
        "items": [
            _message_view(
                row,
                tenant_id,
                await image_urls(settings, row.attachments, limit=4),
                linked.get(row.id),
            )
            for row in rows
        ],
    }


@shared_router.get("/threads/{thread_id}/messages", summary="Messages (marks the chat read)")
async def list_messages(
    thread_id: uuid.UUID, principal: Viewer, db: DbSession, settings: SettingsDep, threads: Threads
) -> dict[str, Any]:
    return await _messages_view(db, settings, principal, threads, thread_id)


class MessagePayload(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


@shared_router.post(
    "/threads/{thread_id}/messages",
    status_code=201,
    summary="Send a message",
    dependencies=[CreatorApproved],
)
async def send_message(
    thread_id: uuid.UUID,
    payload: MessagePayload,
    principal: Manager,
    settings: SettingsDep,
    threads: Threads,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    row = await threads.send(thread_id, tenant_id, principal.user_id, payload.body)
    view = _message_view(row, tenant_id, [])
    view["notice"] = {"en": NOTICE_EN, "bn": NOTICE_BN} if row.body_masked else None
    return view


@shared_router.post(
    "/threads/{thread_id}/smart-replies", summary="Three suggested replies (never sent)"
)
async def smart_replies(
    thread_id: uuid.UUID,
    principal: Manager,
    db: DbSession,
    settings: SettingsDep,
    threads: Threads,
) -> dict[str, Any]:
    """WP-M6.3, ``market_smart_replies_enabled``. Costs one ``market_ai_monthly``
    unit unless the same chat was answered in the last 24 hours. An empty list
    means "write your own" (off, out of allowance or the model is down)."""
    tenant_id = principal.require_tenant()
    ai = MarketAi(db, settings)
    if not await ai.smart_replies_enabled(tenant_id):
        raise ForbiddenError(
            "Smart replies are not on",
            code=ErrorCode.FEATURE_DISABLED,
            message_bn="স্মার্ট রিপ্লাই চালু নেই",
        )
    return {"replies": await threads.smart_replies(thread_id, tenant_id, ai)}


@shared_router.post(
    "/threads/{thread_id}/attachments", status_code=201, summary="Send an image (≤ 5 MB)"
)
async def send_attachment(
    thread_id: uuid.UUID,
    principal: Manager,
    settings: SettingsDep,
    threads: Threads,
    image: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    content = await image.read(MAX_ATTACHMENT_BYTES + 1)
    row = await threads.attach(thread_id, tenant_id, principal.user_id, content)
    return _message_view(row, tenant_id, await image_urls(settings, row.attachments, limit=4))


class OfferPayload(BaseModel):
    #: ``TermsV1``. Only the commission (``basis`` and its rate or amount) is taken from
    #: it; the answer's ``offer_terms`` is the whole deal, on the listing's other terms.
    terms: dict[str, Any]


@shared_router.post(
    "/threads/{thread_id}/offers",
    status_code=201,
    summary="Make an offer",
    dependencies=[CreatorApproved],
)
async def make_offer(
    thread_id: uuid.UUID, payload: OfferPayload, principal: Manager, threads: Threads
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    row = await threads.offer(thread_id, tenant_id, principal.user_id, payload.terms)
    return _message_view(row, tenant_id, [])


@shared_router.post("/messages/{message_id}/offer/accept", summary="Accept an offer")
async def accept_offer(
    message_id: uuid.UUID, principal: Manager, threads: Threads
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    message, contract = await threads.accept_offer(message_id, tenant_id, principal.user_id)
    return {"message": _message_view(message, tenant_id, []), "contract_id": contract.id}


@shared_router.post("/messages/{message_id}/offer/decline", summary="Decline an offer")
async def decline_offer(
    message_id: uuid.UUID, principal: Manager, threads: Threads
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    return _message_view(await threads.decline_offer(message_id, tenant_id), tenant_id, [])


@shared_router.post(
    "/messages/{message_id}/offer/counter", status_code=201, summary="Counter an offer"
)
async def counter_offer(
    message_id: uuid.UUID, payload: OfferPayload, principal: Manager, threads: Threads
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    row = await threads.counter_offer(message_id, tenant_id, principal.user_id, payload.terms)
    return _message_view(row, tenant_id, [])


# --------------------------------------------------------- sponsored posts ---

Money = Annotated[Principal, Depends(market_access(Permission.MARKET_MONEY))]


def _sponsors(db: DbSession, settings: SettingsDep) -> SponsorshipService:
    return SponsorshipService(db, settings)


Sponsors = Annotated[SponsorshipService, Depends(_sponsors)]


class SponsoredOfferPayload(BaseModel):
    fee_paisa: int = Field(gt=0)
    brief: str = Field(min_length=1, max_length=500)
    post_due_days: int | None = Field(default=None, ge=1, le=30)
    #: Optional private commission ``TermsV1``; without it the listing's terms.
    terms: dict[str, Any] | None = None


@shared_router.post(
    "/threads/{thread_id}/sponsored-offers",
    status_code=201,
    summary="Offer a sponsored post (ESCROW; reserves the fee)",
)
async def make_sponsored_offer(
    thread_id: uuid.UUID, payload: SponsoredOfferPayload, principal: Money, sponsors: Sponsors
) -> dict[str, Any]:
    """WP-M6.4: the seller's flat fee for a post. The fee and the platform fee
    move from the wallet to the reserve now; 409 ``MARKET_INSUFFICIENT_BALANCE``
    when the wallet is short, 503 ``MARKET_RAIL_UNAVAILABLE`` outside ESCROW."""
    tenant_id = principal.require_tenant()
    message, row = await sponsors.offer(
        thread_id,
        tenant_id,
        principal.user_id,
        fee_paisa=payload.fee_paisa,
        brief=payload.brief,
        post_due_days=payload.post_due_days,
        terms=payload.terms,
    )
    return _message_view(message, tenant_id, [], row)


@shared_router.get("/sponsorships", summary="Sponsored posts (both sides)")
async def list_sponsorships(
    principal: Viewer,
    sponsors: Sponsors,
    state: Annotated[str | None, Query(max_length=16)] = None,
    contract_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    rows = await sponsors.sponsorships(state=state, contract_id=contract_id)
    return {"items": [_sponsorship_view(row, tenant_id) for row in rows]}


@shared_router.get("/sponsorships/{sponsorship_id}", summary="One sponsored post")
async def get_sponsorship(
    sponsorship_id: uuid.UUID, principal: Viewer, sponsors: Sponsors
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    return _sponsorship_view(await sponsors.get(sponsorship_id), tenant_id)


@shared_router.post("/sponsorships/{sponsorship_id}/accept", summary="Accept (creator)")
async def accept_sponsorship(
    sponsorship_id: uuid.UUID, principal: Manager, sponsors: Sponsors
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    return _sponsorship_view(await sponsors.accept(sponsorship_id, tenant_id), tenant_id)


@shared_router.post("/sponsorships/{sponsorship_id}/decline", summary="Decline (creator)")
async def decline_sponsorship(
    sponsorship_id: uuid.UUID, principal: Manager, sponsors: Sponsors
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    return _sponsorship_view(await sponsors.decline(sponsorship_id, tenant_id), tenant_id)


@shared_router.post(
    "/sponsorships/{sponsorship_id}/withdraw", summary="Take the offer back (seller)"
)
async def withdraw_sponsorship(
    sponsorship_id: uuid.UUID, principal: Money, sponsors: Sponsors
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    return _sponsorship_view(await sponsors.withdraw(sponsorship_id, tenant_id), tenant_id)


class SponsoredPostPayload(BaseModel):
    platform: str = Field(min_length=2, max_length=24)
    url: str = Field(min_length=8, max_length=300)


@shared_router.post(
    "/sponsorships/{sponsorship_id}/post", summary="Send the post for approval (creator)"
)
async def submit_sponsored_post(
    sponsorship_id: uuid.UUID,
    payload: SponsoredPostPayload,
    principal: Manager,
    sponsors: Sponsors,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    row = await sponsors.submit_post(
        sponsorship_id, tenant_id, platform=payload.platform, url=payload.url
    )
    return _sponsorship_view(row, tenant_id)


@shared_router.post(
    "/sponsorships/{sponsorship_id}/cancel", summary="Give the post up before posting (creator)"
)
async def cancel_sponsorship(
    sponsorship_id: uuid.UUID, principal: Manager, sponsors: Sponsors
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    return _sponsorship_view(await sponsors.cancel(sponsorship_id, tenant_id), tenant_id)


@shared_router.post(
    "/sponsorships/{sponsorship_id}/approve", summary="Approve the post: pays the fee (seller)"
)
async def approve_sponsorship(
    sponsorship_id: uuid.UUID, principal: Manager, sponsors: Sponsors
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    return _sponsorship_view(await sponsors.approve(sponsorship_id, tenant_id), tenant_id)


class ChangesPayload(BaseModel):
    note: str = Field(min_length=1, max_length=300)


@shared_router.post(
    "/sponsorships/{sponsorship_id}/request-changes", summary="Ask for changes (seller, ≤ 2)"
)
async def request_sponsorship_changes(
    sponsorship_id: uuid.UUID, payload: ChangesPayload, principal: Manager, sponsors: Sponsors
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    row = await sponsors.request_changes(sponsorship_id, tenant_id, payload.note)
    return _sponsorship_view(row, tenant_id)


__all__ = [
    "ApplicationState",
    "SampleState",
    "creator_router",
    "seller_router",
    "shared_router",
]
