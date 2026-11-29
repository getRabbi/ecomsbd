"""Outbox handler for ``feedback.received`` (launch run 19): one push to the
operator per feedback (:func:`app.feedback.service.notify_operator`)."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.logging import get_logger
from app.worker.jobs import register_handler

__all__: list[str] = []

log = get_logger("app.feedback")


@register_handler(OutboxTopic.FEEDBACK_RECEIVED)
async def _on_feedback_received(_session: AsyncSession, event: OutboxEvent) -> None:
    from app.feedback.service import notify_operator

    try:
        case_id = uuid.UUID(str((event.payload or {}).get("case_id")))
    except ValueError:
        log.warning("feedback event without a case", extra={"event_id": str(event.id)})
        return
    outcome = await notify_operator(case_id)
    log.info("feedback notified", extra={"case_id": str(case_id), "outcome": outcome})
