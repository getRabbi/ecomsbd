"""Provider-neutral call routing (operator task 2026-11-29).

Behind ``voice_routing_enabled`` (default off) and, per piece, the provider
manifest: a capability that is not verified is unsupported, so nothing here
does anything until a provider contract proves it can.

*   **Press 3** (:func:`route_callback`): the customer asked to talk to the
    shop. With ``call_transfer`` verified, the live call goes to the shop's
    customer contact number. The seller push is sent either way; without
    ``call_transfer`` the behaviour is the old one (push, call queue).
*   **Inbound call to a platform number** (:func:`receive_inbound`), with
    ``inbound_calls`` verified: the caller's open orders of the last
    :data:`INBOUND_WINDOW` across shops decide.

    -  exactly one shop → transfer to its contact number and tell that shop;
    -  several shops → the notice "ei number e shudhu order confirmation; shop
       er number SMS e pathano holo", and one SMS with up to
       :data:`MAX_SMS_SHOPS` shop numbers;
    -  none (or no shop number to give) → the notice "ei number e shudhu order
       confirmation", and no SMS: there is no number to send.

    A transfer that does not go through falls back to the notice + SMS. The
    SMS is the platform's (one per inbound call, not metered against a shop).

No raw inbound body is stored (it carries the caller's number): only its hash,
for deduplication, in ``voice_callback_deliveries``. Numbers are never logged.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.logging import get_logger
from app.voice.manifest import VoiceCapability, VoiceManifest
from app.voice.transport import (
    InboundCall,
    VoiceActionResult,
    VoiceAvailabilityState,
    VoiceNotice,
    VoiceTransport,
)

__all__ = [
    "INBOUND_WINDOW",
    "MAX_SMS_SHOPS",
    "InboundOutcome",
    "InboundResult",
    "ShopMatch",
    "open_order_shops",
    "press_3_number",
    "press_3_transfer_number",
    "receive_inbound",
    "route_callback",
    "route_inbound",
    "shops_sms_text",
]

log = get_logger("app.voice")

#: How far back an open order makes the caller "this shop's customer".
INBOUND_WINDOW = timedelta(days=14)
#: At most this many shop numbers in the SMS to a caller with several shops.
MAX_SMS_SHOPS = 2
_SHOP_NAME_MAX = 24
_INBOUND_MARK = "<inbound call webhook: body not stored, it carries the caller's number>"


def _manifest(provider: str) -> VoiceManifest | None:
    from app.core.config import get_settings
    from app.voice.manifest import available_voice_manifests

    return available_voice_manifests(get_settings()).get(provider)


def _supports(provider: str, capability: VoiceCapability) -> bool:
    manifest = _manifest(provider)
    return manifest is not None and manifest.supports(capability)


async def _flag_on(db: AsyncSession, tenant_id: uuid.UUID | None) -> bool:
    from app.common.feature_flags import FeatureFlagService, FlagKey

    return await FeatureFlagService(db).is_enabled(
        FlagKey.VOICE_ROUTING_ENABLED, tenant_id=tenant_id
    )


async def _audit(
    db: AsyncSession, tenant_id: uuid.UUID, *, kind: str, outcome: str, call_ref: str
) -> None:
    from app.common.audit import AuditAction, record_audit

    await record_audit(
        db,
        AuditAction.VOICE_CALL_ROUTED,
        entity_type="tenant",
        entity_id=tenant_id,
        context={"kind": kind, "outcome": outcome, "call_ref": call_ref[:120]},
        tenant_id=tenant_id,
    )


# --------------------------------------------------------------------------- #
# Press 3
# --------------------------------------------------------------------------- #


async def route_callback(
    provider: str, tenant_id: uuid.UUID, call_ref: str, *, transport: VoiceTransport
) -> str:
    """The customer pressed 3 on our call ``call_ref``: transfer it to the shop
    where the provider verifies ``call_transfer``. Runs with the tenant in the
    request context, after the press was applied (the seller push is queued).
    Returns a machine code: the transfer outcome, or why there was none."""
    from app.db.session import session_scope
    from app.tenants.contact import shop_contact

    async with session_scope() as db:
        if not await _flag_on(db, tenant_id):
            return "FLAG_OFF"
        if not _supports(provider, VoiceCapability.CALL_TRANSFER):
            return "TRANSFER_UNSUPPORTED"
        contact = await shop_contact(db, tenant_id)
    if contact is None:
        return "NO_CONTACT"
    result = await transport.transfer_call(call_ref, contact.phone.e164)
    async with session_scope() as db:
        await _audit(db, tenant_id, kind="PRESS_3", outcome=str(result.outcome), call_ref=call_ref)
    log.info(
        "press 3 transfer",
        extra={"provider": provider, "tenant_id": str(tenant_id), "outcome": str(result.outcome)},
    )
    return str(result.outcome)


async def press_3_transfer_number(
    db: AsyncSession, tenant_id: uuid.UUID, provider: str
) -> str | None:
    """Launch run 19, for a provider that sets the press-3 transfer up when the
    call is placed (AwajDigital ``option_type: transfer``): the shop's contact
    number (E.164), or ``None`` = routing off, ``call_transfer`` unverified or
    no contact. Needs the shop's own session."""
    from app.tenants.contact import shop_contact

    if not _supports(provider, VoiceCapability.CALL_TRANSFER) or not await _flag_on(db, tenant_id):
        return None
    contact = await shop_contact(db, tenant_id)
    return contact.phone.e164 if contact is not None else None


