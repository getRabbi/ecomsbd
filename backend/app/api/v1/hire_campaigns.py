"""V6 campaign routes (spec §6.4, WP-H2.1).

* ``seller_router`` (SELLER, ``hire.manage``, ``hire_campaigns_enabled``): briefs
  and their lifecycle, templates.
* ``seller_bids``: shortlist, counter, decline (WP-H2.2), accept → a hire (WP-H2.3);
  the bid table is a campaign's.
* ``creator_router`` (CREATOR): open campaigns, and the creator's own sealed bids.
* ``admin_router``: briefs held by moderation.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl

from app.admin.models import AdminPermission
from app.admin.service import shop_names
from app.api.deps import DbSession, EntitlementsDep, Principal, SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.api.v1.hire_access import hire_access
from app.api.v1.hires import hire_view
from app.common.audit import AuditAction, record_audit
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.errors import (
    ConflictError,
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.creator_profiles import explore
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.discovery.hire.signals import served
from app.hire_campaigns.bids import MAX_INVITES, BidService, bid_band
from app.hire_campaigns.brief import Brief, templates
from app.hire_campaigns.models import (
    OPEN_BIDS,
    BidState,
    HireCampaign,
    HireCampaignBid,
    HireCampaignItem,
    HireCampaignState,
    SwarmSlot,
)
from app.hire_campaigns.service import HireCampaignService, accepting, creator_view
from app.hire_campaigns.swarm import SwarmService, slot_price, swarm_view
from app.hires.access import hiring_problem
from app.hires.formats import get_formats
from app.hires.service import MAX_ADVANCE_BPS, HireService
from app.hires.terms import parse_terms
from app.market.ai import MarketAi
from app.tenants.roles import Permission

#: ``/v1/campaigns`` is V3.3's SMS campaigns, used by shipped clients, so V6 lives here.
seller_router = APIRouter(prefix="/hire/campaigns", tags=["hire-campaigns"])
creator_router = APIRouter(prefix="/opportunities", tags=["hire-campaigns"])
admin_router = APIRouter(prefix="/admin/hire-campaigns", tags=["admin"], include_in_schema=False)


async def _campaigns_on(db: DbSession) -> None:
    if not await FeatureFlagService(db).is_enabled(FlagKey.HIRE_CAMPAIGNS_ENABLED):
        raise ForbiddenError(code=ErrorCode.HIRE_DISABLED)


CampaignsOn = Depends(_campaigns_on)
Seller = Annotated[Principal, Depends(hire_access(Permission.HIRE_MANAGE))]
#: WP "Two personas": a creator waiting for approval browses briefs; applying needs it.
CreatorViewer = Annotated[
    Principal,
    Depends(hire_access(Permission.HIRE_MANAGE, Permission.MARKET_VIEW, building=True)),
]


def _service(
    db: DbSession, settings: SettingsDep, entitlements: EntitlementsDep
) -> HireCampaignService:
    return HireCampaignService(db, settings, entitlements=entitlements, ai=MarketAi(db, settings))


Service = Annotated[HireCampaignService, Depends(_service)]


def _view(row: HireCampaign, items: list[HireCampaignItem] | None = None) -> dict[str, Any]:
    return {
        "id": row.id,
        "title": row.title,
        "state": row.state,
        "accepting": accepting(row),
        "objective": row.objective,
        "visibility": row.visibility,
        "pricing_mode": row.pricing_mode,
        "budget_paisa": row.budget_paisa,
        "per_creator_max_paisa": row.per_creator_max_paisa,
        "apply_until": row.apply_until,
        "published_at": row.published_at,
        # Support's words when it rejected the brief; the rule that held it stays internal.
        "rejected_reason": row.moderation_reason
        if row.state == HireCampaignState.REJECTED
        else None,
        "version": row.version,
        "swarm": _swarm_money(row),
        **({"brief": row.brief, "items": [_item(i) for i in items]} if items is not None else {}),
    }


def _swarm_money(row: HireCampaign) -> dict[str, Any] | None:
    """The seller's view of a swarm: the slots and where the money is (H4)."""
    view = swarm_view(row)
    if view is None:
        return None
    return {
        **view,
        "fee_bps": row.swarm_fee_bps,
        "funded_paisa": row.swarm_funded_paisa,
        "unassigned_paisa": row.swarm_pool_paisa,
        "refunded_paisa": row.swarm_refunded_paisa,
    }


