"""What Twilio's three webhooks do (launch run 19, CONTRACT.md §4-§6).

The routes in :mod:`app.api.v1.voice_twilio` hand each request here with the
URL Twilio signed. Every reply to an unverified request is a bare hang-up or
an empty answer: an unauthenticated caller learns nothing about any call.

*   :func:`twiml_reply` — the customer answered: the shop's intro in a
    one-digit ``<Gather>``, played from a short-lived presigned R2 link.
*   :func:`gather_reply` — a key: applied like any provider's DTMF event,
    answered with ``<Hangup/>``, or ``<Dial>`` to the shop for a routed 3.
*   :func:`status_reply` — progress events; a completed call gets its price
    fetched later (:func:`record_price`, through the outbox).
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import parse_qsl

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from app.core.clock import utc_now
from app.core.logging import get_logger
from app.voice.twilio import (
    TWILIO,
    CallPrice,
    TwilioVoiceTransport,
    dial_twiml,
    empty_twiml,
    hangup_twiml,
    intro_twiml,
)

__all__ = [
    "AUDIO_LINK_SECONDS",
    "PRICE_DELAYS",
    "TwimlReply",
    "call_cost",
    "gather_reply",
    "record_price",
    "schedule_price",
    "status_reply",
    "twiml_reply",
]

log = get_logger("app.voice.twilio")

#: How long the intro's presigned link works: Twilio fetches it at once.
AUDIO_LINK_SECONDS = 600
#: §3 "Populated after the call is completed. May not be immediately
#: available": asked 1, 5 and 30 minutes after the call ended, then given up.
PRICE_DELAYS = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30))


@dataclass(frozen=True, slots=True)
class TwimlReply:
    status_code: int
    body: str


def _transport() -> TwilioVoiceTransport | None:
    from app.confirmations.calls import transport_for

    # The primary, or the fallback behind AwajDigital (launch run 19).
    transport = transport_for(TWILIO)
    if not isinstance(transport, TwilioVoiceTransport):
        return None
    return transport if transport.availability().can_place_calls else None


def _form(body: bytes) -> dict[str, str]:
    try:
        return dict(parse_qsl(body.decode("utf-8"), keep_blank_values=True))
    except (UnicodeDecodeError, ValueError):
        return {}


# --------------------------------------------------------------------------- #
# The call
# --------------------------------------------------------------------------- #


async def _intro(transport: TwilioVoiceTransport, ref: str, audio: str, attempt: int) -> TwimlReply:
    from app.voice.intro import audio_storage

    store = audio_storage()
    if store is None:
        log.error("intro storage missing during a call", extra={"client_ref": ref})
        return TwimlReply(200, hangup_twiml())
    try:
        link = await store.presigned_get_url(audio, expires_seconds=AUDIO_LINK_SECONDS)
    except (RuntimeError, ValueError):
        log.error("intro link could not be signed", extra={"client_ref": ref})
        return TwimlReply(200, hangup_twiml())
    first = transport.gather_url(ref, audio, attempt)
    # The first answer repeats the intro once when no key comes; a repeat
    # (attempt 2, after a key the script does not offer) does not.
    second = transport.gather_url(ref, audio, 2) if attempt == 1 else None
    return TwimlReply(200, intro_twiml(link, first, second))


def _ours(
    transport: TwilioVoiceTransport, kind: str, query: Mapping[str, str]
) -> tuple[str, str, int] | None:
    ref, audio, attempt = query.get("ref", ""), query.get("audio", ""), query.get("try", "")
    if attempt not in ("1", "2") or not transport.url_sig_ok(
        query.get("sig"), kind, ref, audio, attempt
    ):
        return None
    return ref, audio, int(attempt)


async def twiml_reply(
    headers: Mapping[str, str], body: bytes, *, url: str, query: Mapping[str, str]
) -> TwimlReply:
    transport = _transport()
    if transport is None:
        return TwimlReply(404, empty_twiml())
    if not await transport.verify_callback(headers, body, url=url):
        return TwimlReply(403, hangup_twiml())
    ours = _ours(transport, "twiml", query)
    if ours is None:
        return TwimlReply(403, hangup_twiml())
    ref, audio, attempt = ours
    return await _intro(transport, ref, audio, attempt)


async def gather_reply(
    headers: Mapping[str, str], body: bytes, *, url: str, query: Mapping[str, str]
) -> TwimlReply:
    """A key press. The state machine moves first (``receive_callback``); the
    reply only decides what the caller hears next."""
    from app.confirmations.calls import receive_callback
    from app.voice.routing import press_3_number

    transport = _transport()
    if transport is None:
        return TwimlReply(404, empty_twiml())
    ours = _ours(transport, "gather", query)
    if ours is None:
        return TwimlReply(403, hangup_twiml())
    ref, audio, attempt = ours
    result = await receive_callback(TWILIO, headers, body, url=url, route_press_3=False)
    if result.status_code in (401, 404):
        return TwimlReply(403 if result.status_code == 401 else 404, hangup_twiml())
    if result.status_code != 200:
        return TwimlReply(200, hangup_twiml())
    form = _form(body)
    digit = form.get("Digits", "")
    if digit in ("1", "2"):
        return TwimlReply(200, hangup_twiml())
    if digit == "3":
        number = await press_3_number(TWILIO, form.get("CallSid", ""), ref)
        if number is None:
            return TwimlReply(200, hangup_twiml())
        return TwimlReply(
            200,
            dial_twiml(transport.caller_id, number, timeout_seconds=transport.dial_timeout_seconds),
        )
    # A key the script does not offer: the intro once more, on the first try.
    if attempt == 1:
        return await _intro(transport, ref, audio, 2)
    return TwimlReply(200, hangup_twiml())


async def status_reply(headers: Mapping[str, str], body: bytes, *, url: str) -> int:
    """§5: 204 on success (Twilio ignores the body of a status answer)."""
    from app.confirmations.calls import receive_callback

    if _transport() is None:
        return 404
    result = await receive_callback(TWILIO, headers, body, url=url)
    if result.status_code != 200:
        return result.status_code
    form = _form(body)
    if form.get("CallStatus") == "completed" and form.get("CallSid"):
        try:
            await schedule_price(form["CallSid"], try_no=1)
        except Exception as exc:  # the callback is applied; the price is a bonus
            log.warning("price fetch not scheduled", extra={"error": type(exc).__name__})
    return 204


# --------------------------------------------------------------------------- #
# Price (§3)
# --------------------------------------------------------------------------- #


def call_cost(price: CallPrice, bdt_per_usd: Decimal | None) -> tuple[int | None, str]:
    """``(cost_paisa, cost_quality)`` from a fetched call.

    ``REPORTED`` = Twilio billed in taka; ``FX`` = USD at the configured rate;
    ``NO_FX_RATE`` = another currency, or USD with no rate (not converted)."""
    if price.price is None:
        return None, "UNPRICED"
    if price.unit == "BDT":
        amount = price.price * 100
        quality = "REPORTED"
    elif price.unit == "USD" and bdt_per_usd is not None:
        amount = price.price * bdt_per_usd * 100
        quality = "FX"
    else:
        return None, "NO_FX_RATE"
    return int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP)), quality


async def schedule_price(call_sid: str, *, try_no: int) -> bool:
    """Queue the price fetch for our call ``call_sid`` (deduplicated per try).
    ``False`` when it is not our call or the tries are used up."""
    from app.common.outbox import OutboxEvent, OutboxTopic, enqueue
    from app.confirmations.models import AttemptChannel, ConfirmationAttempt
    from app.core.context import ActorType, RequestContext, clear_context, set_context
    from app.db.session import session_scope, system_session

    if not 1 <= try_no <= len(PRICE_DELAYS):
        return False
    async with system_session("twilio: find the priced call") as db:
        found = (
            await db.execute(
                sa.select(ConfirmationAttempt.tenant_id, ConfirmationAttempt.id).where(
                    ConfirmationAttempt.channel == str(AttemptChannel.IVR),
                    ConfirmationAttempt.provider == TWILIO,
                    ConfirmationAttempt.provider_ref == call_sid[:120],
                )
            )
        ).first()
    if found is None:
        return False
    tenant_id, attempt_id = found
    dedupe = f"voice.call_price:{attempt_id}:{try_no}"
    token = set_context(
        RequestContext(
            trace_id=uuid.uuid4().hex,
            tenant_id=tenant_id,
            actor_type=ActorType.SYSTEM,
            job_name="twilio_price",
        )
    )
    try:
        async with session_scope() as db:
            if await db.scalar(sa.select(OutboxEvent.id).where(OutboxEvent.dedupe_key == dedupe)):
                return True
            try:
                async with db.begin_nested():
                    await enqueue(
                        db,
                        OutboxTopic.VOICE_CALL_PRICE_DUE,
                        {"attempt_id": str(attempt_id), "call_sid": call_sid, "try": try_no},
                        tenant_id=tenant_id,
                        dedupe_key=dedupe,
                        available_at=utc_now() + PRICE_DELAYS[try_no - 1],
                    )
            except IntegrityError:  # a concurrent copy of the callback queued it
                return True
    finally:
        clear_context(token)
    return True


async def record_price(tenant_id: uuid.UUID, payload: Mapping[str, object]) -> str:
    """The ``voice.call_price_due`` handler's work, in the shop's scope.
    Returns what happened (a machine code). Never overwrites a known cost."""
    from app.confirmations.models import ConfirmationAttempt
    from app.core.config import get_settings
    from app.db.session import session_scope

    transport = _transport()
    if transport is None:
        return "NOT_TWILIO"
    try:
        attempt_id = uuid.UUID(str(payload.get("attempt_id")))
        try_no = int(str(payload.get("try") or 1))
    except ValueError:
        return "BAD_PAYLOAD"
    call_sid = str(payload.get("call_sid") or "")
    price = await transport.fetch_price(call_sid)
    if price is None or price.price is None:
        if try_no < len(PRICE_DELAYS):
            await schedule_price(call_sid, try_no=try_no + 1)
            return "LATER"
        cost, quality = None, "UNPRICED"
    else:
        cost, quality = call_cost(price, get_settings().voice_cost_bdt_per_usd)
    async with session_scope() as db:
        attempt = await db.get(ConfirmationAttempt, attempt_id)
        if attempt is None or attempt.tenant_id != tenant_id or attempt.cost_paisa is not None:
            return "SKIPPED"
        attempt.cost_paisa = cost
        attempt.cost_quality = quality
    log.info(
        "twilio call priced",
        extra={
            "attempt_id": str(attempt_id),
            "quality": quality,
            "cost_paisa": cost,
            # The raw figure, so an unconverted one is still on record.
            "price": str(price.price) if price is not None else None,
            "price_unit": price.unit if price is not None else None,
        },
    )
    return quality
