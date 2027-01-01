"""V6 hire routes (spec §6.4, WP-H2.3).

* ``seller_router`` (SELLER): a direct offer from a rate-card package or custom
  terms (``hire_direct_enabled``), its price before saying yes, funding (ESCROW,
  ``hire.money``); approve a draft or ask for changes, confirm a post (H3.1).
* ``creator_router`` (CREATOR): accept or decline an offer; images, drafts, UGC
  files and the live link (H3.1).
* ``shared_router`` (both): the hires, one hire with its timeline, cancel before a
  draft, DIRECT milestones (the payer marks, the payee confirms).

Accepting a bid is ``POST /v1/hire/bids/{id}/accept`` (``app.api.v1.hire_campaigns``).
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from app.api.deps import DbSession, Principal, SettingsDep
from app.api.v1.hire_access import hire_access, social_errors
from app.api.v1.market_deals import _counterparts
from app.common.audit import AuditAction, record_audit
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import business_date
from app.core.config import Settings
from app.core.errors import (
    AppError,
    ConflictError,
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.creators.receive import read_receive_method
from app.disputes.models import MarketDispute
from app.hires.deliverables import MAX_IMAGES, MAX_UPLOAD_BYTES, DeliverableService
from app.hires.disputes import HireDisputes
from app.hires.models import (
    DeliverableState,
    Hire,
    HireDeliverable,
    HireDraftNote,
    HireEvent,
    HireMilestone,
    HireState,
    MilestoneKind,
    MilestoneState,
    Protection,
)
from app.hires.money import HireMoney, hire_settlement, kill_fee_base, settlement_view
from app.hires.result_card import ResultCards
from app.hires.reviews import HireReviews
from app.hires.service import MAX_ADVANCE_BPS, HireService, payer_of, side_of
from app.hires.settlement import fee_paisa, settle_due, share_paisa
from app.hires.terms import AnyTerms, parse_terms
from app.market.deal_models import MarketPromoCode, MarketTrackingLink, Party
from app.metrics.models import FlagState, MetricFlag, MetricSnapshot
from app.social.port import withheld_from_shops
from app.tenants.roles import Permission

__all__ = ["creator_router", "hire_view", "seller_router", "shared_router"]

seller_router = APIRouter(prefix="/hires", tags=["hires"])
creator_router = APIRouter(prefix="/hires", tags=["hires"])
shared_router = APIRouter(prefix="/hires", tags=["hires"])

Manager = Annotated[Principal, Depends(hire_access(Permission.HIRE_MANAGE))]
Money = Annotated[Principal, Depends(hire_access(Permission.HIRE_MONEY, Permission.MARKET_MONEY))]
#: Reading: also with paid hires switched off, for a workspace that already has one.
Viewer = Annotated[
    Principal,
    Depends(
        hire_access(
            (Permission.HIRE_MANAGE, Permission.HIRE_MONEY),
            Permission.MARKET_VIEW,
            own_hires=True,
        )
    ),
]


async def _direct_on(db: DbSession) -> None:
    if not await FeatureFlagService(db).is_enabled(FlagKey.HIRE_DIRECT_ENABLED):
        raise ForbiddenError(code=ErrorCode.HIRE_DISABLED)


DirectOn = Depends(_direct_on)


def _service(db: DbSession, settings: SettingsDep) -> HireService:
    return HireService(db, settings)


Service = Annotated[HireService, Depends(_service)]


def _deliverables(db: DbSession, settings: SettingsDep) -> DeliverableService:
    return DeliverableService(db, settings)


Deliverables = Annotated[DeliverableService, Depends(_deliverables)]


# ----------------------------------------------------------------- views ---

#: Long enough for an open hire page; presigning is local (no bucket round trip).
_IMAGE_URL_SECONDS = 3600


async def _image_urls(settings: Settings, keys: list[str] | None) -> list[dict[str, str]]:
    if not keys or not settings.r2_configured:
        return [{"key": k, "url": ""} for k in keys or []]
    from app.common.object_storage import ObjectStorage

    storage = ObjectStorage(settings)
    return [
        {"key": k, "url": await storage.presigned_get_url(k, expires_seconds=_IMAGE_URL_SECONDS)}
        for k in keys
        if k.startswith("hires/")
    ]


async def deliverable_view(
    settings: Settings, hire: Hire, row: HireDeliverable | None
) -> dict[str, Any] | None:
    """Both sides see the same deliverable: links, rounds, dates, the live check."""
    if row is None:
        return None
    late_from = None
    if row.state == DeliverableState.APPROVED and row.publish_due_at is not None:
        late_from = row.publish_due_at + timedelta(days=settings.hire_publish_late_days)
    return {
        "id": row.id,
        "state": row.state,
        "format": row.format,
        "platform": row.platform,
        "draft_url": row.draft_url,
        "draft_images": await _image_urls(settings, row.draft_images),
        "draft_note": row.draft_note,
        "draft_submitted_at": row.draft_submitted_at,
        "review_due_at": row.review_due_at,
        "revision_count": row.revision_count,
        "revisions_left": max(0, hire.revisions_allowed - row.revision_count),
        "revision_note": row.revision_note,
        "timestamps": row.timestamps,
        "approved_at": row.approved_at,
        "approved_by": row.approved_by,
        "publish_due_at": row.publish_due_at,
        "late_cancel_from": late_from,
        "files_url": row.files_url,
        "files_delivered_at": row.files_delivered_at,
        "published_url": row.published_url,
        "published_at": row.published_at,
        "published_late": row.published_late,
        "disclosure_confirmed": row.disclosure_confirmed,
        "keep_live_until": row.keep_live_until,
        "live_check": row.live_check,
        "live_check_due_at": row.live_check_due_at,
        "live_checked_at": row.live_checked_at,
        "fix_by": row.fix_by,
        "seller_confirm_due_at": row.seller_confirm_due_at,
        "seller_confirmed_at": row.seller_confirmed_at,
        "seller_confirmed_by": row.seller_confirmed_by,
        "evidence": await _image_urls(settings, row.evidence),
        "version": row.version,
    }


def _note_view(row: HireDraftNote) -> dict[str, Any]:
    return {
        "id": row.id,
        "round": row.round,
        "at_seconds": row.at_seconds,
        "body": row.body,
        "side": row.author_side,
        "created_at": row.created_at,
    }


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


def _owed(rows: list[HireMilestone], side: Party) -> bool:
    return any(m.state == MilestoneState.DUE and payer_of(m.kind) is side for m in rows)


def _event_view(row: HireEvent) -> dict[str, Any]:
    return {
        "event": row.event,
        "actor": row.actor,
        "from": row.from_state,
        "to": row.to_state,
        "at": row.created_at,
    }


async def metrics_view(
    db: DbSession, row: HireDeliverable | None, side: Party
) -> dict[str, Any] | None:
    """The newest API reading of the post and whether its views are under review."""
    if row is None or row.published_at is None:
        return None
    latest = None
    if side is Party.CREATOR or withheld_from_shops(row.platform) is None:
        latest = await db.scalar(
            sa.select(MetricSnapshot)
            .where(MetricSnapshot.deliverable_id == row.id)
            .order_by(MetricSnapshot.read_at.desc())
            .limit(1)
        )
    readings = await db.scalar(
        sa.select(sa.func.count())
        .select_from(MetricSnapshot)
        .where(MetricSnapshot.deliverable_id == row.id)
    )
    open_flags = await db.scalar(
        sa.select(sa.func.count())
        .select_from(MetricFlag)
        .where(MetricFlag.deliverable_id == row.id, MetricFlag.state == FlagState.OPEN)
    )
    return {
        "readings": int(readings or 0),
        "latest": _snapshot_view(latest) if latest else None,
        "next_reading_at": row.next_reading_at,
        "missing_since": row.missing_since,
        "removed_at": row.removed_at,
        "under_review": row.integrity_hold or bool(open_flags),
    }


def _snapshot_view(row: MetricSnapshot) -> dict[str, Any]:
    return {
        "read_at": row.read_at,
        "views": row.views,
        "likes": row.likes,
        "comments": row.comments,
        "shares": row.shares,
        "available": row.available,
        "level": row.source_level,
        "verified": row.source_level in ("L1", "L2"),
        "purpose": row.purpose,
    }


def _dispute_view(row: MarketDispute | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "id": row.id,
        "kind": row.kind,
        "state": row.state,
        "opened_by_side": row.opened_by_side,
        "support_opened": row.support_opened,
        "summary": row.summary,
        "respond_by": row.respond_by,
        "outcome": row.outcome,
        "resolution_note": row.resolution_note,
        "adjustment_paisa": row.adjustment_paisa,
    }


async def hire_view(
    db: DbSession,
    service: HireService,
    tenant_id: uuid.UUID,
    rows: list[Hire],
    *,
    detail: bool = False,
    money: bool = False,
) -> list[dict[str, Any]]:
    """Both sides read the hire; each sees its own money (the creator: the net).
    ``money``: the reader may pay, so an unpaid part says where to send it."""
    if not rows:
        return []
    side = side_of(rows[0], tenant_id)
    others = await _counterparts(db, side, rows, service.settings)
    owed = await _owed_by_shop(db, rows) if side is Party.SELLER else {}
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
    handed_in = {
        d.hire_id: d
        for d in (
            await db.scalars(
                sa.select(HireDeliverable).where(HireDeliverable.hire_id.in_([r.id for r in rows]))
            )
        ).all()
    }
    out = []
    for row in rows:
        mine = side_of(row, tenant_id)
        work = handed_in.get(row.id)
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
            "deliverable_state": work.state if work else None,
            # What is due next (the list has no other deadline once a draft is in).
            "review_due_at": work.review_due_at if work and work.state == "IN_REVIEW" else None,
            "review_hours": service.settings.hire_review_hours,
            "publish_due_at": work.publish_due_at if work and work.state == "APPROVED" else None,
            "seller_confirm_due_at": (
                work.seller_confirm_due_at
                if work and work.state in ("PUBLISHED", "LIVE") and not work.seller_confirmed_at
                else None
            ),
            "draft_submitted_at": work.draft_submitted_at if work else None,
            # The numbers are counted until then; the last payment comes after it.
            "settles_at": (
                settle_due(parse_terms(row.terms), work.published_at)
                if work and work.published_at and row.state == HireState.MEASURING
                else None
            ),
            "result_card": row.result_card,
        }
        if mine is Party.SELLER:
            view |= {
                "seller_fee_paisa": row.seller_fee_paisa,
                "fee_discount_paisa": row.fee_discount_paisa,
                "promotion_id": row.promotion_id,
                "total_paisa": row.funding_paisa + row.seller_fee_paisa,
                "reserved_paisa": row.reserved_paisa,
                "refunded_paisa": row.refunded_paisa,
                # The part the shop still has to pay the creator itself (DIRECT).
                "owed": owed.get(row.id),
                # What turning the draft down after the last free change costs.
                "kill_fee_bps": service.settings.hire_kill_fee_bps,
                "kill_fee_paisa": share_paisa(
                    kill_fee_base(row.terms), service.settings.hire_kill_fee_bps
                ),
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
            milestones = await service.milestones(row.id)
            view["milestones"] = [_milestone_view(m, mine) for m in milestones]
            if money and mine is Party.SELLER and _owed(milestones, mine):
                # §3.13, as on a statement: the number, only while this shop owes money.
                view["pay_to"] = await read_receive_method(
                    db, service.settings, row.creator_tenant_id
                )
                if view["pay_to"]:
                    await record_audit(
                        db,
                        AuditAction.MARKET_PAYOUT_NUMBER_VIEWED,
                        entity_type="hire",
                        entity_id=row.id,
                    )
            view["deliverable"] = await deliverable_view(service.settings, row, work)
            if work is not None and view["deliverable"] is not None:
                view["deliverable"]["notes"] = [
                    _note_view(n)
                    for n in await DeliverableService(db, service.settings, service).notes(work.id)
                ]
            view["metrics"] = await metrics_view(db, work, mine)
            view["settlement"] = settlement_view(
                await hire_settlement(db, row.id), seller=mine is Party.SELLER
            )
            view["dispute"] = _dispute_view(
                await HireDisputes(db, service.settings).for_hire(row.id)
            )
            view["review"] = {
                **await HireReviews(db, service.settings).view(row, mine),
                "enabled": await _reviews_on(db),
            }
        out.append(view)
    return out


async def _owed_by_shop(db: DbSession, rows: list[Hire]) -> dict[uuid.UUID, dict[str, Any]]:
    """Per hire, the payment to the creator that is due or waits for their "it came"."""
    found = await db.execute(
        sa.select(
            HireMilestone.hire_id,
            HireMilestone.kind,
            HireMilestone.amount_paisa,
            HireMilestone.state,
            HireMilestone.due_at,
        )
        .where(
            HireMilestone.hire_id.in_([r.id for r in rows]),
            HireMilestone.kind != MilestoneKind.RETURN,
            HireMilestone.state.in_((MilestoneState.DUE, MilestoneState.MARKED)),
        )
        .order_by(HireMilestone.due_at.desc())
    )
    return {
        hire_id: {"kind": kind, "amount_paisa": paisa, "state": state, "due_at": due_at}
        for hire_id, kind, paisa, state, due_at in found
    }


async def _reviews_on(db: DbSession) -> bool:
    return await FeatureFlagService(db).is_enabled(FlagKey.MARKET_REVIEWS_ENABLED)


async def _one(
    db: DbSession,
    service: HireService,
    principal: Principal,
    row: Hire,
    *,
    number: bool = True,
) -> dict[str, Any]:
    money = number and principal.can(Permission.HIRE_MONEY)
    tenant_id = principal.require_tenant()
    return (await hire_view(db, service, tenant_id, [row], detail=True, money=money))[0]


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
    #: The sum the shop saw. When it is another one now, nothing is sent.
    total_paisa: int | None = Field(default=None, ge=0)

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
    if body.total_paisa is not None:
        now = await service.quote(principal.require_tenant(), creator.tenant_id, terms)
        if now["total_paisa"] != body.total_paisa:
            raise ConflictError(
                "The price changed. Look at the new sum before you send",
                details={"reason": "quote_changed", "total_paisa": now["total_paisa"]},
                message_bn="দাম বদলেছে। পাঠানোর আগে নতুন অঙ্ক দেখুন",
            )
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


class RevisionIn(BaseModel):
    note: str = Field(min_length=5, max_length=1000)


class RejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


@seller_router.post("/{hire_id}/drafts/{deliverable_id}/approve", summary="Approve the draft")
async def approve_draft(
    hire_id: uuid.UUID,
    deliverable_id: uuid.UUID,
    principal: Manager,
    service: Service,
    work: Deliverables,
    db: DbSession,
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    await work.approve(hire, deliverable_id)
    return await _one(db, service, principal, hire)


@seller_router.post(
    "/{hire_id}/drafts/{deliverable_id}/request-revision", summary="Ask for changes"
)
async def request_revision(
    hire_id: uuid.UUID,
    deliverable_id: uuid.UUID,
    body: RevisionIn,
    principal: Manager,
    service: Service,
    work: Deliverables,
    db: DbSession,
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    await work.request_revision(hire, deliverable_id, body.note)
    return await _one(db, service, principal, hire)


@seller_router.post(
    "/{hire_id}/drafts/{deliverable_id}/reject",
    summary="Reject the draft after the last revision (the creator gets the kill fee)",
)
async def reject_draft(
    hire_id: uuid.UUID,
    deliverable_id: uuid.UUID,
    body: RejectIn,
    principal: Manager,
    service: Service,
    db: DbSession,
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    await HireMoney(db, service.settings, service).reject(hire, deliverable_id, body.reason)
    return await _one(db, service, principal, hire)


@seller_router.post(
    "/{hire_id}/deliverables/{deliverable_id}/confirm", summary="The post is up as agreed"
)
async def confirm_live(
    hire_id: uuid.UUID,
    deliverable_id: uuid.UUID,
    principal: Manager,
    service: Service,
    work: Deliverables,
    db: DbSession,
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    await work.confirm(hire, deliverable_id)
    return await _one(db, service, principal, hire)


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


class Stamp(BaseModel):
    """Where a segment or an overlay sits, in seconds from the start."""

    model_config = ConfigDict(extra="forbid")

    start_s: int = Field(ge=0, le=86_400)
    end_s: int = Field(ge=1, le=86_400)
    label: str | None = Field(default=None, max_length=40)


ImageKeys = Annotated[list[Annotated[str, Field(max_length=120)]], Field(max_length=MAX_IMAGES)]


class DraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: An unlisted or private link (YouTube unlisted, Drive, a draft preview); no files.
    url: HttpUrl | None = None
    #: Keys from ``POST /hires/{id}/uploads``.
    images: ImageKeys = Field(default_factory=list)
    note: str | None = Field(default=None, max_length=500)
    timestamps: list[Stamp] = Field(default_factory=list, max_length=10)


class FilesIn(BaseModel):
    url: HttpUrl


class PublishIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: HttpUrl
    #: Spec §2.9: the paid-partnership / paid-promotion label is on.
    disclosure: bool = False
    #: Where the segment or overlay sits in the live post; default: the draft's.
    timestamps: list[Stamp] | None = Field(default=None, max_length=10)
    #: Up to three screenshots (keys from the upload route), for a platform without an API.
    evidence: ImageKeys = Field(default_factory=list)


def _stamps(rows: list[Stamp] | None) -> list[dict[str, Any]] | None:
    return None if rows is None else [s.model_dump() for s in rows]


@creator_router.post(
    "/{hire_id}/uploads", status_code=201, summary="Store an image for a draft or a screenshot"
)
async def upload(
    hire_id: uuid.UUID,
    principal: Manager,
    service: Service,
    work: Deliverables,
    image: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    content = await image.read(MAX_UPLOAD_BYTES + 1)
    key = await work.store_image(hire, content)
    return {"key": key, "url": (await _image_urls(service.settings, [key]))[0]["url"]}


@creator_router.post("/{hire_id}/drafts", status_code=201, summary="Hand in a draft")
async def submit_draft(
    hire_id: uuid.UUID,
    body: DraftIn,
    principal: Manager,
    service: Service,
    work: Deliverables,
    db: DbSession,
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    await work.submit_draft(
        hire,
        url=str(body.url) if body.url else None,
        images=body.images,
        note=body.note,
        timestamps=_stamps(body.timestamps) or [],
    )
    return await _one(db, service, principal, hire)


@creator_router.post("/{hire_id}/files", summary="Hand over the approved UGC files (a link)")
async def deliver_files(
    hire_id: uuid.UUID,
    body: FilesIn,
    principal: Manager,
    service: Service,
    work: Deliverables,
    db: DbSession,
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    await work.deliver_files(hire, str(body.url))
    return await _one(db, service, principal, hire)


@creator_router.post("/{hire_id}/publish", summary="Paste the live link")
async def publish(
    hire_id: uuid.UUID,
    body: PublishIn,
    principal: Manager,
    service: Service,
    work: Deliverables,
    db: DbSession,
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    with social_errors():
        await work.publish(
            hire,
            url=str(body.url),
            disclosure=body.disclosure,
            timestamps=_stamps(body.timestamps),
            evidence=body.evidence,
        )
    return await _one(db, service, principal, hire)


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
    hire_id: uuid.UUID,
    principal: Viewer,
    service: Service,
    db: DbSession,
    number: Annotated[
        bool, Query(description="Where to send the money, in full. Each look is logged.")
    ] = True,
) -> dict[str, Any]:
    return await _one(db, service, principal, await service.get(hire_id), number=number)


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=500)
    #: Where in the video; without it the note is about all of it.
    at_seconds: int | None = Field(default=None, ge=0, le=21_600)


@shared_router.post(
    "/{hire_id}/drafts/{deliverable_id}/notes",
    status_code=201,
    summary="A note on the draft, at a moment of the video (both sides see it)",
)
async def add_draft_note(
    hire_id: uuid.UUID,
    deliverable_id: uuid.UUID,
    body: NoteIn,
    principal: Manager,
    service: Service,
    work: Deliverables,
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    side = side_of(hire, principal.require_tenant())
    note = await work.add_note(
        hire, deliverable_id, side, principal.user_id, body.body, body.at_seconds
    )
    return _note_view(note)


@shared_router.get("/{hire_id}/snapshots", summary="The post's API readings")
async def snapshots(
    hire_id: uuid.UUID, principal: Viewer, service: Service, db: DbSession
) -> dict[str, Any]:
    hire = await service.get(hire_id)
    if side_of(hire, principal.require_tenant()) is Party.SELLER and withheld_from_shops(
        hire.platform
    ):
        return {"items": []}
    rows = await db.scalars(
        sa.select(MetricSnapshot)
        .where(MetricSnapshot.hire_id == hire.id)
        .order_by(MetricSnapshot.read_at)
        .limit(500)
    )
    return {"items": [_snapshot_view(r) for r in rows.all()]}


async def _performance(
    db: DbSession, settings: Settings, principal: Principal, hire: Hire
) -> dict[str, Any]:
    from app.hires.dashboard import campaign_dashboard
    from app.hires.performance import hire_performance

    work = await db.scalar(sa.select(HireDeliverable).where(HireDeliverable.hire_id == hire.id))
    shop = side_of(hire, principal.require_tenant()) is Party.SELLER
    out = await hire_performance(settings, hire, work, for_shop=shop)
    sales = None
    # The shop's own sales side, and only when something could have counted a sale.
    if shop and (hire.link_id or hire.promo_id or hire.v5_contract_id):
        (row,) = (await campaign_dashboard(db, [hire], {}))["items"]
        keys = (
            "clicks",
            "clicks_human",
            "orders",
            "orders_confirmed",
            "conversion_bps",
            "revenue_paisa",
            "commission_paisa",
            "spent_paisa",
            "committed_paisa",
            "roi_bps",
        )
        sales = {k: row[k] for k in keys}
    return {**out, "sales": sales}


@shared_router.get("/{hire_id}/performance", summary="How the hire's TikTok post is doing")
async def performance(
    hire_id: uuid.UUID, principal: Viewer, service: Service, db: DbSession
) -> dict[str, Any]:
    """For the creator: TikTok's numbers with the time they were read and what ecomsbd works
    out from them. For the shop: the sales counted by its own link and code, and ``withheld``
    (why TikTok's numbers are not shown to it)."""
    return await _performance(db, service.settings, principal, await service.get(hire_id))


@shared_router.post("/{hire_id}/performance/refresh", summary="Read the TikTok post now")
async def refresh_performance(
    hire_id: uuid.UUID, principal: Viewer, service: Service, db: DbSession
) -> dict[str, Any]:
    from app.api.v1.social_tiktok import limited
    from app.hires.performance import refresh_hire

    hire = await service.get(hire_id)
    if hire.platform != "tiktok":
        raise NotFoundError()
    withheld = withheld_from_shops(hire.platform)
    if withheld and side_of(hire, principal.require_tenant()) is Party.SELLER:
        raise AppError(code=ErrorCode.SOCIAL_PLATFORM_UNAVAILABLE, details={"reason": withheld})
    # Once in five minutes for both sides together: the post is read often anyway.
    await limited("tiktok:hire-refresh", str(hire.id), ((1, 300),))
    with social_errors():
        await refresh_hire(service.settings, hire)
    return await _performance(db, service.settings, principal, hire)


class ConsentIn(BaseModel):
    allow: bool


@shared_router.post("/{hire_id}/result-card", summary="Ask the seller to share a result card")
async def ask_result_card(
    hire_id: uuid.UUID, principal: Manager, service: Service, db: DbSession
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    side = side_of(hire, principal.require_tenant())
    await ResultCards(db, service.settings).request(hire, side)
    return await _one(db, service, principal, hire)


@shared_router.post("/{hire_id}/result-card/consent", summary="Say yes or no to a result card")
async def result_card_consent(
    hire_id: uuid.UUID, body: ConsentIn, principal: Manager, service: Service, db: DbSession
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    side = side_of(hire, principal.require_tenant())
    await ResultCards(db, service.settings).consent(hire, side, allow=body.allow)
    return await _one(db, service, principal, hire)


@shared_router.get("/{hire_id}/result-card", summary="The result card's numbers")
async def result_card(
    hire_id: uuid.UUID, principal: Manager, service: Service, db: DbSession
) -> dict[str, Any]:
    hire = await service.get(hire_id)
    side_of(hire, principal.require_tenant())
    return await ResultCards(db, service.settings).card(hire)


class DisputeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Seller: DELIVERABLE_QUALITY or METRICS; creator: METRICS.
    kind: str = Field(min_length=3, max_length=24)
    summary: str = Field(min_length=10, max_length=1000)


@shared_router.post("/{hire_id}/disputes", status_code=201, summary="Open a dispute about the post")
async def open_dispute(
    hire_id: uuid.UUID, body: DisputeIn, principal: Manager, service: Service, db: DbSession
) -> dict[str, Any]:
    hire = await service.get(hire_id, lock=True)
    side = side_of(hire, principal.require_tenant())
    await HireDisputes(db, service.settings, service).open(
        hire, side=side, kind=body.kind, summary=body.summary, user_id=principal.user_id
    )
    return await _one(db, service, principal, hire)


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stars: int = Field(ge=1, le=5)
    tags: list[str] = Field(default_factory=list, max_length=8)
    text: str | None = Field(default=None, max_length=1000)


@shared_router.post("/{hire_id}/review", status_code=201, summary="Review the other side")
async def write_review(
    hire_id: uuid.UUID, body: ReviewIn, principal: Manager, service: Service, db: DbSession
) -> dict[str, Any]:
    if not await _reviews_on(db):
        raise ForbiddenError(code=ErrorCode.FEATURE_DISABLED, details={"feature": "market_reviews"})
    hire = await service.get(hire_id, lock=True)
    side = side_of(hire, principal.require_tenant())
    await HireReviews(db, service.settings).submit(
        hire,
        side,
        stars=body.stars,
        tags=body.tags,
        text=body.text,
        user_id=principal.user_id,
    )
    return await _one(db, service, principal, hire)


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
