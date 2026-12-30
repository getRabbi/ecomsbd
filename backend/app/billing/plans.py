"""Plans (PLANS_PROMPT.md Part 1 §1.2 and §1.5): the 7-day trial, a plan paid by TrxID, and
what happens around the end of a paid period.

* The trial is the promotion type ``PLAN_TRIAL``: once per ``person_key`` (a phone proved by
  OTP, decision D3). It starts a ``TRIAL`` subscription on the plan for the plan's
  ``trial_days`` in the Pricing Book. No payment is taken; afterwards the shop is on Free
  unless it paid. Deals made during the trial keep the plan's rate (they store it).
* A trial deal over the book's review line (৳50,000) is flagged for review: checked, never
  refused. The flag is a ``promotion_ledger`` HOLD row of type ``PLAN_TRIAL``.
* Staff can move a shop to a cheaper plan or stop its plan (:func:`lower_plan`).
* A web plan runs to its paid end, then 3 days of grace, then Free; a reminder goes 3 days
  before the end. Cancelling stops the reminder; nothing is refunded (D8).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from types import EllipsisType
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.models import BillingEventType, BillingProviderKind
from app.common.audit import AuditAction, record_audit
from app.common.outbox import OutboxEvent, OutboxTopic, enqueue
from app.core.clock import business_date, utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ValidationError
from app.core.logging import get_logger
from app.db.reads import together
from app.db.tenancy import allow_cross_tenant
from app.entitlements.catalog import PlanCode
from app.entitlements.models import Subscription, SubscriptionStatus
from app.pricing.service import active
from app.promotions.models import (
    LedgerKind,
    Promotion,
    PromotionLedger,
    PromotionPhone,
    PromotionRedemption,
    PromotionStatus,
    PromotionType,
    RedemptionState,
)
from app.promotions.people import proved_phone, proved_phones

__all__ = [
    "GRACE_DAYS",
    "PERIOD_MONTHS",
    "REMIND_DAYS",
    "TRIAL_DEAL",
    "flag_trial_deal",
    "lower_plan",
    "plans_hourly",
    "start_trial",
    "tell_plan",
    "trial_promotion",
    "trial_state",
]

log = get_logger("app.billing.plans")

GRACE_DAYS = 3
REMIND_DAYS = 3
PERIOD_MONTHS = {"MONTHLY": 1, "YEARLY": 12}
#: The reminder of a plan that renews from the balance (``balance.outlook``).
_BEFORE_THE_END = {"READY": "AUTO_RENEW", "SHORT": "AUTO_SHORT", "CONFIRM": "AUTO_CONFIRM"}
#: ``promotion_redemptions.deal_type`` of a started trial (its ``deal_id`` is the subscription).
TRIAL_DEAL = "PLAN_TRIAL"
#: Paid plans that are not a trial: what a shop "converts" to.
_PAID_ACCESS = (
    str(SubscriptionStatus.ACTIVE),
    str(SubscriptionStatus.GRACE),
    str(SubscriptionStatus.CANCEL_AT_PERIOD_END),
)


async def trial_promotion(db: AsyncSession, now: datetime) -> Promotion | None:
    row: Promotion | None = await db.scalar(
        sa.select(Promotion)
        .where(
            Promotion.type == PromotionType.PLAN_TRIAL,
            Promotion.status == PromotionStatus.ACTIVE,
            Promotion.valid_from <= now,
            Promotion.valid_to > now,
        )
        .order_by(Promotion.created_at)
        .limit(1)
    )
    return row


async def _current(db: AsyncSession, tenant_id: uuid.UUID) -> Subscription | None:
    row: Subscription | None = await db.scalar(
        sa.select(Subscription)
        .where(Subscription.tenant_id == tenant_id)
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )
    return row


async def trial_state(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    now: datetime | None = None,
    current: Subscription | EllipsisType | None = ...,
) -> dict[str, Any]:
    """Whether this shop may start the trial now, and if not, why. ``current``: its newest
    subscription, when the caller has read it.

    ``reason``: NO_TRIAL (none running, or the plan is not on sale), ON_PLAN (a paid plan
    or a trial now), USED (this shop or this person had one), PHONE (prove a phone first).
    """
    now = now or utc_now()
    promotion = await trial_promotion(db, now)
    body = (await active(db, now)).body
    plan = str(promotion.benefit.get("plan", "starter")) if promotion else "starter"
    terms = body.plan_terms(plan)
    out: dict[str, Any] = {
        "available": False,
        "reason": None,
        "plan": plan,
        "days": terms.trial_days if terms.code == plan else 0,
    }
    if promotion is None or terms.code != plan or not terms.on_sale or not terms.trial_days:
        return {**out, "reason": "NO_TRIAL"}
    if current is ...:
        current = await _current(db, tenant_id)
    if current is not None and current.is_current(at=now) and current.plan_code != PlanCode.FREE:
        return {**out, "reason": "ON_PLAN"}
    uses = sa.select(sa.func.count(PromotionRedemption.id)).where(
        PromotionRedemption.promotion_id == promotion.id
    )
    person = proved_phones(tenant_id).with_only_columns(PromotionPhone.person_key).limit(1)
    with allow_cross_tenant("plans: one trial per person"):
        by_shop, person_key, by_person = await together(
            db,
            uses.where(PromotionRedemption.tenant_id == tenant_id),
            person,
            uses.where(PromotionRedemption.person_key == person.scalar_subquery()),
        )
    if by_shop:
        return {**out, "reason": "USED"}
    if person_key is None:
        return {**out, "reason": "PHONE"}
    if by_person:
        return {**out, "reason": "USED"}
    return {**out, "available": True}


def _refused(reason: str) -> ValidationError:
    texts = {
        "NO_TRIAL": ("There is no trial to start now", "এখন কোনো ট্রায়াল নেই"),
        "ON_PLAN": ("You are already on a plan", "আপনি ইতিমধ্যে একটি প্ল্যানে আছেন"),
        "USED": ("The free trial was already used", "ফ্রি ট্রায়াল আগেই নেওয়া হয়েছে"),
        "PHONE": (
            "Verify your phone to start the trial",
            "ট্রায়াল শুরু করতে ফোন নম্বর যাচাই করুন",
        ),
    }
    en, bn = texts[reason]
    return ValidationError(en, message_bn=bn, details={"code": f"TRIAL_{reason}"})


async def start_trial(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID, *, actor_id: uuid.UUID | None
) -> Subscription:
    """Start the trial: a TRIAL subscription on the plan until ``trial_days`` from now."""
    now = utc_now()
    state = await trial_state(db, tenant_id, now=now)
    if not state["available"]:
        raise _refused(str(state["reason"]))
    running = await trial_promotion(db, now)
    if running is None:
        raise _refused("NO_TRIAL")
    promotion = await db.scalar(
        sa.select(Promotion).where(Promotion.id == running.id).with_for_update()
    )
    if promotion is None or promotion.redemption_count >= promotion.max_redemptions:
        raise _refused("NO_TRIAL")
    phone = await proved_phone(db, tenant_id)
    assert phone is not None  # noqa: S101 - checked by trial_state
    version = await active(db, now)
    plan, days = str(state["plan"]), int(state["days"])
    ends = now + timedelta(days=days)
    subscription = await _current(db, tenant_id)
    previous = (subscription.status, subscription.plan_code) if subscription else (None, None)
    if subscription is None:
        subscription = Subscription(
            tenant_id=tenant_id,
            source=str(BillingProviderKind.MANUAL_ADMIN),
            distribution_channel=settings.distribution_channel,
        )
        db.add(subscription)
    subscription.plan_code = plan
    subscription.status = str(SubscriptionStatus.TRIAL)
    subscription.source = str(BillingProviderKind.MANUAL_ADMIN)
    subscription.trial_end = ends
    subscription.current_period_start = now
    subscription.current_period_end = None
    subscription.grace_until = None
    subscription.cancel_at_period_end = True
    subscription.verified_at = now
    subscription.status_reason = f"Free trial for {days} days"
    await db.flush()
    db.add(
        PromotionRedemption(
            tenant_id=tenant_id,
            promotion_id=promotion.id,
            person_key=phone.person_key,
            deal_type=TRIAL_DEAL,
            deal_id=subscription.id,
            state=str(RedemptionState.CONSUMED),
            to_bps=version.body.plan_terms(plan).seller_fee_bps,
        )
    )
    promotion.redemption_count += 1
    from app.billing.providers.registry import build_registry
    from app.billing.service import BillingService

    billing = BillingService(db, settings=settings, registry=build_registry(settings))
    await billing._record_event(
        subscription,
        event_type=BillingEventType.SUBSCRIPTION_STARTED,
        from_status=previous[0],
        from_plan=previous[1],
        provider=BillingProviderKind.MANUAL_ADMIN,
        reason="trial",
    )
    await db.flush()
    await record_audit(
        db,
        AuditAction.BILLING_MANUAL_GRANT,
        entity_type="subscription",
        entity_id=subscription.id,
        reason="plan trial",
        context={"plan": plan, "days": days, "trial_end": ends.isoformat(), "by": str(actor_id)},
        tenant_id=tenant_id,
    )
    return subscription


async def lower_plan(
    db: AsyncSession,
    settings: Settings,
    tenant_id: uuid.UUID,
    *,
    to: PlanCode,
    reason: str,
    actor: str,
) -> Subscription:
    """Staff move a shop to a cheaper plan, or to Free, from now on.

    A cheaper plan keeps its end date. No money moves here: what is given back is sent by
    hand. A plan another service charges for is refused, because that service would go on
    charging and its next answer would bring the plan back. The shop is told; ``reason``
    stays in the panel.
    """
    now = utc_now()
    row = await db.scalar(
        sa.select(Subscription)
        .where(Subscription.tenant_id == tenant_id)
        .order_by(Subscription.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if row is None or row.plan_code == PlanCode.FREE or not row.is_current(at=now):
        raise ConflictError("This shop is on Free already")
    if row.source != BillingProviderKind.MANUAL_ADMIN:
        raise ConflictError(
            "Google Play or bKash charges for this plan, so the shop has to stop it there"
        )
    ranks = [str(code) for code in PlanCode]
    if ranks.index(to) >= ranks.index(row.plan_code):
        raise ConflictError("Pick a cheaper plan than the one the shop has now")
    status, plan = row.status, row.plan_code
    stop = to == PlanCode.FREE
    if stop:
        # The row keeps the name of the plan that ended, as it does when a plan runs out.
        row.status = str(SubscriptionStatus.CANCELLED)
        row.cancelled_at = row.current_period_end = now
        row.trial_end = now if row.trial_end else None
        row.grace_until = None
    else:
        row.plan_code = str(to)
    row.status_reason = "Changed by ecomsbd support"
    from app.billing.providers.registry import build_registry
    from app.billing.service import BillingService

    billing = BillingService(db, settings=settings, registry=build_registry(settings))
    event = await billing._record_event(
        row,
        event_type=BillingEventType.SUBSCRIPTION_CANCELLED
        if stop
        else BillingEventType.PLAN_CHANGED,
        from_status=status,
        from_plan=plan,
        provider=BillingProviderKind.MANUAL_ADMIN,
        reason=reason,
    )
    await record_audit(
        db,
        AuditAction.ADMIN_PLAN_LOWERED,
        entity_type="subscription",
        entity_id=row.id,
        reason=reason,
        context={"from": plan, "to": str(to), "was": status, "admin": actor},
        tenant_id=tenant_id,
    )
    await db.flush()
    names = {p.code: (p.name_en, p.name_bn) for p in (await active(db, now)).body.all_plans()}
    shown = plan if stop else str(to)
    en, bn = names.get(shown, (shown, shown))
    await _notify(
        db,
        tenant_id,
        {"event": "ENDED" if stop else "LOWERED", "name_en": en, "name_bn": bn, "date": None},
        f"plan:staff:{event.id}",
    )
    return row


async def flag_trial_deal(
    db: AsyncSession, shop: uuid.UUID, deal_type: str, deal_id: uuid.UUID, amount_paisa: int
) -> bool:
    """A deal made on a trial over the review line: flagged for review, never refused."""
    now = utc_now()
    version = await active(db, now)
    if amount_paisa <= version.body.alerts.trial_review_paisa:
        return False
    current = await _current(db, shop)
    if (
        current is None
        or current.status != SubscriptionStatus.TRIAL
        or not current.is_current(at=now)
    ):
        return False
    key = f"plan_trial:review:{deal_type}:{deal_id}"
    if await db.scalar(sa.select(PromotionLedger.id).where(PromotionLedger.dedupe_key == key)):
        return False
    db.add(
        PromotionLedger(
            tenant_id=shop,
            kind=LedgerKind.HOLD,
            type=PromotionType.PLAN_TRIAL,
            amount_paisa=0,
            pricing_version_id=version.id,
            dedupe_key=key,
            context={
                "deal_type": deal_type,
                "deal_id": str(deal_id),
                "amount_paisa": amount_paisa,
                "plan": current.plan_code,
            },
        )
    )
    await db.flush()
    log.info("trial deal flagged", extra={"deal_type": deal_type, "amount_paisa": amount_paisa})
    return True


# ------------------------------------------------------------------- the clock ---


async def _notify(db: AsyncSession, tenant_id: uuid.UUID, params: dict[str, Any], key: str) -> None:
    """Queued in the caller's transaction; delivered by :func:`_on_plan_notice`."""
    if await db.scalar(sa.select(OutboxEvent.id).where(OutboxEvent.dedupe_key == key)):
        return
    await enqueue(db, OutboxTopic.PLAN_RENEWAL_DUE, params, tenant_id=tenant_id, dedupe_key=key)


