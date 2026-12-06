"""Integrity rules (V5 spec §3.10, Appendix A.6-A.7). Deterministic; ML never decides.

* ``SELF_PURCHASE``: the order's customer phone has the same keyed HMAC as a
  member of the creator workspace → the commission is VOID.
* ``CUSTOMER_BURST``: more than 3 attributed orders from one customer to one
  creator in 7 days → integrity hold + review.
* ``RETURN_ANOMALY``: n ≥ 10 of the creator's parcels on this seller and
  P(θ > b + 0.15) ≥ 0.95 with θ ~ Beta(1 + f, 1 + n − f) and b the seller's
  baseline failure rate (posterior mean over ≥ 50 parcels) → integrity hold on
  new EARNED commissions. 4,000 ``betavariate`` draws from a ``random.Random``
  seeded by the inputs: the same numbers always give the same answer.
* ``CLICK_FLOOD`` is decided per click (``app.market.links``); its share feeds
  the review score.

The review score (A.7) orders the support queue only; it changes no state.
"""

from __future__ import annotations

import math
import random
import uuid
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.tenancy import allow_cross_tenant

__all__ = [
    "BURST_LIMIT",
    "BURST_WINDOW",
    "CUSTOMER_BURST",
    "RETURN_ANOMALY",
    "SELF_PURCHASE",
    "beta_exceed_probability",
    "customer_burst",
    "is_return_anomaly",
    "review_score",
    "self_purchase",
]

SELF_PURCHASE = "SELF_PURCHASE"
CUSTOMER_BURST = "CUSTOMER_BURST"
RETURN_ANOMALY = "RETURN_ANOMALY"
BURST_LIMIT = 3
BURST_WINDOW = timedelta(days=7)
ANOMALY_MIN_PARCELS = 10
BASELINE_MIN_PARCELS = 50
ANOMALY_MARGIN = 0.15
ANOMALY_CONFIDENCE = 0.95
DRAWS = 4000


def beta_exceed_probability(
    failures: int, parcels: int, threshold: float, *, draws: int = DRAWS
) -> float:
    """P(θ > threshold) for θ ~ Beta(1 + f, 1 + n − f), by seeded Monte Carlo."""
    failures = max(0, min(failures, parcels))
    seed = parcels * 1_000_003 + failures * 10_007 + round(threshold * 1_000_000)
    rng = random.Random(seed)  # noqa: S311 - a seeded, reproducible Monte Carlo, not a secret
    alpha, beta = 1 + failures, 1 + parcels - failures
    hits = sum(1 for _ in range(draws) if rng.betavariate(alpha, beta) > threshold)
    return hits / draws


def is_return_anomaly(failures: int, parcels: int, baseline: float) -> bool:
    if parcels < ANOMALY_MIN_PARCELS:
        return False
    return (
        beta_exceed_probability(failures, parcels, baseline + ANOMALY_MARGIN) >= ANOMALY_CONFIDENCE
    )


def review_score(
    *,
    burst: bool,
    return_anomaly: bool,
    orders_24h: int,
    new_creator: bool,
    bot_click_share: float,
) -> float:
    """Appendix A.7: a logistic score in (0, 1) that orders the review queue."""
    z = (
        -3.0
        + 1.2 * float(burst)
        + 1.5 * float(return_anomaly)
        + 0.8 * math.log1p(max(0, orders_24h))
        + 1.0 * float(new_creator)
        + 0.7 * float(bot_click_share > 0.3)
    )
    return 1.0 / (1.0 + math.exp(-z))


# ----------------------------------------------------------------- queries ---


async def self_purchase(
    db: AsyncSession, *, customer_id: uuid.UUID | None, creator_tenant_id: uuid.UUID
) -> bool:
    """Same keyed phone HMAC as an active member of the creator workspace."""
    if customer_id is None:
        return False
    from app.customers.models import Customer
    from app.tenants.models import TenantUser
    from app.users.models import User

    with allow_cross_tenant("market integrity: does the buyer belong to the creator workspace"):
        phone_hmac = await db.scalar(
            sa.select(Customer.phone_search_hmac).where(Customer.id == customer_id)
        )
        if not phone_hmac:
            return False
        member = await db.scalar(
            sa.select(User.id)
            .join(TenantUser, TenantUser.user_id == User.id)
            .where(
                TenantUser.tenant_id == creator_tenant_id,
                TenantUser.is_active.is_(True),
                User.phone_search_hmac == phone_hmac,
            )
            .limit(1)
        )
    return member is not None


async def customer_burst(
    db: AsyncSession,
    *,
    customer_id: uuid.UUID | None,
    creator_tenant_id: uuid.UUID,
    now: datetime,
) -> bool:
    """More than 3 attributed orders from one customer to one creator in 7 days."""
    if customer_id is None:
        return False
    from app.attribution.models import AttributionStatus, MarketOrderAttribution
    from app.orders.models import Order

    with allow_cross_tenant("market integrity: one customer's orders to one creator"):
        count = int(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketOrderAttribution)
                .join(Order, Order.id == MarketOrderAttribution.order_id)
                .where(
                    MarketOrderAttribution.creator_tenant_id == creator_tenant_id,
                    MarketOrderAttribution.status == AttributionStatus.ACTIVE,
                    MarketOrderAttribution.created_at >= now - BURST_WINDOW,
                    Order.customer_id == customer_id,
                )
            )
            or 0
        )
    return count > BURST_LIMIT


