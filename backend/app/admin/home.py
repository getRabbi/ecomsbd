"""The panel's first page: what waits for a person, and the numbers to know.

``waiting`` also feeds the counts in the menu, so it is asked for often. The API is far from
its database: everything here is one statement, whatever the number of queues.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.auth import AdminPrincipal
from app.admin.models import AdminPermission, SupportCase, SupportCaseStatus
from app.billing.models import (
    BillingPaymentSubmission,
    BillingWebhookEvent,
    ManualPaymentState,
    WebhookProcessingState,
)
from app.billing.online_models import OnlinePayment
from app.billing.online_staff import WAITING as ONLINE_WAITING
from app.commissions.models import MarketCommission
from app.common.outbox import OutboxEvent, OutboxStatus
from app.core.clock import utc_now
from app.couriers.models import CourierAccount, CourierAccountStatus
from app.creator_profiles.intro import waiting as intro_waiting
from app.creator_profiles.models import CreatorIntroVideo
from app.disputes.models import OPEN_DISPUTE_STATES, DisputeState, MarketDispute
from app.entitlements.models import Subscription, SubscriptionStatus
from app.feedback.service import CASE_TYPE as FEEDBACK
from app.hire_campaigns.models import HireCampaign, HireCampaignState
from app.market.models import ListingStatus, MarketListing
from app.market.today import waiting as today_waiting
from app.market.today_models import MarketTodayCard
from app.market_ledger.models import MarketRailOperation, MarketStatement
from app.market_ledger.payout_desk import WAITING as WITHDRAWALS_WAITING
from app.market_ledger.statements import held_clause
from app.metrics.models import FlagState, MetricFlag
from app.orders.models import Order
from app.promotions.models import PromotionRedemption, RedemptionState
from app.reviews.models import MarketReview
from app.site.models import CREATOR_WAITLIST, EarlyAccessRequest, EarlyAccessStatus
from app.tenants.models import NetworkStatus, Tenant, TenantKind, TenantStatus

__all__ = ["home"]

#: Queue, who sees it, since when a row waits, and which rows wait.
_QUEUES: tuple[tuple[str, AdminPermission, Any, tuple[Any, ...]], ...] = (
    (
        "payments",
        AdminPermission.BILLING_READ,
        BillingPaymentSubmission.created_at,
        (BillingPaymentSubmission.state == str(ManualPaymentState.SUBMITTED),),
    ),
    ("online_payments", AdminPermission.BILLING_READ, OnlinePayment.updated_at, ONLINE_WAITING),
    (
        "withdrawals",
        AdminPermission.BILLING_READ,
        MarketRailOperation.created_at,
        WITHDRAWALS_WAITING,
    ),
    (
        # Test accounts are left out: nobody waits for them.
        "verification",
        AdminPermission.PILOT_MANAGE,
        Tenant.network_requested_at,
        (
            Tenant.network_status == str(NetworkStatus.REQUESTED),
            Tenant.kind.in_([str(TenantKind.SELLER), str(TenantKind.CREATOR)]),
            Tenant.deleted_at.is_(None),
            Tenant.is_test.is_(False),
        ),
    ),
    (
        "early_access",
        AdminPermission.PILOT_MANAGE,
        EarlyAccessRequest.created_at,
        (
            EarlyAccessRequest.feature == CREATOR_WAITLIST,
            EarlyAccessRequest.status == str(EarlyAccessStatus.PENDING),
        ),
    ),
    (
        "support",
        AdminPermission.SUPPORT_CASE_WRITE,
        SupportCase.created_at,
        (SupportCase.status == str(SupportCaseStatus.OPEN), SupportCase.case_type != FEEDBACK),
    ),
    (
        "feedback",
        AdminPermission.SUPPORT_CASE_WRITE,
        SupportCase.created_at,
        (SupportCase.status == str(SupportCaseStatus.OPEN), SupportCase.case_type == FEEDBACK),
    ),
    (
        "disputes",
        AdminPermission.MARKET_MODERATE,
        sa.func.coalesce(MarketDispute.escalated_at, MarketDispute.created_at),
        (MarketDispute.hire_id.is_(None), MarketDispute.state == str(DisputeState.IN_MEDIATION)),
    ),
    (
        "hire_disputes",
        AdminPermission.MARKET_MODERATE,
        MarketDispute.created_at,
        (MarketDispute.hire_id.is_not(None), MarketDispute.state.in_(OPEN_DISPUTE_STATES)),
    ),
    (
        "listings",
        AdminPermission.MARKET_MODERATE,
        MarketListing.updated_at,
        (MarketListing.status == ListingStatus.PENDING_REVIEW,),
    ),
    (
        "reviews",
        AdminPermission.MARKET_MODERATE,
        MarketReview.reported_at,
        (MarketReview.reported_at.is_not(None), MarketReview.moderated_at.is_(None)),
    ),
    (
        "today_cards",
        AdminPermission.MARKET_MODERATE,
        MarketTodayCard.created_at,
        today_waiting(),
    ),
    (
        "intros",
        AdminPermission.MARKET_MODERATE,
        CreatorIntroVideo.uploaded_at,
        intro_waiting(),
    ),
    (
        "briefs",
        AdminPermission.MARKET_MODERATE,
        HireCampaign.updated_at,
        (HireCampaign.state == HireCampaignState.PENDING_REVIEW,),
    ),
    (
        "commissions",
        AdminPermission.MARKET_MODERATE,
        MarketCommission.created_at,
        (MarketCommission.integrity_hold.is_(True),),
    ),
    (
        "view_flags",
        AdminPermission.MARKET_MODERATE,
        MetricFlag.raised_at,
        (MetricFlag.state == str(FlagState.OPEN),),
    ),
    (
        "promotion_review",
        AdminPermission.BILLING_READ,
        PromotionRedemption.created_at,
        (PromotionRedemption.state == str(RedemptionState.HELD),),
    ),
    (
        "couriers",
        AdminPermission.TENANT_READ,
        CourierAccount.updated_at,
        (CourierAccount.status == str(CourierAccountStatus.NEEDS_RECONNECT),),
    ),
    (
        "jobs",
        AdminPermission.OPS_READ,
        OutboxEvent.created_at,
        (OutboxEvent.status == str(OutboxStatus.DEAD),),
    ),
    (
        "webhooks",
        AdminPermission.OPS_READ,
        BillingWebhookEvent.received_at,
        (BillingWebhookEvent.state == str(WebhookProcessingState.FAILED),),
    ),
)


def _numbers(now: datetime) -> dict[str, Any]:
    real = (Tenant.deleted_at.is_(None), Tenant.is_test.is_(False))
    shop = (*real, Tenant.kind == str(TenantKind.SELLER))
    week = now - timedelta(days=7)

    def tenants(*where: Any) -> Any:
        return sa.select(sa.func.count()).select_from(Tenant).where(*where)

    def orders(what: Any, *where: Any) -> Any:
        return (
            sa.select(what)
            .select_from(Order)
            .join(Tenant, Tenant.id == Order.tenant_id)
            .where(*shop, Order.deleted_at.is_(None), Order.created_at >= week, *where)
        )

    return {
        "shops": tenants(*shop, Tenant.status == str(TenantStatus.ACTIVE)),
        "shops_new_7d": tenants(*shop, Tenant.created_at >= week),
        "shops_blocked": tenants(*real, Tenant.status == str(TenantStatus.SUSPENDED)),
        "creators": tenants(
            *real,
            Tenant.kind == str(TenantKind.CREATOR),
            Tenant.network_status == str(NetworkStatus.APPROVED),
        ),
        "orders_7d": orders(sa.func.count()),
        "shops_ordering_7d": orders(sa.func.count(sa.distinct(Order.tenant_id))),
        "plans": (
            sa.select(sa.func.count(sa.distinct(Subscription.tenant_id)))
            .select_from(Subscription)
            .join(Tenant, Tenant.id == Subscription.tenant_id)
            .where(
                *shop,
                Subscription.plan_code != "free",
                Subscription.status.in_([str(s) for s in SubscriptionStatus if s.grants_access]),
                sa.or_(
                    Subscription.current_period_end.is_(None),
                    Subscription.current_period_end > now,
                    Subscription.grace_until > now,
                ),
            )
        ),
    }


async def home(db: AsyncSession, admin: AdminPrincipal) -> dict[str, Any]:
    """Counts of the queues this person may work, and the main numbers (``OPS_READ``)."""
    now = utc_now()
    #: A payment nobody answered, and that does not settle by itself.
    held = (
        "held_payments",
        AdminPermission.MARKET_MODERATE,
        MarketStatement.marked_at,
        (held_clause(now),),
    )
    queues = [
        (key, since, where) for key, needs, since, where in (*_QUEUES, held) if admin.can(needs)
    ]
    columns: list[Any] = []
    for key, since, where in queues:
        columns.append(sa.select(sa.func.count()).where(*where).scalar_subquery().label(key))
        columns.append(sa.select(sa.func.min(since)).where(*where).scalar_subquery())
    numbers = _numbers(now) if admin.can(AdminPermission.OPS_READ) else {}
    columns.extend(statement.scalar_subquery().label(key) for key, statement in numbers.items())
    if not columns:
        return {"waiting": [], "numbers": {}, "at": now}
    row = (await db.execute(sa.select(*columns))).one()
    waiting = [
        {"key": key, "count": int(row[2 * at] or 0), "oldest_at": row[2 * at + 1]}
        for at, (key, _, _) in enumerate(queues)
    ]
    start = 2 * len(queues)
    return {
        "waiting": waiting,
        "numbers": {key: int(row[start + at] or 0) for at, key in enumerate(numbers)},
        "at": now,
    }
