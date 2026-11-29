"""The shop's SMS switches (launch run 14).

``GET /v1/shop/sms-settings`` and ``PATCH``: the shop's own opt-in for the SMS
confirm link. With the platform flag ``confirmation_sms_link_enabled`` on, a
customer gets a link only from a shop that switched it on here (default off),
because every link is an SMS that costs from the SMS balance.

``available`` is the platform side (flag, a sending SMS transport,
``PUBLIC_WEB_URL``); ``enabled`` is the shop's switch. Clients show the switch
only while it is available. Order-update SMS keep their own switch, the
messaging channel ``SMS`` (``POST /v1/messaging/channels/SMS``).

``GET /v1/shop/customer-contact`` and ``PATCH`` (operator task 2026-11-29): the
number platform SMS and voice give customers (``customer_contact_phone``),
default the pickup phone. Owner or manager only.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import DbSession, TenantPrincipal, require_permission
from app.common.audit import AuditAction, record_audit
from app.common.phone import normalize_bd_phone
from app.confirmations.links import SHOP_LINK_SWITCH, links_available, shop_link_switch
from app.core.errors import AppError, ErrorCode, ForbiddenError
from app.tenants.contact import ContactSource, set_customer_contact, shop_contact_of
from app.tenants.models import Tenant
from app.tenants.roles import Permission, TenantRole

router = APIRouter(prefix="/shop", tags=["shop"])


class SmsSwitch(BaseModel):
    available: bool
    enabled: bool


class SmsSettingsResponse(BaseModel):
    confirmation_link: SmsSwitch


class SmsSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_link_enabled: bool


async def _response(db: DbSession, principal: TenantPrincipal) -> SmsSettingsResponse:
    tenant_id = principal.require_tenant()
    return SmsSettingsResponse(
        confirmation_link=SmsSwitch(
            available=await links_available(db, tenant_id),
            enabled=await shop_link_switch(db, tenant_id),
        )
    )


@router.get(
    "/sms-settings",
    response_model=SmsSettingsResponse,
    summary="The shop's SMS switches",
    dependencies=[Depends(require_permission(Permission.SETTINGS_MANAGE))],
)
async def get_sms_settings(db: DbSession, principal: TenantPrincipal) -> SmsSettingsResponse:
    return await _response(db, principal)


@router.patch(
    "/sms-settings",
    response_model=SmsSettingsResponse,
    summary="Switch the SMS confirm link on or off for this shop",
    dependencies=[Depends(require_permission(Permission.SETTINGS_MANAGE))],
)
async def update_sms_settings(
    payload: SmsSettingsPatch, db: DbSession, principal: TenantPrincipal
) -> SmsSettingsResponse:
    tenant_id = principal.require_tenant()
    enabled = payload.confirmation_link_enabled
    if enabled and not await links_available(db, tenant_id):
        raise AppError("The SMS confirm link is not available yet", code=ErrorCode.FEATURE_DISABLED)
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:  # pragma: no cover - the principal's own shop
        raise AppError("Shop not found", code=ErrorCode.NOT_FOUND)
    before = (tenant.settings or {}).get(SHOP_LINK_SWITCH) is True
    if before != enabled:
        # A new dict, so the JSON column is written.
        tenant.settings = {**(tenant.settings or {}), SHOP_LINK_SWITCH: enabled}
        await db.flush()
        await record_audit(
            db,
            AuditAction.SMS_SETTINGS_UPDATED,
            entity_type="tenant",
            entity_id=tenant_id,
            context={"confirmation_link_enabled": enabled},
            tenant_id=tenant_id,
        )
    return await _response(db, principal)


# ------------------------------------------------------ customer contact ---


class CustomerContactResponse(BaseModel):
    #: National form ``01XXXXXXXXX``; ``None`` when the shop has no number at all.
    customer_contact_phone: str | None
    #: ``SHOP`` = set here; ``PICKUP`` = the pickup phone (the default).
    source: Literal["SHOP", "PICKUP"] | None


class CustomerContactPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: A Bangladeshi mobile number; empty or ``null`` = back to the pickup phone.
    customer_contact_phone: str | None = Field(default=None, max_length=24)


def _owner_or_manager(principal: TenantPrincipal) -> None:
    if principal.role not in (TenantRole.OWNER, TenantRole.MANAGER):
        raise ForbiddenError("Only the shop owner or a manager can see or change this number")


def _contact_response(tenant: Tenant | None) -> CustomerContactResponse:
    contact = shop_contact_of(tenant)
    if contact is None:
        return CustomerContactResponse(customer_contact_phone=None, source=None)
    source: Literal["SHOP", "PICKUP"] = "SHOP" if contact.source is ContactSource.SHOP else "PICKUP"
    return CustomerContactResponse(customer_contact_phone=contact.phone.national, source=source)


@router.get(
    "/customer-contact",
    response_model=CustomerContactResponse,
    summary="The number customers are given to call the shop",
)
async def get_customer_contact(
    db: DbSession, principal: TenantPrincipal
) -> CustomerContactResponse:
    _owner_or_manager(principal)
    return _contact_response(await db.get(Tenant, principal.require_tenant()))


@router.patch(
    "/customer-contact",
    response_model=CustomerContactResponse,
    summary="Set the number customers are given (empty = the pickup phone)",
)
async def update_customer_contact(
    payload: CustomerContactPatch, db: DbSession, principal: TenantPrincipal
) -> CustomerContactResponse:
    _owner_or_manager(principal)
    tenant_id = principal.require_tenant()
    raw = (payload.customer_contact_phone or "").strip()
    phone = normalize_bd_phone(raw) if raw else None
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:  # pragma: no cover - the principal's own shop
        raise AppError("Shop not found", code=ErrorCode.NOT_FOUND)
    if set_customer_contact(tenant, phone):
        await db.flush()
        await record_audit(
            db,
            AuditAction.SHOP_CONTACT_UPDATED,
            entity_type="tenant",
            entity_id=tenant_id,
            context={"source": "SHOP" if phone else "PICKUP"},
            tenant_id=tenant_id,
        )
    return _contact_response(tenant)


__all__ = ["router"]