def _item(row: HireCampaignItem) -> dict[str, Any]:
    return {
        "id": row.id,
        "format": row.format,
        "platforms": list(row.platforms or []),
        "product_id": row.product_id,
        "listing_id": row.listing_id,
    }


@seller_router.get("/templates", summary="Starting briefs", dependencies=[CampaignsOn])
async def list_templates(principal: Seller) -> dict[str, Any]:
    return {"items": templates()}


@seller_router.get("/formats", summary="The placement formats", dependencies=[CampaignsOn])
async def list_formats(principal: Seller) -> dict[str, Any]:
    """The catalogue the brief wizard offers (the creator's copy is ``/v1/hire-formats``)."""
    return {"items": [f.as_dict() for f in get_formats().formats]}


@seller_router.get("/hiring", summary="May this shop hire now", dependencies=[CampaignsOn])
async def hiring(principal: Seller, db: DbSession, settings: SettingsDep) -> dict[str, Any]:
    """Asked before a brief is written: without protected payment a new shop may post and
    take bids, but hire for paid work only from ``hire_from``."""
    found = await hiring_problem(db, settings, principal.require_tenant())
    problem, hire_from = found or (None, None)
    return {"problem": problem, "hire_from": hire_from}


@seller_router.get("", summary="My campaigns", dependencies=[CampaignsOn])
async def list_campaigns(
    principal: Seller, service: Service, state: Annotated[HireCampaignState | None, Query()] = None
) -> dict[str, Any]:
    return {"items": [_view(r) for r in await service.all(state=state)]}


@seller_router.post("", status_code=201, summary="Save a draft brief", dependencies=[CampaignsOn])
async def create(brief: Brief, principal: Seller, service: Service) -> dict[str, Any]:
    row = await service.create(principal.require_tenant(), brief)
    return _view(row, await service.items(row.id))


@seller_router.get("/{campaign_id}", summary="One campaign", dependencies=[CampaignsOn])
async def detail(campaign_id: uuid.UUID, principal: Seller, service: Service) -> dict[str, Any]:
    row = await service.get(campaign_id)
    return _view(row, await service.items(row.id))


@seller_router.put("/{campaign_id}", summary="Replace a draft brief", dependencies=[CampaignsOn])
async def update(
    campaign_id: uuid.UUID, brief: Brief, principal: Seller, service: Service
) -> dict[str, Any]:
    row = await service.update(await service.get(campaign_id), brief)
    return _view(row, await service.items(row.id))


class ExtendBody(BaseModel):
    apply_until: AwareDatetime


@seller_router.patch("/{campaign_id}", summary="Give creators longer", dependencies=[CampaignsOn])
async def extend(
    campaign_id: uuid.UUID, body: ExtendBody, principal: Seller, service: Service
) -> dict[str, Any]:
    until: datetime = body.apply_until
    return _view(await service.extend(await service.get(campaign_id), until))


@seller_router.post("/{campaign_id}/publish", summary="Publish", dependencies=[CampaignsOn])
async def publish(campaign_id: uuid.UUID, principal: Seller, service: Service) -> dict[str, Any]:
    return _view(await service.publish(await service.get(campaign_id)))


# Closing and cancelling stay possible with campaigns switched off (kill switch).
@seller_router.post("/{campaign_id}/close", summary="Stop taking applications")
async def close(campaign_id: uuid.UUID, principal: Seller, service: Service) -> dict[str, Any]:
    return _view(await service.close(await service.get(campaign_id)))


@seller_router.post("/{campaign_id}/cancel", summary="Cancel before any funded hire")
async def cancel(campaign_id: uuid.UUID, principal: Seller, service: Service) -> dict[str, Any]:
    return _view(await service.cancel(await service.get(campaign_id)))


# ------------------------------------------------------- bids (WP-H2.2) ---


class BidBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    platform: str | None = Field(default=None, max_length=24)
    #: Bidding briefs only; a fixed-price brief sets them.
    terms: dict[str, Any] | None = None
    delivery_date: date | None = None
    revisions: int = Field(default=2, ge=0, le=5)
    pitch: str = Field(min_length=10, max_length=1000)
    samples: list[HttpUrl] = Field(default_factory=list, max_length=5)


class BidEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms: dict[str, Any] | None = None
    delivery_date: date | None = None
    revisions: int | None = Field(default=None, ge=0, le=5)
    pitch: str | None = Field(default=None, min_length=10, max_length=1000)
    samples: list[HttpUrl] | None = Field(default=None, max_length=5)


class CounterBody(BaseModel):
    terms: dict[str, Any]
    message: str | None = Field(default=None, max_length=500)


class DeclineBody(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class InviteBody(BaseModel):
    handles: list[Annotated[str, Field(min_length=3, max_length=40)]] = Field(
        min_length=1, max_length=MAX_INVITES
    )
    note: str | None = Field(default=None, max_length=300)


def _bids(db: DbSession, settings: SettingsDep) -> BidService:
    return BidService(db, settings)


Bids = Annotated[BidService, Depends(_bids)]
CreatorManager = Annotated[Principal, Depends(hire_access(Permission.HIRE_MANAGE))]


async def _bid_view(bids: BidService, row: HireCampaignBid) -> dict[str, Any]:
    counter = await bids.open_counter(row.id) if row.state == BidState.COUNTERED else None
    return {
        "id": row.id,
        "campaign_id": row.campaign_id,
        "item_id": row.item_id,
        "kind": row.kind,
        "format": row.format,
        "platform": row.platform,
        "terms": row.terms,
        "pricing_model": row.pricing_model,
        "funding_paisa": row.funding_paisa,
        "delivery_date": row.delivery_date,
        "revisions": row.revisions,
        "pitch": row.pitch,
        "samples": list(row.samples or []),
        "state": row.state,
        "can_edit": row.edit_count < 1,
        "agreed_at": row.agreed_at,
        "decline_reason": row.decline_reason,
        "hire_id": row.hire_id,
        "created_at": row.created_at,
        "counter": (
            {"terms": counter.terms, "message": counter.message, "expires_at": counter.expires_at}
            if counter
            else None
        ),
    }


@seller_router.get(
    "/{campaign_id}/dashboard", summary="Results per hire: views, clicks, orders, spend"
)
async def dashboard(
    campaign_id: uuid.UUID, principal: Seller, service: Service, db: DbSession
) -> dict[str, Any]:
    """Live campaign dashboard (spec §5): readable even after the campaigns flag is off."""
    from app.api.v1.market_deals import _counterparts
    from app.hires.dashboard import campaign_dashboard
    from app.market.deal_models import Party

    campaign = await service.get(campaign_id)
    hires = await HireService(db, service.settings).hires(campaign_id=campaign.id)
    cards = await _counterparts(db, Party.SELLER, hires) if hires else {}
    return {"campaign_id": campaign.id, **await campaign_dashboard(db, hires, cards)}


@seller_router.get("/{campaign_id}/slots", summary="Who took the swarm's slots")
async def swarm_slots(
    campaign_id: uuid.UUID, principal: Seller, service: Service, settings: SettingsDep
) -> dict[str, Any]:
    row = await service.get(campaign_id)
    slots = await SwarmService(service.db, settings).slots(row.id)
    handles = await _handles(service.db, [s.creator_tenant_id for s in slots])
    return {
        "swarm": _swarm_money(row),
        "items": [{**_slot(s), "handle": handles.get(s.creator_tenant_id)} for s in slots],
    }


async def _handles(db: Any, tenant_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not tenant_ids:
        return {}
    with allow_cross_tenant("swarm slots: the creators' public handles"):
        rows = await db.execute(
            sa.select(CreatorProfile.tenant_id, CreatorProfile.handle).where(
                CreatorProfile.tenant_id.in_(tenant_ids)
            )
        )
    return dict(rows.tuples().all())


class BudgetAdviceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_paisa: int = Field(gt=0, le=10_000_000_000)
    format: str = Field(max_length=24)
    platforms: list[Annotated[str, Field(max_length=24)]] = Field(min_length=1, max_length=7)
    category: str | None = Field(default=None, max_length=60)


@seller_router.post("/advice", summary="What a budget buys (H5 §4.2)", dependencies=[CampaignsOn])
async def budget_advice(body: BudgetAdviceBody, principal: Seller, db: DbSession) -> dict[str, Any]:
    """Creators at the typical price, views P10–P90, clicks, orders. Advice only."""
    from app.discovery.hire.advice import budget_advice as advise

    if get_formats().get(body.format) is None:
        raise ValidationError(details={"field": "format", "reason": "unknown"})
    return await advise(
        db,
        principal.require_tenant(),
        budget_paisa=body.budget_paisa,
        fmt=body.format,
        platforms=list(dict.fromkeys(body.platforms)),
        category=body.category,
    )


@seller_router.get("/{campaign_id}/bids", summary="The bid table", dependencies=[CampaignsOn])
async def bid_table(
    campaign_id: uuid.UUID,
    principal: Seller,
    service: Service,
    bids: Bids,
    db: DbSession,
    sort: Annotated[Literal["newest", "value", "price", "views"], Query()] = "newest",
) -> dict[str, Any]:
    """Each bid with the creator's public card, the predicted views of what they offer
    (P10–P90 of the placement) and, while the bid is open, its Value Score (H5)."""
    from app.discovery.hire.bidscore import score_bids, sort_bids

    campaign = await service.get(campaign_id)
    rows = await bids.bids(campaign_id=campaign_id)
    items = await service.items(campaign_id)
    scored = await score_bids(db, service.settings, campaign, items, rows)
    handles = [p.handle for p in scored.people.values() if p.handle]
    cards = {c.handle: c for c in await explore.load(db, handles=handles)}
    out = []
    for row in sort_bids(rows, scored, sort):
        who = scored.people.get(row.creator_tenant_id)
        card = cards.get((who.handle if who else None) or "")
        score = scored.scores.get(row.id)
        creator = {
            "handle": (who.handle or None) if who else None,
            "display_name": card.display_name if card else None,
            "level": card.level if card else None,
            "rating": card.rating if card else None,
            "rating_avg": card.rating_avg if card else None,
            "reviews": card.reviews if card else 0,
            "median_views": card.median_views(row.platform) if card else None,
            "verified": card.proven(row.platform) if card else False,
        }
        out.append(
            {
                **await _bid_view(bids, row),
                "creator": creator,
                "prediction": scored.predictions.get(row.id),
                "value": score.as_dict() if score else None,
            }
        )
    return {"items": out, "objective": campaign.objective}


@seller_router.get(
    "/{campaign_id}/team-suggestion",
    summary="The best team a budget buys (H5 §4.5)",
    dependencies=[CampaignsOn],
)
async def team_suggestion(
    campaign_id: uuid.UUID,
    principal: Seller,
    service: Service,
    bids: Bids,
    db: DbSession,
    budget: Annotated[int | None, Query(gt=0, le=10_000_000_000)] = None,
) -> dict[str, Any]:
    """Among the open bids, by Value Score and audience overlap; ``budget`` in paisa
    (default: what the brief has left). A swarm takes no bids, so its team is who to
    invite at the slot price. A suggestion: nothing is hired here."""
    from app.discovery.hire.bidscore import remaining_budget, score_bids

    campaign = await service.get(campaign_id)
    rows = await bids.bids(campaign_id=campaign_id)
    items = await service.items(campaign_id)
    if campaign.pricing_mode == "SWARM":
        return await _swarm_team(service, campaign, items, budget)
    scored = await score_bids(db, service.settings, campaign, items, rows)
    budget_paisa = budget if budget is not None else await remaining_budget(db, campaign)
    team = scored.team(rows, budget_paisa)
    by_id = {str(r.id): r for r in rows}
    members = []
    for ident in team.ids:
        row = by_id[ident]
        who = scored.people.get(row.creator_tenant_id)
        prediction = scored.predictions[row.id] or {}
        members.append(
            {
                "bid_id": row.id,
                "handle": who.handle if who else None,
                "display_name": who.name if who else None,
                "platform": row.platform,
                "format": row.format,
                "funding_paisa": row.funding_paisa,
                "views": {k: prediction[k] for k in ("p10", "median", "p90")},
                "value": scored.scores[row.id].as_dict(),
            }
        )
    open_bids = sum(1 for r in rows if r.state in OPEN_BIDS)
    return {
        "source": "BIDS",
        "budget_paisa": budget_paisa,
        "total_paisa": team.price_paisa,
        "left_paisa": budget_paisa - team.price_paisa,
        #: The part of the members' value lost to audiences they share.
        "overlap_bps": round((1 - team.value / team.alone) * 10_000) if team.alone else 0,
        "members": members,
        "open_bids": open_bids,
        "scored_bids": len(scored.scores),
    }


async def _swarm_team(
    service: HireCampaignService,
    campaign: HireCampaign,
    items: list[HireCampaignItem],
    budget: int | None,
) -> dict[str, Any]:
    from app.discovery.hire.match import recommended
    from app.discovery.hire.team import Candidate, celf

    # A draft has its slots only in the brief: they are written when it opens.
    slots = campaign.slots if campaign.slots is not None else int(campaign.brief.get("slots") or 0)
    price = slot_price(campaign)
    open_paisa = price * max(0, slots - campaign.slots_filled)
    budget_paisa = min(budget, open_paisa) if budget is not None else open_paisa
    people = await recommended(service.db, service.settings, campaign, items, limit=100)
    by_id = {str(p.tenant_id): p for p in people if p.value is not None and not p.invite_capped}
    team = celf(
        [
            Candidate(
                id=key,
                creator=key,
                value=p.value.value if p.value else 0.0,
                price_paisa=price,
                platform=p.platform,
                niches=tuple(p.row.niches),
                districts=tuple(p.districts),
            )
            for key, p in by_id.items()
        ],
        budget_paisa,
    )
    members = []
    for key in team.ids:
        p = by_id[key]
        prediction = p.prediction or {}
        members.append(
            {
                "bid_id": None,
                "handle": p.row.handle,
                "display_name": p.row.display_name,
                "platform": p.platform,
                "format": p.format,
                "funding_paisa": price,
                "views": {k: prediction[k] for k in ("p10", "median", "p90")},
                "value": p.value.as_dict() if p.value else None,
            }
        )
    return {
        "source": "CREATORS",
        "budget_paisa": budget_paisa,
        "total_paisa": team.price_paisa,
        "left_paisa": budget_paisa - team.price_paisa,
        "overlap_bps": round((1 - team.value / team.alone) * 10_000) if team.alone else 0,
        "members": members,
        "open_bids": 0,
        "scored_bids": len(by_id),
    }


@seller_router.get(
    "/{campaign_id}/recommended-creators",
    summary="Who suits this brief (H5 §4.4)",
    dependencies=[CampaignsOn],
)
async def recommended_creators(
    campaign_id: uuid.UUID, principal: Seller, service: Service
) -> dict[str, Any]:
    """Creators who meet every requirement and are not on the brief yet, best first;
    only what they publish, and what they would cost and reach."""
    from app.discovery.hire.match import recommended

    campaign = await service.get(campaign_id)
    people = await recommended(
        service.db, service.settings, campaign, await service.items(campaign_id)
    )
    return served() | {"items": [p.view() for p in people], "can_invite": accepting(campaign)}


class InviteTopBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(default=10, ge=1, le=10)
    note: str | None = Field(default=None, max_length=300)


@seller_router.post(
    "/{campaign_id}/invite-top",
    summary="Invite the best recommended creators",
    dependencies=[CampaignsOn],
)
async def invite_top(
    campaign_id: uuid.UUID, body: InviteTopBody, principal: Seller, service: Service
) -> dict[str, Any]:
    from app.discovery.hire.match import invite_top as run

    campaign = await service.get(campaign_id)
    if not accepting(campaign):
        raise ConflictError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": campaign.state})
    return await run(
        service.db,
        service.settings,
        campaign,
        await service.items(campaign_id),
        count=body.count,
        note=body.note,
    )


@seller_router.post("/{campaign_id}/invites", summary="Invite creators", dependencies=[CampaignsOn])
async def invite(
    campaign_id: uuid.UUID, body: InviteBody, principal: Seller, service: Service, bids: Bids
) -> dict[str, Any]:
    return await bids.invite(await service.get(campaign_id), body.handles, body.note)


seller_bids = APIRouter(prefix="/hire/bids", tags=["hire-campaigns"])


@seller_bids.post("/{bid_id}/shortlist", summary="Shortlist a bid")
async def shortlist(
    bid_id: uuid.UUID, principal: Seller, bids: Bids, on: Annotated[bool, Query()] = True
) -> dict[str, Any]:
    return await _bid_view(bids, await bids.shortlist(await bids.get(bid_id), on))


@seller_bids.post("/{bid_id}/counter", summary="Offer other terms", dependencies=[CampaignsOn])
async def counter(
    bid_id: uuid.UUID, body: CounterBody, principal: Seller, bids: Bids
) -> dict[str, Any]:
    row = await bids.get(bid_id)
    await bids.counter(row, terms=body.terms, message=body.message, user_id=principal.user_id)
    return await _bid_view(bids, row)


class AcceptBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: The seller's deal that pays the commission of a CPA or hybrid bid.
    listing_id: uuid.UUID | None = None
    #: Required when the hire would run without protected payment (§2.7).
    accept_unprotected: bool = False
    advance_bps: int = Field(default=MAX_ADVANCE_BPS, ge=0, le=MAX_ADVANCE_BPS)


@seller_bids.get("/{bid_id}/quote", summary="What hiring on this bid costs")
async def bid_quote(
    bid_id: uuid.UUID, principal: Seller, bids: Bids, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    row = await bids.get(bid_id)
    hires = HireService(db, settings)
    return await hires.quote(row.seller_tenant_id, row.creator_tenant_id, parse_terms(row.terms))


@seller_bids.post(
    "/{bid_id}/accept", status_code=201, summary="Hire on this bid", dependencies=[CampaignsOn]
)
async def accept_bid(
    bid_id: uuid.UUID,
    body: AcceptBody,
    principal: Seller,
    bids: Bids,
    db: DbSession,
    settings: SettingsDep,
) -> dict[str, Any]:
    await bids.get(bid_id)  # party-scoped: another shop's bid is 404
    hires = HireService(db, settings)
    row = await hires.from_bid(
        bid_id,
        user_id=principal.user_id,
        listing_id=body.listing_id,
        accept_unprotected=body.accept_unprotected,
        advance_bps=body.advance_bps,
    )
    return (await hire_view(db, hires, principal.require_tenant(), [row], detail=True))[0]


@seller_bids.post("/{bid_id}/decline", summary="Decline a bid")
async def decline(
    bid_id: uuid.UUID, body: DeclineBody, principal: Seller, bids: Bids
) -> dict[str, Any]:
    return await _bid_view(bids, await bids.decline(await bids.get(bid_id), body.reason))


# -------------------------------------------------------------- creator ---


@creator_router.get("", summary="Campaigns I could work on", dependencies=[CampaignsOn])
async def opportunities(principal: CreatorViewer, bids: Bids) -> dict[str, Any]:
    """Ranked for this creator (H5 §4.4): invitations first, then the briefs that suit
    them, then the ones they answered, then the ones they may not take and why."""
    from app.discovery.hire.match import opportunities as feed

    rows = await feed(bids.db, bids.settings, principal.require_tenant())
    return served() | {
        "items": [
            {
                **creator_view(o.campaign),
                "reasons": o.reasons,
                "fit": fit,
                "bids": bid_band(o.bids),
                "invited": o.invited,
                "answered": o.answered,
            }
            for o, fit in rows
        ]
    }


@creator_router.get("/bids/mine", summary="My applications and bids")
async def my_bids(principal: CreatorViewer, bids: Bids) -> dict[str, Any]:
    rows = await bids.bids()
    with allow_cross_tenant("my bids: what each campaign is called"):
        briefs = dict(
            (
                await bids.db.execute(
                    sa.select(HireCampaign.id, HireCampaign.brief).where(
                        HireCampaign.id.in_({row.campaign_id for row in rows})
                    )
                )
            )
            .tuples()
            .all()
        )
    return {
        "items": [
            await _bid_view(bids, row)
            | {"title": str((briefs.get(row.campaign_id) or {}).get("title") or "")}
            for row in rows
        ]
    }


@creator_router.get("/{campaign_id}", summary="A campaign's brief", dependencies=[CampaignsOn])
async def opportunity(
    campaign_id: uuid.UUID, principal: CreatorViewer, bids: Bids
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    row, items = await bids.campaign_for_creator(campaign_id, tenant_id)
    return {
        **creator_view(row),
        "items": [
            {"id": i.id, "format": i.format, "platforms": list(i.platforms or [])} for i in items
        ],
        "reasons": await bids.reasons(row, tenant_id),
        "my_bids": [await _bid_view(bids, b) for b in await bids.bids(campaign_id=row.id)],
        "my_slot": await _my_slot(bids.db, row.id, tenant_id),
    }


async def _my_slot(db: Any, campaign_id: uuid.UUID, tenant_id: uuid.UUID) -> dict[str, Any] | None:
    """The creator's own place in a swarm (a party row: theirs only)."""
    slot = await db.scalar(
        sa.select(SwarmSlot)
        .where(
            SwarmSlot.campaign_id == campaign_id,
            SwarmSlot.creator_tenant_id == tenant_id,
            SwarmSlot.state == "FILLED",
        )
        .limit(1)
    )
    return _slot(slot) if slot is not None else None


@creator_router.get(
    "/{campaign_id}/advice",
    summary="Fair range for me on this brief (H5 §4.2)",
    dependencies=[CampaignsOn],
)
async def bid_advice(
    campaign_id: uuid.UUID,
    principal: CreatorViewer,
    bids: Bids,
    platform: Annotated[str, Query(max_length=24)],
    item_id: Annotated[uuid.UUID | None, Query()] = None,
) -> dict[str, Any]:
    """Predicted views, the CPM band and the fair range for the creator's own channel,
    and how often past bids inside and above such a range were hired. Advice only."""
    from app.discovery.hire.advice import bid_advice as advise

    tenant_id = principal.require_tenant()
    _row, items = await bids.campaign_for_creator(campaign_id, tenant_id)
    item = next((i for i in items if item_id is None or i.id == item_id), None)
    if item is None:
        raise NotFoundError()
    if item.platforms and platform not in item.platforms:
        raise ValidationError(details={"field": "platform", "reason": "not_in_brief"})
    return {"item_id": item.id, **await advise(bids.db, tenant_id, item.format, platform)}


@creator_router.post(
    "/{campaign_id}/bids", status_code=201, summary="Apply or bid", dependencies=[CampaignsOn]
)
async def submit_bid(
    campaign_id: uuid.UUID, body: BidBody, principal: CreatorManager, bids: Bids
) -> dict[str, Any]:
    row = await bids.submit(
        campaign_id,
        principal.require_tenant(),
        item_id=body.item_id,
        platform=body.platform,
        terms=body.terms,
        delivery_date=body.delivery_date,
        revisions=body.revisions,
        pitch=body.pitch,
        samples=[str(u) for u in body.samples],
    )
    return await _bid_view(bids, row)


class JoinBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: str | None = Field(default=None, max_length=24)


async def _swarm_on(db: DbSession) -> None:
    if not await FeatureFlagService(db).is_enabled(FlagKey.HIRE_SWARM_ENABLED):
        raise ForbiddenError(code=ErrorCode.HIRE_DISABLED, details={"feature": "swarm"})


SwarmOn = Depends(_swarm_on)


def _slot(row: SwarmSlot) -> dict[str, Any]:
    return {
        "id": row.id,
        "position": row.position,
        "platform": row.platform,
        "state": row.state,
        "hire_id": row.hire_id,
        "joined_at": row.joined_at,
        "released_at": row.released_at,
    }


@creator_router.post(
    "/{campaign_id}/join",
    status_code=201,
    summary="Take a swarm slot: hired and paid for at once",
    dependencies=[CampaignsOn, SwarmOn],
)
async def join_swarm(
    campaign_id: uuid.UUID,
    body: JoinBody,
    principal: CreatorManager,
    db: DbSession,
    settings: SettingsDep,
) -> dict[str, Any]:
    slot, hire = await SwarmService(db, settings).join(
        campaign_id, principal.require_tenant(), platform=body.platform, user_id=principal.user_id
    )
    hires = HireService(db, settings)
    view = (await hire_view(db, hires, principal.require_tenant(), [hire], detail=True))[0]
    return {"slot": _slot(slot), "hire": view}


@creator_router.patch("/bids/{bid_id}", summary="Change my bid once", dependencies=[CampaignsOn])
async def edit_bid(
    bid_id: uuid.UUID, body: BidEdit, principal: CreatorManager, bids: Bids
) -> dict[str, Any]:
    row = await bids.edit(
        await bids.get(bid_id),
        terms=body.terms,
        delivery_date=body.delivery_date,
        revisions=body.revisions,
        pitch=body.pitch,
        samples=[str(u) for u in body.samples] if body.samples is not None else None,
    )
    return await _bid_view(bids, row)


@creator_router.post("/bids/{bid_id}/withdraw", summary="Withdraw my bid")
async def withdraw_bid(bid_id: uuid.UUID, principal: CreatorManager, bids: Bids) -> dict[str, Any]:
    return await _bid_view(bids, await bids.withdraw(await bids.get(bid_id)))


class CounterAnswer(BaseModel):
    accept: bool


@creator_router.post("/bids/{bid_id}/counter", summary="Accept or decline the seller's terms")
async def answer_counter(
    bid_id: uuid.UUID, body: CounterAnswer, principal: CreatorManager, bids: Bids
) -> dict[str, Any]:
    row = await bids.answer_counter(await bids.get(bid_id), accept=body.accept)
    return await _bid_view(bids, row)


# ---------------------------------------------------------------- admin ---


class Decision(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@admin_router.get("/funnel", summary="Seen, opened, asked, hired per list (H6)")
async def hire_funnel(
    admin: CurrentAdmin, db: AdminDb, days: Annotated[int, Query(ge=1, le=180)] = 30
) -> dict[str, Any]:
    from app.discovery.hire.signals import funnel

    admin.require(AdminPermission.MARKET_MODERATE)
    return {"days": days, "items": await funnel(db, days=days)}


@admin_router.get("/benchmarks", summary="Price benchmarks from market data (H5)")
async def benchmarks(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    """Read only: the nightly job fills the cells from published rate cards, accepted
    bids and settled hires; a cell answers from ``min_data_points``."""
    from app.discovery.hire.prices import MIN_DATA_POINTS, WEIGHTS, load_cells

    admin.require(AdminPermission.MARKET_MODERATE)
    cells = await load_cells(db)
    return {
        "min_data_points": MIN_DATA_POINTS,
        "weights": dict(WEIGHTS),
        "cells": [
            {
                "platform": r.platform,
                "format": r.format,
                "tier": r.tier,
                "niche": r.niche,
                "data_points": r.n,
                "answers": r.n >= MIN_DATA_POINTS,
                "cpm_p25_paisa": r.cpm_p25_paisa,
                "cpm_median_paisa": r.cpm_median_paisa,
                "cpm_p75_paisa": r.cpm_p75_paisa,
                "raw_median_paisa": r.raw_median_paisa,
                "computed_at": r.computed_at,
            }
            for r in sorted(cells.values(), key=lambda r: (r.platform, r.format, r.tier, r.niche))
        ],
    }


@admin_router.get("/moderation", summary="Briefs waiting for review")
async def moderation(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    found = await db.scalars(
        sa.select(HireCampaign)
        .where(HireCampaign.state == HireCampaignState.PENDING_REVIEW)
        .order_by(HireCampaign.updated_at)
        .limit(100)
    )
    rows = found.all()
    return {
        "items": [
            {
                "id": r.id,
                "tenant_id": r.tenant_id,
                "held_by": r.moderation_reason,
                "brief": r.brief,
                "updated_at": r.updated_at,
            }
            for r in rows
        ],
        "shops": await shop_names(db, (r.tenant_id for r in rows)),
    }


async def _decide(
    campaign_id: uuid.UUID, approve: bool, body: Decision, admin: Any, db: Any, settings: Any
) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    service = HireCampaignService(db, settings)
    row = await service.decide(await service.get(campaign_id), approve=approve, reason=body.reason)
    await record_audit(
        db,
        AuditAction.ADMIN_HIRE_CAMPAIGN_DECIDED,
        entity_type="hire_campaigns",
        entity_id=row.id,
        reason=body.reason,
        context={"approve": approve, "admin": admin.label},
        tenant_id=row.tenant_id,
    )
    return {"id": row.id, "state": row.state}


@admin_router.post("/{campaign_id}/approve", summary="Open a held brief")
async def approve(
    campaign_id: uuid.UUID, body: Decision, admin: CurrentAdmin, db: AdminDb, settings: SettingsDep
) -> dict[str, Any]:
    return await _decide(campaign_id, True, body, admin, db, settings)


@admin_router.post("/{campaign_id}/reject", summary="Reject a held brief, with a reason")
async def reject(
    campaign_id: uuid.UUID, body: Decision, admin: CurrentAdmin, db: AdminDb, settings: SettingsDep
) -> dict[str, Any]:
    return await _decide(campaign_id, False, body, admin, db, settings)
