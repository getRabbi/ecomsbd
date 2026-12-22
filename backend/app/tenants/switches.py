"""The shop's own opt-in switches (launch run 19).

A platform flag being on — even globally — only makes a switch *visible*.
Nothing calls a customer, sends an SMS or spends money until the shop's owner
or a manager turns its switch on in Settings. Every switch is off by default.

The switches live in ``Tenant.settings`` (``True`` = on; anything else = off),
except two that already had their own home:

*   ``bdcourier`` — the shop's BD Courier connection (``risk_provider_connections``
    ``enabled``), which also needs the seller's own key and a passing test;
*   ``autopilot`` — ``shop_delivery_rules.autopilot_on``, changed on the
    Autopilot screen (consent and a checklist come with it). Shown here, read only.

``confirmation_sms_link`` is the launch run 14 switch (Settings → SMS) under
the same key, so turning it on in either place is the same switch.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.config import get_settings

__all__ = [
    "SETTINGS_KEYS",
    "ShopSwitch",
    "SwitchState",
    "set_switch",
    "shop_switch_on",
    "switch_states",
]


class ShopSwitch(StrEnum):
    #: "Automatic confirmation call": the IVR calls this shop's customers.
    VOICE_CALLS = "voice_calls"
    #: "AI order reading": messages the rules cannot read go to the AI model.
    AI_PARSE = "ai_parse"
    #: "Fraud check with my BD Courier key".
    BDCOURIER = "bdcourier"
    #: The SMS confirm link after an unanswered call (launch run 14).
    CONFIRMATION_SMS_LINK = "confirmation_sms_link"
    #: " Call: <shop number>" at the end of the confirm link / tracking SMS.
    SMS_CALL_LINE = "sms_call_line"
    #: After press 3, an SMS with the shop's number.
    CALLBACK_SMS = "callback_sms"
    #: Autopilot (its own screen).
    AUTOPILOT = "autopilot"


#: ``Tenant.settings`` keys of the switches stored there.
SETTINGS_KEYS: dict[ShopSwitch, str] = {
    ShopSwitch.VOICE_CALLS: "voice_calls",
    ShopSwitch.AI_PARSE: "ai_parse",
    ShopSwitch.CONFIRMATION_SMS_LINK: "confirmation_sms_link",
    ShopSwitch.SMS_CALL_LINE: "sms_call_line",
    ShopSwitch.CALLBACK_SMS: "callback_sms",
}

#: The platform flag that makes each switch visible.
_FLAGS: dict[ShopSwitch, FlagKey] = {
    ShopSwitch.VOICE_CALLS: FlagKey.VOICE_CONFIRMATION_ENABLED,
    ShopSwitch.AI_PARSE: FlagKey.AI_PARSE_ENABLED,
    ShopSwitch.BDCOURIER: FlagKey.BDCOURIER_ENABLED,
    ShopSwitch.CONFIRMATION_SMS_LINK: FlagKey.CONFIRMATION_SMS_LINK_ENABLED,
    ShopSwitch.SMS_CALL_LINE: FlagKey.SMS_CALL_LINE_ENABLED,
    ShopSwitch.CALLBACK_SMS: FlagKey.CALLBACK_SMS_ENABLED,
    ShopSwitch.AUTOPILOT: FlagKey.AUTOPILOT_ENABLED,
}


async def shop_switch_on(db: AsyncSession, tenant_id: uuid.UUID, switch: ShopSwitch) -> bool:
    """The shop's own switch, for a switch stored in ``Tenant.settings``."""
    from app.tenants.models import Tenant

    key = SETTINGS_KEYS[switch]
    settings = await db.scalar(sa.select(Tenant.settings).where(Tenant.id == tenant_id))
    return (settings or {}).get(key) is True


@dataclass(frozen=True, slots=True)
class SwitchState:
    switch: ShopSwitch
    #: The platform side: the flag, and what the feature needs to run at all.
    available: bool
    enabled: bool
    #: Why it cannot be turned on (or does nothing yet), a machine code.
    blocker: str | None = None
    #: Only here, never changed by ``PATCH /v1/shop/switches``.
    read_only: bool = False
    detail: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": str(self.switch),
            "available": self.available,
            "enabled": self.enabled,
            "blocker": self.blocker,
            "read_only": self.read_only,
            "detail": self.detail,
        }


