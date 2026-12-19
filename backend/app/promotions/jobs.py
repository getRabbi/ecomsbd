"""Promotion jobs: what ends by the clock, referral rewards, and the operator's notices."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import utc_now
from app.core.config import get_settings
from app.core.context import use_context
from app.core.logging import get_logger
from app.worker.jobs import register_handler

__all__ = ["notify_shop", "promotions_hourly"]

log = get_logger("app.promotions")


async def promotions_hourly(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    from app.db.session import system_session
    from app.promotions.engine import Promotions
    from app.promotions.service import end_finished
    from app.referrals.rewards import reward_due

    now = utc_now()
    async with system_session("promotions: what ended by the clock") as db:
        ended = await end_finished(db, now)
        closed = await Promotions(db, get_settings()).close_windows(now)
    rewarded = await reward_due(now)
    counts = {"ended": ended, "windows_closed": closed, "referrals_rewarded": rewarded}
    log.info("promotions hourly", extra=counts)
    return counts


async def notify_shop(
    db: AsyncSession, params: dict[str, Any], *, dedupe_key: str, route: str = "billing"
) -> None:
    """One notice in the shop of the current context."""
    from app.notifications.models import NotificationKind, Severity
    from app.notifications.service import NotificationService
    from app.notifications.templates import render
    from app.tenants.roles import Permission

    title, body = render(NotificationKind.PROMOTION_UPDATE, params, "en") or ("", "")
    await NotificationService(db).notify(
        kind=NotificationKind.PROMOTION_UPDATE,
        severity=Severity.ACTION,
        title=title,
        body=body,
        dedupe_key=dedupe_key,
        entity_type="promotion",
        audience=Permission.BILLING_MANAGE,
        payload={"params": params, "target": {"route": route}},
    )


@register_handler(OutboxTopic.PROMOTION_CHANGED)
async def _on_changed(_session: AsyncSession, event: OutboxEvent) -> None:
    """Tell the operator, in their own shop (``FEEDBACK_NOTIFY_TENANT_ID``)."""
    from app.db.session import session_scope, system_session
    from app.promotions.models import Promotion

    operator = get_settings().feedback_notify_tenant_id
    if operator is None:
        return
    payload = event.payload or {}
    async with system_session("promotions: the offer to report") as db:
        row = await db.get(Promotion, uuid.UUID(str(payload["promotion_id"])))
        if row is None:
            return
        names = {"name_en": row.name_en, "name_bn": row.name_bn}
    with use_context(tenant_id=operator):
        async with session_scope() as db:
            await notify_shop(
                db,
                {"event": payload["event"], **names},
                dedupe_key=f"promotion:{event.id}",
                route="notifications",
            )
