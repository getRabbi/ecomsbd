"""Marketplace administration (WP-M1.2): moderation queue and channel review.

X-Admin-Token like the rest of the console, every decision audited.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.common.audit import AuditAction, record_audit
from app.creators.service import CreatorService
from app.market.listings import ListingService
from app.market.models import ListingStatus, MarketListing
from app.market.projections import rebuild_all

router = APIRouter(prefix="/admin/market", tags=["admin"], include_in_schema=False)


@router.get("/moderation", summary="Listings waiting for review")
async def moderation_queue(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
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
                "moderation_reason": row.moderation_reason,
                "updated_at": row.updated_at,
            }
            for row in rows
        ]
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
        reason=payload.reason,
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
                "state": row.state,
                "reason": row.integrity_reason,
                "review_score": (row.review_score_bp or 0) / 10_000,
                "commission_paisa": row.commission_paisa,
                "created_at": row.created_at,
            }
            for row in rows
        ]
    }


class IntegrityDecision(BaseModel):
    decision: str = Field(pattern="^(CLEAR|VOID)$")
    reason: str = Field(default="INTEGRITY_SUPPORT", min_length=3, max_length=40)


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
        reason=payload.reason,
        context={"decision": payload.decision, "admin": admin.label},
        tenant_id=row.seller_tenant_id,
    )
    return {"id": row.id, "state": row.state, "integrity_hold": row.integrity_hold}


@router.post("/projections/rebuild", summary="Rebuild the public projections now")
async def rebuild(admin: CurrentAdmin, db: AdminDb) -> dict[str, int]:
    admin.require(AdminPermission.REPAIR_RUN)
    return await rebuild_all(db)


__all__ = ["router"]
