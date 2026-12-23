"""The daily work of the staff panel.

``GET /admin/home``
    What waits for this person and how long, and the main numbers. Also the menu's counts.
``GET /admin/tenants/{id}/market``
    A seller's settlement mode and deals, a creator's channels.
``GET /admin/support-cases/{id}``
    One case with its answers and notes.
``POST /admin/support-cases/{id}/messages``
    Answer the shop (a notice in their app and an e-mail) or write a note for the panel.
``POST /admin/tenants/{id}/block`` and ``/unblock``, ``POST /admin/users/{id}/block`` and ``/unblock``
    Stop a workspace or a person, and let them back in (:mod:`app.admin.blocking`).
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.admin import blocking
from app.admin.home import home
from app.admin.models import AdminPermission, SupportCase, SupportCaseStatus, SupportMessageKind
from app.admin.support import add_message, case_messages, message_view
from app.api.deps import SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.api.v1.admin_schemas import SupportCaseResponse
from app.core.errors import NotFoundError
from app.creators.models import CreatorChannel
from app.market.models import ListingStatus, MarketListing, SellerMarketSettings
from app.tenants.models import Tenant

__all__ = ["router"]

router = APIRouter(prefix="/admin", tags=["admin"], include_in_schema=False)


@router.get("/home", summary="What waits, how long, and the main numbers")
async def staff_home(admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    return await home(db, admin)


@router.get("/tenants/{tenant_id}/market", summary="A shop's or creator's marketplace side")
async def tenant_market(tenant_id: uuid.UUID, admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    """The seller's settlement mode and deals, the creator's channels and follower counts."""
    admin.require(AdminPermission.TENANT_READ)
    seller = await db.scalar(
        sa.select(SellerMarketSettings).where(SellerMarketSettings.tenant_id == tenant_id)
    )
    channels = await db.scalars(
        sa.select(CreatorChannel)
        .where(CreatorChannel.tenant_id == tenant_id)
        .order_by(CreatorChannel.created_at)
    )
    # Live ones first; a draft was never shown to anybody.
    listings = await db.scalars(
        sa.select(MarketListing)
        .where(MarketListing.tenant_id == tenant_id, MarketListing.status != ListingStatus.DRAFT)
        .order_by(
            sa.case((MarketListing.status == ListingStatus.ACTIVE, 0), else_=1),
            MarketListing.updated_at.desc(),
        )
        .limit(200)
    )
    return {
        "seller": None if seller is None else {"settlement_mode": seller.settlement_mode},
        "channels": [
            {
                "id": row.id,
                "platform": row.platform,
                "url": row.url,
                "followers_declared": row.followers_declared,
                "followers_verified": row.followers_verified,
                "verified_at": row.verified_at,
                "verified_by": row.verified_by,
            }
            for row in channels.all()
        ],
        "listings": [
            {
                "id": row.id,
                "title": row.title_en or row.title_bn,
                "slug": row.slug,
                "status": row.status,
                "price_paisa": row.display_price_paisa,
                "published_at": row.published_at,
                "moderation_reason": row.moderation_reason,
            }
            for row in listings.all()
        ],
    }


# ---------------------------------------------------------------- support ---


async def _case_view(db: AdminDb, case: SupportCase) -> dict[str, Any]:
    shop = (
        await db.scalar(sa.select(Tenant.name).where(Tenant.id == case.tenant_id))
        if case.tenant_id
        else None
    )
    meta = case.metadata_json or {}
    view = SupportCaseResponse.model_validate(case, from_attributes=True).model_dump()
    return view | {
        "shop_name": shop,
        "messages": [message_view(row) for row in await case_messages(db, case.id)],
        # What the app added to a feedback; never the storage key.
        "from_app": {
            key: meta.get(key) for key in ("screen", "app_version", "platform") if meta.get(key)
        },
        "has_screenshot": bool(meta.get("screenshot_key")),
    }


@router.get("/support-cases/{case_id}", summary="One case with its answers and notes")
async def support_case(case_id: uuid.UUID, admin: CurrentAdmin, db: AdminDb) -> dict[str, Any]:
    admin.require(AdminPermission.SUPPORT_CASE_WRITE)
    case = await db.get(SupportCase, case_id)
    if case is None:
        raise NotFoundError("No such support case")
    return await _case_view(db, case)


class MessageIn(BaseModel):
    kind: SupportMessageKind
    #: A notice shows the whole answer, so it stays short enough to read on a phone.
    body: str = Field(min_length=2, max_length=2000)
    #: Move the case at the same time. Solving it keeps this text as the solution.
    status: SupportCaseStatus | None = None


@router.post("/support-cases/{case_id}/messages", status_code=201, summary="Answer or note")
async def write_message(
    case_id: uuid.UUID, body: MessageIn, admin: CurrentAdmin, db: AdminDb, settings: SettingsDep
) -> dict[str, Any]:
    case, _row = await add_message(
        db, admin, settings, case_id, kind=body.kind, body=body.body, status=body.status
    )
    return await _case_view(db, case)


# --------------------------------------------------------------- blocking ---


class BlockIn(BaseModel):
    reason: str = Field(min_length=8, max_length=400)


async def _shop(
    tenant_id: uuid.UUID, body: BlockIn, admin: Any, db: Any, *, blocked: bool
) -> dict[str, Any]:
    tenant, changed = await blocking.set_shop_blocked(
        db, admin, tenant_id, blocked=blocked, reason=body.reason
    )
    return {"tenant_id": tenant.id, "status": tenant.status, "changed": changed}


@router.post("/tenants/{tenant_id}/block", summary="Stop a shop or creator, with a reason")
async def block_shop(
    tenant_id: uuid.UUID, body: BlockIn, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    return await _shop(tenant_id, body, admin, db, blocked=True)


@router.post("/tenants/{tenant_id}/unblock", summary="Let a shop or creator back in")
async def unblock_shop(
    tenant_id: uuid.UUID, body: BlockIn, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    return await _shop(tenant_id, body, admin, db, blocked=False)


async def _person(
    user_id: uuid.UUID, body: BlockIn, admin: Any, db: Any, *, blocked: bool
) -> dict[str, Any]:
    user, changed = await blocking.set_user_blocked(
        db, admin, user_id, blocked=blocked, reason=body.reason
    )
    return {"user_id": user.id, "status": user.status, "changed": changed}


@router.post("/users/{user_id}/block", summary="Stop a person in every workspace")
async def block_user(
    user_id: uuid.UUID, body: BlockIn, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    return await _person(user_id, body, admin, db, blocked=True)


@router.post("/users/{user_id}/unblock", summary="Let a person back in")
async def unblock_user(
    user_id: uuid.UUID, body: BlockIn, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    return await _person(user_id, body, admin, db, blocked=False)
