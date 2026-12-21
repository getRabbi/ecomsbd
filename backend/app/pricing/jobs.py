"""Pricing Book events: every shop hears about a change that touches what it pays.

``pricing.published`` (a version was published, or a scheduled one began) drops this
process's cache and fans out one ``pricing.notice`` per workspace, so one failing shop is
retried alone. Creators are told only when the creator fee changes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.clock import business_date, ensure_utc, utc_now
from app.core.context import current_context, use_context
from app.core.ids import new_id
from app.core.logging import get_logger
from app.worker.jobs import register_handler

__all__ = ["pricing_activate"]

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
async def _on_published(_session: AsyncSession, event: OutboxEvent) -> None:
    from app.db.session import system_session
    from app.pricing.models import PricingVersion
    from app.pricing.service import reset_pricing_cache
    from app.tenants.models import Tenant, TenantKind, TenantStatus

    reset_pricing_cache()
    payload = event.payload or {}
    keys = {str(key) for key in payload.get("keys") or []}
    kinds = [TenantKind.SELLER] if keys - {"creator_fee_bps"} else []
    if "creator_fee_bps" in keys:
        kinds.append(TenantKind.CREATOR)
    if not kinds:
        return
    numbers = (payload["from_number"], payload["number"])
    async with system_session("pricing: tell every workspace") as db:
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
        # Plans: "Growth (৳499) brings it to 7 %, Pro (৳1,499) to 5 %. The workstation stays
        # free." Said with a change of the Free fee or of the plans.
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


@register_handler(OutboxTopic.PRICING_NOTICE)
async def _on_notice(_session: AsyncSession, event: OutboxEvent) -> None:
    from app.db.session import session_scope
    from app.notifications.models import NotificationKind, Severity
    from app.notifications.service import NotificationService
    from app.notifications.templates import render
    from app.tenants.roles import Permission

    payload = event.payload or {}
    started = bool(payload.get("started"))
    begins = ensure_utc(datetime.fromisoformat(str(payload["date"])))
    params = {
        "creator": bool(payload.get("creator")),
        "old_fee_bps": int(payload["old_fee_bps"]),
        "new_fee_bps": int(payload["new_fee_bps"]),
        "sms": payload.get("sms"),
        "calls": payload.get("calls"),
        "plans": payload.get("plans") or [],
        "date": None if started else business_date(at=begins).isoformat(),
    }
    title, body = render(NotificationKind.PRICING_CHANGED, params, "en") or ("", "")
    with use_context(tenant_id=event.tenant_id):
        async with session_scope() as db:
            await NotificationService(db).notify(
                kind=NotificationKind.PRICING_CHANGED,
                severity=Severity.ACTION,
                title=title,
                body=body,
                dedupe_key=f"pricing:{payload['number']}:{'started' if started else 'scheduled'}",
                entity_type="pricing_version",
                audience=Permission.MARKET_VIEW if params["creator"] else Permission.BILLING_MANAGE,
                payload={"params": params, "target": {"route": "billing"}},
            )
