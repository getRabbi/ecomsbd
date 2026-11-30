"""What AwajDigital's webhook and the result poll do (launch run 19).

``docs/providers/voice/awajdigital/CONTRACT.md``; section numbers refer to it.

*   :class:`R2AudioLinks` — the links one call plays: the shop's intro (a WAV
    whose format the call worker checked) and the fixed prompts, each made
    once by TTS as WAV 8000 Hz mono and kept in R2. Links live 60 minutes.
*   :func:`webhook_hint` — ``POST /v1/webhooks/voice/awajdigital/{token}``.
    No signature exists (§4), so the path token only keeps strangers out;
    the body gives a survey id and nothing else is read from it.
*   :func:`apply_survey` — fetch the survey's result with our own token (§3)
    and apply it like any provider's events (deduplicated per survey), then
    the estimated cost (§8).
*   :func:`poll_open_surveys` — ``CALLING`` attempts older than
    :data:`POLL_AFTER` with no result yet are fetched (no webhook retry is
    documented).
*   :func:`notify_low_balance` — a 402: one push a day to the operator.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa

from app.core.clock import utc_now
from app.core.logging import get_logger
from app.voice.awajdigital import (
    AWAJ,
    PROMPT_TEXT,
    AwajVoiceTransport,
    CallAudio,
    Prompt,
    estimated_cost_paisa,
    result_events,
)

__all__ = [
    "AUDIO_LINK_SECONDS",
    "POLL_AFTER",
    "R2AudioLinks",
    "apply_survey",
    "notify_low_balance",
    "poll_open_surveys",
    "prompt_key",
    "webhook_hint",
]

log = get_logger("app.voice.awajdigital")

#: Operator, run 19: each link works 60 minutes (validated before the survey
#: starts, played during the call; §2.1).
AUDIO_LINK_SECONDS = 3600
#: A ``CALLING`` attempt this old with no result is fetched by the dispatcher.
POLL_AFTER = timedelta(minutes=3)
#: Surveys fetched per dispatcher tick at most.
POLL_LIMIT = 50
_HINT_MAX_BYTES = 64 * 1024
_HINT_MARK = "<awajdigital webhook hint: body not stored, it carries phone numbers>"


# --------------------------------------------------------------------------- #
# Recordings
# --------------------------------------------------------------------------- #


def prompt_key(prompt: Prompt) -> str:
    """R2 key of a prompt: a new text is a new file, made once."""
    digest = hashlib.sha256(PROMPT_TEXT[prompt].encode()).hexdigest()[:12]
    return f"voice/platform/{AWAJ}/{prompt.value.lower()}-{digest}.wav"


#: Prompt files known to exist in R2, per process.
_MADE: set[str] = set()


class R2AudioLinks:
    """:class:`app.voice.awajdigital.AudioLinks` from R2 + the TTS port."""

    async def _ensure(self, store: Any, prompt: Prompt) -> str:
        from app.voice.intro import INTRO_LANGUAGE, tts_client
        from app.voice.tts import TtsAvailability, TtsFormat, is_wav_8k_mono

        key = prompt_key(prompt)
        if key in _MADE:
            return key
        try:
            if is_wav_8k_mono(await store.get(key)):
                _MADE.add(key)
                return key
        except RuntimeError:
            pass  # not there yet (or R2 hiccup: making it again is harmless)
        client = tts_client()
        if client.availability() is not TtsAvailability.AVAILABLE:
            raise RuntimeError("AWAJ_PROMPTS_NEED_TTS")
        audio = await client.synthesize(
            PROMPT_TEXT[prompt], language=INTRO_LANGUAGE, audio_format=TtsFormat.WAV_8K_MONO
        )
        if not is_wav_8k_mono(audio.content):
            raise RuntimeError("AWAJ_PROMPT_NOT_WAV_8K_MONO")
        await store.put(key, audio.content, "audio/wav")
        _MADE.add(key)
        log.info(
            "awajdigital prompt made", extra={"prompt": str(prompt), "bytes": len(audio.content)}
        )
        return key

    async def for_call(self, intro_ref: str) -> CallAudio:
        from app.voice.intro import audio_storage

        store = audio_storage()
        if store is None:
            raise RuntimeError("AUDIO_STORAGE_NOT_CONFIGURED")
        prompts: dict[Prompt, str] = {}
        for prompt in Prompt:
            key = await self._ensure(store, prompt)
            prompts[prompt] = await store.presigned_get_url(key, expires_seconds=AUDIO_LINK_SECONDS)
        intro = await store.presigned_get_url(intro_ref, expires_seconds=AUDIO_LINK_SECONDS)
        return CallAudio(intro=intro, prompts=prompts)


# --------------------------------------------------------------------------- #
# Results
# --------------------------------------------------------------------------- #


def _transport() -> AwajVoiceTransport | None:
    from app.confirmations.calls import transport_for

    transport = transport_for(AWAJ)
    if not isinstance(transport, AwajVoiceTransport):
        return None
    return transport if transport.availability().can_place_calls else None


def _price_per_minute() -> int | None:
    from app.core.config import get_settings
    from app.voice.manifest import VoiceFact, available_voice_manifests

    manifest = available_voice_manifests(get_settings()).get(AWAJ)
    return manifest.fact(VoiceFact.PRICE_PER_MINUTE_PAISA) if manifest else None


async def _attempt_of(survey_id: str) -> tuple[uuid.UUID, uuid.UUID, str] | None:
    """``(tenant_id, attempt_id, status)`` of our attempt for this survey."""
    from app.confirmations.models import AttemptChannel, ConfirmationAttempt
    from app.db.session import system_session

    async with system_session("awajdigital: find the survey") as db:
        found = (
            await db.execute(
                sa.select(
                    ConfirmationAttempt.tenant_id,
                    ConfirmationAttempt.id,
                    ConfirmationAttempt.status,
                    ConfirmationAttempt.cost_paisa,
                ).where(
                    ConfirmationAttempt.channel == str(AttemptChannel.IVR),
                    ConfirmationAttempt.provider == AWAJ,
                    ConfirmationAttempt.provider_ref == survey_id[:120],
                )
            )
        ).first()
    if found is None:
        return None
    tenant_id, attempt_id, status, cost = found
    # Settled = no longer live and costed: nothing left to fetch.
    return tenant_id, attempt_id, "SETTLED" if cost is not None else str(status)


async def _claim_ref(attempt_id: uuid.UUID, tenant_id: uuid.UUID, survey_id: str) -> bool:
    """Store the survey id on an attempt that has none yet (a 409 placed it).
    ``False`` when the attempt already names another survey."""
    from app.confirmations.models import ConfirmationAttempt
    from app.core.context import ActorType, RequestContext, clear_context, set_context
    from app.db.session import session_scope

    token = set_context(
        RequestContext(
            trace_id=uuid.uuid4().hex,
            tenant_id=tenant_id,
            actor_type=ActorType.SYSTEM,
            job_name="awajdigital_result",
        )
    )
    try:
        async with session_scope() as db:
            attempt = await db.get(ConfirmationAttempt, attempt_id, with_for_update=True)
            if attempt is None:
                return False
            if attempt.provider_ref is None:
                attempt.provider_ref = survey_id[:120]
                return True
            return attempt.provider_ref == survey_id[:120]
    finally:
        clear_context(token)


async def _record_cost(tenant_id: uuid.UUID, attempt_id: uuid.UUID, duration: int | None) -> None:
    """§8: ``ceil(duration / 60)`` × the manifest price, ``ESTIMATED``."""
    from app.confirmations.models import ConfirmationAttempt, CostQuality
    from app.core.context import ActorType, RequestContext, clear_context, set_context
    from app.db.session import session_scope

    price = _price_per_minute()
    if price is None:
        return
    token = set_context(
        RequestContext(
            trace_id=uuid.uuid4().hex,
            tenant_id=tenant_id,
            actor_type=ActorType.SYSTEM,
            job_name="awajdigital_cost",
        )
    )
    try:
        async with session_scope() as db:
            attempt = await db.get(ConfirmationAttempt, attempt_id, with_for_update=True)
            if attempt is None or attempt.cost_paisa is not None:
                return
            attempt.duration_seconds = (
                duration if duration is not None else attempt.duration_seconds
            )
            attempt.cost_paisa = estimated_cost_paisa(duration, price)
            attempt.cost_quality = str(CostQuality.ESTIMATED)
    finally:
        clear_context(token)


async def apply_survey(
    transport: AwajVoiceTransport,
    survey_id: str,
    *,
    delivery_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> str:
    """Fetch one survey's result (§3) and apply it. Returns a machine code.

    Deduplicated per survey: a settled attempt is not fetched again, and each
    event is applied once (``voice_call_events``) however often the webhook
    and the poll bring the same survey.
    """
    from app.confirmations.calls import _find_attempt, _ingest

    if not survey_id.isdigit():
        return "NOT_A_SURVEY"
    known = await _attempt_of(survey_id)
    if known is not None and known[2] == "SETTLED":
        return "ALREADY_APPLIED"
    result = await transport.fetch_result(survey_id)
    if result is None:
        return "UNREADABLE"
    if not result.complete:
        return "NOT_COMPLETE"
    events = result_events(result)
    if not events:
        return "NO_EVENTS"
    found = await _find_attempt(AWAJ, events[0])
    if found is None:
        return "NOT_OURS"
    tenant_id, attempt_id = found
    if known is not None and known[1] != attempt_id:
        # The authenticated metadata names another attempt than the survey id
        # we stored: something is off; apply nothing.
        log.error("awajdigital survey and metadata disagree", extra={"survey_id": survey_id})
        return "MISMATCH"
    if not await _claim_ref(attempt_id, tenant_id, survey_id):
        log.error("awajdigital attempt names another survey", extra={"survey_id": survey_id})
        return "MISMATCH"
    moment = now or utc_now()
    applied = 0
    for event in events:
        outcome = await _ingest(AWAJ, event, delivery_id, moment, route_press_3=False)
        applied += int(str(outcome) == "APPLIED")
    await _record_cost(tenant_id, attempt_id, result.duration_seconds)
    log.info(
        "awajdigital survey applied",
        extra={
            "survey_id": survey_id,
            "attempt_id": str(attempt_id),
            "status": result.number_status,
            "applied": applied,
        },
    )
    return "APPLIED" if applied else "RECORDED"


def _survey_id(body: bytes) -> str | None:
    try:
        raw = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return None
    value = raw.get("survey_id") if isinstance(raw, dict) else None
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return str(value)
    if isinstance(value, str) and value.isdigit():
        return value
    return None


async def webhook_hint(token: str, body: bytes) -> int:
    """§4: a survey finished. 404 for a wrong token or when AwajDigital is not
    a transport here (nothing stored), 413/400 for a body we will not read,
    200 otherwise: the result is fetched and applied, whatever the body said."""
    from app.db.session import system_session
    from app.voice.models import CallbackState, VoiceCallbackDelivery

    transport = _transport()
    if transport is None or not transport.webhook_token_ok(token):
        return 404
    if len(body) > _HINT_MAX_BYTES:
        return 413
    survey_id = _survey_id(body)
    if survey_id is None:
        return 400
    digest = hashlib.sha256(body).hexdigest()
    now = utc_now()
    async with system_session("awajdigital webhook: store") as db:
        delivery = await db.scalar(
            sa.select(VoiceCallbackDelivery).where(
                VoiceCallbackDelivery.provider == AWAJ,
                VoiceCallbackDelivery.body_sha256 == digest,
            )
        )
        if delivery is None:
            delivery = VoiceCallbackDelivery(
                provider=AWAJ,
                state=str(CallbackState.RECEIVED),
                raw_body=f"{_HINT_MARK} survey_id={survey_id}",
                body_sha256=digest,
                header_names=[],
                received_at=now,
            )
            db.add(delivery)
        else:
            delivery.delivery_count += 1
        await db.flush()
        delivery_id = delivery.id
    outcome = await apply_survey(transport, survey_id, delivery_id=delivery_id, now=now)
    async with system_session("awajdigital webhook: outcome") as db:
        row = await db.get(VoiceCallbackDelivery, delivery_id)
        if row is not None:
            row.state = str(CallbackState.PROCESSED)
            row.reason = outcome[:64]
            row.processed_at = utc_now()
    return 200


async def poll_open_surveys(now: datetime | None = None) -> dict[str, int]:
    """``CALLING`` attempts on AwajDigital older than :data:`POLL_AFTER`:
    fetch and apply (the webhook may never come)."""
    from app.confirmations.calls import _LIVE
    from app.confirmations.models import (
        AttemptChannel,
        ConfirmationAttempt,
        ConfirmationState,
        OrderConfirmation,
    )
    from app.db.session import system_session

    transport = _transport()
    if transport is None:
        return {}
    moment = now or utc_now()
    async with system_session("awajdigital: open surveys") as db:
        refs = (
            await db.scalars(
                sa.select(ConfirmationAttempt.provider_ref)
                .join(
                    OrderConfirmation,
                    OrderConfirmation.id == ConfirmationAttempt.confirmation_id,
                )
                .where(
                    OrderConfirmation.state == str(ConfirmationState.CALLING),
                    OrderConfirmation.attempt_count == ConfirmationAttempt.attempt_no,
                    ConfirmationAttempt.channel == str(AttemptChannel.IVR),
                    ConfirmationAttempt.provider == AWAJ,
                    ConfirmationAttempt.provider_ref.is_not(None),
                    ConfirmationAttempt.status.in_([str(status) for status in _LIVE]),
                    ConfirmationAttempt.started_at <= moment - POLL_AFTER,
                )
                .order_by(ConfirmationAttempt.started_at)
                .limit(POLL_LIMIT)
            )
        ).all()
    counts: Counter[str] = Counter()
    for ref in refs:
        try:
            counts[await apply_survey(transport, str(ref), now=moment)] += 1
        except Exception as exc:
            counts["failed"] += 1
            log.warning("awajdigital poll failed", extra={"error": type(exc).__name__})
    if refs:
        log.info("awajdigital poll finished", extra=dict(counts))
    return dict(counts)


# --------------------------------------------------------------------------- #
# Balance
# --------------------------------------------------------------------------- #


async def notify_low_balance() -> str:
    """A call was refused for balance (402): one push a day to the operator's
    shop (``FEEDBACK_NOTIFY_TENANT_ID``). Returns a machine code."""
    from app.core.config import get_settings
    from app.core.context import ActorType, RequestContext, clear_context, set_context
    from app.db.session import session_scope
    from app.notifications.models import NotificationKind, Severity
    from app.notifications.service import NotificationService
    from app.notifications.templates import render

    operator = get_settings().feedback_notify_tenant_id
    if operator is None:
        return "NO_OPERATOR_SHOP"
    from app.confirmations.calls import fallback_transport

    backup = fallback_transport()
    params = {"provider": "AwajDigital", "fallback": backup.name.title() if backup else ""}
    title, body = render(NotificationKind.VOICE_PROVIDER_BALANCE_LOW, params, "en") or ("", "")
    token = set_context(
        RequestContext(
            trace_id=uuid.uuid4().hex,
            tenant_id=operator,
            actor_type=ActorType.SYSTEM,
            job_name="awajdigital_balance",
        )
    )
    try:
        async with session_scope() as db:
            # Default dedupe key: the kind + today's Dhaka date = one a day.
            made = await NotificationService(db).notify(
                kind=NotificationKind.VOICE_PROVIDER_BALANCE_LOW,
                severity=Severity.ACTION,
                title=title,
                body=body,
                payload={"params": params, "target": {"route": "notifications"}},
            )
    finally:
        clear_context(token)
    log.warning("awajdigital balance too low", extra={"notified": made is not None})
    return "NOTIFIED" if made is not None else "DUPLICATE"
