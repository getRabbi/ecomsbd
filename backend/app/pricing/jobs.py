"""Pricing Book events: every shop hears about a change that touches what it pays.

``pricing.published`` (a version was published, or a scheduled one began) drops this
process's cache and queues one ``pricing.notice`` per workspace. Creators are told only when
the creator fee or the withdrawal fee changes, and shops never of those two alone.

:func:`send_pricing_notices` writes them, politely: :data:`NOTICE_BATCH` at a time, each batch
in one short transaction on one connection, with a pause between batches. The claim, the
notifications and the DONE marks commit together, so a crash repeats a batch and never half
of it, and a shop has one notice per version and moment.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import (
    OutboxEvent,
    OutboxStatus,
    OutboxTopic,
    claim_batch,
    mark_failed,
)
from app.core.clock import business_date, ensure_utc, utc_now
from app.core.config import get_settings
from app.core.context import ActorType, current_context, use_context
from app.core.ids import new_id
from app.core.logging import get_logger
from app.pricing.schema import PAYOUT_RULES
from app.worker.jobs import register_handler

__all__ = ["pricing_activate", "send_pricing_notices"]

#: Shops per batch, and the pause between two batches: the time other jobs get.
NOTICE_BATCH = 50
NOTICE_PAUSE_SECONDS = 1.0
#: What creators pay; shops do not.
_CREATOR_FEES = {"creator_fee_bps", "payout_fee_bps", *PAYOUT_RULES}

log = get_logger("app.pricing")


async def pricing_activate(ctx: dict[str, Any] | None = None) -> int | None:
    """Every five minutes: a scheduled version that has begun is marked and announced."""
    from app.db.session import system_session
    from app.pricing.service import activate_due

    async with system_session("pricing: a scheduled version begins") as db:
        number = await activate_due(db)
    if number is not None:
        log.info("pricing version began", extra={"number": number})
    return number


@register_handler(OutboxTopic.PRICING_PUBLISHED)
async def _on_published(db: AsyncSession, event: OutboxEvent) -> None:
    from app.pricing.models import PricingVersion
    from app.pricing.service import reset_pricing_cache
    from app.tenants.models import Tenant, TenantKind, TenantStatus

    reset_pricing_cache()
    payload = event.payload or {}
    keys = {str(key) for key in payload.get("keys") or []}
    kinds = [TenantKind.SELLER] if keys - _CREATOR_FEES else []
    if keys & _CREATOR_FEES:
        kinds.append(TenantKind.CREATOR)
    if not kinds:
        return
    numbers = (payload["from_number"], payload["number"])
    # In the dispatcher's own (system) session: queued together with this event's DONE mark.
    found = await db.execute(
        sa.select(PricingVersion.number, PricingVersion.body).where(
            PricingVersion.number.in_(numbers)
        )
    )
    bodies = {row.number: row.body for row in found}
    old, new = (bodies[number] for number in numbers)
    workspaces = (
        await db.execute(
            sa.select(Tenant.id, Tenant.kind).where(
                Tenant.kind.in_([str(kind) for kind in kinds]),
                Tenant.status == TenantStatus.ACTIVE,
            )
        )
    ).all()
    free = new["benefits"]
    # Said in words only when shops start to have a free number, or get another one.
    told = free["metered"] and any(key.startswith("benefits.") for key in keys)
    # Plans: "Growth (৳499) brings the fee to 7 %, Pro (৳1,499) to 5 %. The workstation
    # stays free." Said with a change of the Free fee or of the plans.
    plans = [
        {
            "name_en": plan["name_en"],
            "name_bn": plan["name_bn"],
            "price_paisa": plan["price_monthly_paisa"],
            "fee_bps": plan["seller_fee_bps"],
        }
        for plan in sorted(new.get("plans") or [], key=lambda p: p["price_monthly_paisa"])
        if plan["price_monthly_paisa"] > 0 and plan["on_sale"]
    ]
    if not (keys & {"seller_fee_bps"} or any(key.startswith("plans.") for key in keys)):
        plans = []
    now = utc_now()
    for tenant_id, kind in workspaces:
        fee = "creator_fee_bps" if kind == TenantKind.CREATOR else "seller_fee_bps"
        db.add(
            OutboxEvent(
                id=new_id(),
                tenant_id=tenant_id,
                topic=str(OutboxTopic.PRICING_NOTICE),
                payload={
                    "number": payload["number"],
                    "started": bool(payload.get("started")),
                    "creator": kind == TenantKind.CREATOR,
                    "old_fee_bps": old[fee],
                    "new_fee_bps": new[fee],
                    # Absent from a body while it is 0 (``PriceBody.dump``).
                    "old_payout_fee_bps": old.get("payout_fee_bps", 0),
                    "new_payout_fee_bps": new.get("payout_fee_bps", 0),
                    # The withdrawal rules, only when they are what changes.
                    **{key: new.get(key) for key in PAYOUT_RULES if key in keys},
                    "sms": free["sms_segments"] if told else None,
                    "calls": free["auto_calls"] if told else None,
                    "plans": [] if kind == TenantKind.CREATOR else plans,
                    "date": payload["effective_from"],
                },
                available_at=now,
                trace_id=current_context().trace_id,
            )
        )
    log.info("pricing notice queued", extra={"workspaces": len(workspaces)})


async def send_pricing_notices(ctx: dict[str, Any] | None = None) -> int:
    """Every two minutes: write the queued notices, one batch and one connection at a time."""
    from app.db.session import system_session

    settings = get_settings()
    worker_id = str((ctx or {}).get("job_id") or f"notices-{uuid.uuid4().hex[:8]}")
    started = time.monotonic()
    sent = 0
    while True:
        async with system_session("pricing: a batch of notices") as db:
            events = await claim_batch(
                db, worker_id=worker_id, batch_size=NOTICE_BATCH, topic=OutboxTopic.PRICING_NOTICE
            )
            await _write_notices(db, events, max_attempts=settings.outbox_max_attempts)
        sent += len(events)
        if len(events) < NOTICE_BATCH:
            break
        if time.monotonic() - started >= settings.outbox_time_budget_seconds:
            break  # the next run goes on
        await asyncio.sleep(NOTICE_PAUSE_SECONDS)
    if sent:
        log.info("pricing notices written", extra={"sent": sent})
    return sent


async def _write_notices(db: AsyncSession, events: list[OutboxEvent], *, max_attempts: int) -> None:
    from app.notifications.models import NotificationKind, Severity
    from app.notifications.service import NewNotice, NotificationService
    from app.notifications.templates import render
    from app.tenants.roles import Permission

    notices: list[NewNotice] = []
    done: list[OutboxEvent] = []
    for event in events:
        try:
            if event.tenant_id is None:
                raise ValueError("a pricing notice needs a workspace")
            params, dedupe_key = _notice(event.payload or {})
            title, body = render(NotificationKind.PRICING_CHANGED, params, "en") or ("", "")
        except Exception as exc:
            # One unreadable event must not hold the other shops' notices.
            await mark_failed(db, event, f"{type(exc).__name__}: {exc}", max_attempts=max_attempts)
            continue
        notices.append(
            NewNotice(
                tenant_id=event.tenant_id,
                title=title,
                body=body,
                dedupe_key=dedupe_key,
                audience=Permission.MARKET_VIEW if params["creator"] else Permission.BILLING_MANAGE,
                payload={"params": params, "target": {"route": "billing"}},
            )
        )
        done.append(event)
    with use_context(actor_type=ActorType.SYSTEM, job_name="pricing.notices"):
        await NotificationService(db).notify_many(
            notices,
            kind=NotificationKind.PRICING_CHANGED,
            severity=Severity.ACTION,
            entity_type="pricing_version",
        )
    now = utc_now()
    for event in done:
        event.status = OutboxStatus.DONE
        event.processed_at = now
        event.locked_at = None
        event.locked_by = None
        event.last_error = None


def _notice(payload: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """The notice's stored parameters, and the key that makes it one per shop and moment."""
    started = bool(payload.get("started"))
    begins = ensure_utc(datetime.fromisoformat(str(payload["date"])))
    params = {
        "creator": bool(payload.get("creator")),
        "old_fee_bps": int(payload["old_fee_bps"]),
        "new_fee_bps": int(payload["new_fee_bps"]),
        "old_payout_fee_bps": int(payload.get("old_payout_fee_bps", 0)),
        "new_payout_fee_bps": int(payload.get("new_payout_fee_bps", 0)),
        **{key: payload[key] for key in PAYOUT_RULES if payload.get(key) is not None},
        "sms": payload.get("sms"),
        "calls": payload.get("calls"),
        "plans": payload.get("plans") or [],
        "date": None if started else business_date(at=begins).isoformat(),
    }
    return params, f"pricing:{payload['number']}:{'started' if started else 'scheduled'}"
