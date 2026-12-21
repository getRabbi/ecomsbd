"""The ad bonus: extra SMS and calls for last month's settled creator deals.

Runs at 00:10 Asia/Dhaka. It acts on the 1st, and again on the 2nd and 3rd for a shop the
1st did not reach; the ledger row makes it once per shop and month. While the Pricing Book
does not meter SMS and calls there is nothing to add to, so it gives nothing.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import sqlalchemy as sa

from app.core.clock import business_date, business_day_bounds, utc_now
from app.core.context import use_context
from app.core.logging import get_logger
from app.credits import packs
from app.credits.models import PackSource
from app.fees.settled import settled_deals
from app.pricing.schema import AdBonus, PackKind
from app.pricing.service import Version, active
from app.promotions.models import LedgerKind, PromotionLedger, PromotionType

__all__ = ["Bonus", "ad_bonus_monthly", "bonus_for", "month_before"]

log = get_logger("app.credits")

#: ৳1,000, the step the bonus grows by.
_STEP_PAISA = 100_000
#: Days of the month on which a missed shop is still given its bonus.
_RETRY_DAYS = 3


@dataclass(frozen=True, slots=True)
class Bonus:
    sms: int
    calls: int


def bonus_for(rule: AdBonus, deals_paisa: int) -> Bonus:
    """``min(cap, per ৳1,000 × whole thousands)`` for each of the two."""
    steps = deals_paisa // _STEP_PAISA
    return Bonus(
        sms=min(rule.sms_cap, rule.sms_per_1000 * steps),
        calls=min(rule.calls_cap, rule.calls_per_1000 * steps),
    )


def month_before(today: date) -> tuple[str, datetime, datetime, datetime]:
    """Last month's name, its start and end, and the end of this month (Asia/Dhaka)."""
    this_month = today.replace(day=1)
    last_month = (this_month - timedelta(days=1)).replace(day=1)
    next_month = (this_month + timedelta(days=32)).replace(day=1)
    start, end, ends = (business_day_bounds(day)[0] for day in (last_month, this_month, next_month))
    return f"{last_month:%Y-%m}", start, end, ends


async def ad_bonus_monthly(
    ctx: dict[str, Any] | None = None, *, now: datetime | None = None
) -> dict[str, int]:
    from app.db.session import system_session
    from app.tenants.models import Tenant, TenantKind, TenantStatus

    now = now or utc_now()
    today = business_date(at=now)
    if today.day > _RETRY_DAYS:
        return {"granted": 0}
    month, start, end, ends = month_before(today)
    async with system_session("ad bonus: last month's settled deals") as db:
        version = await active(db, now)
        if not version.body.benefits.metered:
            return {"granted": 0}
        deals = await settled_deals(db, start, end)
        shops = set(
            (
                await db.scalars(
                    sa.select(Tenant.id).where(
                        Tenant.kind == TenantKind.SELLER,
                        Tenant.status == TenantStatus.ACTIVE,
                        Tenant.is_test.is_(False),
                    )
                )
            ).all()
        )
        done = set(
            (
                await db.scalars(
                    sa.select(PromotionLedger.tenant_id).where(
                        PromotionLedger.dedupe_key.startswith(f"ad_bonus:{month}:")
                    )
                )
            ).all()
        )
    granted = failed = 0
    for tenant_id, (paisa, _deals) in deals.items():
        bonus = bonus_for(version.body.ad_bonus, paisa)
        if tenant_id not in shops or tenant_id in done or not (bonus.sms or bonus.calls):
            continue
        try:
            await _give(tenant_id, month, paisa, bonus, version, ends, now)
            granted += 1
        except Exception:
            # One shop's failure must not cost the others theirs; tomorrow tries again.
            failed += 1
            log.exception("ad bonus not given", extra={"tenant_id": str(tenant_id)})
    log.info("ad bonus", extra={"month": month, "granted": granted, "failed": failed})
    return {"granted": granted, "failed": failed}


async def _give(
    tenant_id: uuid.UUID,
    month: str,
    paisa: int,
    bonus: Bonus,
    version: Version,
    ends: datetime,
    now: datetime,
) -> None:
    """Both packs, the ledger row and the notification, in one transaction."""
    from app.db.session import session_scope
    from app.notifications.models import NotificationKind, Severity
    from app.notifications.service import NotificationService
    from app.notifications.templates import render
    from app.tenants.roles import Permission

    cost = version.body.cost_basis
    params = {"sms": bonus.sms, "calls": bonus.calls, "month": month}
    title, body = render(NotificationKind.AD_BONUS, params, "en") or ("", "")
    with use_context(tenant_id=tenant_id):
        async with session_scope() as db:
            # First: its unique key is what stops a second run.
            db.add(
                PromotionLedger(
                    tenant_id=tenant_id,
                    kind=LedgerKind.GRANT,
                    type=PromotionType.AD_BONUS,
                    amount_paisa=bonus.sms * cost.sms_paisa + bonus.calls * cost.call_paisa,
                    sms_segments=bonus.sms,
                    calls=bonus.calls,
                    pricing_version_id=version.id,
                    dedupe_key=f"ad_bonus:{month}:{tenant_id}",
                    context={"month": month, "deals_paisa": paisa},
                )
            )
            await db.flush()
            for kind, units in ((PackKind.SMS, bonus.sms), (PackKind.CALLS, bonus.calls)):
                if units:
                    await packs.grant(
                        db,
                        kind,
                        tenant_id,
                        units=units,
                        source=PackSource.AD_BONUS,
                        grant_key=f"ad_bonus:{month}",
                        reason=f"Creator deals settled in {month}",
                        granted_by="SYSTEM",
                        expires_at=ends,
                        now=now,
                    )
            await NotificationService(db).notify(
                kind=NotificationKind.AD_BONUS,
                severity=Severity.ACTION,
                title=title,
                body=body,
                dedupe_key=f"ad_bonus:{month}",
                entity_type="promotion_ledger",
                audience=Permission.BILLING_MANAGE,
                payload={"params": params, "target": {"route": "billing"}},
            )


# --------------------------------------------------------------- low credit (plans) ---


def _register_low_credit() -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.common.outbox import OutboxEvent, OutboxTopic
    from app.worker.jobs import register_handler

    @register_handler(OutboxTopic.CREDITS_LOW)
    async def _on_low(_session: AsyncSession, event: OutboxEvent) -> None:
        """In-app and push, with the Top up button (the billing route)."""
        from app.db.session import session_scope
        from app.notifications.models import NotificationKind, Severity
        from app.notifications.service import NotificationService
        from app.notifications.templates import render
        from app.tenants.roles import Permission

        payload = event.payload or {}
        params = {"kind": payload["kind"], "level": int(payload["level"]), "top_up": True}
        title, body = render(NotificationKind.CREDITS_LOW, params, "en") or ("", "")
        with use_context(tenant_id=event.tenant_id):
            async with session_scope() as db:
                await NotificationService(db).notify(
                    kind=NotificationKind.CREDITS_LOW,
                    severity=Severity.ACTION,
                    title=title,
                    body=body,
                    dedupe_key=f"credits:low:{payload['kind']}:{payload['month']}:{payload['level']}",
                    entity_type="credits",
                    audience=Permission.BILLING_MANAGE,
                    payload={
                        "params": params,
                        "target": {"route": "billing", "action": "top_up"},
                    },
                )


_register_low_credit()