_FAILED = ("CANCELLED", "RETURNED", "LOST", "DAMAGED", "FAILED", "RETURN_REQUESTED", "RETURNING")
_TERMINAL = ("DELIVERED", "PARTIAL_DELIVERED", *_FAILED)


async def return_anomaly(
    db: AsyncSession, *, seller_tenant_id: uuid.UUID, creator_tenant_id: uuid.UUID
) -> bool:
    """§3.10 ``RETURN_ANOMALY`` for one creator on one seller (A.6)."""
    from app.attribution.models import MarketOrderAttribution
    from app.consignments.models import Consignment

    with allow_cross_tenant("market integrity: a seller's parcel outcomes"):
        creator_rows = (
            (
                await db.execute(
                    sa.select(Consignment.status)
                    .join(
                        MarketOrderAttribution,
                        MarketOrderAttribution.order_id == Consignment.order_id,
                    )
                    .where(
                        MarketOrderAttribution.seller_tenant_id == seller_tenant_id,
                        MarketOrderAttribution.creator_tenant_id == creator_tenant_id,
                        Consignment.status.in_(_TERMINAL),
                    )
                )
            )
            .scalars()
            .all()
        )
        n = len(creator_rows)
        if n < ANOMALY_MIN_PARCELS:
            return False
        f = sum(1 for status in creator_rows if status in _FAILED)
        totals = (
            await db.execute(
                sa.select(
                    sa.func.count(),
                    sa.func.sum(sa.case((Consignment.status.in_(_FAILED), 1), else_=0)),
                ).where(
                    Consignment.tenant_id == seller_tenant_id,
                    Consignment.status.in_(_TERMINAL),
                )
            )
        ).one()
    seller_n, seller_f = int(totals[0] or 0), int(totals[1] or 0)
    if seller_n < BASELINE_MIN_PARCELS:
        return False
    baseline = (1 + seller_f) / (2 + seller_n)
    return is_return_anomaly(f, n, baseline)


async def market_integrity_scan(ctx: dict[str, object] | None = None) -> dict[str, int]:
    """Hourly (spec §8): review scores for held commissions and RETURN_ANOMALY on
    recently EARNED ones. Bounded batches; the score orders the queue only."""
    from app.attribution.models import MarketOrderAttribution
    from app.commissions.models import CommissionState, MarketCommission
    from app.core.clock import utc_now
    from app.db.session import system_session
    from app.market.deal_models import MarketLinkClick, MarketTrackingLink

    now = utc_now()
    scored = flagged = 0
    async with system_session("market: integrity scan") as db:
        recent = (
            await db.scalars(
                sa.select(MarketCommission)
                .where(
                    MarketCommission.state == CommissionState.EARNED,
                    MarketCommission.integrity_hold.is_(False),
                    MarketCommission.earned_at >= now - timedelta(hours=2),
                )
                .limit(500)
            )
        ).all()
        pairs: dict[tuple[uuid.UUID, uuid.UUID], bool] = {}
        for commission in recent:
            pair = (commission.seller_tenant_id, commission.creator_tenant_id)
            if pair not in pairs:
                pairs[pair] = await return_anomaly(
                    db, seller_tenant_id=pair[0], creator_tenant_id=pair[1]
                )
            if pairs[pair]:
                commission.integrity_hold = True
                commission.integrity_reason = RETURN_ANOMALY
                flagged += 1
        held = (
            await db.scalars(
                sa.select(MarketCommission)
                .where(
                    MarketCommission.integrity_hold.is_(True),
                    MarketCommission.state.in_(
                        (CommissionState.TRACKED, CommissionState.PENDING, CommissionState.EARNED)
                    ),
                )
                .limit(1000)
            )
        ).all()
        for commission in held:
            orders_24h = int(
                await db.scalar(
                    sa.select(sa.func.count())
                    .select_from(MarketOrderAttribution)
                    .where(
                        MarketOrderAttribution.creator_tenant_id == commission.creator_tenant_id,
                        MarketOrderAttribution.created_at >= now - timedelta(hours=24),
                    )
                )
                or 0
            )
            earlier = await db.scalar(
                sa.select(MarketCommission.id)
                .where(
                    MarketCommission.creator_tenant_id == commission.creator_tenant_id,
                    MarketCommission.earned_at < now - timedelta(days=30),
                )
                .limit(1)
            )
            clicks = (
                await db.execute(
                    sa.select(
                        sa.func.count(MarketLinkClick.id),
                        sa.func.sum(sa.case((MarketLinkClick.is_bot.is_(True), 1), else_=0)),
                    )
                    .join(MarketTrackingLink, MarketTrackingLink.id == MarketLinkClick.link_id)
                    .where(
                        MarketTrackingLink.contract_id == commission.contract_id,
                        MarketLinkClick.clicked_at >= now - timedelta(days=7),
                    )
                )
            ).one()
            total, bots = int(clicks[0] or 0), int(clicks[1] or 0)
            score = review_score(
                burst=commission.integrity_reason == CUSTOMER_BURST,
                return_anomaly=commission.integrity_reason == RETURN_ANOMALY,
                orders_24h=orders_24h,
                new_creator=earlier is None,
                bot_click_share=bots / total if total else 0.0,
            )
            commission.review_score_bp = round(score * 10_000)
            scored += 1
    return {"scored": scored, "flagged": flagged}
