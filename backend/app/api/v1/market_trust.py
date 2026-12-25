"""Trust routes (V5 §3.12, §5.3 item 10, §5.4 item 8, WP-M6.1): reviews,
levels, badges and the monthly leaderboard.

* ``shared_router`` (both kinds): write a review, reply to one or report one
  (``market_reviews_enabled``, ``market.manage``), the reviews waiting for you
  and how many, given and received, one contract's review state, and ``/market/trust`` (your level or your badges,
  your rating, what the next step needs).
* ``creator_router``: the leaderboard (opt in on the profile) and the
  creator's referral link with the creators it brought (WP-M6.3).
* ``seller_router``: a creator's revealed reviews from sellers, when choosing
  creators (no seller names).

Ratings, levels and badges are the nightly numbers (``discovery_stats_nightly``
02:00 BDT); a review written today counts from the next night.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.api.deps import DbSession, Principal
from app.api.v1.market import market_access
from app.api.v1.market_deals import _creator_cards, _seller_names
from app.api.v1.network_access import viewer_is_test
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import business_date
from app.core.errors import ErrorCode, ForbiddenError, NotFoundError, ValidationError
from app.creators.models import CreatorLevelHistory, CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.discovery.models import DiscoveryEntityStats
from app.hires.reviews import pending_hires
from app.market.deal_models import MarketContract, Party
from app.market.models import MarketListing
from app.reviews.service import ReviewService, review_view
from app.reviews.summary import numbers_of
from app.reviews.trust import (
    BADGES,
    FAST_REPLY_MINUTES,
    FAST_REPLY_THREADS,
    HIGH_DELIVERY_LB,
    HIGH_DELIVERY_PARCELS,
    LEVEL_NAMES,
    ON_TIME_DAYS,
    ON_TIME_STATEMENTS,
    TAGS,
    level_progress,
)
from app.tenants.models import TenantKind
from app.tenants.roles import Permission

seller_router = APIRouter(prefix="/market", tags=["market-trust"])
creator_router = APIRouter(prefix="/market", tags=["market-trust"])
shared_router = APIRouter(prefix="/market", tags=["market-trust"])

Viewer = Annotated[Principal, Depends(market_access(Permission.MARKET_VIEW))]
Manager = Annotated[Principal, Depends(market_access(Permission.MARKET_MANAGE))]


def _side(principal: Principal) -> Party:
    return Party.CREATOR if principal.tenant_kind == str(TenantKind.CREATOR) else Party.SELLER


async def _reviews_on(db: DbSession) -> bool:
    return await FeatureFlagService(db).is_enabled(FlagKey.MARKET_REVIEWS_ENABLED)


async def _stats(db: DbSession, entity_type: str, entity_id: str) -> dict[str, Any]:
    params = await db.scalar(
        sa.select(DiscoveryEntityStats.params).where(
            DiscoveryEntityStats.entity_type == entity_type,
            DiscoveryEntityStats.entity_id == entity_id,
        )
    )
    return dict(params or {})


async def _listing_titles(db: DbSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    if not ids:
        return {}
    with allow_cross_tenant("market trust: the deal names on reviews"):
        rows = (
            await db.execute(
                sa.select(MarketListing.id, MarketListing.title_en, MarketListing.title_bn).where(
                    MarketListing.id.in_(ids)
                )
            )
        ).all()
    return {row[0]: {"title_en": row[1], "title_bn": row[2]} for row in rows}


async def _counterparts(
    db: DbSession, side: Party, seller_ids: set[uuid.UUID], creator_ids: set[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The other party's public card: a seller's name, a creator's name and handle."""
    if side is Party.CREATOR:
        return {key: {"name": name} for key, name in (await _seller_names(db, seller_ids)).items()}
    return await _creator_cards(db, creator_ids)