async def tell_plan(
    db: AsyncSession, tenant_id: uuid.UUID, event: str, plan_code: str, *, key: str, **more: Any
) -> None:
    """A notice about the shop's plan by its name in the Pricing Book."""
    names = {p.code: (p.name_en, p.name_bn) for p in (await active(db)).body.all_plans()}
    en, bn = names.get(plan_code, (plan_code, plan_code))
    await _notify(db, tenant_id, {"event": event, "name_en": en, "name_bn": bn, **more}, key)


async def plans_hourly(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Plans that renew from the shop's balance; reminders 3 days before a web plan ends; trials
    and web plans that ended go to Free."""
    from app.billing.balance import balance_renewals, outlook
    from app.billing.balance_models import ShopBalance
    from app.billing.providers.registry import build_registry
    from app.billing.service import BillingService
    from app.core.config import get_settings
    from app.db.session import system_session

    now = utc_now()
    settings = get_settings()
    counts = {"reminded": 0, "trials_ended": 0, "plans_ended": 0}
    # Before anything is ended, so a plan with money behind it never is.
    counts |= {f"balance_{key}": value for key, value in (await balance_renewals()).items()}
    async with system_session("plans: renewals, trial and plan ends") as db:
        body = (await active(db, now)).body
        names = {p.code: (p.name_en, p.name_bn) for p in body.all_plans()}
        manual = str(BillingProviderKind.MANUAL_ADMIN)
        due = await db.scalars(
            sa.select(Subscription).where(
                Subscription.source == manual,
                Subscription.plan_code != str(PlanCode.FREE),
                Subscription.status == str(SubscriptionStatus.ACTIVE),
                Subscription.current_period_end.is_not(None),
                Subscription.current_period_end > now,
                Subscription.current_period_end <= now + timedelta(days=REMIND_DAYS),
            )
        )
        ending = due.all()
        balances = {
            held.tenant_id: held
            for held in await db.scalars(
                sa.select(ShopBalance).where(
                    ShopBalance.tenant_id.in_([row.tenant_id for row in ending]),
                    ShopBalance.auto_renew.is_(True),
                )
            )
        }
        for row in ending:
            assert row.current_period_end is not None  # noqa: S101 - in the query
            en, bn = names.get(row.plan_code, (row.plan_code, row.plan_code))
            next_one = outlook(body, balances.get(row.tenant_id), row) or {}
            await _notify(
                db,
                row.tenant_id,
                {
                    "event": _BEFORE_THE_END.get(str(next_one.get("state")), "RENEW_DUE"),
                    "name_en": en,
                    "name_bn": bn,
                    "date": business_date(at=row.current_period_end).isoformat(),
                    "amount_paisa": next_one.get("amount_paisa"),
                    "short_paisa": next_one.get("short_paisa"),
                },
                f"plan:renew:{row.id}:{row.current_period_end.date().isoformat()}",
            )
            counts["reminded"] += 1
        billing = BillingService(db, settings=settings, registry=build_registry(settings))
        trials = await db.scalars(
            sa.select(Subscription).where(
                Subscription.status == str(SubscriptionStatus.TRIAL),
                Subscription.trial_end.is_not(None),
                Subscription.trial_end <= now,
            )
        )
        for row in trials.all():
            en, bn = names.get(row.plan_code, (row.plan_code, row.plan_code))
            await billing.expire_subscription(
                subscription=row,
                reason="The free trial ended",
                provider=BillingProviderKind(row.source),
            )
            await _notify(
                db,
                row.tenant_id,
                {"event": "TRIAL_ENDED", "name_en": en, "name_bn": bn, "date": None},
                f"plan:trial_ended:{row.id}",
            )
            counts["trials_ended"] += 1
        ended = await db.scalars(
            sa.select(Subscription).where(
                Subscription.source == manual,
                Subscription.plan_code != str(PlanCode.FREE),
                Subscription.status.in_(_PAID_ACCESS),
                Subscription.current_period_end.is_not(None),
                Subscription.current_period_end <= now,
                sa.or_(Subscription.grace_until.is_(None), Subscription.grace_until <= now),
            )
        )
        for row in ended.all():
            en, bn = names.get(row.plan_code, (row.plan_code, row.plan_code))
            await billing.expire_subscription(
                subscription=row,
                reason="The paid period and its grace ended",
                provider=BillingProviderKind(row.source),
            )
            await _notify(
                db,
                row.tenant_id,
                {"event": "ENDED", "name_en": en, "name_bn": bn, "date": None},
                f"plan:ended:{row.id}:{now.date().isoformat()}",
            )
            counts["plans_ended"] += 1
    log.info("plans hourly", extra=counts)
    return counts


def _register() -> None:
    from app.worker.jobs import register_handler

    @register_handler(OutboxTopic.PLAN_RENEWAL_DUE)
    async def _on_plan_notice(_session: AsyncSession, event: OutboxEvent) -> None:
        from app.core.context import use_context
        from app.db.session import session_scope
        from app.notifications.models import NotificationKind, Severity
        from app.notifications.service import NotificationService
        from app.notifications.templates import render
        from app.tenants.roles import Permission

        params = dict(event.payload or {})
        title, body = render(NotificationKind.PLAN_UPDATE, params, "en") or ("", "")
        with use_context(tenant_id=event.tenant_id):
            async with session_scope() as db:
                await NotificationService(db).notify(
                    kind=NotificationKind.PLAN_UPDATE,
                    severity=Severity.ACTION,
                    title=title,
                    body=body,
                    dedupe_key=str(event.dedupe_key or event.id),
                    entity_type="subscription",
                    audience=Permission.BILLING_MANAGE,
                    payload={"params": params, "target": {"route": "billing"}},
                )


_register()
