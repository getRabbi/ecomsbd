"""What a draft would have done to the last 90 days: the admin's preview before publishing.

:func:`impact` is pure. :func:`recent_use` reads what it needs (SELECTs only): settled
creator deals per shop from statements, sponsored releases and hire settlements; SMS
segments and calls from the usage counters. Test workspaces are left out.

The preview prices every deal at the draft's rates. In reality deals already made keep
theirs, so a real change arrives more slowly than the preview shows.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import business_date
from app.db.tenancy import allow_cross_tenant
from app.fees.quote import fee_of, vat_part
from app.pricing.schema import PackKind, PriceBody

__all__ = ["MONTHS", "WINDOW_DAYS", "ShopUse", "impact", "monthly_cost", "recent_use", "tau"]

WINDOW_DAYS = 90
MONTHS = 3
#: ৳1,000, the step of the ad bonus.
_STEP_PAISA = 100_000


@dataclass(frozen=True, slots=True)
class ShopUse:
    """One shop over the window."""

    deals_paisa: int = 0
    deals: int = 0
    sms: int = 0
    calls: int = 0


def tau(body: PriceBody) -> float:
    """Net take per taka of deal value: ``f·(1 − v/(1+v)) − f·c``."""
    fee = body.seller_fee_bps / 10_000
    vat = body.vat_bps / 10_000
    return fee * (1 - vat / (1 + vat)) - fee * body.cost_basis.collection_bps / 10_000


def _net(body: PriceBody, deals_paisa: int) -> int:
    fee = fee_of(deals_paisa, body.seller_fee_bps)
    return fee - vat_part(fee, body.vat_bps) - fee_of(fee, body.cost_basis.collection_bps)


def _allowance(body: PriceBody, kind: PackKind, deals_paisa: int) -> int:
    """A month's free units: the benefit plus the ad bonus on that month's deals."""
    steps = deals_paisa // _STEP_PAISA
    bonus = body.ad_bonus
    if kind is PackKind.SMS:
        return body.benefits.sms_segments + min(bonus.sms_cap, bonus.sms_per_1000 * steps)
    return body.benefits.auto_calls + min(bonus.calls_cap, bonus.calls_per_1000 * steps)


def _units(body: PriceBody, use: ShopUse) -> dict[PackKind, tuple[int, int]]:
    """``{kind: (free units, paid units)}`` of an average month (use rounded up)."""
    deals = use.deals_paisa // MONTHS
    out = {}
    for kind, used in ((PackKind.SMS, use.sms), (PackKind.CALLS, use.calls)):
        month = -(-used // MONTHS)
        free = min(month, _allowance(body, kind, deals)) if body.benefits.metered else month
        out[kind] = (free, month - free)
    return out


def monthly_cost(body: PriceBody, use: ShopUse) -> int:
    """An average month under ``body``: the fee, and units past the allowance at the
    best pack price."""
    cost = fee_of(use.deals_paisa // MONTHS, body.seller_fee_bps)
    for kind, (_free, paid) in _units(body, use).items():
        prices = [(p.price_paisa, p.units) for p in body.packs if p.kind is kind]
        if paid and prices:
            cost += min(-(-paid * price // units) for price, units in prices)
    return cost


def impact(old: PriceBody, new: PriceBody, shops: list[ShopUse]) -> dict[str, Any]:
    """Both books side by side over the window, and how many shops pay more or less."""
    deals_paisa = sum(use.deals_paisa for use in shops)

    def side(body: PriceBody) -> dict[str, Any]:
        benefit = 0
        for use in shops:
            units = _units(body, use)
            benefit += units[PackKind.SMS][0] * body.cost_basis.sms_paisa
            benefit += units[PackKind.CALLS][0] * body.cost_basis.call_paisa
        return {
            "tau": round(tau(body), 6),
            "net_revenue_paisa": _net(body, deals_paisa),
            "benefit_cost_paisa": benefit * MONTHS,
        }

    costs = [(monthly_cost(old, use), monthly_cost(new, use)) for use in shops]
    return {
        "window_days": WINDOW_DAYS,
        "settled_deals": sum(use.deals for use in shops),
        "deals_paisa": deals_paisa,
        "now": side(old),
        "draft": side(new),
        "shops_active": len(shops),
        "shops_affected": sum(before != after for before, after in costs),
        "shops_paying_more": sum(after > before for before, after in costs),
    }


async def recent_use(db: AsyncSession, now: datetime) -> list[ShopUse]:
    """Every shop with a settled deal, a message or a call in the window."""
    from app.entitlements.catalog import Entitlement
    from app.entitlements.usage import UsageCounter
    from app.hires.models import HireSettlement
    from app.market.sponsor_models import MarketSponsorship
    from app.market_ledger.models import MarketStatement, StatementState
    from app.tenants.models import test_tenant_ids
    from app.voice.models import ChargeState, VoiceCallCharge

    since = now - timedelta(days=WINDOW_DAYS)
    today = business_date(at=now)
    first = today.year * 12 + today.month - MONTHS  # months since year 0, of the oldest one
    first_month = f"{first // 12:04d}-{first % 12 + 1:02d}"
    count, total = sa.func.count(), sa.func.sum
    queries: dict[str, sa.Select[Any]] = {
        "statements": sa.select(
            MarketStatement.seller_tenant_id,
            total(
                MarketStatement.gross_paisa
                + MarketStatement.tds_paisa
                - MarketStatement.clawback_paisa
            ),
            count,
        )
        .where(
            MarketStatement.state == StatementState.SETTLED, MarketStatement.confirmed_at >= since
        )
        .group_by(MarketStatement.seller_tenant_id),
        "sponsored": sa.select(
            MarketSponsorship.seller_tenant_id, total(MarketSponsorship.released_paisa), count
        )
        .where(MarketSponsorship.released_paisa > 0, MarketSponsorship.ended_at >= since)
        .group_by(MarketSponsorship.seller_tenant_id),
        "hires": sa.select(
            HireSettlement.seller_tenant_id,
            total(
                HireSettlement.gross_paisa
                + HireSettlement.kill_fee_paisa
                - HireSettlement.holdback_refund_paisa
            ),
            count,
        )
        .where(HireSettlement.settled_at >= since)
        .group_by(HireSettlement.seller_tenant_id),
        "sms": sa.select(UsageCounter.tenant_id, total(UsageCounter.used), count)
        .where(
            UsageCounter.entitlement_key == str(Entitlement.SMS_SEGMENTS_MONTHLY),
            UsageCounter.period_key >= first_month,
            UsageCounter.used > 0,
        )
        .group_by(UsageCounter.tenant_id),
        "calls": sa.select(VoiceCallCharge.tenant_id, count, count)
        .where(
            VoiceCallCharge.state == ChargeState.CHARGED,
            VoiceCallCharge.day >= business_date(at=since).isoformat(),
        )
        .group_by(VoiceCallCharge.tenant_id),
    }
    found: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    with allow_cross_tenant("pricing preview: every shop's use"):
        tests = set((await db.scalars(test_tenant_ids())).all())
        for name, query in queries.items():
            for tenant_id, amount, rows in (await db.execute(query)).all():
                if name in ("sms", "calls"):
                    found[tenant_id][name] += int(amount)
                else:
                    found[tenant_id]["deals_paisa"] += max(0, int(amount or 0))
                    found[tenant_id]["deals"] += int(rows)
    return [ShopUse(**use) for tenant_id, use in found.items() if tenant_id not in tests]
