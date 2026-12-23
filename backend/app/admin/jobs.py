"""Outbox handler for ``staff.alert`` (:mod:`app.admin.alerts`)."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.logging import get_logger
from app.worker.jobs import register_handler

__all__: list[str] = []

log = get_logger("app.admin")


@register_handler(OutboxTopic.STAFF_ALERT)
async def _on_staff_alert(_session: AsyncSession, event: OutboxEvent) -> None:
    from app.admin.alerts import alert_staff

    payload = event.payload or {}
    try:
        subject = uuid.UUID(str(payload.get("id")))
    except ValueError:
        log.warning("staff alert about nothing", extra={"event_id": str(event.id)})
        return
    outcome = await alert_staff(str(payload.get("kind")), subject)
    log.info("staff alerted", extra={"kind": payload.get("kind"), "outcome": outcome})
