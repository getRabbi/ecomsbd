"""The numbers behind a promotion: what it may cost, when it pays back, and what it did.

:func:`economics`, :func:`wilson` and :func:`lift` are pure. ``C`` is the most one use costs,
``τ`` the net take per taka of deal value (``app.pricing.impact.tau``) and ``X = C / τ`` the
extra deal value one redeemer must bring before the use has paid for itself.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timedelta
from statistics import median
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import ensure_utc
from app.db.tenancy import allow_cross_tenant
from app.fees.quote import discount_of, fee_of, vat_part
from app.fees.settled import SettledDeal, settled_events
from app.pricing.impact import tau
from app.pricing.schema import PriceBody
from app.pricing.service import active
from app.promotions.engine import CREDIT, to_bps
from app.promotions.models import (
    OPEN_STATES,
    Promotion,
    PromotionRedemption,
    PromotionType,
    RedemptionState,
)
from app.promotions.schema import CreditGrant, PackPercentOff, PlanTrial, PromotionBody

__all__ = ["credit_cost", "economics", "lift", "simulate", "stats", "wilson"]

WINDOW_DAYS = 90
#: Fewer settled deals than this: the typical deal is not known yet, so C is the cap.
MIN_DEALS = 30
#: Fewer shops than this in either group: chance alone can explain the difference.
MIN_ARM = 100
BEFORE_DAYS = 28
_Z95 = 1.959963984540054


def credit_cost(prices: PriceBody, benefit: CreditGrant) -> int:
    cost = prices.cost_basis
    return benefit.sms * cost.sms_paisa + benefit.calls * cost.call_paisa


def economics(
    body: PromotionBody, prices: PriceBody, *, median_paisa: int | None, deals: int
) -> dict[str, Any]:
    """Cost per use, break-even and worst case of a promotion that is being written."""
    benefit = body.benefit
    take = tau(prices)
    estimate = False
    if isinstance(benefit, PlanTrial):
        # The plan's price for the trial days, not charged: what one trial gives away.
        terms = prices.plan_terms(benefit.plan)
        cost = terms.price_monthly_paisa * terms.trial_days // 30
    elif isinstance(benefit, CreditGrant):
        cost = credit_cost(prices, benefit)
    elif isinstance(benefit, PackPercentOff):
        dearest = max((pack.price_paisa for pack in prices.packs), default=0)
        cost = min(benefit.cap_paisa, fee_of(dearest, benefit.percent * 100))
    elif body.type is PromotionType.FEE_HOLIDAY:
        cost = body.conditions.shop_cap_paisa or benefit.cap_paisa
    elif body.type is PromotionType.REFERRAL:
        cost = 2 * benefit.cap_paisa  # both shops
    else:
        estimate = median_paisa is None or deals < MIN_DEALS
        rate = to_bps(benefit.model_dump(), prices.seller_fee_bps)
        cost = (
            benefit.cap_paisa
            if estimate or median_paisa is None or rate is None
            else discount_of(median_paisa, prices.seller_fee_bps, rate, benefit.cap_paisa)
        )
    return {
        "cost_per_use_paisa": cost,
        "break_even_paisa": math.ceil(cost / take) if take > 0 else None,
        "worst_case_paisa": min(body.budget_paisa, body.max_redemptions * cost),
        "tau": round(take, 6),
        "median_deal_paisa": median_paisa,
        "settled_deals": deals,
        #: True: "estimate - no deals yet" (decision D7).
        "estimate": estimate,
    }


async def simulate(db: AsyncSession, body: PromotionBody, now: datetime) -> dict[str, Any]:
    sizes = [
        deal.paisa
        for deal in await settled_events(db, now - timedelta(days=WINDOW_DAYS), now)
        if deal.count and deal.paisa > 0
    ]
    return economics(
        body,
        (await active(db)).body,
        median_paisa=int(median(sizes)) if sizes else None,
        deals=len(sizes),
    )


def wilson(successes: int, n: int, z: float = _Z95) -> tuple[float, float]:
    """The 95 % Wilson score interval of a share."""
    if n == 0:
        return 0.0, 1.0
    share = successes / n
    middle = share + z * z / (2 * n)
    spread = z * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n))
    whole = 1 + z * z / n
    return (middle - spread) / whole, (middle + spread) / whole


def lift(treated: tuple[int, int], holdout: tuple[int, int]) -> dict[str, Any]:
    """Activation with the offer minus without it, each ``(activated, shops)``. The interval
    is Newcombe's, made of the two Wilson intervals."""
    (a1, n1), (a2, n2) = treated, holdout
    out: dict[str, Any] = {"treated_shops": n1, "holdout_shops": n2, "enough_data": False}
    if min(n1, n2) < MIN_ARM:
        return out
    p1, p2 = a1 / n1, a2 / n2
    (low1, high1), (low2, high2) = wilson(a1, n1), wilson(a2, n2)
    return {
        **out,
        "enough_data": True,
        "treated_rate": round(p1, 4),
        "holdout_rate": round(p2, 4),
        "lift": round(p1 - p2, 4),
        "low": round(p1 - p2 - math.hypot(p1 - low1, high2 - p2), 4),
        "high": round(p1 - p2 + math.hypot(high1 - p1, p2 - low2), 4),
    }