async def _decorate(
    db: DbSession, side: Party, items: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Add the deal's (or hire's) title and the other party's card."""
    from app.hires.models import Hire

    contract_ids = {uuid.UUID(item["contract_id"]) for item in items if item.get("contract_id")}
    hire_ids = {uuid.UUID(item["hire_id"]) for item in items if item.get("hire_id")}
    contracts: dict[uuid.UUID, MarketContract] = {}
    hires: dict[uuid.UUID, Hire] = {}
    if hire_ids:
        hires = {
            row.id: row
            for row in (await db.scalars(sa.select(Hire).where(Hire.id.in_(hire_ids)))).all()
        }
    if contract_ids:
        contracts = {
            row.id: row
            for row in (
                await db.scalars(
                    sa.select(MarketContract).where(MarketContract.id.in_(contract_ids))
                )
            ).all()
        }
    titles = await _listing_titles(db, {c.listing_id for c in contracts.values()})
    cards = await _counterparts(
        db,
        side,
        {c.seller_tenant_id for c in contracts.values()}
        | {h.seller_tenant_id for h in hires.values()},
        {c.creator_tenant_id for c in contracts.values()}
        | {h.creator_tenant_id for h in hires.values()},
    )
    out = []
    for item in items:
        subject: MarketContract | Hire | None
        if item.get("hire_id"):
            subject = hire = hires.get(uuid.UUID(item["hire_id"]))
            deal = {"title_en": hire.title, "title_bn": hire.title} if hire else {}
        else:
            subject = contract = contracts.get(uuid.UUID(item["contract_id"]))
            deal = titles.get(contract.listing_id, {}) if contract else {}
        if subject is None:
            continue
        other = subject.creator_tenant_id if side is Party.SELLER else subject.seller_tenant_id
        out.append({**item, "deal": deal, "counterpart": cards.get(other, {})})
    return out


# --------------------------------------------------------------- reviews ---


class ReviewPayload(BaseModel):
    contract_id: uuid.UUID
    stars: int = Field(ge=1, le=5)
    tags: list[str] = Field(default_factory=list, max_length=8)
    text: str | None = Field(default=None, max_length=1000)


@shared_router.post("/reviews", status_code=201, summary="Review the other side of a deal")
async def write_review(payload: ReviewPayload, principal: Manager, db: DbSession) -> dict[str, Any]:
    await _writing_on(db)
    tenant_id = principal.require_tenant()
    service = ReviewService(db)
    await service.submit(
        tenant_id,
        payload.contract_id,
        stars=payload.stars,
        tags=payload.tags,
        text=payload.text,
        user_id=principal.user_id,
    )
    contract = await db.get(MarketContract, payload.contract_id)
    if contract is None:  # pragma: no cover - submit() found it under a lock
        raise NotFoundError("Contract not found")
    return await service.contract_view(tenant_id, contract)


