"""Commission advisor (WP-M1.3, spec Appendix A.1-A.2).

Pure math first (:func:`advise`), then :func:`commission_advice` gathers the
inputs for one listing from the seller's own data: price and cost from the
product, the delivery charge from the shop's delivery rules, and the delivered
rate from the shop's finished parcels. Where the shop has too little history
the BD default is used and the answer says so (``estimated`` names the
inputs that are estimates). The seller sees their own cost here; it never
leaves the seller tenant.

* Seller margin per delivered order at commission share ``c``:
  ``Md = (P - cost) - c*P*(1 + phi) - k - s``.
* Break-even delivery rate ``d* = r / (Md + r)``.
* Suggested rate ``c* = eps*M / ((1 + eps)(1 + phi))`` with
  ``M = (P - cost - k - s) / P``, for ``eps`` = 0.4 / 0.6 / 1.0 (low /
  suggested / high), clamped to ``MARKET_MIN/MAX_COMMISSION_BPS``.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.consignments.models import Consignment, ConsignmentStatus
from app.core.config import Settings
from app.delivery_rules.models import ShopDeliveryRules
from app.entitlements.catalog import PlanCode
from app.entitlements.service import EntitlementService

__all__ = [
    "DEFAULT_DELIVERY_CHARGE_PAISA",
    "DEFAULT_DELIVERY_RATE",
    "ELASTICITIES",
    "Advice",
    "AdviceInputs",
    "advise",
    "commission_advice",
    "fee_bps_for_plan",
]

#: Low / suggested / high price-response elasticity (Appendix A.2 prior 0.6).
ELASTICITIES = (0.4, 0.6, 1.0)
#: BD defaults when the shop has no usable history (labelled estimates).
DEFAULT_DELIVERY_RATE = 0.70
DEFAULT_DELIVERY_CHARGE_PAISA = 9_000
#: A return costs the outbound charge plus about ৳20 of return handling.
RETURN_EXTRA_PAISA = 2_000
#: Couriers charge about 1% to collect COD.
COD_FEE_BPS = 100
#: Finished parcels the shop needs before its own delivered rate is used.
MIN_HISTORY = 20


@dataclass(frozen=True, slots=True)
class AdviceInputs:
    price_paisa: int
    cost_paisa: int
    delivery_charge_paisa: int
    cod_fee_paisa: int
    return_loss_paisa: int
    delivery_rate: float
    fee_share: float
    estimated: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Advice:
    suggested_low_bps: int
    suggested_bps: int
    suggested_high_bps: int
    profit_per_delivered_paisa: int
    break_even_delivery_rate: float | None
    expected_profit_per_shipped_paisa: int
    explain: list[dict[str, Any]] = field(default_factory=list)
    inputs: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def margin_per_delivered(inputs: AdviceInputs, rate_bps: int) -> int:
    """``Md``, in paisa, at commission ``rate_bps`` (A.1)."""
    commission = inputs.price_paisa * rate_bps // 10_000
    platform_fee = round(commission * inputs.fee_share)
    return (
        inputs.price_paisa
        - inputs.cost_paisa
        - commission
        - platform_fee
        - inputs.delivery_charge_paisa
        - inputs.cod_fee_paisa
    )


def break_even(inputs: AdviceInputs, rate_bps: int) -> float | None:
    """``d* = r / (Md + r)``; ``None`` when no delivery rate breaks even."""
    md = margin_per_delivered(inputs, rate_bps)
    if md <= 0:
        return None
    return inputs.return_loss_paisa / (md + inputs.return_loss_paisa)


def advise(inputs: AdviceInputs, *, min_bps: int, max_bps: int) -> Advice:
    price = inputs.price_paisa
    margin_share = (
        (price - inputs.cost_paisa - inputs.delivery_charge_paisa - inputs.cod_fee_paisa) / price
        if price > 0
        else 0.0
    )
    rates: list[int] = []
    for eps in ELASTICITIES:
        c = eps * margin_share / ((1 + eps) * (1 + inputs.fee_share)) if margin_share > 0 else 0.0
        rates.append(min(max_bps, max(min_bps, round(c * 10_000))))
    low, suggested, high = rates
    md = margin_per_delivered(inputs, suggested)
    d = inputs.delivery_rate
    expected = round(d * md - (1 - d) * inputs.return_loss_paisa)
    explain: list[dict[str, Any]] = [
        {"key": "margin_share", "value": round(margin_share, 4)},
        {"key": "fee_share", "value": inputs.fee_share},
        {"key": "delivery_rate", "value": d, "estimated": "delivery_rate" in inputs.estimated},
    ]
    if margin_share <= 0:
        explain.append({"key": "no_margin"})
    return Advice(
        suggested_low_bps=low,
        suggested_bps=suggested,
        suggested_high_bps=high,
        profit_per_delivered_paisa=md,
        break_even_delivery_rate=(
            round(value, 4) if (value := break_even(inputs, suggested)) is not None else None
        ),
        expected_profit_per_shipped_paisa=expected,
        explain=explain,
        inputs=asdict(inputs),
    )


def fee_bps_for_plan(settings: Settings, plan: PlanCode | str) -> int:
    """The marketplace fee on a commission, by the seller's plan (§3.8)."""
    from app.core.clock import business_date

    promo_until = settings.market_promo_fee_until
    if promo_until is not None and business_date(None) <= promo_until:
        return settings.market_promo_fee_bps
    code = str(plan)
    if code == PlanCode.STARTER:
        return settings.market_fee_bps_starter
    if code == PlanCode.PRO:
        return settings.market_fee_bps_pro
    return settings.market_fee_bps_free


