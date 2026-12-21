"""The Pricing Book over HTTP (fees program, P2).

``GET /v1/fees/quote`` is public: the seller's total for a creator price, for the site's
calculator and the apps. ``/v1/admin/pricing`` is the operator's: reading needs
``admin.billing_read``, every write ``admin.pricing_write`` (SUPERADMIN) and is audited.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from pydantic import AwareDatetime, BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import DbSession, SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.billing.plan_admin import current_plans
from app.core.clock import utc_now
from app.fees import rates
from app.fees.quote import DealType, quote
from app.pricing.impact import impact, recent_use
from app.pricing.models import PricingVersion
from app.pricing.plan_preview import plan_preview
from app.pricing.schema import PriceBody
from app.pricing.service import PricingService

router = APIRouter(prefix="/fees", tags=["fees"])
admin_router = APIRouter(prefix="/admin/pricing", tags=["admin"], include_in_schema=False)

#: ৳10 lakh, as the sponsored offer's own guard.
MAX_QUOTE_PAISA = 100_000_000


@router.get("/quote", summary="What a seller pays for a creator price")
async def fee_quote(
    response: Response,
    db: DbSession,
    amount: Annotated[int, Query(ge=1, le=MAX_QUOTE_PAISA, description="Creator price, paisa")],
    deal_type: Annotated[DealType, Query(alias="type")] = DealType.SPONSOR,
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "public, max-age=60"
    return {
        "type": deal_type,
        "vat_included": True,
        **asdict(quote(amount, await rates.current(db))),
    }


# ------------------------------------------------------------------- admin ---


class DraftPayload(BaseModel):
    #: ``None`` starts from the version in force.
    body: dict[str, Any] | None = None


class DraftEditPayload(BaseModel):
    body: dict[str, Any]


class PublishPayload(BaseModel):
    #: ``None`` = now. Changes that cost people more must be given notice.
    effective_from: AwareDatetime | None = None
    reason: str = Field(min_length=3, max_length=300)
    #: Withdraw a version that is scheduled and has not begun.
    replace_scheduled: bool = False


class AnnouncePayload(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class RollbackPayload(PublishPayload):
    to_version: int = Field(ge=1)


def _view(row: PricingVersion) -> dict[str, Any]:
    return {
        "id": row.id,
        "number": row.number,
        "state": row.state,
        "effective_from": row.effective_from,
        "body": row.body,
        "reason": row.reason,
        "created_by": row.created_by,
        "created_at": row.created_at,
        "published_by": row.published_by,
        "published_at": row.published_at,
    }


def _service(db: AdminDb, settings: SettingsDep, admin: CurrentAdmin) -> PricingService:
    return PricingService(db, settings, actor=admin.label)


@admin_router.get("/active", summary="The prices in force")
async def active_version(db: AdminDb, settings: SettingsDep, admin: CurrentAdmin) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    return _view(await _service(db, settings, admin).in_force())


@admin_router.get("/versions", summary="Every version, newest first")
async def list_versions(db: AdminDb, settings: SettingsDep, admin: CurrentAdmin) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    return {"items": [_view(row) for row in await _service(db, settings, admin).versions()]}


@admin_router.post("/draft", status_code=201, summary="Start a draft")
async def create_draft(
    payload: DraftPayload, db: AdminDb, settings: SettingsDep, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.PRICING_WRITE)
    return _view(await _service(db, settings, admin).create_draft(payload.body))


@admin_router.put("/draft", summary="Replace the draft's prices")
async def update_draft(
    payload: DraftEditPayload, db: AdminDb, settings: SettingsDep, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.PRICING_WRITE)
    return _view(await _service(db, settings, admin).update_draft(payload.body))


@admin_router.post("/draft/preview", summary="The draft against the last 90 days")
async def preview_draft(db: AdminDb, settings: SettingsDep, admin: CurrentAdmin) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    service = _service(db, settings, admin)
    draft = PriceBody.model_validate((await service.draft()).body)
    current = PriceBody.model_validate((await service.in_force()).body)
    diff = await service.compare(draft)
    now = utc_now()
    shops = await recent_use(db, now)
    return {
        **impact(current, draft, shops),
        # Plans (PLANS_PROMPT.md Q2): break-evens and ecomsbd's net per plan, web and Play.
        "plans": plan_preview(draft, shops, await current_plans(db, now)),
        "changes": [change.model_dump(mode="json") for change in diff],
        "needs_notice": any(change.worse for change in diff),
        "notice_days": settings.market_terms_notice_days,
    }


@admin_router.post("/draft/publish", summary="Publish the draft, now or later")
async def publish_draft(
    payload: PublishPayload, db: AdminDb, settings: SettingsDep, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.PRICING_WRITE)
    return _view(await _service(db, settings, admin).publish(**payload.model_dump()))


@admin_router.post("/announce", summary="Tell shops about the version in force, once")
async def announce(
    payload: AnnouncePayload, db: AdminDb, settings: SettingsDep, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.PRICING_WRITE)
    return _view(await _service(db, settings, admin).announce(payload.reason))


@admin_router.post("/rollback", summary="Publish an old version again as a new one")
async def rollback(
    payload: RollbackPayload, db: AdminDb, settings: SettingsDep, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.PRICING_WRITE)
    values = payload.model_dump()
    return _view(await _service(db, settings, admin).rollback(values.pop("to_version"), **values))
