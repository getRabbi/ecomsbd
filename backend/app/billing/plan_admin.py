"""What the admin sees of plans (PLANS_PROMPT.md Q2). SELECTs only.

*   :func:`current_plans`: each shop's plan today (missing = Free);
*   :func:`subscriptions`: the list for ``/admin/subscriptions``;
*   :func:`trial_stats`: the Growth trial, started, converted and flagged;
*   :func:`ceo_numbers`: the three numbers of Part 1 §1.4: the share of active sellers on a
    paid plan, monthly churn per plan, and ad value per shop 90 days before and after
    subscribing.

Test workspaces are left out everywhere.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.models import BillingTransaction, TransactionKind, TransactionState
from app.db.tenancy import allow_cross_tenant
from app.entitlements.models import Subscription, SubscriptionStatus
from app.fees.settled import settled_deals
from app.promotions.models import (
    LedgerKind,
    PromotionLedger,
    PromotionRedemption,
    PromotionType,
)
from app.tenants.models import Tenant, test_tenant_ids

__all__ = ["PAID", "ceo_numbers", "current_plans", "subscriptions", "trial_stats"]

PAID = ("starter", "pro")
#: Ended without the shop's access going on.
_ENDED = (
    SubscriptionStatus.CANCELLED,
    SubscriptionStatus.EXPIRED,
    SubscriptionStatus.REFUNDED,
)
_ACCESS = tuple(str(s) for s in SubscriptionStatus if s.grants_access)
_WINDOW = timedelta(days=90)
_MONTH = timedelta(days=30)


async def _tests(db: AsyncSession) -> set[uuid.UUID]:
    return set((await db.scalars(test_tenant_ids())).all())


def _paid_since() -> sa.Select[Any]:
    """``(shop, first paid day)``: the first verified plan payment of each shop."""
    return (
        sa.select(BillingTransaction.tenant_id, sa.func.min(BillingTransaction.occurred_at))
        .where(
            BillingTransaction.kind.in_(
                [str(TransactionKind.PURCHASE), str(TransactionKind.RENEWAL)]
            ),
            BillingTransaction.state == str(TransactionState.VERIFIED),
            BillingTransaction.amount_paisa > 0,
        )
        .group_by(BillingTransaction.tenant_id)
    )


async def current_plans(db: AsyncSession, now: datetime) -> dict[uuid.UUID, str]:
    """``{shop: plan}`` for every shop on a paid plan or its trial right now."""
    with allow_cross_tenant("admin: every shop's plan"):
        rows = (
            await db.scalars(
                sa.select(Subscription).where(
                    Subscription.plan_code.in_(PAID), Subscription.status.in_(_ACCESS)
                )
            )
        ).all()
    return {row.tenant_id: row.plan_code for row in rows if row.is_current(at=now)}


async def subscriptions(
    db: AsyncSession, now: datetime, *, plan: str | None = None, limit: int = 200
) -> list[dict[str, Any]]:
    """Paid plans and trials, the latest change first: shop, plan, channel, end, state."""
    query = (
        sa.select(Subscription, Tenant.name)
        .join(Tenant, Tenant.id == Subscription.tenant_id)
        .where(Subscription.plan_code.in_((plan,) if plan else PAID))
        .order_by(Subscription.updated_at.desc())
        .limit(limit)
    )
    with allow_cross_tenant("admin: the subscriptions list"):
        tests = await _tests(db)
        rows = (await db.execute(query)).all()
    out = []
    for row, name in rows:
        if row.tenant_id in tests:
            continue
        ends = row.trial_end if row.status == SubscriptionStatus.TRIAL else row.current_period_end
        out.append(
            {
                "id": str(row.id),
                "tenant_id": str(row.tenant_id),
                "shop_name": name,
                "plan": row.plan_code,
                "status": row.status,
                "current": row.is_current(at=now),
                "channel": "PLAY" if row.source == "google_play" else "WEB",
                "source": row.source,
                "period_end": ends.isoformat() if ends else None,
                "grace_until": row.grace_until.isoformat() if row.grace_until else None,
                "cancel_at_period_end": row.cancel_at_period_end,
            }
        )
    return out


async def trial_stats(db: AsyncSession, now: datetime) -> dict[str, Any]:
    """The Growth trial: started, still running, converted to a paid plan, and flagged."""
    with allow_cross_tenant("admin: trial numbers"):
        tests = await _tests(db)
        started = (
            await db.execute(
                sa.select(PromotionRedemption.tenant_id, PromotionRedemption.created_at).where(
                    PromotionRedemption.deal_type == str(PromotionType.PLAN_TRIAL)
                )
            )
        ).all()
        shops = {tenant for tenant, _ in started if tenant not in tests}
        subs = (
            (
                await db.scalars(sa.select(Subscription).where(Subscription.tenant_id.in_(shops)))
            ).all()
            if shops
            else []
        )
        paid: dict[uuid.UUID, datetime] = (
            {r[0]: r[1] for r in (await db.execute(_paid_since())).all()} if shops else {}
        )
        flagged = int(
            await db.scalar(
                sa.select(sa.func.count()).where(
                    PromotionLedger.type == PromotionType.PLAN_TRIAL,
                    PromotionLedger.kind == LedgerKind.HOLD,
                )
            )
            or 0
        )
    running = {
        s.tenant_id for s in subs if s.status == SubscriptionStatus.TRIAL and s.is_current(at=now)
    }
    began = {tenant: at for tenant, at in started if tenant in shops}
    # Converted: the shop paid for a plan after its trial began.
    converted = {t for t, at in paid.items() if t in began and at >= began[t]}
    ended = len(shops) - len(running)
    from app.pricing.service import active

    return {
        "review_paisa": (await active(db, now)).body.alerts.trial_review_paisa,
        "started": len(shops),
        "running": len(running),
        "converted": len(converted),
        "conversion_pct": round(100 * len(converted) / ended, 1) if ended else None,
        "flagged": flagged,
    }


async def ceo_numbers(db: AsyncSession, now: datetime) -> dict[str, Any]:
    """Part 1 §1.4: watch these three."""
    plans = await current_plans(db, now)
    with allow_cross_tenant("admin: the CEO numbers"):
        tests = await _tests(db)
        active = {t for t in (await settled_deals(db, now - _MONTH, now)) if t not in tests}
        subs = (
            await db.scalars(sa.select(Subscription).where(Subscription.plan_code.in_(PAID)))
        ).all()
    subs = [s for s in subs if s.tenant_id not in tests]
    on_plan = {code: sum(1 for t in active if plans.get(t) == code) for code in PAID}

    # Churn: of the paid plans running 30 days ago, the share that has ended since.
    start = now - _MONTH
    churn: dict[str, Any] = {}
    for code in PAID:
        mine = [s for s in subs if s.plan_code == code and s.status != SubscriptionStatus.TRIAL]
        then = [
            s
            for s in mine
            if s.created_at <= start and (s.status in _ACCESS or s.updated_at >= start)
        ]
        gone = [s for s in then if s.status in _ENDED and s.updated_at >= start]
        churn[code] = {
            "at_start": len(then),
            "ended": len(gone),
            "pct": round(100 * len(gone) / len(then), 1) if then else None,
        }

    # Ad value: settled deals 90 days before the first paid day and 90 days after it, for
    # shops that paid at least 90 days ago (so both windows are whole).
    before = after = 0
    with allow_cross_tenant("admin: ad value before and after a plan"):
        first: dict[uuid.UUID, datetime] = {
            r[0]: r[1] for r in (await db.execute(_paid_since())).all()
        }
        whole = {t: at for t, at in first.items() if t not in tests and at <= now - _WINDOW}
        for tenant, at in list(whole.items())[:200]:
            before += (await settled_deals(db, at - _WINDOW, at)).get(tenant, (0, 0))[0]
            after += (await settled_deals(db, at, at + _WINDOW)).get(tenant, (0, 0))[0]
    counted = min(len(whole), 200)
    return {
        "active_sellers": len(active),
        "on_paid_plan": on_plan,
        "paid_share_pct": round(100 * sum(on_plan.values()) / len(active), 1) if active else None,
        "shops_on_plan": {code: sum(1 for c in plans.values() if c == code) for code in PAID},
        "churn_30d": churn,
        "ad_value": {
            "shops": counted,
            "before_paisa": before // counted if counted else None,
            "after_paisa": after // counted if counted else None,
            "change_pct": round(100 * (after - before) / before, 1) if before else None,
            # Part 1 §1.4: under +25 % after 90 days, raise Growth's fee to 8 % (with notice).
            "target_pct": 25,
        },
    }