async def _delivery_rate(db: AsyncSession, tenant_id: uuid.UUID) -> float | None:
    finished = [s for s in ConsignmentStatus if s.is_terminal]
    delivered = [s for s in finished if s.produces_collectible]
    rows = (
        await db.execute(
            sa.select(
                sa.func.count(),
                sa.func.count().filter(Consignment.status.in_([str(s) for s in delivered])),
            ).where(
                Consignment.tenant_id == tenant_id,
                Consignment.status.in_([str(s) for s in finished]),
            )
        )
    ).one()
    total, ok = int(rows[0] or 0), int(rows[1] or 0)
    if total < MIN_HISTORY:
        return None
    return ok / total


async def commission_advice(
    db: AsyncSession,
    settings: Settings,
    *,
    tenant_id: uuid.UUID,
    price_paisa: int,
    cost_paisa: int,
) -> Advice:
    estimated: list[str] = []
    rules = await db.scalar(
        sa.select(ShopDeliveryRules).where(ShopDeliveryRules.tenant_id == tenant_id)
    )
    charges = [
        c
        for c in (
            (rules.inside_dhaka_charge_paisa if rules else 0),
            (rules.outside_dhaka_charge_paisa if rules else 0),
        )
        if c > 0
    ]
    if charges:
        delivery = round(sum(charges) / len(charges))
    else:
        delivery = DEFAULT_DELIVERY_CHARGE_PAISA
        estimated.append("delivery_charge")
    rate = await _delivery_rate(db, tenant_id)
    if rate is None:
        rate = DEFAULT_DELIVERY_RATE
        estimated.append("delivery_rate")
    if cost_paisa <= 0:
        estimated.append("cost")
    plan = (await EntitlementService(db, settings=settings).plan_for(tenant_id)).code
    inputs = AdviceInputs(
        price_paisa=price_paisa,
        cost_paisa=max(0, cost_paisa),
        delivery_charge_paisa=delivery,
        cod_fee_paisa=price_paisa * COD_FEE_BPS // 10_000,
        return_loss_paisa=delivery + RETURN_EXTRA_PAISA,
        delivery_rate=round(rate, 4),
        fee_share=fee_bps_for_plan(settings, plan) / 10_000,
        estimated=tuple(estimated),
    )
    return advise(
        inputs,
        min_bps=settings.market_min_commission_bps,
        max_bps=settings.market_max_commission_bps,
    )
