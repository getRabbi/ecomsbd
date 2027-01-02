"""V6 seller Explore, shortlists and compare (spec §3.2, §6.4, WP-H1.4).

WP "Two personas": browsing needs no approval. Any shop member whose role may
view the network searches, compares and saves shortlists; the global
``creator_explore_enabled`` row, when off, is the kill switch
(:func:`app.network.service.browse_open`). Inviting and hiring stay behind the
shop's approval (its ``market_enabled`` / ``hire_enabled`` rows). Test creators
are shown to test shops only. The advanced filters are a plan entitlement."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import DbSession, EntitlementsDep, Principal, SettingsDep
from app.api.v1.hire_access import hire_access
from app.api.v1.network_access import seller_browse, viewer_is_test
from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import business_date, utc_now
from app.core.errors import (
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    RateLimitedError,
    ValidationError,
)
from app.creator_profiles import budget, growth
from app.creator_profiles import explore as engine
from app.creator_profiles.models import SellerShortlist, SellerShortlistItem
from app.creator_profiles.public import lowest_prices
from app.creators.handles import normalize_handle
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.discovery.hire.advice import bid_advice
from app.discovery.hire.signals import served
from app.discovery.models import DiscoveryEntityStats, DiscoveryInteraction, InteractionKind
from app.entitlements.catalog import Entitlement
from app.market.images import image_urls
from app.market.models import MarketPublicCreator
from app.market.together import results
from app.product_events.models import ProductEventName
from app.product_events.service import ProductEventService
from app.promotions.offers import OfferService
from app.reviews.summary import creator_lines
from app.tenants.roles import Permission

router = APIRouter(tags=["creator-explore"])
#: H4 niche leaderboards: sellers (Explore) and creators (their own standing) read them.
boards_router = APIRouter(tags=["creator-explore"])
MAX_LISTS = 30
EXPLORE_PER_MINUTE = 60
MAX_ITEMS = 200
MAX_TOTALS = 60
MAX_PAISA = 100_000_000


Seller = Annotated[Principal, Depends(seller_browse)]


async def _hide_test(db: DbSession, principal: Principal) -> bool:
    """A real shop never sees a test workspace's creators."""
    return not await viewer_is_test(db, principal)


class ExploreQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str | None = Field(default=None, max_length=80)
    platform: str | None = Field(default=None, max_length=24)
    niche: str | None = Field(default=None, max_length=40)
    district: str | None = Field(default=None, max_length=40)
    verified: bool = False
    available: bool = False
    min_followers: int | None = Field(default=None, ge=0)
    max_followers: int | None = Field(default=None, ge=0)
    min_median_views: int | None = Field(default=None, ge=0)
    max_median_views: int | None = Field(default=None, ge=0)
    min_price_paisa: int | None = Field(default=None, ge=0)
    max_price_paisa: int | None = Field(default=None, ge=0)
    format: str | None = Field(default=None, max_length=24)
    pricing_model: Literal["FLAT", "CPM", "FLAT_PLUS_CPM", "CPC"] | None = None
    language: str | None = Field(default=None, max_length=20)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    #: Creators this shop works with; each then has ``with_you``.
    working: bool = False
    following: bool = False
    #: "New here": their profile opened in the last two weeks.
    new: bool = False
    sort: Literal[
        "recommended",
        "best_value",
        "most_views",
        "top_rated",
        "new",
        "lowest_price",
        "most_delivered",
    ] = "recommended"
    #: The format whose price "Lowest price" compares; it filters nobody out.
    price_format: str | None = Field(default=None, max_length=24)
    offset: int = Field(default=0, ge=0, le=2000)
    limit: int = Field(default=24, ge=1, le=48)


async def _card(row: engine.Row, settings: SettingsDep) -> dict[str, Any]:
    return {
        "handle": row.handle,
        "display_name": row.display_name,
        "avatar_urls": await image_urls(settings, [row.avatar_key] if row.avatar_key else []),
        "niches": row.niches,
        "level": row.level,
        "rating": row.rating,
        "rating_avg": row.rating_avg,
        "reviews": row.reviews,
        "delivered_band": row.delivered_band,
        "stats": row.stats,
        "rate_from_paisa": row.rate_from_paisa,
        "prices": lowest_prices(row.packages),
        "hire_open": row.hire_open,
        "availability": row.availability,
        "badges": row.badges,
        "reasons": row.reasons,
        "districts": list(row.about.get("districts") or [])[:3],
        "on_time_bps": row.on_time_bps,
        "on_time_of": row.on_time_of,
        "arrive_bps": row.arrive_bps,
        "arrive_of": row.arrive_of,
    }


