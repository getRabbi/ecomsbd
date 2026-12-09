"""V6 outbox handlers and the ``hires_sla`` job (spec §6.4, §6.5)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.logging import get_logger
from app.discovery.hire import signals
from app.hires import notify
from app.worker.jobs import register_handler

__all__ = ["hires_settle", "hires_sla", "on_bid_changed", "on_campaign_changed", "on_hire_changed"]

log = get_logger(__name__)


@register_handler(OutboxTopic.HIRE_CAMPAIGN_CHANGED)
async def on_campaign_changed(session: AsyncSession, event: OutboxEvent) -> None:
    await notify.on_campaign_changed(session, event)


@register_handler(OutboxTopic.HIRE_BID_CHANGED)
async def on_bid_changed(session: AsyncSession, event: OutboxEvent) -> None:
    await notify.on_bid_changed(session, event)
    await signals.on_bid(session, event)


@register_handler(OutboxTopic.HIRE_CHANGED)
async def on_hire_changed(session: AsyncSession, event: OutboxEvent) -> None:
    await notify.on_hire_changed(session, event)
    await signals.on_hire(session, event)


async def hires_sla(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Every 15 minutes: offers, unpaid hires and counters that ran out, the end of a
    campaign's intake, draft reminders; drafts not reviewed in time, posts not confirmed
    in time, live checks, unfixed posts, publish reminders (H3.1). Bounded batches;
    running it twice adds nothing.
    Runs whatever the flags say: a switched-off feature must not strand anyone."""
    from app.core.config import get_settings
    from app.db.session import system_session
    from app.hire_campaigns.service import campaigns_due
    from app.hires.deliverables import DeliverableService
    from app.hires.service import HireService

    async with system_session("hires: sla timers") as db:
        counts = await HireService(db, get_settings()).run_due()
    async with system_session("hires: deliverables due") as db:
        counts |= await DeliverableService(db, get_settings()).run_due()
    async with system_session("hires: campaigns due") as db:
        counts |= await campaigns_due(db)
    log.info("hires sla", extra=counts)
    return counts


async def hires_settle(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Every 30 minutes (spec §6.5): settle days, UGC hand-overs and +30-day rechecks.
    Amounts come only from ``settle()``/``recheck()``; every ledger entry has the
    hire's business key, so a second run moves nothing."""
    from app.core.config import get_settings
    from app.db.session import system_session
    from app.hires.money import HireMoney

    async with system_session("hires: settle and recheck") as db:
        counts = await HireMoney(db, get_settings()).run_due()
    log.info("hires settle", extra=counts)
    return counts