async def _flag(db: AsyncSession, switch: ShopSwitch, tenant_id: uuid.UUID) -> bool:
    return await FeatureFlagService(db).is_enabled(_FLAGS[switch], tenant_id=tenant_id)


async def _platform_blocker(
    db: AsyncSession, switch: ShopSwitch, tenant_id: uuid.UUID
) -> str | None:
    """Why the platform cannot run ``switch`` for this shop, or ``None``."""
    if not await _flag(db, switch, tenant_id):
        return "NOT_AVAILABLE"
    settings = get_settings()
    if switch is ShopSwitch.VOICE_CALLS:
        from app.confirmations.calls import fallback_transport, voice_transport
        from app.voice.transport import VoiceAvailabilityState

        if not any(
            transport is not None
            and transport.availability().state is VoiceAvailabilityState.AVAILABLE
            for transport in (voice_transport(), fallback_transport())
        ):
            return "NOT_AVAILABLE"
    elif switch is ShopSwitch.AI_PARSE:
        from app.orders.parser.enhanced import build_ai_parse_client

        if build_ai_parse_client(settings) is None:
            return "NOT_AVAILABLE"
    elif switch is ShopSwitch.CONFIRMATION_SMS_LINK:
        from app.confirmations.links import links_available

        if not await links_available(db, tenant_id):
            return "NOT_AVAILABLE"
    return None


async def runs_for_shop(db: AsyncSession, tenant_id: uuid.UUID, switch: ShopSwitch) -> bool:
    """Whether the platform can run this for the shop today, whatever the shop chose."""
    return await _platform_blocker(db, switch, tenant_id) is None


async def _state(db: AsyncSession, tenant_id: uuid.UUID, switch: ShopSwitch) -> SwitchState:
    blocker = await _platform_blocker(db, switch, tenant_id)
    available = blocker is None
    if switch is ShopSwitch.BDCOURIER:
        return await _bdcourier(db, tenant_id, available=available)
    if switch is ShopSwitch.AUTOPILOT:
        return await _autopilot(db, tenant_id, available=available)
    enabled = await shop_switch_on(db, tenant_id, switch)
    detail: dict[str, Any] = {}
    if switch is ShopSwitch.VOICE_CALLS:
        detail = await _voice_detail(db, tenant_id)
        if available and enabled and detail.get("intro") != "ON":
            # On, but calls wait for the intro the seller listens to and turns on.
            blocker = "INTRO_NEEDED"
    elif switch in (ShopSwitch.SMS_CALL_LINE, ShopSwitch.CALLBACK_SMS):
        from app.tenants.contact import shop_contact_of
        from app.tenants.models import Tenant

        if available and shop_contact_of(await db.get(Tenant, tenant_id)) is None:
            blocker = "NO_CONTACT"
    return SwitchState(switch, available, enabled, blocker, detail=detail)


async def _voice_detail(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, Any]:
    from app.tenants.models import Tenant
    from app.voice.intro import IntroAudioService
    from app.voice.models import IntroState

    tenant = await db.get(Tenant, tenant_id)
    name = tenant.name if tenant is not None else ""
    rows = [
        row
        for row in await IntroAudioService(db).versions(tenant_id)
        if row.state != IntroState.RETIRED and row.shop_name == name
    ]
    intro = (
        "ON" if any(row.state == IntroState.ON for row in rows) else ("READY" if rows else "NONE")
    )
    settings = get_settings()
    return {"intro": intro, "daily_cap": settings.voice_daily_shop_cap}


