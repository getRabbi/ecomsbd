"""Outbox handlers for voice topics (V4 WP3.3).

``voice.intro_requested`` → make the shop's intro with the TTS port, in the
shop's own tenant scope (the dispatcher has put the event's tenant into the
context). Idempotent: a name already recorded, or one the shop no longer has,
makes nothing; a retryable TTS failure raises so the outbox tries again. A
quota refusal (2026-12-01) commits the shop's fallback (its intro kept, or the
generic one on) first, then tells the operator once and raises for the retry.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.logging import get_logger
from app.db.session import session_scope
from app.worker.jobs import register_handler

__all__: list[str] = []

log = get_logger("app.voice")


@register_handler(OutboxTopic.VOICE_INTRO_REQUESTED)
async def _on_intro_requested(_session: AsyncSession, event: OutboxEvent) -> None:
    from app.voice.intro import IntroAudioService

    if event.tenant_id is None:
        log.warning("intro request without a shop", extra={"event_id": str(event.id)})
        return
    key = str((event.payload or {}).get("shop_name_key") or "")
    async with session_scope() as db:
        service = IntroAudioService(db)
        row = await service.generate(event.tenant_id, key)
    log.info(
        "intro request handled",
        extra={"tenant_id": str(event.tenant_id), "made": row is not None},
    )
    if service.quota_refusal is not None:
        from app.voice.intro import notify_tts_quota

        provider, error = service.quota_refusal
        try:
            await notify_tts_quota(provider)
        except Exception as exc:  # the fallback is committed; the push is a bonus
            log.warning("tts quota push failed", extra={"error": type(exc).__name__})
        raise error  # the outbox tries the shop's own intro again later


@register_handler(OutboxTopic.VOICE_CALL_PRICE_DUE)
async def _on_call_price_due(_session: AsyncSession, event: OutboxEvent) -> None:
    """Launch run 19: a completed Twilio call's ``Price`` (CONTRACT.md §3)."""
    from app.voice.twilio_flow import record_price

    if event.tenant_id is None:
        return
    outcome = await record_price(event.tenant_id, event.payload or {})
    log.info("call price handled", extra={"tenant_id": str(event.tenant_id), "outcome": outcome})
