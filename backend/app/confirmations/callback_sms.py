"""Press 3 on the IVR: also tell the customer the shop will call (operator task 2026-11-29).

The seller push (``CHAT_CALLBACK_REQUESTED``) always goes. With
``callback_sms_enabled`` on for the shop, the customer additionally gets one
SMS, one segment:

    ``<shop> apnake shighroi call korbe. Number: 01XXXXXXXXX``

Only when the shop's SMS is on (its order-update SMS switch, the messaging
channel ``SMS``, with the platform gateway sending), the shop has a customer
contact number (:mod:`app.tenants.contact`) and its SMS allowance has a segment
left. The SMS is a delivery of the callback notification, so a retried outbox
event finds it and never sends twice; it is metered like every customer SMS.
"""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger

__all__ = ["CallbackSms", "callback_text", "send_callback_sms"]

log = get_logger("app.confirmations")

#: Longest shop name tried; shorter when the SMS would need a second segment.
_SHOP_MAX = 24


class CallbackSms(StrEnum):
    SENT = "SENT"
    FLAG_OFF = "FLAG_OFF"
    #: Launch run 19: the shop has not turned "Callback SMS" on.
    SHOP_SWITCH_OFF = "SHOP_SWITCH_OFF"
    SMS_OFF = "SMS_OFF"
    NO_CONTACT = "NO_CONTACT"
    NO_CUSTOMER = "NO_CUSTOMER"
    NO_ALLOWANCE = "NO_ALLOWANCE"
    TOO_LONG = "TOO_LONG"
    ALREADY_SENT = "ALREADY_SENT"
    NOT_SENT = "NOT_SENT"


def callback_text(shop_name: str, contact_national: str) -> str | None:
    """The SMS, its shop name cut until it is one segment; ``None`` if it can't be."""
    from app.notifications.transport import count_sms_segments

    shop = " ".join(shop_name.split())[:_SHOP_MAX].strip() or "ecomsbd"
    while shop:
        text = f"{shop} apnake shighroi call korbe. Number: {contact_national}"
        if count_sms_segments(text) == 1:
            return text
        shop = shop[:-1].strip()
    return None


async def send_callback_sms(
    db: AsyncSession, payload: dict[str, Any], *, notification_dedupe_key: str
) -> CallbackSms:
    """Runs in the tenant-scoped session of the callback-requested handler."""
    from app.common.feature_flags import FeatureFlagService, FlagKey
    from app.confirmations.models import OrderConfirmation
    from app.core.errors import AppError
    from app.customers.models import Customer
    from app.messaging.service import channel_blocker
    from app.notifications.delivery import Channel, NotificationDelivery
    from app.notifications.models import Notification, NotificationKind
    from app.orders.models import Order
    from app.tenants.contact import shop_contact_of
    from app.tenants.models import Tenant

    confirmation = await db.get(OrderConfirmation, uuid.UUID(str(payload["confirmation_id"])))
    if confirmation is None:
        return CallbackSms.NO_CUSTOMER
    tenant_id = confirmation.tenant_id
    if not await FeatureFlagService(db).is_enabled(
        FlagKey.CALLBACK_SMS_ENABLED, tenant_id=tenant_id
    ):
        return CallbackSms.FLAG_OFF
    from app.tenants.switches import ShopSwitch, shop_switch_on

    if not await shop_switch_on(db, tenant_id, ShopSwitch.CALLBACK_SMS):
        return CallbackSms.SHOP_SWITCH_OFF
    if await channel_blocker(db, "SMS") is not None:
        return CallbackSms.SMS_OFF
    tenant = await db.get(Tenant, tenant_id)
    contact = shop_contact_of(tenant)
    if tenant is None or contact is None:
        return CallbackSms.NO_CONTACT
    order = await db.get(Order, confirmation.order_id)
    customer = (
        await db.get(Customer, order.customer_id)
        if order is not None and order.customer_id is not None
        else None
    )
    if customer is None:
        return CallbackSms.NO_CUSTOMER
    text = callback_text(tenant.name, contact.phone.national)
    if text is None:
        return CallbackSms.TOO_LONG
    notification_id = await db.scalar(
        sa.select(Notification.id).where(
            Notification.kind == str(NotificationKind.CHAT_CALLBACK_REQUESTED),
            Notification.dedupe_key == notification_dedupe_key,
        )
    )
    if notification_id is None:
        return CallbackSms.NOT_SENT
    already = await db.scalar(
        sa.select(NotificationDelivery.id).where(
            NotificationDelivery.notification_id == notification_id,
            NotificationDelivery.channel == str(Channel.SMS),
        )
    )
    if already is not None:
        return CallbackSms.ALREADY_SENT

    from app.api.deps import get_hasher, get_vault
    from app.confirmations.links import current_sms_transport
    from app.core.config import get_settings
    from app.customers.service import CustomerService
    from app.notifications.delivery import DeliveryState, NotificationDispatcher
    from app.notifications.transport import build_push_transport

    customers = CustomerService(db, hasher=get_hasher(), vault=get_vault())
    settings = get_settings()
    dispatcher = NotificationDispatcher(
        db,
        settings=settings,
        push=build_push_transport(settings),
        sms=await current_sms_transport(db),
    )
    try:
        async with db.begin_nested():
            delivery = await dispatcher.send_sms(
                tenant_id=tenant_id,
                notification_id=notification_id,
                phone_e164=customers.phone_number(customer).e164,
                body=text,
            )
    except AppError:
        # The month's SMS allowance is spent (or not in the plan): the push
        # alone tells the seller, as before this SMS existed.
        return CallbackSms.NO_ALLOWANCE
    if delivery is None:
        return CallbackSms.ALREADY_SENT
    return CallbackSms.SENT if delivery.state == str(DeliveryState.SENT) else CallbackSms.NOT_SENT