async def _bdcourier(db: AsyncSession, tenant_id: uuid.UUID, *, available: bool) -> SwitchState:
    from app.risk_providers.models import RiskProviderConnection

    row = await db.scalar(
        sa.select(RiskProviderConnection).where(
            RiskProviderConnection.tenant_id == tenant_id,
            RiskProviderConnection.provider_id == "bdcourier",
        )
    )
    enabled = bool(row is not None and row.enabled and row.credentials_enc)
    blocker: str | None = None if available else "NOT_AVAILABLE"
    if available and not enabled:
        if row is None or not row.credentials_enc:
            blocker = "KEY_REQUIRED"
        elif row.last_test_result != "OK":
            blocker = "TEST_REQUIRED"
    return SwitchState(ShopSwitch.BDCOURIER, available, enabled, blocker)


async def _autopilot(db: AsyncSession, tenant_id: uuid.UUID, *, available: bool) -> SwitchState:
    from app.delivery_rules.models import ShopDeliveryRules

    row = await db.scalar(
        sa.select(ShopDeliveryRules).where(ShopDeliveryRules.tenant_id == tenant_id)
    )
    enabled = bool(row is not None and row.autopilot_on)
    return SwitchState(
        ShopSwitch.AUTOPILOT,
        available,
        enabled,
        None if available else "NOT_AVAILABLE",
        read_only=True,
        detail={"daily_cap": get_settings().autopilot_daily_shop_cap},
    )


async def switch_states(db: AsyncSession, tenant_id: uuid.UUID) -> list[SwitchState]:
    return [await _state(db, tenant_id, switch) for switch in ShopSwitch]


async def set_switch(
    db: AsyncSession, tenant_id: uuid.UUID, switch: ShopSwitch, enabled: bool
) -> SwitchState:
    """Turn one switch on or off, audited. Raises with a clear reason when it
    cannot be turned on; turning off always works."""
    from app.common.audit import AuditAction, record_audit
    from app.core.errors import AppError, ErrorCode, ValidationError
    from app.tenants.models import Tenant

    if switch is ShopSwitch.AUTOPILOT:
        raise ValidationError(
            "Autopilot is switched on its own screen",
            details={"key": str(switch), "blocker": "USE_AUTOPILOT_SCREEN"},
            message_bn="অটোপাইলট তার নিজের স্ক্রিন থেকে চালু করুন",
        )
    if enabled and await _platform_blocker(db, switch, tenant_id) is not None:
        raise AppError(
            "This is not available for your shop yet",
            code=ErrorCode.FEATURE_DISABLED,
            details={"key": str(switch)},
        )
    if switch is ShopSwitch.BDCOURIER:
        from app.api.deps import get_vault
        from app.risk_providers.service import ExternalRiskService

        service = ExternalRiskService(db, tenant_id, get_vault())
        # Its own refusals (no key yet, no passing test) are clear, in EN + BN.
        await service.set_enabled("bdcourier", enabled)
        return await _state(db, tenant_id, switch)

    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:  # pragma: no cover - the caller's own shop
        raise AppError("Shop not found", code=ErrorCode.NOT_FOUND)
    key = SETTINGS_KEYS[switch]
    before = (tenant.settings or {}).get(key) is True
    if before != enabled:
        # A new dict, so the JSON column is written.
        tenant.settings = {**(tenant.settings or {}), key: enabled}
        await db.flush()
        await record_audit(
            db,
            AuditAction.SHOP_SWITCH_UPDATED,
            entity_type="tenant",
            entity_id=tenant_id,
            context={"switch": str(switch), "enabled": enabled},
            tenant_id=tenant_id,
        )
        if switch is ShopSwitch.VOICE_CALLS and enabled:
            await _request_intro(db, tenant_id)
    return await _state(db, tenant_id, switch)


async def _request_intro(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Turning calls on asks the TTS port for the shop's intro once (the seller
    then listens to it and turns it on). Without TTS the team records it."""
    from app.core.errors import AppError
    from app.voice.intro import IntroAudioService, tts_client
    from app.voice.tts import TtsAvailability

    if tts_client().availability() is not TtsAvailability.AVAILABLE:
        return
    try:
        await IntroAudioService(db).request(tenant_id)
    except AppError:  # a race on the outbox dedupe key: already asked
        return
