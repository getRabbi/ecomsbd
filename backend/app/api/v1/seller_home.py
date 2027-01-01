"""``GET /v1/market/seller-home`` (seller final, S2): the first screen in one call.

How ready the shop page is, the first steps of a new shop, "Needs you today", the last 30
days and creators for this shop. Every read is a round trip to the database, so a part is
read only when its count says there is something: a quiet day costs four.

A shop builds its page before it is verified, so the call needs only the permission; what
belongs to the marketplace is empty until the shop is in it."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from statistics import quantiles
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Query

from app.api.deps import DbSession, Principal, SettingsDep
from app.api.v1.explore import _card
from app.api.v1.market import ProfileViewer
from app.api.v1.market_overview import _count, draft_waits, read_numbers, work_counts
from app.api.v1.network_access import browse_open, viewer_is_test
from app.attribution.models import MarketOrderAttribution
from app.chat_orders.models import NEEDS_INFO, READY_FOR_REVIEW, ChatOrderDraft
from app.common.cache import get_cache
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.config import Settings
from app.core.logging import get_logger
from app.creator_profiles import explore as engine
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hires.models import Hire
from app.hires.reviews import pending_hires
from app.market import analytics as an
from app.market import last_home
from app.market import seller_home as home
from app.market.deal_models import (
    ApplicationState,
    ContractStatus,
    InviteState,
    MarketApplication,
    MarketContract,
    MarketInvite,
    MarketThread,
    Party,
)
from app.market.images import image_urls
from app.market.models import (
    ListingStatus,
    MarketListing,
    MarketPublicListing,
    SellerMarketSettings,
)
from app.market.seller_orders import creator_orders, step_of
from app.market_ledger.models import FeeInvoiceState, MarketFeeInvoice
from app.market_ledger.owed import owed, unpaid_jobs, unpaid_weeks
from app.reviews.service import ReviewService
from app.tenants.models import Tenant, test_tenant_ids
from app.tenants.roles import Permission

log = get_logger(__name__)

router = APIRouter(prefix="/market", tags=["seller-home"])

DAYS = 30
SHOWN = 3
#: Kept per shop: enough to still show three once the shop works with some of them.
_KEPT = 24
_KEEP_SECONDS = 600


def _numbers(principal: Principal, tenant: uuid.UUID) -> dict[str, sa.Select[tuple[int]]]:
    a = MarketOrderAttribution
    numbers = {
        "requests": _count(
            MarketApplication.seller_tenant_id == tenant,
            MarketApplication.state == str(ApplicationState.PENDING),
        ),
        **work_counts(tenant),
        "unread": sa.select(sa.func.coalesce(sa.func.sum(MarketThread.seller_unread), 0)).where(
            MarketThread.seller_tenant_id == tenant
        ),
        "contracts": _count(MarketContract.seller_tenant_id == tenant),
        "hires": _count(Hire.seller_tenant_id == tenant),
        "orders": _count(a.seller_tenant_id == tenant),
        "posted": _count(
            MarketListing.tenant_id == tenant, MarketListing.status != str(ListingStatus.DRAFT)
        ),
        **{
            f"listed_{key}": _count(
                MarketListing.tenant_id == tenant, MarketListing.status == str(status)
            )
            for key, status in home.SELLING.items()
        },
        "invited": sa.select(sa.func.count(sa.distinct(MarketInvite.creator_tenant_id))).where(
            MarketInvite.seller_tenant_id == tenant
        ),
    }
    if principal.can(Permission.ORDER_VIEW):
        steps = creator_orders(tenant, step_of(tenant).label("step")).subquery()
        for key, step in (("to_call", "confirm"), ("to_send", "ship")):
            numbers[key] = sa.select(sa.func.count()).where(steps.c.step == step)
    if principal.can(Permission.ORDER_WRITE):
        numbers["to_check"] = _count(
            ChatOrderDraft.tenant_id == tenant,
            ChatOrderDraft.status.in_([READY_FOR_REVIEW, NEEDS_INFO]),
        )
    if principal.can(Permission.MARKET_MONEY):
        numbers["problems"] = _count(*home.problem_waits(tenant))
        numbers["weeks"] = _count(*unpaid_weeks(tenant))
        numbers["jobs"] = _count(*unpaid_jobs(tenant))
        numbers["bills"] = _count(
            MarketFeeInvoice.tenant_id == tenant, MarketFeeInvoice.state == FeeInvoiceState.OPEN
        )
    return numbers


async def _unread_from(db: DbSession, tenant: uuid.UUID) -> str | None:
    """Who wrote last and has no answer yet."""
    with allow_cross_tenant("seller home: the name of the creator who wrote last"):
        return await db.scalar(
            sa.select(CreatorProfile.display_name)
            .join(MarketThread, MarketThread.creator_tenant_id == CreatorProfile.tenant_id)
            .where(MarketThread.seller_tenant_id == tenant, MarketThread.seller_unread > 0)
            .order_by(MarketThread.last_message_at.desc())
            .limit(1)
        )


async def _needs(
    db: DbSession, settings: Settings, tenant: uuid.UUID, now: datetime, n: dict[str, int]
) -> list[dict[str, Any]]:
    bill = None
    if n.get("bills"):
        bill = await db.scalar(
            sa.select(MarketFeeInvoice)
            .where(
                MarketFeeInvoice.tenant_id == tenant,
                MarketFeeInvoice.state == FeeInvoiceState.OPEN,
            )
            .order_by(MarketFeeInvoice.due_at)
            .limit(1)
        )
    reviews = 0
    if (n["contracts"] or n["hires"]) and await FeatureFlagService(db).is_enabled(
        FlagKey.MARKET_REVIEWS_ENABLED
    ):
        reviews = len(await ReviewService(db).pending(tenant, Party.SELLER))
        if n["hires"]:
            reviews += len(await pending_hires(db, now, tenant, Party.SELLER))
    rows = home.needs(
        now=now,
        numbers=n,
        draft_rows=await home.drafts(db, draft_waits(tenant)) if n["drafts"] else [],
        problem=await home.first_problem(db, tenant) if n.get("problems") else None,
        owed=await owed(db, tenant) if n.get("weeks") or n.get("jobs") else [],
        bill=bill,
        request=await home.first_request(db, tenant, "REQUEST") if n["requests"] else None,
        sample=await home.first_request(db, tenant, "SAMPLE") if n["samples"] else None,
        unread_from=await _unread_from(db, tenant) if n["unread"] else None,
        reviews=reviews,
    )
    for row in rows:
        key = row.pop("avatar_key")
        photo = await image_urls(settings, [key], limit=1) if key else []
        row["avatar_url"] = photo[0] if photo else None
    return rows


async def _totals(db: DbSession, tenant: uuid.UUID, now: datetime) -> dict[str, Any]:
    """The last 30 Dhaka days, counted as Analytics counts them."""
    w = an.window(DAYS, now)
    day = an.dhaka_day(MarketOrderAttribution.order_created_at, an.dialect_of(db))
    total, by_day = an.Totals(), {}
    for (number,), t in await an.aggregate(db, tenant, w.start, w.end, [day]):
        total.add(t)
        by_day[int(number)] = t.sales_paisa
    first = an.dhaka_day_number(w.start)
    return {
        "days": DAYS,
        **total.view(),
        "series": [
            {"day": an.day_from_number(d).isoformat(), "sales_paisa": by_day.get(d, 0)}
            for d in range(first, first + DAYS)
        ],
    }


async def _best(
    db: DbSession, settings: Settings, principal: Principal, tenant: uuid.UUID
) -> list[dict[str, Any]]:
    """The first creators of "Find creators" for this shop, kept for ten minutes: the order
    changes by the hour, and reading everyone is the most expensive part of Home."""
    key = f"seller-home:creators:{tenant}"
    keep = settings.read_cache_ttl > 0
    if keep:
        try:
            if kept := await get_cache(settings).get(key):
                return list(json.loads(kept))
        except Exception:
            log.warning("seller home: the kept creators cannot be read", exc_info=True)
    found = await engine.explore(
        db,
        tenant,
        engine.Filters(),
        "recommended",
        exclude_test=not await viewer_is_test(db, principal),
    )
    first = found.rows[:_KEPT]
    cards = [await _card(r, settings) | {"tenant_id": str(r.tenant_id)} for r in first]
    if keep:
        try:
            await get_cache(settings).set(
                key, json.dumps(cards, default=str), ttl_seconds=_KEEP_SECONDS
            )
        except Exception:
            log.warning("seller home: the creators cannot be kept", exc_info=True)
    return cards


async def _creators(
    db: DbSession, settings: Settings, principal: Principal, tenant: uuid.UUID, known: bool
) -> list[dict[str, Any]]:
    """D7: three creators this shop does not work with yet, each once."""
    if not await browse_open(db):
        return []
    cards = await _best(db, settings, principal, tenant)
    mine: dict[str, str] = {}
    if known:
        rows = await db.execute(
            sa.union_all(
                sa.select(MarketInvite.creator_tenant_id, sa.literal("INVITED")).where(
                    MarketInvite.seller_tenant_id == tenant,
                    MarketInvite.state == str(InviteState.PENDING),
                ),
                sa.select(MarketContract.creator_tenant_id, sa.literal("WORKS")).where(
                    MarketContract.seller_tenant_id == tenant,
                    MarketContract.status != str(ContractStatus.ENDED),
                ),
            )
        )
        for creator, how in rows:
            if mine.get(str(creator)) != "WORKS":
                mine[str(creator)] = how
    out = []
    for card in cards:
        how = mine.get(card.pop("tenant_id"))
        if how != "WORKS":
            out.append(card | {"invited": how == "INVITED"})
    return out[:SHOWN]


#: D15: below this a category has no "usual".
USUAL_FROM = 20


@router.get("/usual-commission", summary="What shops usually pay in a category")
async def usual_commission(
    principal: ProfileViewer,
    db: DbSession,
    category: Annotated[str, Query(max_length=60)],
) -> dict[str, Any]:
    """The middle half of the rates of live products in ``category``, real shops only.
    ``low_bps`` and ``high_bps`` are null while there are too few to say."""
    row = MarketPublicListing
    with allow_cross_tenant("usual commission: the public rates of live products"):
        shown = (
            await db.scalars(
                sa.select(row.commission_display)
                .join(MarketListing, MarketListing.id == row.id)
                .where(row.category == category, MarketListing.tenant_id.not_in(test_tenant_ids()))
                .limit(5000)
            )
        ).all()
    rates = sorted(int(c["rate_bps"]) for c in shown if (c or {}).get("rate_bps"))
    enough = len(rates) >= USUAL_FROM
    low, _middle, high = quantiles(rates, n=4) if enough else (None, None, None)

    def whole(bps: float | None) -> int | None:
        # Whole percents: "10-15%" is a hint, not a statistic.
        return None if bps is None else round(bps / 100) * 100

    return {
        "category": category,
        "products": len(rates) if enough else None,
        "low_bps": whole(low),
        "high_bps": whole(high),
    }


@router.get("/seller-home/last", summary="Seller Home as it was last read, or null")
async def seller_home_last(
    principal: ProfileViewer, settings: SettingsDep
) -> dict[str, Any] | None:
    """Shown until ``/seller-home`` answers; costs no read of the database of its own."""
    return await last_home.read(settings, principal.require_tenant(), str(principal.role))


@router.get("/seller-home", summary="Seller Home's first screen in one call")
async def seller_home(
    principal: ProfileViewer, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    tenant, now = principal.require_tenant(), datetime.now(UTC)
    account, shop = (
        await db.execute(
            sa.select(Tenant, SellerMarketSettings)
            .outerjoin(SellerMarketSettings, SellerMarketSettings.tenant_id == Tenant.id)
            .where(Tenant.id == tenant)
        )
    ).one()
    n = await read_numbers(db, _numbers(principal, tenant))
    in_market = await FeatureFlagService(db).is_enabled(FlagKey.MARKET_ENABLED, tenant_id=tenant)
    ready = home.setup(account, shop)
    works = bool(n["contracts"] or n["hires"] or n["orders"])
    needs = await _needs(db, settings, tenant, now, n) if in_market else []
    answer = {
        "shop_name": (shop.public_name if shop else None) or account.name,
        "category": (shop.shop_category if shop else None) or account.business_category,
        "in_market": in_market,
        "setup": ready,
        "start": home.start(ready, n["posted"], n["invited"], works),
        "selling": home.selling(n),
        "needs": needs,
        "totals": await _totals(db, tenant, now) if n["orders"] else None,
        "creators": await _creators(
            db, settings, principal, tenant, bool(n["invited"] or n["contracts"])
        ),
    }
    # The first steps of a new shop change with everything it does: always read fresh.
    if not answer["start"]["new_shop"]:
        await last_home.keep(settings, tenant, str(principal.role), answer)
    return answer