async def press_3_number(provider: str, call_ref: str, client_ref: str | None) -> str | None:
    """For a provider whose key-press reply *is* the next instruction (Twilio's
    gather answer): the shop's number to ``<Dial>`` after a press 3 that was
    applied (the attempt is ``CALLBACK``). ``None`` = hang up: routing off,
    ``call_transfer`` unverified, no contact number, or not our press 3.
    Runs after :func:`~app.confirmations.calls.receive_callback` (the seller
    push is already queued); a retried request gets the same answer."""
    from app.confirmations.calls import IvrStatus, _find_attempt
    from app.confirmations.models import ConfirmationAttempt
    from app.core.context import ActorType, RequestContext, clear_context, set_context
    from app.db.session import session_scope
    from app.tenants.contact import shop_contact
    from app.voice.transport import VoiceEvent, VoiceEventKind

    probe = VoiceEvent(
        kind=VoiceEventKind.DTMF, provider_ref=call_ref, client_ref=client_ref, digit="3"
    )
    found = await _find_attempt(provider, probe)
    if found is None:
        return None
    tenant_id, attempt_id = found
    token = set_context(
        RequestContext(
            trace_id=uuid.uuid4().hex,
            tenant_id=tenant_id,
            actor_type=ActorType.SYSTEM,
            job_name="voice_press_3",
        )
    )
    reason = "DIAL"
    number: str | None = None
    try:
        async with session_scope() as db:
            attempt = await db.get(ConfirmationAttempt, attempt_id)
            if (
                attempt is None
                or attempt.status != IvrStatus.CALLBACK
                or attempt.provider_ref not in (None, call_ref[:120])
            ):
                reason = "NOT_PRESS_3"
            elif not await _flag_on(db, tenant_id):
                reason = "FLAG_OFF"
            elif not _supports(provider, VoiceCapability.CALL_TRANSFER):
                reason = "TRANSFER_UNSUPPORTED"
            else:
                contact = await shop_contact(db, tenant_id)
                if contact is None:
                    reason = "NO_CONTACT"
                else:
                    number = contact.phone.e164
                    await _audit(db, tenant_id, kind="PRESS_3", outcome="DIAL", call_ref=call_ref)
    finally:
        clear_context(token)
    log.info(
        "press 3 dial",
        extra={"provider": provider, "tenant_id": str(tenant_id), "outcome": reason},
    )
    return number


# --------------------------------------------------------------------------- #
# Inbound calls
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class ShopMatch:
    tenant_id: uuid.UUID
    last_order_at: datetime


