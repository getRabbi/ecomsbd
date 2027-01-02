"""Marketplace administration: moderation queue and channel review (WP-M1.2),
attributions and integrity (M3), disputes, statements, fees, ledger and recon (M4).

X-Admin-Token like the rest of the console, every decision audited.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.admin.service import shop_names
from app.api.deps import SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.common.audit import AuditAction, record_audit
from app.creators.service import CreatorService
from app.market.listings import ListingService
from app.market.models import ListingStatus, MarketListing
from app.market.projections import rebuild_all

router = APIRouter(prefix="/admin/market", tags=["admin"], include_in_schema=False)


async def _both_names(db: Any, rows: Iterable[Any]) -> dict[uuid.UUID, str]:
    """The names of both sides of deals, by workspace id."""
    return await shop_names(
        db, (side for row in rows for side in (row.seller_tenant_id, row.creator_tenant_id))
    )


@router.get("/moderation", summary="Listings waiting for review")
async def moderation_queue(
    admin: CurrentAdmin, db: AdminDb, settings: SettingsDep
) -> dict[str, Any]:
    from app.market.images import image_urls
    from app.market.video import video_url

    admin.require(AdminPermission.MARKET_MODERATE)
    rows = (
        await db.scalars(
            sa.select(MarketListing)
            .where(MarketListing.status == ListingStatus.PENDING_REVIEW)
            .order_by(MarketListing.updated_at)
            .limit(100)
        )
    ).all()
    return {
        "items": [
            {
                "id": row.id,
                "tenant_id": row.tenant_id,
                "title_en": row.title_en,
                "title_bn": row.title_bn,
                "description_en": row.description_en,
                "description_bn": row.description_bn,
                "category": row.category,
                "tags": row.tags,
                "price_paisa": row.display_price_paisa,
                "images": await image_urls(settings, row.images, limit=4),
                "video_url": await video_url(settings, row.video_key),
                "moderation_reason": row.moderation_reason,
                "updated_at": row.updated_at,
            }
            for row in rows
        ],
        "shops": await shop_names(db, (row.tenant_id for row in rows)),
    }


class DecisionPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


async def _decide(
    listing_id: uuid.UUID,
    approve: bool,
    payload: DecisionPayload,
    admin: Any,
    db: Any,
    settings: Any,
) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    listing = await ListingService(db, settings).decide(
        listing_id, approve=approve, reason=payload.reason
    )
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_LISTING_DECIDED,
        entity_type="market_listings",
        entity_id=listing.id,
        reason=payload.reason,
        context={"approve": approve, "admin": admin.label},
        tenant_id=listing.tenant_id,
    )
    return {
        "id": listing.id,
        "status": listing.status,
        "moderation_state": listing.moderation_state,
    }


@router.post("/listings/{listing_id}/approve", summary="Approve a held listing")
async def approve(
    listing_id: uuid.UUID,
    payload: DecisionPayload,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await _decide(listing_id, True, payload, admin, db, settings)


@router.post("/listings/{listing_id}/reject", summary="Reject a held listing, with a reason")
async def reject(
    listing_id: uuid.UUID,
    payload: DecisionPayload,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await _decide(listing_id, False, payload, admin, db, settings)


class TakeDownPayload(BaseModel):
    reason: str = Field(min_length=8, max_length=300)


@router.post("/listings/{listing_id}/take-down", summary="Take a live listing down, with a reason")
async def take_down(
    listing_id: uuid.UUID,
    payload: TakeDownPayload,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    listing = await ListingService(db, settings).take_down(listing_id, reason=payload.reason)
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_LISTING_TAKEN_DOWN,
        entity_type="market_listings",
        entity_id=listing.id,
        reason=payload.reason,
        context={"admin": admin.label},
        tenant_id=listing.tenant_id,
    )
    return {
        "id": listing.id,
        "status": listing.status,
        "moderation_state": listing.moderation_state,
    }


class VerifyPayload(BaseModel):
    followers_verified: int = Field(ge=0, le=100_000_000)


@router.post("/channels/{channel_id}/verify", summary="Record a reviewed follower count")
async def verify_channel(
    channel_id: uuid.UUID, payload: VerifyPayload, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    row = await CreatorService(db).verify_channel(
        channel_id, followers_verified=payload.followers_verified, verified_by=admin.label
    )
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_CHANNEL_VERIFIED,
        entity_type="creator_channels",
        entity_id=row.id,
        context={"followers_verified": row.followers_verified, "admin": admin.label},
        tenant_id=row.tenant_id,
    )
    return {"id": row.id, "followers_verified": row.followers_verified}


class RevokePayload(BaseModel):
    reason: str = Field(min_length=3, max_length=40)
    reattribute_contract_id: uuid.UUID | None = None
    #: In whole words, for the audit log. ``reason`` is the short code on the row.
    note: str | None = Field(default=None, max_length=400)


@router.post("/attributions/{attribution_id}/revoke", summary="Revoke an attribution (support)")
async def revoke_attribution(
    attribution_id: uuid.UUID,
    payload: RevokePayload,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    """§3.4: after the lock only support (or a dispute outcome) changes an
    attribution: REVOKED + optionally a new one; commissions follow as VOID or
    clawback rows, never edited."""
    from app.attribution.service import AttributionService

    admin.require(AdminPermission.MARKET_MODERATE)
    revoked, replacement = await AttributionService(db, settings).revoke(
        attribution_id,
        reason=payload.reason,
        actor="SUPPORT",
        reattribute_to=payload.reattribute_contract_id,
    )
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_ATTRIBUTION_REVOKED,
        entity_type="market_order_attributions",
        entity_id=revoked.id,
        reason=payload.note or payload.reason,
        context={
            "admin": admin.label,
            "replacement": str(replacement.id) if replacement else None,
        },
        tenant_id=revoked.seller_tenant_id,
    )
    return {
        "revoked": revoked.id,
        "replacement": replacement.id if replacement else None,
    }


@router.get("/integrity", summary="Commissions on an integrity hold, highest review score first")
async def integrity_queue(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    from app.commissions.models import MarketCommission

    admin.require(AdminPermission.MARKET_MODERATE)
    rows = (
        await db.scalars(
            sa.select(MarketCommission)
            .where(MarketCommission.integrity_hold.is_(True))
            .order_by(
                MarketCommission.review_score_bp.desc().nulls_last(),
                MarketCommission.created_at,
            )
            .limit(100)
        )
    ).all()
    return {
        "items": [
            {
                "id": row.id,
                "seller_tenant_id": row.seller_tenant_id,
                "creator_tenant_id": row.creator_tenant_id,
                "order_id": row.order_id,
                "attribution_id": row.attribution_id,
                "state": row.state,
                "reason": row.integrity_reason,
                "review_score": (row.review_score_bp or 0) / 10_000,
                "commission_paisa": row.commission_paisa,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        "shops": await _both_names(db, rows),
    }


# --------------------------------------------------------------- reviews ---


def _reported_view(row: Any) -> dict[str, Any]:
    return {
        "id": row.id,
        "work": "HIRE" if row.hire_id else "DEAL",
        "contract_id": row.contract_id,
        "hire_id": row.hire_id,
        "author_side": row.author_side,
        "seller_tenant_id": row.seller_tenant_id,
        "creator_tenant_id": row.creator_tenant_id,
        "stars": row.stars,
        "tags": list(row.tags or []),
        "text": row.text,
        "reply": row.reply_text,
        "submitted_at": row.submitted_at,
        "report_reason": row.report_reason,
        "report_note": row.report_note,
        "reported_at": row.reported_at,
        "moderation": row.moderation_state,
        "moderated_at": row.moderated_at,
        "moderated_by": row.moderated_by,
        "moderation_note": row.moderation_note,
    }


@router.get("/reviews/reported", summary="Reported reviews, and the last decisions")
async def reported_reviews(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    from app.reviews.moderation import reported

    admin.require(AdminPermission.MARKET_MODERATE)
    waiting, decided = await reported(db)
    return {
        "items": [_reported_view(row) for row in waiting],
        "decided": [_reported_view(row) for row in decided],
        "shops": await _both_names(db, [*waiting, *decided]),
    }


class ReviewDecision(BaseModel):
    decision: str = Field(pattern="^(KEEP|HIDE_TEXT|REMOVE|RESTORE)$")
    reason: str = Field(min_length=8, max_length=400)


@router.post("/reviews/{review_id}/decide", summary="Keep, hide the text of, remove or restore")
async def decide_review(
    review_id: uuid.UUID, payload: ReviewDecision, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    from app.core.clock import utc_now
    from app.reviews.moderation import decide

    admin.require(AdminPermission.MARKET_MODERATE)
    row = await decide(
        db, review_id, payload.decision, reason=payload.reason, by=admin.label, now=utc_now()
    )
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_REVIEW_DECIDED,
        entity_type="market_reviews",
        entity_id=row.id,
        reason=payload.reason,
        context={"decision": payload.decision, "admin": admin.label},
        tenant_id=row.creator_tenant_id if row.author_side == "SELLER" else row.seller_tenant_id,
    )
    return _reported_view(row)


# ----------------------------------------------------------- Today cards ---


@router.get("/today", summary="Today cards that wait for staff, and the last decisions")
async def today_queue(admin: CurrentAdmin, db: AdminDb, settings: SettingsDep) -> dict[str, Any]:
    from app.market.today import queue, staff_view

    admin.require(AdminPermission.MARKET_MODERATE)
    waiting, decided, reasons = await queue(db)
    return {
        "items": [await staff_view(settings, row, reasons.get(row.id)) for row in waiting],
        "decided": [await staff_view(settings, row, reasons.get(row.id)) for row in decided],
        "shops": await shop_names(db, (row.tenant_id for row in (*waiting, *decided))),
    }


class TodayDecision(BaseModel):
    decision: str = Field(pattern="^(KEEP|REMOVE)$")
    reason: str = Field(min_length=8, max_length=400)


@router.post("/today/{card_id}/decide", summary="Keep or remove a Today card")
async def decide_today(
    card_id: uuid.UUID,
    payload: TodayDecision,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    from app.core.clock import utc_now
    from app.market.today import decide, staff_view

    admin.require(AdminPermission.MARKET_MODERATE)
    row = await decide(
        db, card_id, payload.decision, reason=payload.reason, by=admin.label, now=utc_now()
    )
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_TODAY_DECIDED,
        entity_type="market_today_cards",
        entity_id=row.id,
        reason=payload.reason,
        context={"decision": payload.decision, "admin": admin.label},
        tenant_id=row.tenant_id,
    )
    return await staff_view(settings, row)


# ---------------------------------------------------------- intro videos ---


@router.get("/intros", summary="Creators' intro videos that wait for staff, and the newest")
async def intro_queue(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    from app.creator_profiles import intro

    admin.require(AdminPermission.MARKET_MODERATE)
    found = await intro.queue(db)

    def views(rows: list[Any]) -> list[dict[str, Any]]:
        return [intro.staff_view(row, found.reasons.get(row.id)) for row in rows]

    return {
        "items": views(found.waiting),
        "decided": views(found.decided),
        "recent": views(found.recent),
        "shops": await shop_names(
            db, (row.tenant_id for row in (*found.waiting, *found.decided, *found.recent))
        ),
    }


class IntroDecision(BaseModel):
    decision: str = Field(pattern="^(KEEP|REMOVE)$")
    reason: str = Field(min_length=8, max_length=400)


@router.post("/intros/{intro_id}/decide", summary="Keep or remove an intro video")
async def decide_intro(
    intro_id: uuid.UUID, payload: IntroDecision, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    from app.core.clock import utc_now
    from app.creator_profiles import intro

    admin.require(AdminPermission.MARKET_MODERATE)
    row = await intro.decide(
        db, intro_id, payload.decision, reason=payload.reason, by=admin.label, now=utc_now()
    )
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_INTRO_DECIDED,
        entity_type="creator_intro_videos",
        entity_id=row.id,
        reason=payload.reason,
        context={"decision": payload.decision, "admin": admin.label},
        tenant_id=row.tenant_id,
    )
    return intro.staff_view(row)


class IntegrityDecision(BaseModel):
    decision: str = Field(pattern="^(CLEAR|VOID)$")
    reason: str = Field(default="INTEGRITY_SUPPORT", min_length=3, max_length=40)
    #: In whole words, for the audit log. ``reason`` is the short code on the row.
    note: str | None = Field(default=None, max_length=400)


@router.post("/commissions/{commission_id}/integrity", summary="Clear or void a held commission")
async def decide_integrity(
    commission_id: uuid.UUID,
    payload: IntegrityDecision,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    from app.commissions.service import CommissionService

    admin.require(AdminPermission.MARKET_MODERATE)
    service = CommissionService(db, settings, actor="SUPPORT")
    if payload.decision == "CLEAR":
        row = await service.clear_integrity(commission_id)
    else:
        row = await service.void_by_support(commission_id, payload.reason)
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_INTEGRITY_DECIDED,
        entity_type="market_commissions",
        entity_id=row.id,
        reason=payload.note or payload.reason,
        context={"decision": payload.decision, "admin": admin.label},
        tenant_id=row.seller_tenant_id,
    )
    return {"id": row.id, "state": row.state, "integrity_hold": row.integrity_hold}


# ------------------------------------------------------------- money (M4) ---


def _dispute_admin_view(row: Any) -> dict[str, Any]:
    return {
        "id": row.id,
        "seller_tenant_id": row.seller_tenant_id,
        "creator_tenant_id": row.creator_tenant_id,
        "kind": row.kind,
        "state": row.state,
        "outcome": row.outcome,
        "opened_by_side": row.opened_by_side,
        "support_opened": row.support_opened,
        "commission_id": row.commission_id,
        "statement_id": row.statement_id,
        "attribution_id": row.attribution_id,
        "contract_id": row.contract_id,
        "summary": row.summary,
        "respond_by": row.respond_by,
        "escalated_at": row.escalated_at,
        "resolved_at": row.resolved_at,
        "resolution_note": row.resolution_note,
        "adjustment_direction": row.adjustment_direction,
        "adjustment_paisa": row.adjustment_paisa,
        "created_at": row.created_at,
    }


@router.get("/disputes", summary="Disputes, mediation first")
async def dispute_queue(
    admin: CurrentAdmin, db: AdminDb, state: str | None = None
) -> dict[str, Any]:
    from app.disputes.models import DisputeState, MarketDispute

    admin.require(AdminPermission.MARKET_MODERATE)
    # A hire's dispute is decided with the hire's money (``/admin/hire-disputes``).
    stmt = sa.select(MarketDispute).where(MarketDispute.hire_id.is_(None))
    stmt = stmt.where(MarketDispute.state == (state or DisputeState.IN_MEDIATION).upper())
    rows = (
        await db.scalars(
            stmt.order_by(MarketDispute.escalated_at, MarketDispute.created_at).limit(100)
        )
    ).all()
    return {
        "items": [_dispute_admin_view(r) for r in rows],
        "shops": await _both_names(db, rows),
    }


@router.get("/disputes/{dispute_id}", summary="One dispute with every event")
async def dispute_detail(
    dispute_id: uuid.UUID, admin: CurrentAdmin, db: AdminDb, settings: SettingsDep
) -> dict[str, Any]:
    from app.commissions.models import MarketCommission
    from app.disputes.service import DisputeService
    from app.market.images import image_urls
    from app.market_ledger.models import MarketStatement

    admin.require(AdminPermission.MARKET_MODERATE)
    service = DisputeService(db, settings)
    row = await service.get(dispute_id)
    commission = (
        await db.get(MarketCommission, row.commission_id) if row.commission_id is not None else None
    )
    statement = (
        await db.get(MarketStatement, row.statement_id) if row.statement_id is not None else None
    )
    return {
        **_dispute_admin_view(row),
        "hire_id": row.hire_id,
        # The money it is about: a decision may change it.
        "commission": None
        if commission is None
        else {
            "state": commission.state,
            "commission_paisa": commission.commission_paisa,
            "order_id": commission.order_id,
        },
        "statement": None
        if statement is None
        else {
            "state": statement.state,
            "amount_paisa": statement.amount_paisa,
            "due_at": statement.due_at,
        },
        "shops": await _both_names(db, [row]),
        "events": [
            {
                "kind": e.kind,
                "actor_side": e.actor_side,
                "body": e.body,
                "images": await image_urls(settings, e.attachments, limit=5),
                "created_at": e.created_at,
            }
            for e in await service.events(row.id)
        ],
    }


class SupportDisputePayload(BaseModel):
    side: str = Field(pattern="^(SELLER|CREATOR)$")
    kind: str = Field(max_length=20)
    summary: str = Field(min_length=3, max_length=1000)
    commission_id: uuid.UUID | None = None
    statement_id: uuid.UUID | None = None
    contract_id: uuid.UUID | None = None


@router.post("/disputes", status_code=201, summary="Open a dispute for a party (beyond its limit)")
async def open_dispute_for_party(
    payload: SupportDisputePayload, admin: CurrentAdmin, db: AdminDb, settings: SettingsDep
) -> dict[str, Any]:
    from app.disputes.service import DisputeService
    from app.market.deal_models import Party

    admin.require(AdminPermission.MARKET_MODERATE)
    row = await DisputeService(db, settings, actor="SUPPORT").open(
        None,
        kind=payload.kind,
        summary=payload.summary,
        commission_id=payload.commission_id,
        statement_id=payload.statement_id,
        contract_id=payload.contract_id,
        on_behalf_of=Party(payload.side),
    )
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_DISPUTE_OPENED,
        entity_type="market_disputes",
        entity_id=row.id,
        reason=payload.summary[:200],
        context={"admin": admin.label, "side": payload.side, "kind": row.kind},
        tenant_id=row.seller_tenant_id,
    )
    return _dispute_admin_view(row)


class ResolvePayload(BaseModel):
    outcome: str = Field(pattern="^(UPHELD|REJECTED|PARTIAL)$")
    note: str = Field(min_length=3, max_length=1000)
    adjustment_direction: str | None = Field(
        default=None, pattern="^(CREDIT_CREATOR|DEBIT_CREATOR)$"
    )
    adjustment_paisa: int = Field(default=0, ge=0, le=10_000_000)
    reattribute_contract_id: uuid.UUID | None = None
    void_commission: bool = False
    end_contract: bool = False


@router.post("/disputes/{dispute_id}/resolve", summary="Decide a dispute (mediation)")
async def resolve_dispute(
    dispute_id: uuid.UUID,
    payload: ResolvePayload,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    from app.disputes.service import DisputeService

    admin.require(AdminPermission.MARKET_MODERATE)
    row = await DisputeService(db, settings, actor="SUPPORT").resolve(
        dispute_id,
        outcome=payload.outcome,
        note=payload.note,
        admin_label=admin.label,
        adjustment_direction=payload.adjustment_direction,
        adjustment_paisa=payload.adjustment_paisa,
        reattribute_contract_id=payload.reattribute_contract_id,
        void_commission=payload.void_commission,
        end_contract=payload.end_contract,
    )
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_DISPUTE_RESOLVED,
        entity_type="market_disputes",
        entity_id=row.id,
        reason=payload.note[:200],
        context={
            "admin": admin.label,
            "outcome": payload.outcome,
            "adjustment_direction": payload.adjustment_direction,
            "adjustment_paisa": payload.adjustment_paisa,
            "void_commission": payload.void_commission,
            "end_contract": payload.end_contract,
        },
        tenant_id=row.seller_tenant_id,
    )
    return _dispute_admin_view(row)


@router.get(
    "/statements",
    summary="DIRECT statements by state (HELD: marked paid, no answer in 7 days, to look at)",
)
async def statements_overview(
    admin: CurrentAdmin, db: AdminDb, state: str = "OVERDUE"
) -> dict[str, Any]:
    from app.core.clock import utc_now
    from app.market_ledger.models import MarketStatement
    from app.market_ledger.statements import held_clause

    admin.require(AdminPermission.OPS_READ)
    which = (
        held_clause(utc_now())
        if state.upper() == "HELD"
        else MarketStatement.state == state.upper()
    )
    rows = (
        await db.scalars(
            sa.select(MarketStatement).where(which).order_by(MarketStatement.due_at).limit(200)
        )
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "seller_tenant_id": r.seller_tenant_id,
                "creator_tenant_id": r.creator_tenant_id,
                "amount_paisa": r.amount_paisa,
                "state": r.state,
                "due_at": r.due_at,
                "marked_at": r.marked_at,
                "period_end": r.period_end,
            }
            for r in rows
        ],
        "shops": await _both_names(db, rows),
    }


@router.get("/fee-invoices", summary="Marketplace fee invoices by state")
async def fee_invoices_overview(
    admin: CurrentAdmin, db: AdminDb, state: str = "OPEN"
) -> dict[str, Any]:
    from app.market_ledger.models import MarketFeeInvoice

    admin.require(AdminPermission.BILLING_READ)
    rows = (
        await db.scalars(
            sa.select(MarketFeeInvoice)
            .where(MarketFeeInvoice.state == state.upper())
            .order_by(MarketFeeInvoice.due_at)
            .limit(200)
        )
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "tenant_id": r.tenant_id,
                "month": r.month,
                "amount_paisa": r.amount_paisa,
                "state": r.state,
                "due_at": r.due_at,
                "payment_submission_id": r.payment_submission_id,
            }
            for r in rows
        ],
        "shops": await shop_names(db, (r.tenant_id for r in rows)),
    }


@router.post("/ledger/invariants", summary="Check every entry and balance now")
async def ledger_invariants(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    from app.market_ledger.service import LedgerService

    admin.require(AdminPermission.OPS_READ)
    return await LedgerService(db).check_invariants()


@router.get("/recon-runs", summary="Daily rail recon results")
async def recon_runs(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    from app.market_ledger.models import MarketReconRun

    admin.require(AdminPermission.OPS_READ)
    rows = (
        await db.scalars(sa.select(MarketReconRun).order_by(MarketReconRun.day.desc()).limit(60))
    ).all()
    return {
        "items": [
            {
                "rail": r.rail,
                "day": r.day,
                "status": r.status,
                "rail_total_paisa": r.rail_total_paisa,
                "ledger_total_paisa": r.ledger_total_paisa,
                "mismatches": r.mismatches,
            }
            for r in rows
        ]
    }


class SettlementModePayload(BaseModel):
    mode: str | None = Field(default=None, pattern="^(DIRECT|ESCROW)$")
    reason: str = Field(min_length=3, max_length=200)


@router.put("/sellers/{tenant_id}/settlement-mode", summary="A pilot seller's settlement mode")
async def set_settlement_mode(
    tenant_id: uuid.UUID, payload: SettlementModePayload, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    """§3.9 per-seller override (``null`` follows ``MARKET_SETTLEMENT_MODE``).
    Affects only commissions that become RELEASABLE afterwards."""
    from app.market.models import SellerMarketSettings

    admin.require(AdminPermission.FEATURE_FLAG_WRITE)
    row = await db.scalar(
        sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == tenant_id)
    )
    if row is None:
        from app.core.errors import NotFoundError

        raise NotFoundError("This shop has not joined the network")
    row.settlement_mode = payload.mode
    await db.flush()
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_SETTLEMENT_MODE,
        entity_type="seller_market_settings",
        entity_id=row.id,
        reason=payload.reason,
        context={"admin": admin.label, "mode": payload.mode},
        tenant_id=tenant_id,
    )
    return {"tenant_id": tenant_id, "settlement_mode": payload.mode}


@router.post("/projections/rebuild", summary="Rebuild the public projections now")
async def rebuild(admin: CurrentAdmin, db: AdminDb) -> dict[str, int]:
    admin.require(AdminPermission.REPAIR_RUN)
    return await rebuild_all(db)


__all__ = ["router"]
