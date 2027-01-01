"""Whether a shop can use what a credit pack holds. A pack it cannot use is not sold.

The answer is the platform's own for the shop (its flag, and a provider that can send or
call now), never the shop's choice: a shop that turned automatic calls off itself may buy
calls and use them once it turns them on again.

Only buying asks here. Credit a shop has, and a payment that was already made or sent, are
untouched.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.tenants.switches import ShopSwitch, runs_for_shop, shop_switch_on

__all__ = ["pack_blocker", "require_usable", "switched_off"]

CALLS = "CALLS"

_WHY = {
    "CALLS_NOT_AVAILABLE": (
        "Automatic calls cannot run for your shop yet, so this pack is not sold",
        "আপনার দোকানে স্বয়ংক্রিয় কল এখনো চালানো যায় না, তাই এই প্যাক বিক্রি হচ্ছে না",
    ),
    "SMS_NOT_AVAILABLE": (
        "SMS cannot be sent right now, so this pack is not sold",
        "এখন এসএমএস পাঠানো যাচ্ছে না, তাই এই প্যাক বিক্রি হচ্ছে না",
    ),
}


async def sms_can_be_sent(db: AsyncSession) -> bool:
    from app.confirmations.links import current_sms_transport

    return (await current_sms_transport(db)).is_configured


async def pack_blocker(db: AsyncSession, tenant_id: uuid.UUID, kind: str) -> str | None:
    """Why this shop could not use a pack of ``kind``, or ``None``."""
    if kind == CALLS:
        runs = await runs_for_shop(db, tenant_id, ShopSwitch.VOICE_CALLS)
        return None if runs else "CALLS_NOT_AVAILABLE"
    return None if await sms_can_be_sent(db) else "SMS_NOT_AVAILABLE"


async def switched_off(db: AsyncSession, tenant_id: uuid.UUID, kind: str) -> bool:
    """The shop itself has automatic calls off: a pack waits until it turns them on."""
    return kind == CALLS and not await shop_switch_on(db, tenant_id, ShopSwitch.VOICE_CALLS)


async def require_usable(db: AsyncSession, tenant_id: uuid.UUID, pack: Any) -> None:
    """Before any payment for ``pack`` starts or is recorded."""
    reason = await pack_blocker(db, tenant_id, str(pack.kind))
    if reason is None:
        return
    english, bangla = _WHY[reason]
    raise AppError(
        f"{english}. If you already sent the money, write to support with the TrxID",
        code=ErrorCode.FEATURE_DISABLED,
        message_bn=f"{bangla}। টাকা পাঠিয়ে থাকলে TrxID দিয়ে সাপোর্টে লিখুন",
        details={"code": "PACK_NOT_USABLE", "reason": reason, "field": "pack_code"},
    )
