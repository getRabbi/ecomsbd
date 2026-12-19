"""Promotions over HTTP (fees program, P4).

``/v1/promotions`` is the seller's: the offers they can use, codes, the one-time phone check
and the fee of a deal with their best offer. ``/v1/admin/promotions`` is the operator's:
reading needs ``admin.billing_read``, every write ``admin.promo_write`` and is audited.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import (
    DbSession,
    SettingsDep,
    TenantPrincipal,
    client_ip,
    require_permission,
)
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.core.clock import ensure_utc, utc_now
from app.core.errors import NotFoundError
from app.db.tenancy import allow_cross_tenant
from app.fees.quote import DealType
from app.promotions import phones
from app.promotions.codes import fold
from app.promotions.engine import Deal, body_of
from app.promotions.models import CouponCode, Promotion, PromotionRedemption, RedemptionState
from app.promotions.offers import CodeContext, CodeResult, OfferService
from app.promotions.people import links
from app.promotions.schema import PromotionBody
from app.promotions.service import MAX_CODES, PromotionService
from app.promotions.stats import simulate, stats
from app.tenants.models import Tenant
from app.tenants.roles import Permission

router = APIRouter(prefix="/promotions", tags=["promotions"])
admin_router = APIRouter(prefix="/admin/promotions", tags=["admin"], include_in_schema=False)

BillingManager = Annotated[object, Depends(require_permission(Permission.BILLING_MANAGE))]
ClientIp = Annotated[str | None, Depends(client_ip)]
#: ৳10 lakh, as the public fee quote.
MAX_PAISA = 100_000_000


# ------------------------------------------------------------------ seller ---


class CodeContextPayload(BaseModel):
    #: ``DEAL`` (the fee breakdown), ``WORKSTATION`` (SMS and calls) or ``PACK`` (web checkout).
    place: Literal["DEAL", "WORKSTATION", "PACK"]
    deal_type: DealType | None = None
    amount_paisa: int | None = Field(default=None, ge=1, le=MAX_PAISA)
    pack_code: str | None = Field(default=None, max_length=40)


class CodePayload(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    context: CodeContextPayload


class CodeResponse(BaseModel):
    valid: bool
    result: str
    message_en: str
    message_bn: str
    saved_paisa: int | None = None
    sms: int = 0
    calls: int = 0
    promotion: dict[str, Any] | None = None


class PhoneStartPayload(BaseModel):
    phone: str = Field(min_length=6, max_length=20)


class PhoneStartResponse(BaseModel):
    challenge_id: uuid.UUID
    last2: str
    expires_in_seconds: int
    debug_code: str | None = None


class PhoneVerifyPayload(BaseModel):
    challenge_id: uuid.UUID
    code: str = Field(min_length=4, max_length=10)


def _offers(db: DbSession, settings: SettingsDep) -> OfferService:
    return OfferService(db, settings)


Offers = Annotated[OfferService, Depends(_offers)]


def _context(payload: CodeContextPayload) -> CodeContext:
    return CodeContext(**payload.model_dump())


def _code(result: CodeResult) -> CodeResponse:
    return CodeResponse.model_validate(result, from_attributes=True)


@router.get("/mine", summary="The offers this shop can use now")
async def my_offers(principal: TenantPrincipal, offers: Offers) -> dict[str, Any]:
    return await offers.mine(principal.require_tenant())


@router.get("/quote", summary="The fee of a deal with this shop's best offer")
async def my_quote(
    principal: TenantPrincipal,
    offers: Offers,
    deal_type: Annotated[DealType, Query(alias="type")],
    amount: Annotated[int | None, Query(ge=1, le=MAX_PAISA, description="Creator price")] = None,
    creator: Annotated[uuid.UUID | None, Query()] = None,
) -> dict[str, Any]:
    """``promotion`` is the offer that applies; ``locked`` one that waits for a proved phone.
    Without an amount (a commission deal) ``promotion.up_to_paisa`` says what it can save."""
    return await offers.quote(
        principal.require_tenant(), Deal(deal_type, amount, creator_tenant_id=creator)
    )


@router.post("/code/check", response_model=CodeResponse, summary="Is this code good here?")
async def check_code(
    payload: CodePayload,
    principal: TenantPrincipal,
    _: BillingManager,
    offers: Offers,
    address: ClientIp,
) -> CodeResponse:
    """Changes nothing. Too many wrong codes: 429."""
    return _code(
        await offers.check(
            principal.require_tenant(), payload.code, _context(payload.context), client_ip=address
        )
    )


@router.post("/code/apply", response_model=CodeResponse, summary="Use a code")
async def apply_code(
    payload: CodePayload,
    principal: TenantPrincipal,
    _: BillingManager,
    offers: Offers,
    address: ClientIp,
) -> CodeResponse:
    """SMS and calls arrive at once (``APPLIED``); a fee or pack code is saved for the next
    deal or pack (``OK``). Sending it again changes nothing."""
    return _code(
        await offers.apply(
            principal.require_tenant(), payload.code, _context(payload.context), client_ip=address
        )
    )


@router.post("/phone/start", response_model=PhoneStartResponse, summary="Text me a code")
async def start_phone(
    payload: PhoneStartPayload,
    principal: TenantPrincipal,
    _: BillingManager,
    db: DbSession,
    settings: SettingsDep,
    address: ClientIp,
) -> PhoneStartResponse:
    """Some offers are one per person, so a phone is proved first. The number is not kept."""
    made = await phones.start(
        db,
        settings,
        tenant_id=principal.require_tenant(),
        user_id=principal.user_id,
        phone=payload.phone,
        client_ip=address,
    )
    return PhoneStartResponse(
        challenge_id=made.id,
        last2=made.last2,
        expires_in_seconds=made.expires_in_seconds,
        debug_code=made.debug_code,
    )


@router.post("/phone/verify", summary="Check the texted code")
async def verify_phone(
    payload: PhoneVerifyPayload,
    principal: TenantPrincipal,
    _: BillingManager,
    db: DbSession,
    settings: SettingsDep,
    offers: Offers,
) -> dict[str, Any]:
    """Answers with the offers, now unlocked."""
    tenant_id = principal.require_tenant()
    await phones.verify(
        db, settings, tenant_id=tenant_id, challenge_id=payload.challenge_id, code=payload.code
    )
    return await offers.mine(tenant_id)


# ------------------------------------------------------------------- admin ---


class SharedCodePayload(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    channel: str | None = Field(default=None, max_length=40)


class BulkCodesPayload(BaseModel):
    count: int = Field(ge=1, le=MAX_CODES)
    prefix: str = Field(default="", max_length=6)
    channel: str | None = Field(default=None, max_length=40)


class ReviewPayload(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


def _view(row: Promotion) -> dict[str, Any]:
    return {
        "id": row.id,
        "status": row.status,
        **body_of(row).model_dump(mode="json"),
        "used_paisa": row.used_paisa,
        "redemption_count": row.redemption_count,
        "created_by": row.created_by,
        "created_at": row.created_at,
        "activated_at": row.activated_at,
    }


def _code_view(row: CouponCode) -> dict[str, Any]:
    return {
        "id": row.id,
        "promotion_id": row.promotion_id,
        "code": row.code,
        "single_use": row.single_use,
        "used_count": row.used_count,
        "channel": row.channel,
        "created_at": row.created_at,
    }


def _use_view(row: PromotionRedemption) -> dict[str, Any]:
    names = (
        "id",
        "promotion_id",
        "tenant_id",
        "creator_tenant_id",
        "deal_type",
        "deal_id",
        "state",
        "reserved_paisa",
        "consumed_paisa",
        "credited_paisa",
        "credited_to",
        "settled_amount_paisa",
        "flags",
        "decided_by",
        "decided_at",
        "decision_reason",
        "created_at",
    )
    return {name: getattr(row, name) for name in names}


async def _uses(db: AdminDb, rows: list[PromotionRedemption]) -> dict[str, Any]:
    """Uses with the names of both sides."""
    ids = {i for row in rows for i in (row.tenant_id, row.creator_tenant_id) if i}
    found = await db.execute(sa.select(Tenant.id, Tenant.name).where(Tenant.id.in_(ids)))
    names = dict(found.tuples().all())
    return {
        "items": [
            {
                **_use_view(row),
                "shop_name": names.get(row.tenant_id),
                "creator_name": names.get(row.creator_tenant_id) if row.creator_tenant_id else None,
            }
            for row in rows
        ]
    }


def _service(db: AdminDb, settings: SettingsDep, admin: CurrentAdmin) -> PromotionService:
    return PromotionService(db, settings, actor=admin.label)


Service = Annotated[PromotionService, Depends(_service)]


@admin_router.get("", summary="Every promotion, newest first")
async def list_promotions(service: Service, admin: CurrentAdmin) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    return {"items": [_view(row) for row in await service.promotions()]}


@admin_router.post("", status_code=201, summary="Write a promotion (a draft)")
async def create_promotion(
    body: PromotionBody, service: Service, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.PROMO_WRITE)
    return _view(await service.create(body))


@admin_router.post("/simulate", summary="What a promotion may cost and when it pays back")
async def simulate_promotion(
    body: PromotionBody, db: AdminDb, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    return await simulate(db, body, utc_now())


@admin_router.get("/review", summary="Uses that wait for a decision, oldest first")
async def review_queue(service: Service, db: AdminDb, admin: CurrentAdmin) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    return await _uses(db, await service.redemptions(state=RedemptionState.HELD, limit=200))


@admin_router.get("/review/{use_id}/links", summary="What the shop and the creator share now")
async def review_links(
    use_id: uuid.UUID, db: AdminDb, settings: SettingsDep, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    with allow_cross_tenant("admin: are a shop and a creator the same people"):
        row = await db.get(PromotionRedemption, use_id)
        if row is None:
            raise NotFoundError("Not found")
        found = (
            await links(db, settings, row.tenant_id, row.creator_tenant_id, now=utc_now())
            if row.creator_tenant_id
            else []
        )
    return {"links": found}


@admin_router.get("/coupons", summary="Search codes of every promotion")
async def search_codes(
    db: AdminDb, admin: CurrentAdmin, q: Annotated[str, Query(max_length=40)] = ""
) -> dict[str, Any]:
    """Codes that start with ``q``, newest first; without it the latest ones."""
    admin.require(AdminPermission.BILLING_READ)
    stmt = sa.select(CouponCode, Promotion).join(Promotion)
    if q.strip():
        stmt = stmt.where(CouponCode.code_normalised.startswith(fold(q), autoescape=True))
    rows = await db.execute(stmt.order_by(CouponCode.created_at.desc(), CouponCode.id).limit(100))
    return {
        "items": [
            {**_code_view(code), "promotion_name": row.name_en, "promotion_status": row.status}
            for code, row in rows.tuples()
        ]
    }


@admin_router.post("/review/{use_id}/{decision}", summary="Clear or refuse a held use")
async def decide(
    use_id: uuid.UUID,
    decision: Literal["clear", "reject"],
    payload: ReviewPayload,
    service: Service,
    admin: CurrentAdmin,
) -> dict[str, Any]:
    admin.require(AdminPermission.PROMO_WRITE)
    return _use_view(await service.decide(use_id, clear=decision == "clear", reason=payload.reason))


@admin_router.get("/{promotion_id}", summary="One promotion and its numbers")
async def get_promotion(
    promotion_id: uuid.UUID, db: AdminDb, service: Service, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    row = await service.get(promotion_id)
    now = utc_now()
    return {
        **_view(row),
        "stats": await stats(db, row, now),
        "economics": await simulate(db, body_of(row), now),
    }


@admin_router.put("/{promotion_id}", summary="Change a promotion")
async def update_promotion(
    promotion_id: uuid.UUID, body: PromotionBody, service: Service, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.PROMO_WRITE)
    return _view(await service.update(promotion_id, body))


@admin_router.get("/{promotion_id}/redemptions", summary="Who used it")
async def list_redemptions(
    promotion_id: uuid.UUID,
    service: Service,
    db: AdminDb,
    admin: CurrentAdmin,
    state: Annotated[RedemptionState | None, Query()] = None,
    code_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    return await _uses(
        db,
        await service.redemptions(
            promotion_id=promotion_id, state=state, code_id=code_id, limit=limit
        ),
    )


@admin_router.get("/{promotion_id}/codes", summary="Its codes")
async def list_codes(
    promotion_id: uuid.UUID,
    service: Service,
    admin: CurrentAdmin,
    fmt: Annotated[Literal["json", "csv"], Query(alias="format")] = "json",
) -> Any:
    admin.require(AdminPermission.BILLING_READ)
    rows = await service.codes(promotion_id)
    if fmt == "json":
        return {"items": [_code_view(row) for row in rows]}
    return _csv(rows)


def _csv(rows: list[CouponCode]) -> Response:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["code", "channel", "used", "created_at"])
    for row in rows:
        made: datetime = ensure_utc(row.created_at)
        # A channel name is typed by a person: never let a spreadsheet run it.
        channel = row.channel or ""
        if channel[:1] in ("=", "+", "-", "@"):
            channel = f"'{channel}"
        writer.writerow([row.code, channel, row.used_count, made.isoformat()])
    return Response(
        out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="codes.csv"'},
    )


@admin_router.post("/{promotion_id}/codes", status_code=201, summary="Add one shared code")
async def add_code(
    promotion_id: uuid.UUID, payload: SharedCodePayload, service: Service, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.PROMO_WRITE)
    return _code_view(await service.add_code(promotion_id, payload.code, channel=payload.channel))


@admin_router.post(
    "/{promotion_id}/codes/bulk", status_code=201, summary="Make codes for one shop each"
)
async def make_codes(
    promotion_id: uuid.UUID, payload: BulkCodesPayload, service: Service, admin: CurrentAdmin
) -> dict[str, Any]:
    admin.require(AdminPermission.PROMO_WRITE)
    rows = await service.make_codes(
        promotion_id, count=payload.count, prefix=payload.prefix, channel=payload.channel
    )
    return {"items": [_code_view(row) for row in rows]}


@admin_router.post("/{promotion_id}/{step}", summary="Start, pause, resume or end it")
async def move_promotion(
    promotion_id: uuid.UUID,
    step: Literal["activate", "pause", "resume", "end"],
    service: Service,
    admin: CurrentAdmin,
) -> dict[str, Any]:
    admin.require(AdminPermission.PROMO_WRITE)
    return _view(await service.move(promotion_id, step))
