"""V6 hire routes (spec §6.4, WP-H2.3).

* ``seller_router`` (SELLER): a direct offer from a rate-card package or custom
  terms (``hire_direct_enabled``), its price before saying yes, funding (ESCROW,
  ``hire.money``).
* ``creator_router`` (CREATOR): accept or decline an offer.
* ``shared_router`` (both): the hires, one hire with its timeline, cancel before a
  draft, DIRECT milestones (the payer marks, the payee confirms).

Accepting a bid is ``POST /v1/hire/bids/{id}/accept`` (``app.api.v1.hire_campaigns``).
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from app.api.deps import DbSession, Principal, SettingsDep
from app.api.v1.hire_access import hire_access
from app.api.v1.market_deals import _counterparts
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import business_date
from app.core.errors import ErrorCode, ForbiddenError, ValidationError
from app.hires.models import Hire, HireEvent, HireMilestone, HireState, Protection
from app.hires.service import MAX_ADVANCE_BPS, HireService, payer_of, side_of
from app.hires.settlement import fee_paisa
from app.hires.terms import AnyTerms
from app.market.deal_models import MarketPromoCode, MarketTrackingLink, Party
from app.tenants.roles import Permission

__all__ = ["creator_router", "hire_view", "seller_router", "shared_router"]

seller_router = APIRouter(prefix="/hires", tags=["hires"])
creator_router = APIRouter(prefix="/hires", tags=["hires"])
shared_router = APIRouter(prefix="/hires", tags=["hires"])

Manager = Annotated[Principal, Depends(hire_access(Permission.HIRE_MANAGE))]
Money = Annotated[Principal, Depends(hire_access(Permission.HIRE_MONEY, Permission.MARKET_MONEY))]
Viewer = Annotated[
    Principal,
    Depends(hire_access((Permission.HIRE_MANAGE, Permission.HIRE_MONEY), Permission.MARKET_VIEW)),
]


async def _direct_on(db: DbSession) -> None:
    if not await FeatureFlagService(db).is_enabled(FlagKey.HIRE_DIRECT_ENABLED):
        raise ForbiddenError(code=ErrorCode.HIRE_DISABLED)


DirectOn = Depends(_direct_on)


def _service(db: DbSession, settings: SettingsDep) -> HireService:
    return HireService(db, settings)


Service = Annotated[HireService, Depends(_service)]


# ----------------------------------------------------------------- views ---


def _milestone_view(row: HireMilestone, side: Party) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "amount_paisa": row.amount_paisa,
        "state": row.state,
        "due_at": row.due_at,
        "trx_ref": row.trx_ref,
        "marked_at": row.marked_at,
        "confirmed_at": row.confirmed_at,
        "refused_at": row.refused_at,
        "i_pay": payer_of(row.kind) is side,
    }


def _event_view(row: HireEvent) -> dict[str, Any]:
    return {
        "event": row.event,
        "actor": row.actor,
        "from": row.from_state,
        "to": row.to_state,
        "at": row.created_at,
    }


async def hire_view(
    db: DbSession,
    service: HireService,
    tenant_id: uuid.UUID,
    rows: list[Hire],
    *,
    detail: bool = False,
) -> list[dict[str, Any]]:
    """Both sides read the hire; each sees its own money (the creator: the net)."""
    if not rows:
        return []
    side = side_of(rows[0], tenant_id)
    others = await _counterparts(db, side, rows)
    links = dict(
        (
            await db.execute(
                sa.select(MarketTrackingLink.id, MarketTrackingLink.code).where(
                    MarketTrackingLink.id.in_([r.link_id for r in rows if r.link_id])
                )
            )
        )
        .tuples()
        .all()
    )
    promos = dict(
        (
            await db.execute(
                sa.select(MarketPromoCode.id, MarketPromoCode.code).where(
                    MarketPromoCode.id.in_([r.promo_id for r in rows if r.promo_id])
                )
            )
        )
        .tuples()
        .all()
    )
    out = []
    for row in rows:
        mine = side_of(row, tenant_id)
        view: dict[str, Any] = {
            "id": row.id,
            "state": row.state,
            "source": row.source,
            "campaign_id": row.campaign_id,
            "bid_id": row.bid_id,
            "title": row.title,
            "format": row.format,
            "platform": row.platform,
            "brief": row.brief,
            "terms": row.terms,
            "pricing_model": row.pricing_model,
            "licence": row.licence,
            "funding_paisa": row.funding_paisa,
            "protection": row.protection,
            "unprotected": row.protection == Protection.DIRECT_UNPROTECTED,
            "advance_paisa": row.advance_paisa,
            "revisions_allowed": row.revisions_allowed,
            "respond_by": row.respond_by if row.state == HireState.OFFERED else None,
            "fund_by": row.fund_by if row.state == HireState.ACCEPTED else None,
            "draft_due_at": row.draft_due_at,
            "publish_from": row.publish_from,
            "publish_by": row.publish_by,
            "accepted_at": row.accepted_at,
            "started_at": row.started_at,
            "ended_at": row.ended_at,
            "ended_by": row.ended_by,
            "end_reason": row.end_reason,
            "listing_id": row.listing_id,
            "v5_contract_id": row.v5_contract_id,
            "thread_id": row.thread_id,
            "link_code": links.get(row.link_id) if row.link_id else None,
            "promo_code": promos.get(row.promo_id) if row.promo_id else None,
            "counterpart": others.get(
                row.creator_tenant_id if mine is Party.SELLER else row.seller_tenant_id, {}
            ),
            "side": mine,
            "version": row.version,
        }
        if mine is Party.SELLER:
            view |= {
                "seller_fee_paisa": row.seller_fee_paisa,
                "total_paisa": row.funding_paisa + row.seller_fee_paisa,
                "reserved_paisa": row.reserved_paisa,
                "refunded_paisa": row.refunded_paisa,
            }
        else:
            fee = fee_paisa(row.funding_paisa, row.creator_fee_bps)
            view |= {
                "creator_fee_bps": row.creator_fee_bps,
                # The most the creator receives (a cap for CPM/CPC), after the fee.
                "net_max_paisa": row.funding_paisa - fee,
            }
        if detail:
            view["timeline"] = [_event_view(e) for e in await service.events(row.id)]
            view["milestones"] = [
                _milestone_view(m, mine) for m in await service.milestones(row.id)
            ]
        out.append(view)
    return out


async def _one(
    db: DbSession, service: HireService, principal: Principal, row: Hire
) -> dict[str, Any]:
    return (await hire_view(db, service, principal.require_tenant(), [row], detail=True))[0]


# ---------------------------------------------------------------- seller ---


class DirectOffer(BaseModel):
    """A rate-card package (``package_id``) or custom terms (``format`` + ``terms``)."""

    model_config = ConfigDict(extra="forbid")

    creator_handle: str = Field(min_length=3, max_length=40)
    package_id: uuid.UUID | None = None
    rush: bool = False
    format: str | None = Field(default=None, max_length=24)
    platform: str | None = Field(default=None, max_length=24)
    terms: dict[str, Any] | None = None
    revisions: int = Field(default=2, ge=0, le=5)
    title: str | None = Field(default=None, min_length=3, max_length=120)
    instructions: str = Field(default="", max_length=2000)
    references: list[HttpUrl] = Field(default_factory=list, max_length=5)
    #: Default: the package's delivery days from today.
    draft_due: date | None = None
    listing_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    accept_unprotected: bool = False
    advance_bps: int = Field(default=MAX_ADVANCE_BPS, ge=0, le=MAX_ADVANCE_BPS)

    @model_validator(mode="after")
    def _one_way(self) -> DirectOffer:
        custom = self.format is not None or self.terms is not None
        if (self.package_id is None) == (not custom) or (
            custom and (self.format is None or self.terms is None)
        ):
            raise ValueError("send a package_id, or a format with terms")
        return self


async def _priced(
    service: HireService, creator_tenant_id: uuid.UUID, body: DirectOffer
) -> tuple[Any, AnyTerms, str, str | None, int | None]:
    if body.package_id is not None:
        package, terms, days = await service.package_terms(
            creator_tenant_id, body.package_id, rush=body.rush
        )
        return package, terms, package.format, package.platform, days
    if body.format is None or body.terms is None:  # pragma: no cover - the validator
        raise ValidationError("Send a format with terms", details={"field": "terms"})
    terms = await service.custom_terms(creator_tenant_id, body.format, body.platform, body.terms)
    return None, terms, body.format, body.platform, None


@seller_router.post("/quote", summary="What a direct hire costs and how it is paid")
async def quote(body: DirectOffer, principal: Manager, service: Service) -> dict[str, Any]:
    creator = await service.creator_for(body.creator_handle)
    _, terms, _, _, days = await _priced(service, creator.tenant_id, body)
    out = await service.quote(principal.require_tenant(), creator.tenant_id, terms)
    return {**out, "terms": terms.dump(), "delivery_days": days}


@seller_router.post(
    "", status_code=201, summary="Offer a creator paid work", dependencies=[DirectOn]
)
async def offer(
    body: DirectOffer, principal: Manager, service: Service, db: DbSession
) -> dict[str, Any]:
    creator = await service.creator_for(body.creator_handle)
    package, terms, fmt, platform, days = await _priced(service, creator.tenant_id, body)
    due = body.draft_due or business_date() + timedelta(days=days or 7)
    row = await service.offer(
        principal.require_tenant(),
        creator.tenant_id,
        user_id=principal.user_id,
        terms=terms,
        fmt=fmt,
        platform=platform,
        draft_due=due,
        instructions=body.instructions,
        title=body.title,
        package=package,
        revisions=body.revisions,
        references=[str(u) for u in body.references],
        listing_id=body.listing_id,
        product_id=body.product_id,
        accept_unprotected=body.accept_unprotected,
        advance_bps=body.advance_bps,
    )
    return await _one(db, service, principal, row)


@seller_router.post("/{hire_id}/fund", summary="Pay for the hire from the wallet (ESCROW)")
async def fund(hire_id: uuid.UUID, principal: Money, service: Service, db: DbSession) -> Any:
    row = await service.fund(await service.get(hire_id, lock=True), actor=str(principal.user_id))
    return await _one(db, service, principal, row)


# --------------------------------------------------------------- creator ---


class Answer(BaseModel):
    #: Required to accept a hire without protected payment (§2.7).
    accept_unprotected: bool = False


class Reason(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


@creator_router.post("/{hire_id}/accept", summary="Take the offer")
async def accept(
    hire_id: uuid.UUID, body: Answer, principal: Manager, service: Service, db: DbSession
) -> dict[str, Any]:
    row = await service.get(hire_id, lock=True)
    await service.accept(row, accept_unprotected=body.accept_unprotected)
    return await _one(db, service, principal, row)


@creator_router.post("/{hire_id}/decline", summary="Say no to the offer")
async def decline(
    hire_id: uuid.UUID, body: Reason, principal: Manager, service: Service, db: DbSession
) -> dict[str, Any]:
    row = await service.decline(await service.get(hire_id, lock=True), body.reason)
    return await _one(db, service, principal, row)


# ---------------------------------------------------------------- shared ---


@shared_router.get("", summary="My hires")
async def list_hires(
    principal: Viewer,
    service: Service,
    db: DbSession,
    state: Annotated[list[HireState] | None, Query()] = None,
    campaign_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    rows = await service.hires(states=state, campaign_id=campaign_id)
    return {"items": await hire_view(db, service, principal.require_tenant(), rows)}


@shared_router.get("/{hire_id}", summary="One hire with its timeline")
async def detail(
    hire_id: uuid.UUID, principal: Viewer, service: Service, db: DbSession
) -> dict[str, Any]:
    return await _one(db, service, principal, await service.get(hire_id))


@shared_router.post("/{hire_id}/cancel", summary="Cancel before a draft is in")
async def cancel(
    hire_id: uuid.UUID, body: Reason, principal: Manager, service: Service, db: DbSession
) -> dict[str, Any]:
    row = await service.get(hire_id, lock=True)
    side = side_of(row, principal.require_tenant())
    await service.cancel(row, side=side, reason=body.reason, actor=str(principal.user_id))
    return await _one(db, service, principal, row)


class Paid(BaseModel):
    trx_ref: str | None = Field(default=None, max_length=40)


class Received(BaseModel):
    received: bool


@shared_router.post("/{hire_id}/milestones/{milestone_id}/paid", summary="I sent this money")
async def mark_paid(
    hire_id: uuid.UUID,
    milestone_id: uuid.UUID,
    body: Paid,
    principal: Money,
    service: Service,
    db: DbSession,
) -> dict[str, Any]:
    row = await service.get(hire_id, lock=True)
    side = side_of(row, principal.require_tenant())
    await service.mark_paid(row, milestone_id, side=side, trx_ref=body.trx_ref)
    return await _one(db, service, principal, row)


@shared_router.post(
    "/{hire_id}/milestones/{milestone_id}/received", summary="Did this money arrive"
)
async def answer_paid(
    hire_id: uuid.UUID,
    milestone_id: uuid.UUID,
    body: Received,
    principal: Money,
    service: Service,
    db: DbSession,
) -> dict[str, Any]:
    row = await service.get(hire_id, lock=True)
    side = side_of(row, principal.require_tenant())
    await service.answer_paid(row, milestone_id, side=side, received=body.received)
    return await _one(db, service, principal, row)
