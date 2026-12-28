"""What a deal pays, before there is an order (QA-02).

Every "you earn ৳X" on a card, a preview or a simulator comes from here, and
here only asks the settlement engine: one eligible line, the buyer's code used,
nothing returned. So an estimate rounds, discounts, tiers and caps exactly as
the delivered order will (:func:`app.commissions.engine.compute`), and settled
commissions are not touched by anything in this file.

The order of the sum: price x units, less the buyer's discount (rounded down,
once, as :func:`app.attribution.service.customer_discount_paisa` does), times
the rate (rounded down) or the fixed amount per unit, plus a first-time-buyer
bonus, then the cap for the whole order. ecomsbd's fee is the seller's and is
on top; it never lowers what the creator gets.

``backend/tests/fixtures/commission_estimates.json`` holds the cases. The web's
and the phone's offline previews run the same file.
"""

from __future__ import annotations

from app.commissions.engine import CommissionQuote, Line, ListingScope, compute
from app.market.terms import TermsV1

__all__ = ["estimate", "per_delivered_paisa"]


def estimate(
    terms: TermsV1,
    price_paisa: int,
    *,
    units: int = 1,
    delivered_in_month_before: int = 0,
    is_new_customer: bool = False,
    fee_bps: int = 0,
    tds_bps: int = 0,
    price_is_discounted: bool = False,
) -> CommissionQuote:
    """The commission on one delivered order of ``units`` at ``price_paisa`` each.

    ``price_is_discounted``: the caller already took the buyer's discount off
    the price, so it is not taken a second time.
    """
    value = price_paisa * units
    discount = 0 if price_is_discounted else value * terms.customer_discount_bps // 10_000
    return compute(
        terms,
        [Line("unit", "product", None, price_paisa, units)],
        {"unit": units},
        scope=ListingScope(product_id="product"),
        order_discount_paisa=discount,
        delivered_in_month_before=delivered_in_month_before,
        is_new_customer=is_new_customer,
        fee_bps=fee_bps,
        tds_bps=tds_bps,
    )


def per_delivered_paisa(
    terms: TermsV1, price_paisa: int, *, delivered_in_month_before: int = 0
) -> int:
    """What the creator earns on one delivered unit, before any fee or tax."""
    return estimate(
        terms, price_paisa, delivered_in_month_before=delivered_in_month_before
    ).commission_paisa
