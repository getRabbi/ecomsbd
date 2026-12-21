"""The plans in the admin's preview (PLANS_PROMPT.md Part 1 §1.4).

Pure. For each plan of a book: what a seller pays and what ecomsbd keeps at a few monthly
deal values ``G``, where a plan starts to pay for the seller (the break-even against the
next cheaper plan) and, from the shops' real last 90 days, how many would pay less on
another plan than on the one they are on.

ecomsbd's net per shop and month:

*   the subscription without its VAT (web), and also without Google's share (Play);
*   minus what the plan's extra SMS and calls cost us, over Free's;
*   plus the fee on ``G`` without its VAT and without the cost of collecting it.

All in paisa, rounded per part the way :mod:`app.pricing.impact` rounds a fee.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from app.fees.quote import fee_of, vat_part
from app.pricing.impact import MONTHS, ShopUse
from app.pricing.schema import PlanTerms, PriceBody

__all__ = ["G_POINTS", "best_plan", "break_even", "plan_preview", "plan_tau", "seller_cost"]

#: ৳5,000 / ৳10,000 / ৳30,000 / ৳100,000 of creator deals a month.
G_POINTS = (500_000, 1_000_000, 3_000_000, 10_000_000)


def plan_tau(body: PriceBody, plan: PlanTerms) -> float:
    """ecomsbd's net per taka of deals on this plan: ``f·(1 − v/(1+v)) − f·c``."""
    fee = plan.seller_fee_bps / 10_000
    vat = body.vat_bps / 10_000
    return fee * (1 - vat / (1 + vat)) - fee * body.cost_basis.collection_bps / 10_000


def _fee_net(body: PriceBody, plan: PlanTerms, deals_paisa: int) -> int:
    fee = fee_of(deals_paisa, plan.seller_fee_bps)
    return fee - vat_part(fee, body.vat_bps) - fee_of(fee, body.cost_basis.collection_bps)


def _extra_cost(body: PriceBody, plan: PlanTerms) -> int:
    """What the plan's SMS and calls above Free's cost us a month, if all are used."""
    free = body.plan_terms("free")
    sms = max(0, plan.sms_segments - free.sms_segments) * body.cost_basis.sms_paisa
    calls = max(0, plan.auto_calls - free.auto_calls) * body.cost_basis.call_paisa
    return sms + calls


def _subscription_net(body: PriceBody, plan: PlanTerms, *, play: bool) -> int:
    price = plan.price_monthly_paisa
    net = price - vat_part(price, body.vat_bps)
    if play:
        net -= fee_of(net, body.cost_basis.play_fee_bps)
    return net


def seller_cost(plan: PlanTerms, deals_paisa: int) -> int:
    """A month on this plan for a seller with ``deals_paisa`` of deals: price + fee."""
    return plan.price_monthly_paisa + fee_of(deals_paisa, plan.seller_fee_bps)


def best_plan(plans: Sequence[PlanTerms], deals_paisa: int) -> PlanTerms:
    """The plan with the lowest month; on a tie the cheaper plan (never upsell)."""
    return min(plans, key=lambda plan: (seller_cost(plan, deals_paisa), plan.price_monthly_paisa))


def break_even(cheaper: PlanTerms, dearer: PlanTerms) -> int | None:
    """The monthly deal value (paisa, rounded up) from which ``dearer`` costs the seller
    less; ``None`` when its fee is not lower."""
    saved_bps = cheaper.seller_fee_bps - dearer.seller_fee_bps
    if saved_bps <= 0:
        return None
    extra = dearer.price_monthly_paisa - cheaper.price_monthly_paisa
    return -(-extra * 10_000 // saved_bps)


def plan_preview(
    body: PriceBody,
    shops: Sequence[ShopUse],
    current: Mapping[uuid.UUID, str] | None = None,
) -> dict[str, Any]:
    """Every plan of ``body`` side by side; ``current`` is each shop's plan code today."""
    plans = [plan for plan in body.all_plans() if plan.code == "free" or plan.on_sale]
    current = current or {}
    out: list[dict[str, Any]] = []
    for index, plan in enumerate(plans):
        web, play = (
            _subscription_net(body, plan, play=False),
            _subscription_net(body, plan, play=True),
        )
        extra = _extra_cost(body, plan)
        out.append(
            {
                "code": plan.code,
                "name_en": plan.name_en,
                "price_monthly_paisa": plan.price_monthly_paisa,
                "seller_fee_bps": plan.seller_fee_bps,
                "tau": round(plan_tau(body, plan), 6),
                "fixed_net_paisa": {"web": web - extra, "play": play - extra},
                "extra_benefit_cost_paisa": extra,
                "break_even_paisa": break_even(plans[index - 1], plan) if index else None,
                "at": [
                    {
                        "deals_paisa": g,
                        "seller_pays_paisa": seller_cost(plan, g),
                        "net_web_paisa": web - extra + _fee_net(body, plan, g),
                        "net_play_paisa": play - extra + _fee_net(body, plan, g),
                    }
                    for g in G_POINTS
                ],
                "shops_best": 0,
            }
        )
    by_code = {row["code"]: row for row in out}
    would_save = 0
    for use in shops:
        month = use.deals_paisa // MONTHS
        best = best_plan(plans, month)
        by_code[best.code]["shops_best"] += 1
        now_code = current.get(use.tenant_id, "free") if use.tenant_id else "free"
        now_plan = next((plan for plan in plans if plan.code == now_code), plans[0])
        if seller_cost(best, month) < seller_cost(now_plan, month):
            would_save += 1
    return {"g_points_paisa": list(G_POINTS), "plans": out, "shops_would_save": would_save}