async def _pending(
    db: DbSession, principal: Principal
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    tenant_id, side, service = principal.require_tenant(), _side(principal), ReviewService(db)
    return (
        await service.pending(tenant_id, side),
        await pending_hires(db, service.now(), tenant_id, side),
    )


@shared_router.get("/reviews/pending", summary="Deals and hires waiting for your review")
async def pending_reviews(principal: Viewer, db: DbSession) -> dict[str, Any]:
    """``items`` are deals only: installed phone apps read each one's ``contract_id``."""
    side = _side(principal)
    enabled = await _reviews_on(db)
    deals, hires = await _pending(db, principal) if enabled else ([], [])
    rows = await _decorate(db, side, [*deals, *hires])
    return {
        "enabled": enabled,
        "tags": list(TAGS[str(side)]),
        "items": [row for row in rows if "contract_id" in row],
        "hire_items": [row for row in rows if "hire_id" in row],
    }


@shared_router.get("/reviews/count", summary="How many reviews you still have to write")
async def pending_count(principal: Viewer, db: DbSession) -> dict[str, int]:
    deals, hires = await _pending(db, principal) if await _reviews_on(db) else ([], [])
    return {"pending": len(deals) + len(hires)}


class ReplyPayload(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class ReportPayload(BaseModel):
    reason: str = Field(max_length=16)
    note: str | None = Field(default=None, max_length=1000)


async def _writing_on(db: DbSession) -> None:
    if not await _reviews_on(db):
        raise ForbiddenError(code=ErrorCode.FEATURE_DISABLED, details={"feature": "market_reviews"})


@shared_router.post("/reviews/{review_id}/reply", status_code=201, summary="Reply once")
async def reply_to_review(
    review_id: uuid.UUID, payload: ReplyPayload, principal: Manager, db: DbSession
) -> dict[str, Any]:
    await _writing_on(db)
    service = ReviewService(db)
    row = await service.reply(
        principal.require_tenant(), review_id, text=payload.text, user_id=principal.user_id
    )
    return review_view(row, service.now(), _side(principal))


@shared_router.post("/reviews/{review_id}/report", status_code=201, summary="Report a review")
async def report_review(
    review_id: uuid.UUID, payload: ReportPayload, principal: Manager, db: DbSession
) -> dict[str, Any]:
    await _writing_on(db)
    service = ReviewService(db)
    row = await service.report(
        principal.require_tenant(), review_id, reason=payload.reason, note=payload.note
    )
    return review_view(row, service.now(), _side(principal))


@shared_router.get("/reviews", summary="Reviews you wrote, or received (revealed only)")
async def list_reviews(
    principal: Viewer,
    db: DbSession,
    scope: str = Query(default="received", pattern="^(given|received)$"),
) -> dict[str, Any]:
    side = _side(principal)
    service = ReviewService(db)
    rows = await service.listed(principal.require_tenant(), side, scope)
    now = service.now()
    return {"items": await _decorate(db, side, [review_view(row, now, side) for row in rows])}


@shared_router.get("/contracts/{contract_id}/review", summary="Where a deal's reviews stand")
async def contract_review(
    contract_id: uuid.UUID, principal: Viewer, db: DbSession
) -> dict[str, Any]:
    contract = await db.get(MarketContract, contract_id)
    if contract is None:
        raise NotFoundError("Contract not found")
    view = await ReviewService(db).contract_view(principal.require_tenant(), contract)
    return {**view, "enabled": await _reviews_on(db)}


# ----------------------------------------------------------------- trust ---


def _rating(stats: dict[str, Any]) -> dict[str, Any]:
    return {"rating": stats.get("rating"), **numbers_of(stats)}


async def _creator_trust(db: DbSession, tenant_id: uuid.UUID) -> dict[str, Any]:
    profile = await db.scalar(
        sa.select(CreatorProfile).where(CreatorProfile.tenant_id == tenant_id)
    )
    if profile is None:
        raise NotFoundError("Creator profile not found")
    stats = await _stats(db, "CREATOR", str(tenant_id))
    history = (
        await db.scalars(
            sa.select(CreatorLevelHistory)
            .where(CreatorLevelHistory.tenant_id == tenant_id)
            .order_by(CreatorLevelHistory.changed_at.desc())
            .limit(10)
        )
    ).all()
    return {
        "kind": "CREATOR",
        "level": profile.level,
        "level_name": LEVEL_NAMES.get(profile.level, "NEW"),
        "level_changed_at": profile.level_changed_at,
        "progress": level_progress(
            profile.level,
            int(stats.get("delivered_all") or 0),
            int(stats.get("failed_all") or 0),
            int(stats.get("upheld_disputes") or 0),
        ),
        "history": [
            {"from": h.from_level, "to": h.to_level, "changed_at": h.changed_at} for h in history
        ],
        **_rating(stats),
        "leaderboard_opt_in": profile.leaderboard_opt_in,
        "leaderboard": stats.get("leaderboard"),
        "computed": bool(stats),
    }


async def _seller_trust(db: DbSession, tenant_id: uuid.UUID) -> dict[str, Any]:
    stats = await _stats(db, "SELLER", str(tenant_id))
    return {
        "kind": "SELLER",
        "badges": [b for b in stats.get("badges") or [] if b in BADGES],
        "progress": {
            "PAYS_ON_TIME": {
                "on_time_statements": int(stats.get("on_time_statements") or 0),
                "needed": ON_TIME_STATEMENTS,
                "within_days": ON_TIME_DAYS,
                "overdue_now": bool(stats.get("overdue_now")),
                "escrow_funded": bool(stats.get("escrow_funded")),
            },
            "HIGH_DELIVERY": {
                "parcels": int(stats.get("parcels") or 0),
                "needed_parcels": HIGH_DELIVERY_PARCELS,
                "lower_bound": stats.get("delivered_lb"),
                "needed_lower_bound": HIGH_DELIVERY_LB,
            },
            "FAST_REPLY": {
                "threads": int(stats.get("reply_threads") or 0),
                "needed_threads": FAST_REPLY_THREADS,
                "median_minutes": stats.get("reply_median_minutes"),
                "under_minutes": FAST_REPLY_MINUTES,
            },
        },
        "delivered_rate_band": stats.get("delivered_rate_band"),
        **_rating(stats),
        "computed": bool(stats),
    }


@shared_router.get("/trust", summary="Your level or badges, your rating")
async def my_trust(principal: Viewer, db: DbSession) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    body = (
        await _creator_trust(db, tenant_id)
        if _side(principal) is Party.CREATOR
        else await _seller_trust(db, tenant_id)
    )
    return {**body, "reviews_enabled": await _reviews_on(db)}


# ----------------------------------------------------------- leaderboard ---


@creator_router.get("/leaderboard", summary="This month's top creators (opt-in)")
async def leaderboard(
    principal: Viewer,
    db: DbSession,
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
) -> dict[str, Any]:
    month = month or business_date().strftime("%Y-%m")
    board = await _stats(db, "GLOBAL", f"leaderboard:{month}")
    profile = await db.scalar(
        sa.select(CreatorProfile).where(CreatorProfile.tenant_id == principal.require_tenant())
    )
    mine = (await _stats(db, "CREATOR", str(principal.require_tenant()))).get("leaderboard")
    return {
        "month": month,
        "entries": board.get("entries") or [],
        "count": int(board.get("count") or 0),
        "updated_at": board.get("updated_at"),
        "opted_in": bool(profile and profile.leaderboard_opt_in),
        "me": mine if mine and mine.get("month") == month else None,
    }


# ------------------------------------------------------------- referrals ---


@creator_router.get("/creator/referrals", summary="Your referral link and the creators it brought")
async def creator_referrals(principal: Viewer, db: DbSession) -> dict[str, Any]:
    from app.creators.referrals import referral_summary

    return await referral_summary(db, principal.require_tenant())


# ------------------------------------------------------- seller: creators ---


@seller_router.get("/creators/{handle}/reviews", summary="A creator's reviews from sellers")
async def creator_reviews(handle: str, principal: Viewer, db: DbSession) -> dict[str, Any]:
    clean = handle.strip().lstrip("@").lower()
    if not clean or len(clean) > 24:
        raise ValidationError("Not a handle", details={"field": "handle", "reason": "format"})
    with allow_cross_tenant("market trust: a creator's card"):
        profile = await db.scalar(sa.select(CreatorProfile).where(CreatorProfile.handle == clean))
    if profile is None:
        raise NotFoundError("Creator not found")
    stats = await _stats(db, "CREATOR", str(profile.tenant_id))
    return {
        "handle": profile.handle,
        "level": profile.level,
        **_rating(stats),
        "items": await ReviewService(db).about_creator(
            profile.tenant_id, include_test=await viewer_is_test(db, principal)
        ),
    }


__all__ = ["creator_router", "seller_router", "shared_router"]
