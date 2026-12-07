"""V6 campaign routes (spec §6.4, WP-H2.1).

* ``seller_router`` (SELLER, ``hire.manage``, ``hire_campaigns_enabled``): briefs
  and their lifecycle, templates.
* ``creator_router`` (CREATOR): the brief of an open public campaign.
* ``admin_router``: briefs held by moderation.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import DbSession, EntitlementsDep, Principal, SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.api.v1.hire_access import hire_access
from app.campaigns.brief import Brief, templates
from app.campaigns.models import Campaign, CampaignItem, CampaignState, Visibility
from app.campaigns.service import CampaignService, accepting, creator_view
from app.common.audit import AuditAction, record_audit
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.errors import ErrorCode, ForbiddenError, NotFoundError
from app.db.tenancy import allow_cross_tenant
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
CreatorViewer = Annotated[
    Principal, Depends(hire_access(Permission.HIRE_MANAGE, Permission.MARKET_VIEW))
]


def _service(
    db: DbSession, settings: SettingsDep, entitlements: EntitlementsDep
) -> CampaignService:
    return CampaignService(db, settings, entitlements=entitlements, ai=MarketAi(db, settings))


Service = Annotated[CampaignService, Depends(_service)]


def _view(row: Campaign, items: list[CampaignItem] | None = None) -> dict[str, Any]:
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
        "rejected_reason": row.moderation_reason if row.state == CampaignState.REJECTED else None,
        "version": row.version,
        **({"brief": row.brief, "items": [_item(i) for i in items]} if items is not None else {}),
    }


def _item(row: CampaignItem) -> dict[str, Any]:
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


@seller_router.get("", summary="My campaigns", dependencies=[CampaignsOn])
async def list_campaigns(
    principal: Seller, service: Service, state: Annotated[CampaignState | None, Query()] = None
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


@creator_router.get(
    "/{campaign_id}", summary="A campaign's brief, for creators", dependencies=[CampaignsOn]
)
async def opportunity(
    campaign_id: uuid.UUID, principal: CreatorViewer, db: DbSession
) -> dict[str, Any]:
    with allow_cross_tenant("opportunity: a public campaign's brief"):
        row = await db.scalar(
            sa.select(Campaign).where(
                Campaign.id == campaign_id,
                Campaign.state == CampaignState.OPEN,
                Campaign.visibility == Visibility.PUBLIC,
            )
        )
    if row is None:
        raise NotFoundError()
    return creator_view(row)


# ---------------------------------------------------------------- admin ---


class Decision(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@admin_router.get("/moderation", summary="Briefs waiting for review")
async def moderation(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    rows = await db.scalars(
        sa.select(Campaign)
        .where(Campaign.state == CampaignState.PENDING_REVIEW)
        .order_by(Campaign.updated_at)
        .limit(100)
    )
    return {
        "items": [
            {"id": r.id, "tenant_id": r.tenant_id, "held_by": r.moderation_reason, "brief": r.brief}
            for r in rows.all()
        ]
    }


async def _decide(
    campaign_id: uuid.UUID, approve: bool, body: Decision, admin: Any, db: Any, settings: Any
) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    service = CampaignService(db, settings)
    row = await service.decide(await service.get(campaign_id), approve=approve, reason=body.reason)
    await record_audit(
        db,
        AuditAction.ADMIN_CAMPAIGN_DECIDED,
        entity_type="campaigns",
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