async def open_order_shops(
    db: AsyncSession, phone_e164: str, *, now: datetime, limit: int = MAX_SMS_SHOPS + 1
) -> list[ShopMatch]:
    """Shops where this number has an open order created in the window, most
    recent first. Needs a system session: it reads across shops."""
    from app.api.deps import get_hasher
    from app.orders.models import Order, OrderStatus

    digest = get_hasher().phone_search_hash(phone_e164)
    last = sa.func.max(Order.created_at).label("last_order_at")
    rows = (
        await db.execute(
            sa.select(Order.tenant_id, last)
            .where(
                Order.customer_phone_hmac == digest,
                Order.deleted_at.is_(None),
                Order.status.not_in([str(OrderStatus.COMPLETED), str(OrderStatus.CANCELLED)]),
                Order.created_at >= now - INBOUND_WINDOW,
            )
            .group_by(Order.tenant_id)
            .order_by(last.desc())
            .limit(limit)
        )
    ).all()
    return [ShopMatch(row[0], row[1]) for row in rows]


def shops_sms_text(shops: list[tuple[str, str]]) -> str:
    """``ecomsbd: <shop> 01XXXXXXXXX, <shop> 01XXXXXXXXX`` (at most two)."""
    parts = [
        f"{' '.join(name.split())[:_SHOP_NAME_MAX].strip() or 'Shop'} {number}"
        for name, number in shops[:MAX_SMS_SHOPS]
    ]
    return "ecomsbd: " + ", ".join(parts)


class InboundOutcome(StrEnum):
    TRANSFERRED = "TRANSFERRED"
    NOTICE_AND_SMS = "NOTICE_AND_SMS"
    NOTICE_ONLY = "NOTICE_ONLY"
    FLAG_OFF = "FLAG_OFF"
    UNSUPPORTED = "UNSUPPORTED"


async def route_inbound(
    provider: str, call: InboundCall, *, transport: VoiceTransport, now: datetime | None = None
) -> InboundOutcome:
    from app.common.phone import try_normalize_bd_phone
    from app.db.session import system_session
    from app.tenants.contact import shop_contact_of
    from app.tenants.models import Tenant

    moment = now or utc_now()
    async with system_session("voice inbound: flag") as db:
        if not await _flag_on(db, None):
            return InboundOutcome.FLAG_OFF
    if not _supports(provider, VoiceCapability.INBOUND_CALLS):
        return InboundOutcome.UNSUPPORTED

    caller = try_normalize_bd_phone(call.from_e164)
    contacts: list[tuple[uuid.UUID, str, str, str]] = []  # tenant, name, national, e164
    shops_found = 0
    if caller is not None:
        async with system_session("voice inbound: find the caller's shops") as db:
            matches = await open_order_shops(db, caller.e164, now=moment)
            shops_found = len(matches)
            for match in matches:
                tenant = await db.get(Tenant, match.tenant_id)
                contact = shop_contact_of(tenant)
                if tenant is not None and contact is not None:
                    contacts.append(
                        (tenant.id, tenant.name, contact.phone.national, contact.phone.e164)
                    )

    if shops_found == 1 and len(contacts) == 1:
        tenant_id, _name, _national, e164 = contacts[0]
        result = await transport.transfer_call(call.provider_ref, e164)
        await _after_transfer(tenant_id, call, result)
        if result.done:
            return InboundOutcome.TRANSFERRED
        # Not transferred: the caller still gets the shop's number.

    if contacts and caller is not None and await _sms_numbers(call, caller.e164, contacts):
        await transport.play_notice(call.provider_ref, VoiceNotice.NUMBERS_SENT_BY_SMS)
        return InboundOutcome.NOTICE_AND_SMS
    await transport.play_notice(call.provider_ref, VoiceNotice.CONFIRMATION_ONLY)
    return InboundOutcome.NOTICE_ONLY


