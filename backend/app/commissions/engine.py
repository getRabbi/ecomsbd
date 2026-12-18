"""``compute()``: the commission on one parcel (V5 spec §3.5, decision M5).

A pure function of (terms snapshot, order snapshot, delivered units, the
creator's delivered count this month, whether the customer is new, the fee
and TDS rates). No I/O, no clock, integers only. Every amount a commission
ever carries comes from here (invariant 2).

1. Eligible lines by ``scope``: the listing's product (and variants, when the
   listing names some) or the whole order.
2. The order discount is allocated over **all** lines by line value with the
   largest-remainder method, so the shares sum exactly; a line's own discount
   is added to its share.
3. ``base_line = unit_price × qty_delivered − floor(allocation × qty_delivered / qty)``;
   delivery and COD fees are never in the base.
4. Rate: the highest tier whose ``min_delivered_in_month`` ≤ the count before
   this parcel, else ``rate_bps``. Tiers are never retroactive.
5. PERCENT: ``floor(base × rate / 10000)``; FIXED: ``fixed × eligible delivered units``.
6. ``+ new_customer_bonus_paisa`` for a customer with no earlier delivered order.
7. ``cap_paisa_per_order`` caps commission + bonus (the bonus gives way first).
8. ``fee = round half up(total × fee_bps / 10000)``, ``tds = floor(total × tds_bps / 10000)``.
9. ``net_to_creator = total − tds``; ``seller_cost = total + fee``.

No eligible base (for either basis) gives a zero quote
with ``void_reason = NO_ELIGIBLE_ITEMS``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.fees.quote import fee_of
from app.market.terms import TermsV1

__all__ = [
    "NO_ELIGIBLE_ITEMS",
    "CommissionQuote",
    "Line",
    "ListingScope",
    "allocate",
    "compute",
]

NO_ELIGIBLE_ITEMS = "NO_ELIGIBLE_ITEMS"


@dataclass(frozen=True, slots=True)
class Line:
    """One order line as it was ordered."""

    key: str
    product_id: str | None
    variant_id: str | None
    unit_price_paisa: int
    quantity: int
    #: The line's own discount (on top of its share of the order discount).
    discount_paisa: int = 0

    @property
    def value_paisa(self) -> int:
        return max(0, self.unit_price_paisa * self.quantity)


@dataclass(frozen=True, slots=True)
class ListingScope:
    product_id: str
    #: Empty = every variant of the product.
    variant_ids: tuple[str, ...] = ()

    def covers(self, line: Line) -> bool:
        if line.product_id != self.product_id:
            return False
        return not self.variant_ids or line.variant_id in self.variant_ids


@dataclass(frozen=True, slots=True)
class CommissionQuote:
    base_paisa: int
    rate_bps: int
    commission_paisa: int
    bonus_paisa: int
    fee_bps: int
    fee_paisa: int
    tds_paisa: int
    net_to_creator_paisa: int
    seller_cost_paisa: int
    delivered_units: int
    void_reason: str | None = None
    explain: list[dict[str, Any]] = field(default_factory=list)

    @property
    def total_paisa(self) -> int:
        return self.commission_paisa + self.bonus_paisa

    def as_dict(self) -> dict[str, Any]:
        return {
            "base_paisa": self.base_paisa,
            "rate_bps": self.rate_bps,
            "commission_paisa": self.commission_paisa,
            "bonus_paisa": self.bonus_paisa,
            "fee_bps": self.fee_bps,
            "fee_paisa": self.fee_paisa,
            "tds_paisa": self.tds_paisa,
            "net_to_creator_paisa": self.net_to_creator_paisa,
            "seller_cost_paisa": self.seller_cost_paisa,
            "delivered_units": self.delivered_units,
            "void_reason": self.void_reason,
            "explain": list(self.explain),
        }


def allocate(total: int, weights: Sequence[int]) -> list[int]:
    """Split ``total`` over ``weights`` proportionally; the shares sum exactly.

    Largest-remainder method: everyone gets the floor of their exact share,
    then the leftover paisa go one by one to the largest remainders (ties to
    the earlier line). ``total`` above the weights' sum is capped at it, so no
    line is ever allocated more than its own value.
    """
    clean = [max(0, int(w)) for w in weights]
    whole = sum(clean)
    if whole <= 0 or total <= 0:
        return [0] * len(clean)
    total = min(int(total), whole)
    shares = [total * w // whole for w in clean]
    remainders = [(total * w % whole, -index) for index, w in enumerate(clean)]
    leftover = total - sum(shares)
    for _, negative_index in sorted(remainders, reverse=True)[:leftover]:
        shares[-negative_index] += 1
    return shares


def _rate(terms: TermsV1, delivered_in_month_before: int) -> int:
    rate = terms.rate_bps or 0
    for tier in terms.tiers:
        if tier.min_delivered_in_month <= delivered_in_month_before:
            rate = tier.rate_bps
    return rate


def compute(
    terms: TermsV1,
    lines: Sequence[Line],
    delivered: Mapping[str, int],
    *,
    scope: ListingScope,
    order_discount_paisa: int = 0,
    delivered_in_month_before: int = 0,
    is_new_customer: bool = False,
    fee_bps: int = 0,
    tds_bps: int = 0,
) -> CommissionQuote:
    """The commission for the delivered units of one parcel (§3.5)."""
    explain: list[dict[str, Any]] = []
    shares = allocate(order_discount_paisa, [line.value_paisa for line in lines])
    base = 0
    units = 0
    for line, share in zip(lines, shares, strict=True):
        eligible = terms.scope == "WHOLE_ORDER" or scope.covers(line)
        qty = max(0, line.quantity)
        qd = min(max(0, int(delivered.get(line.key, 0))), qty)
        if not eligible or qd == 0 or qty == 0:
            continue
        allocation = min(line.value_paisa, share + max(0, line.discount_paisa))
        base_line = line.unit_price_paisa * qd - (allocation * qd // qty)
        base += max(0, base_line)
        units += qd
        explain.append(
            {"step": "line", "line": line.key, "delivered": qd, "of": qty, "base_paisa": base_line}
        )
    if base <= 0:
        return CommissionQuote(
            base_paisa=0,
            rate_bps=0,
            commission_paisa=0,
            bonus_paisa=0,
            fee_bps=fee_bps,
            fee_paisa=0,
            tds_paisa=0,
            net_to_creator_paisa=0,
            seller_cost_paisa=0,
            delivered_units=units,
            void_reason=NO_ELIGIBLE_ITEMS,
            explain=[*explain, {"step": "void", "reason": NO_ELIGIBLE_ITEMS}],
        )
    if terms.basis == "FIXED":
        rate = 0
        commission = (terms.fixed_paisa_per_unit or 0) * units
        explain.append(
            {"step": "fixed", "per_unit_paisa": terms.fixed_paisa_per_unit, "units": units}
        )
    else:
        rate = _rate(terms, delivered_in_month_before)
        commission = base * rate // 10_000
        explain.append({"step": "rate", "base_paisa": base, "rate_bps": rate})
        if rate != (terms.rate_bps or 0):
            explain.append({"step": "tier", "delivered_this_month": delivered_in_month_before})
    bonus = terms.new_customer_bonus_paisa if is_new_customer else 0
    if bonus:
        explain.append({"step": "new_customer_bonus", "bonus_paisa": bonus})
    cap = terms.cap_paisa_per_order
    if cap is not None and commission + bonus > cap:
        if commission >= cap:
            commission, bonus = cap, 0
        else:
            bonus = cap - commission
        explain.append({"step": "cap", "cap_paisa": cap})
    total = commission + bonus
    fee = fee_of(total, fee_bps)
    tds = total * max(0, tds_bps) // 10_000
    explain.append({"step": "fee", "fee_bps": fee_bps, "fee_paisa": fee})
    if tds:
        explain.append({"step": "tds", "tds_bps": tds_bps, "tds_paisa": tds})
    return CommissionQuote(
        base_paisa=base,
        rate_bps=rate,
        commission_paisa=commission,
        bonus_paisa=bonus,
        fee_bps=fee_bps,
        fee_paisa=fee,
        tds_paisa=tds,
        net_to_creator_paisa=total - tds,
        seller_cost_paisa=total + fee,
        delivered_units=units,
        explain=explain,
    )
