"""The number a shop's customers should call (operator task 2026-11-29).

``customer_contact_phone`` is a shop setting: the number platform SMS and voice
give the customer when they need the shop (the confirm link, tracking SMS, the
press-3 callback SMS, a transferred call). It defaults to the shop's pickup
phone until an owner or manager sets another one in Settings → SMS.

Stored encrypted in ``Tenant.settings`` (like the pickup phone, which has its
own column), so no migration: ``customer_contact_phone_enc`` holds the E.164
number sealed under :data:`CONTACT_CONTEXT`, ``customer_contact_phone_last4``
the last four digits for support. Never logged, never in an audit context.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from app.common.phone import PhoneNumber, try_normalize_bd_phone

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.core.security import CredentialVault
    from app.tenants.models import Tenant

__all__ = [
    "CONTACT_CONTEXT",
    "CONTACT_KEY",
    "ContactSource",
    "ShopContact",
    "call_line_contact",
    "set_customer_contact",
    "shop_contact",
    "shop_contact_of",
    "with_call_line",
]

#: ``Tenant.settings`` keys.
CONTACT_KEY = "customer_contact_phone_enc"
CONTACT_LAST4_KEY = "customer_contact_phone_last4"
CONTACT_CONTEXT = "tenant.customer_contact_phone"
_PICKUP_CONTEXT = "tenant.pickup_phone"


class ContactSource(StrEnum):
    #: Set by the shop in Settings → SMS.
    SHOP = "SHOP"
    #: Not set: the shop's pickup phone.
    PICKUP = "PICKUP"


@dataclass(frozen=True, slots=True)
class ShopContact:
    phone: PhoneNumber
    source: ContactSource


def _vault() -> CredentialVault:
    from app.api.deps import get_vault

    return get_vault()


def shop_contact_of(tenant: Tenant | None) -> ShopContact | None:
    """The shop's customer contact number, or ``None`` when it has none at all."""
    if tenant is None:
        return None
    vault = _vault()
    sealed = (tenant.settings or {}).get(CONTACT_KEY)
    if isinstance(sealed, str) and sealed:
        phone = try_normalize_bd_phone(vault.decrypt(sealed, context=CONTACT_CONTEXT))
        if phone is not None:
            return ShopContact(phone, ContactSource.SHOP)
    if tenant.pickup_phone_enc:
        phone = try_normalize_bd_phone(
            vault.decrypt(tenant.pickup_phone_enc, context=_PICKUP_CONTEXT)
        )
        if phone is not None:
            return ShopContact(phone, ContactSource.PICKUP)
    return None


async def shop_contact(db: AsyncSession, tenant_id: uuid.UUID) -> ShopContact | None:
    from app.tenants.models import Tenant

    return shop_contact_of(await db.get(Tenant, tenant_id))


def set_customer_contact(tenant: Tenant, phone: PhoneNumber | None) -> bool:
    """Set (or, with ``None``, clear back to the pickup phone) the shop's
    contact number. ``True`` when the stored value changed."""
    settings = dict(tenant.settings or {})
    current = shop_contact_of(tenant)
    was_set = current is not None and current.source is ContactSource.SHOP
    if phone is None:
        if not was_set and CONTACT_KEY not in settings:
            return False
        settings.pop(CONTACT_KEY, None)
        settings.pop(CONTACT_LAST4_KEY, None)
    else:
        if was_set and current is not None and current.phone.e164 == phone.e164:
            return False
        settings[CONTACT_KEY] = _vault().encrypt(phone.e164, context=CONTACT_CONTEXT)
        settings[CONTACT_LAST4_KEY] = phone.last4
    # A new dict, so the JSON column is written.
    tenant.settings = settings
    return True


async def call_line_contact(db: AsyncSession, tenant: Tenant | None) -> ShopContact | None:
    """The contact for an SMS's Call line: ``None`` while ``sms_call_line_enabled``
    is off for the shop (default), so the SMS stays as it was."""
    from app.common.feature_flags import FeatureFlagService, FlagKey

    if tenant is None or not await FeatureFlagService(db).is_enabled(
        FlagKey.SMS_CALL_LINE_ENABLED, tenant_id=tenant.id
    ):
        return None
    # Launch run 19: the shop's own switch too (Settings → Features).
    if (tenant.settings or {}).get("sms_call_line") is not True:
        return None
    return shop_contact_of(tenant)


def with_call_line(text: str, contact: ShopContact | None) -> str:
    """``text`` + `` Call: 01XXXXXXXXX`` when the whole SMS stays one GSM
    segment; otherwise ``text`` unchanged (operator task 2026-11-29)."""
    if contact is None:
        return text
    from app.notifications.transport import fits_one_gsm_segment

    candidate = f"{text} Call: {contact.phone.national}"
    return candidate if fits_one_gsm_segment(candidate) else text