async def _after_transfer(
    tenant_id: uuid.UUID, call: InboundCall, result: VoiceActionResult
) -> None:
    """Audit the transfer; on success tell the shop (tenant-scoped session)."""
    from app.core.context import ActorType, RequestContext, clear_context, set_context
    from app.db.session import session_scope
    from app.notifications.models import NotificationKind, Severity
    from app.notifications.service import NotificationService
    from app.notifications.templates import render

    token = set_context(
        RequestContext(
            trace_id=uuid.uuid4().hex,
            tenant_id=tenant_id,
            actor_type=ActorType.SYSTEM,
            job_name="voice_inbound",
        )
    )
    try:
        async with session_scope() as db:
            await _audit(
                db,
                tenant_id,
                kind="INBOUND",
                outcome=str(result.outcome),
                call_ref=call.provider_ref,
            )
            if result.done:
                params = {"via": "inbound"}
                title, body = render(NotificationKind.INBOUND_CALL_ROUTED, params, "en") or (
                    "",
                    "",
                )
                await NotificationService(db).notify(
                    kind=NotificationKind.INBOUND_CALL_ROUTED,
                    severity=Severity.ACTION,
                    title=title,
                    body=body,
                    dedupe_key=f"inbound:{call.provider_ref[:120]}",
                    payload={"params": params, "target": {"route": "orders"}},
                )
    finally:
        clear_context(token)
    log.info(
        "inbound call transfer",
        extra={"tenant_id": str(tenant_id), "outcome": str(result.outcome)},
    )


async def _sms_numbers(
    call: InboundCall, caller_e164: str, contacts: list[tuple[uuid.UUID, str, str, str]]
) -> bool:
    """One platform SMS with up to two shop numbers. ``True`` when it went."""
    from app.db.session import system_session
    from app.notifications.transport import DeliveryOutcome, SmsMessage
    from app.sms_providers.service import active_sms_transport

    text = shops_sms_text([(name, national) for _tid, name, national, _e164 in contacts])
    async with system_session("voice inbound: SMS transport") as db:
        transport = await active_sms_transport(db)
    if transport is None:
        return False
    result = await transport.send(
        SmsMessage(
            phone_e164=caller_e164,
            body=text,
            idempotency_key=f"inbound:{call.provider_ref[:120]}",
        )
    )
    return result.outcome in (
        DeliveryOutcome.SENT,
        DeliveryOutcome.DUPLICATE,
        DeliveryOutcome.UNKNOWN,
    )


@dataclass(frozen=True, slots=True)
class InboundResult:
    status_code: int
    state: str
    calls: int = 0
    outcomes: tuple[str, ...] = ()


async def receive_inbound(
    provider: str,
    headers: Mapping[str, str],
    body: bytes,
    *,
    transport: VoiceTransport | None = None,
) -> InboundResult:
    """Verify, deduplicate and route one inbound-call webhook."""
    from app.confirmations.calls import voice_transport
    from app.db.session import system_session
    from app.voice.models import CallbackState, VoiceCallbackDelivery

    voice = transport or voice_transport()
    if (
        provider != voice.name
        or voice.availability().state is VoiceAvailabilityState.NOT_CONFIGURED
    ):
        return InboundResult(404, "PROVIDER_NOT_ACTIVE")
    if not await voice.verify_callback(headers, body):
        return InboundResult(401, str(CallbackState.REJECTED))
    try:
        calls = voice.parse_inbound(body)
    except ValueError:
        return InboundResult(400, str(CallbackState.MALFORMED))

    digest = hashlib.sha256(body).hexdigest()
    now = utc_now()
    async with system_session("voice inbound: store") as db:
        seen = await db.scalar(
            sa.select(VoiceCallbackDelivery).where(
                VoiceCallbackDelivery.provider == provider,
                VoiceCallbackDelivery.body_sha256 == digest,
            )
        )
        if seen is not None:
            seen.delivery_count += 1
            return InboundResult(200, "DUPLICATE", seen.event_count)
        db.add(
            VoiceCallbackDelivery(
                provider=provider,
                state=str(CallbackState.PROCESSED),
                raw_body=_INBOUND_MARK,
                body_sha256=digest,
                header_names=sorted({name.lower() for name in headers}),
                received_at=now,
                event_count=len(calls),
                processed_at=now,
            )
        )
    outcomes = [
        str(await route_inbound(provider, call, transport=voice, now=now)) for call in calls
    ]
    log.info("inbound calls", extra={"provider": provider, "outcomes": outcomes})
    return InboundResult(200, str(CallbackState.PROCESSED), len(calls), tuple(outcomes))