@router.get("/creators/explore", summary="Find creators to hire")
async def explore(
    query: Annotated[ExploreQuery, Query()],
    principal: Seller,
    db: DbSession,
    settings: SettingsDep,
    entitlements: EntitlementsDep,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    # WP-H6.6 review: the list is public projections only, but a shop paging through
    # every creator with every filter is scraping, not choosing.
    limited = await RateLimiter().hit(
        "creator_explore", str(tenant_id), limit=EXPLORE_PER_MINUTE, window_seconds=60
    )
    if not limited.allowed:
        raise RateLimitedError(retry_after_seconds=limited.retry_after_seconds)
    filters = engine.Filters(
        **query.model_dump(exclude={"sort", "price_format", "offset", "limit"})
    )
    advanced = await entitlements.is_allowed(
        tenant_id, Entitlement.CREATOR_EXPLORE_ADVANCED_FILTERS
    )
    if filters.advanced() and not advanced:
        await entitlements.require(tenant_id, Entitlement.CREATOR_EXPLORE_ADVANCED_FILTERS)
    found = await engine.explore(
        db,
        tenant_id,
        filters,
        query.sort,
        price_format=query.price_format,
        exclude_test=await _hide_test(db, principal),
    )
    rows = found.rows
    page = rows[query.offset : query.offset + query.limit]
    end = query.offset + len(page)
    ids = [r.tenant_id for r in page if r.tenant_id is not None]
    together = await results(db, tenant_id, ids) if query.working else {}
    # The newest review with words, one line per card.
    lines = await creator_lines(
        db,
        utc_now(),
        ids,
        include_test=await viewer_is_test(db, principal),
    )
    return served() | {
        "items": [
            await _card(r, settings)
            | {"review": r.tenant_id and lines.get(r.tenant_id)}
            | ({"with_you": r.tenant_id and together.get(r.tenant_id)} if query.working else {})
            for r in page
        ],
        "total": len(rows),
        "next_offset": end if end < len(rows) else None,
        "advanced_filters": advanced,
        # The "from" price of each format over everyone found, not over this page.
        "format_prices": engine.format_prices(rows),
        # The page around the list, the same whatever is filtered: the goals' "from" prices,
        # the niches to pick from, and how many creators this shop works with.
        "all_prices": engine.format_prices(found.everyone),
        "all_niches": engine.niches_of(found.everyone),
        "working": found.working,
    }


@router.get("/creators/totals", summary="What these prices cost me in all")
async def totals(
    amounts: Annotated[str, Query(min_length=1, max_length=700, pattern=r"^\d+(,\d+)*$")],
    principal: Seller,
    db: DbSession,
    settings: SettingsDep,
) -> dict[str, Any]:
    """``{a creator's price: this shop's sum with the fee, its VAT and the best offer}``, for
    the cards of one page. ``POST /hires/quote`` asks again for the picked creator."""
    asked = {int(part) for part in amounts.split(",")}
    if len(asked) > MAX_TOTALS or not all(0 < amount <= MAX_PAISA for amount in asked):
        raise ValidationError(
            "Ask for up to 60 prices", details={"field": "amounts", "reason": "limit"}
        )
    quotes = await OfferService(db, settings).hire_quotes(principal.require_tenant(), asked)
    return {
        "items": {str(amount): quotes[amount]["seller_total_paisa"] for amount in sorted(asked)}
    }


@router.get("/creators/spotlight", summary="This week's rising creators (Spotlight)")
async def creator_spotlight(
    principal: Seller, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    week, rows = await growth.spotlight(db)
    return served() | {"week": week, "items": [await _card(r, settings) for r in rows]}


async def _boards_on(
    principal: Annotated[
        Principal, Depends(hire_access(Permission.HIRE_MANAGE, Permission.MARKET_VIEW))
    ],
    db: DbSession,
) -> Principal:
    if not await FeatureFlagService(db).is_enabled(FlagKey.CREATOR_EXPLORE_ENABLED):
        raise ForbiddenError(code=ErrorCode.HIRE_DISABLED)
    return principal


@boards_router.get("/creators/leaderboards", summary="Monthly niche leaderboards (opt-in)")
async def niche_leaderboard(
    principal: Annotated[Principal, Depends(_boards_on)],
    db: DbSession,
    metric: Literal["VIEWS", "SALES"] = "VIEWS",
    niche: str = Query(default=growth.ALL, max_length=40),
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
) -> dict[str, Any]:
    month = month or business_date().strftime("%Y-%m")
    board = dict(
        await db.scalar(
            sa.select(DiscoveryEntityStats.params).where(
                DiscoveryEntityStats.entity_type == "GLOBAL",
                DiscoveryEntityStats.entity_id == f"niche_board:{month}:{metric}",
            )
        )
        or {}
    )
    niches = board.get("niches") or {}
    part = niches.get(niche) or {}
    return {
        "month": month,
        "metric": metric,
        "niche": niche,
        "niches": sorted(niches),
        "entries": part.get("entries") or [],
        "count": int(part.get("count") or 0),
        "updated_at": board.get("updated_at"),
    }


@router.get("/creators/compare", summary="Compare up to four creators")
async def compare(
    ids: Annotated[str, Query(min_length=1, max_length=200)],
    principal: Seller,
    db: DbSession,
    settings: SettingsDep,
) -> dict[str, Any]:
    handles = list(dict.fromkeys(h.strip() for h in ids.split(",") if h.strip()))
    if len(handles) > 4:
        raise ValidationError(
            "Compare at most four creators", details={"field": "ids", "reason": "limit"}
        )
    rows = await engine.compare(db, handles, exclude_test=await _hide_test(db, principal))
    deals = await budget.side_by_side(db, settings, principal.require_tenant(), rows)
    return {
        "items": [
            {
                **await _card(r, settings),
                "packages": r.packages,
                "about": r.about,
                "median_views": r.median_views(None),
                "videos": r.videos,
                # What each format costs this shop, its fee included.
                "deals": each,
            }
            for r, each in zip(rows, deals, strict=True)
        ]
    }


@router.get("/creators/budget", summary="Up to three creators my budget fits, fee included")
async def within_budget(
    amount_paisa: Annotated[int, Query(ge=budget.BUDGET_MIN, le=budget.BUDGET_MAX)],
    principal: Seller,
    db: DbSession,
    settings: SettingsDep,
) -> dict[str, Any]:
    """Free on every plan. ``quote`` is what ``/promotions/quote`` answers for that price."""
    found = await budget.within(
        db,
        settings,
        principal.require_tenant(),
        amount_paisa,
        exclude_test=await _hide_test(db, principal),
    )
    return {
        "budget_paisa": amount_paisa,
        "items": [
            {
                "creator": await _card(item["row"], settings),
                "package": item["package"],
                "median_views": item["median_views"],
                "quote": item["quote"],
            }
            for item in found
        ],
    }


@router.get("/creators/price-range", summary="The usual price of a format")
async def price_range(
    principal: Seller,
    db: DbSession,
    format: Annotated[str, Query(max_length=24)],
    platform: Annotated[str | None, Query(max_length=24)] = None,
    handle: Annotated[str | None, Query(max_length=40)] = None,
    niche: Annotated[str | None, Query(max_length=40)] = None,
) -> dict[str, Any]:
    """With ``handle`` and ``platform``: the fair range for that creator's views. Without:
    the middle half of published prices. ``NOT_ENOUGH_DATA`` and no numbers under 30."""
    exclude_test = await _hide_test(db, principal)
    out: dict[str, Any] = {"status": "NOT_ENOUGH_DATA", "basis": None, "niche": None}
    out |= {"low_paisa": None, "mid_paisa": None, "high_paisa": None}
    if handle and platform:
        rows = await engine.load(db, handles=[normalize_handle(handle)], exclude_test=exclude_test)
        if not rows or rows[0].tenant_id is None:
            raise NotFoundError("Creator not found")
        advice = await bid_advice(db, rows[0].tenant_id, format, platform, past_bids=False)
        fair = advice["fair"]
        if fair:
            out |= {"status": "OK", "basis": "VIEWS"}
            out |= {f"{k}_paisa": fair[f"{k}_paisa"] for k in ("low", "mid", "high")}
        return out
    usual = budget.usual_prices(await engine.load(db, exclude_test=exclude_test), format, niche)
    return out | {"status": "OK", "basis": "PRICES", **usual} if usual else out


@router.get("/creators/{handle}/similar", summary="Similar creators")
async def similar(
    handle: str, principal: Seller, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    rows = await engine.similar(db, handle, exclude_test=await _hide_test(db, principal))
    return {"items": [await _card(r, settings) for r in rows]}


# ----------------------------------------------------------- shortlists ---


class ListBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    #: Save a first creator with the new list in one request: a second request for
    #: the item could reach the API before the list's commit lands.
    handle: str | None = Field(default=None, min_length=3, max_length=40)


class ItemBody(BaseModel):
    handle: str = Field(min_length=3, max_length=40)
    note: str | None = Field(default=None, max_length=300)


async def _list(db: DbSession, list_id: uuid.UUID) -> SellerShortlist:
    row = await db.get(SellerShortlist, list_id)
    if row is None:
        raise NotFoundError()
    return row


async def _lists(
    db: DbSession,
    settings: SettingsDep,
    tenant_id: uuid.UUID,
    list_id: uuid.UUID | None = None,
    *,
    loose: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The shop's lists with their creators, newest first: two reads, however many lists.
    ``loose``: also the creators saved from a match before a save went into a list."""
    lists, items, act = SellerShortlist, SellerShortlistItem, DiscoveryInteraction
    stmt: Any = (
        sa.select(
            lists.id.label("list_id"),
            lists.name,
            lists.created_at,
            items.id.label("item_id"),
            items.note,
            items.created_at.label("at"),
            CreatorProfile.handle,
            sa.cast(sa.null(), sa.String(24)).label("act"),
        )
        .select_from(lists)
        .outerjoin(items, items.shortlist_id == lists.id)
        .outerjoin(CreatorProfile, CreatorProfile.tenant_id == items.creator_tenant_id)
        .where(lists.tenant_id == tenant_id)
    )
    if list_id is not None:
        stmt = stmt.where(lists.id == list_id)
    if loose:
        nothing = (lists.id, lists.name, lists.created_at, items.id, items.note)
        stmt = stmt.union_all(
            sa.select(
                *(sa.cast(sa.null(), column.type) for column in nothing),
                act.occurred_at,
                CreatorProfile.handle,
                act.kind,
            )
            .join(CreatorProfile, CreatorProfile.tenant_id == act.target_tenant_id)
            .where(
                act.tenant_id == tenant_id,
                act.kind.in_((InteractionKind.SAVE_CREATOR, InteractionKind.UNSAVE_CREATOR)),
            )
        )
    with allow_cross_tenant("shortlist: the saved creators' current public handles"):
        rows = (await db.execute(stmt)).all()
    # The newest of a creator's saves and unsaves is the one that holds.
    last = {r.handle: r.act for r in sorted((r for r in rows if r.act), key=lambda r: r.at)}
    listed = {r.handle for r in rows if r.item_id}
    left = [h for h, kind in last.items() if kind == InteractionKind.SAVE_CREATOR]
    left = [h for h in reversed(left) if h and h not in listed]
    handles = sorted({h for h in listed if h} | set(left))
    cards = {r.handle: r for r in await engine.load(db, handles=handles)} if handles else {}
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for r in sorted(
        (r for r in rows if r.list_id), key=lambda r: (r.created_at, r.list_id.hex), reverse=True
    ):
        out.setdefault(
            r.list_id, {"id": r.list_id, "name": r.name, "created_at": r.created_at, "items": []}
        )
    for r in sorted((r for r in rows if r.item_id), key=lambda r: r.at, reverse=True):
        card = cards.get(r.handle or "")
        out[r.list_id]["items"].append(
            {
                "id": r.item_id,
                "note": r.note,
                # A creator who left or hid the profile stays listed, without data.
                "creator": await _card(card, settings) if card else None,
            }
        )
    saved = [
        # Whose card it is, as the matching's own cards say: taking the save back needs it.
        {**await _card(cards[h], settings), "creator_tenant_id": cards[h].tenant_id}
        for h in left
        if h in cards
    ]
    return list(out.values()), saved


async def _forget(db: DbSession, seller: uuid.UUID, creators: list[uuid.UUID]) -> None:
    """Creators just taken out of a list. Whoever is in no other list is not saved any more,
    also when the save began on a match."""
    listed = set(
        await db.scalars(
            sa.select(SellerShortlistItem.creator_tenant_id).where(
                SellerShortlistItem.creator_tenant_id.in_(creators)
            )
        )
    )
    act = DiscoveryInteraction
    rows = await db.execute(
        sa.select(act.target_tenant_id, act.kind)
        .where(
            act.tenant_id == seller,
            act.target_tenant_id.in_([one for one in creators if one not in listed]),
            act.kind.in_((InteractionKind.SAVE_CREATOR, InteractionKind.UNSAVE_CREATOR)),
        )
        .order_by(act.occurred_at)
    )
    for creator, kind in dict(rows.tuples().all()).items():
        if kind == InteractionKind.SAVE_CREATOR:
            db.add(
                act(
                    tenant_id=seller,
                    kind=str(InteractionKind.UNSAVE_CREATOR),
                    target_tenant_id=creator,
                    occurred_at=utc_now(),
                )
            )
    await db.flush()


async def _view(db: DbSession, settings: SettingsDep, row: SellerShortlist) -> dict[str, Any]:
    return (await _lists(db, settings, row.tenant_id, row.id))[0][0]


@router.get("/shortlists", summary="My shortlists")
async def shortlists(principal: Seller, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    """``saved``: creators saved without a list."""
    items, saved = await _lists(db, settings, principal.require_tenant(), loose=True)
    return {"items": items, "saved": saved}


@router.post("/shortlists", status_code=201, summary="New shortlist")
async def create_shortlist(
    body: ListBody, principal: Seller, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    count = await db.scalar(sa.select(sa.func.count()).select_from(SellerShortlist))
    if int(count or 0) >= MAX_LISTS:
        raise ValidationError(
            "Delete a shortlist first", details={"field": "name", "reason": "limit"}
        )
    row = SellerShortlist(name=body.name.strip())
    db.add(row)
    await db.flush()
    if body.handle:
        await _save(db, principal, row, body.handle, None)
    return await _view(db, settings, row)


@router.delete("/shortlists/{list_id}", status_code=204, summary="Delete a shortlist")
async def delete_shortlist(list_id: uuid.UUID, principal: Seller, db: DbSession) -> Response:
    row = await _list(db, list_id)
    out = await db.scalars(
        sa.delete(SellerShortlistItem)
        .where(SellerShortlistItem.shortlist_id == row.id)
        .returning(SellerShortlistItem.creator_tenant_id)
    )
    gone = list(out)
    await db.delete(row)
    await db.flush()
    await _forget(db, principal.require_tenant(), gone)
    return Response(status_code=204)


@router.post("/shortlists/{list_id}/items", status_code=201, summary="Save a creator")
async def add_item(
    list_id: uuid.UUID, body: ItemBody, principal: Seller, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    row = await _list(db, list_id)
    await _save(db, principal, row, body.handle, body.note)
    return await _view(db, settings, row)


async def _save(
    db: DbSession, principal: Principal, row: SellerShortlist, handle: str, note: str | None
) -> None:
    public = await db.scalar(
        sa.select(MarketPublicCreator.id).where(
            MarketPublicCreator.handle == normalize_handle(handle)
        )
    )
    if public is None:
        raise NotFoundError("Creator not found")
    with allow_cross_tenant("shortlist: the workspace behind a public creator"):
        creator = await db.scalar(
            sa.select(CreatorProfile.tenant_id).where(CreatorProfile.id == public)
        )
    if creator is None:
        raise NotFoundError("Creator not found")
    item = await db.scalar(
        sa.select(SellerShortlistItem).where(
            SellerShortlistItem.shortlist_id == row.id,
            SellerShortlistItem.creator_tenant_id == creator,
        )
    )
    if item is None:
        count = await db.scalar(
            sa.select(sa.func.count())
            .select_from(SellerShortlistItem)
            .where(SellerShortlistItem.shortlist_id == row.id)
        )
        if int(count or 0) >= MAX_ITEMS:
            raise ValidationError(
                "This shortlist is full", details={"field": "handle", "reason": "limit"}
            )
        item = SellerShortlistItem(shortlist_id=row.id, creator_tenant_id=creator)
        db.add(item)
        await ProductEventService(db).record(
            ProductEventName.SHORTLIST_SAVED,
            tenant_id=principal.require_tenant(),
            user_id=principal.user_id,
            dedupe_key=f"{row.id.hex[:16]}:{creator.hex}",
        )
    # Saving somebody who is on the list already says nothing about their note.
    if note is not None:
        item.note = note or None
    await db.flush()


@router.delete("/shortlists/{list_id}/items/{item_id}", status_code=204, summary="Remove a creator")
async def remove_item(
    list_id: uuid.UUID, item_id: uuid.UUID, principal: Seller, db: DbSession
) -> Response:
    item = await db.get(SellerShortlistItem, item_id)
    if item is None or item.shortlist_id != list_id:
        raise NotFoundError()
    creator = item.creator_tenant_id
    await db.delete(item)
    await db.flush()
    await _forget(db, principal.require_tenant(), [creator])
    return Response(status_code=204)