def _net(deal: SettledDeal, prices: PriceBody) -> int:
    """What is left of a fee after VAT and collecting it (money that came back is negative)."""
    fee = abs(deal.fee_paisa)
    net = fee - vat_part(fee, prices.vat_bps) - fee_of(fee, prices.cost_basis.collection_bps)
    return net if deal.fee_paisa >= 0 else -net


async def stats(db: AsyncSession, promotion: Promotion, now: datetime) -> dict[str, Any]:
    """What the promotion did so far. Redeemers are followed for 90 days from their first use."""
    prices = (await active(db)).body
    with allow_cross_tenant("promotion stats: every use"):
        rows = list(
            (
                await db.scalars(
                    sa.select(PromotionRedemption)
                    .where(
                        PromotionRedemption.promotion_id == promotion.id,
                        PromotionRedemption.state.in_([*OPEN_STATES, RedemptionState.HOLDOUT]),
                    )
                    .order_by(PromotionRedemption.created_at)
                )
            ).all()
        )
    uses = [row for row in rows if row.state != RedemptionState.HOLDOUT]
    first: dict[uuid.UUID, datetime] = {}
    for row in rows:
        first.setdefault(row.tenant_id, ensure_utc(row.created_at))
    arms = {
        "treated": {row.tenant_id for row in uses},
        "holdout": {row.tenant_id for row in rows if row.state == RedemptionState.HOLDOUT},
    }
    # A commission contract settles as weekly statements, which carry no contract: those
    # count as deals after the offer.
    own = {(row.deal_type, row.deal_id) for row in rows}
    start = min(first.values(), default=now)
    later = [
        deal
        for deal in await settled_events(db, start, now, shops=first.keys())
        if (str(deal.type), deal.id) not in own
        and timedelta(0) <= deal.at - first[deal.tenant_id] < timedelta(days=WINDOW_DAYS)
    ]
    active_shops = {deal.tenant_id for deal in later if deal.count}

    waived = sum(row.consumed_paisa for row in uses if row.deal_type != CREDIT)
    credits = sum(row.consumed_paisa for row in uses if row.deal_type == CREDIT)
    cost = waived + credits
    by_day = [0] * WINDOW_DAYS
    for deal in later:
        if deal.tenant_id in arms["treated"]:
            by_day[(deal.at - first[deal.tenant_id]).days] += _net(deal, prices)
    curve, total = [], 0
    for day in by_day:
        total += day
        curve.append(total)
    redeemers = len(arms["treated"])
    activated = {name: len(active_shops & shops) for name, shops in arms.items()}
    return {
        "uses": len(uses),
        "redeemers": redeemers,
        "held": sum(row.state == RedemptionState.HELD for row in uses),
        "waived_paisa": waived,
        "credit_cost_paisa": credits,
        "cost_paisa": cost,
        "reserved_paisa": sum(row.reserved_paisa - row.consumed_paisa for row in uses),
        "return_90d_paisa": total,
        "roi_90d": round((total - cost) / cost, 4) if cost else None,
        "payback_day": (
            next((day for day, value in enumerate(curve) if value >= cost), None) if cost else None
        ),
        "activation_rate": round(activated["treated"] / redeemers, 4) if redeemers else None,
        "curve_paisa": curve,
        "lift": (
            lift((activated["treated"], redeemers), (activated["holdout"], len(arms["holdout"])))
            if promotion.holdout_bps
            else None
        ),
        "before_after": await _before_after(db, promotion, now) if promotion.advertised else None,
    }


async def _before_after(
    db: AsyncSession, promotion: Promotion, now: datetime
) -> dict[str, Any] | None:
    """An advertised offer has no comparison group: the 4 weeks before it against the first
    4 weeks with it. Not causal, and the console says so."""
    if promotion.activated_at is None:
        return None
    launch = ensure_utc(promotion.activated_at)
    span = timedelta(days=BEFORE_DAYS)
    deals = await settled_events(db, launch - span, min(now, launch + span))

    def side(wanted: list[SettledDeal]) -> dict[str, int]:
        return {
            "deals": sum(deal.count for deal in wanted),
            "deals_paisa": sum(deal.paisa for deal in wanted),
            "shops": len({deal.tenant_id for deal in wanted if deal.count}),
        }

    return {
        "days_after": min(BEFORE_DAYS, (now - launch).days),
        "before": side([deal for deal in deals if deal.at < launch]),
        "after": side([deal for deal in deals if deal.at >= launch]),
    }
