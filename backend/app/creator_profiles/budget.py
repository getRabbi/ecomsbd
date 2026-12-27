"""The two price reads of a shop (Marketplace V2): what a budget gets, and what is usual.

* :func:`within`: up to three creators who are open for work, each with the flat-price
  package that fits the budget **with the shop's own fee and offer in it** (D10). The fee is
  the fee engine's, never a number here.
* :func:`usual_prices`: the middle half of what creators ask for a format, only from
  :data:`~app.discovery.hire.prices.MIN_DATA_POINTS` creators on.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.creator_profiles.explore import Row, load
from app.creator_profiles.public import lowest_prices
from app.discovery.hire.prices import MIN_DATA_POINTS, percentile
from app.hires.terms import FlatTerms, parse_terms
from app.promotions.offers import OfferService

__all__ = ["BUDGET_MAX", "BUDGET_MIN", "usual_prices", "within"]

#: ৳1,500 to ৳50,000, fee included.
BUDGET_MIN = 150_000
BUDGET_MAX = 5_000_000
CREATORS = 3


async def within(
    db: AsyncSession,
    settings: Settings,
    shop: uuid.UUID,
    budget_paisa: int,
    *,
    exclude_test: bool,
) -> list[dict[str, Any]]:
    """``[{row, package, median_views, quote}]``: most views first, then the lowest price; a
    platform whose views nobody has read comes last."""
    found: list[tuple[int, Row, dict[str, Any], int | None]] = []
    for row in await load(db, exclude_test=exclude_test):
        if not row.open_now():
            continue
        for package in row.packages:
            terms = parse_terms(package["terms"])
            if isinstance(terms, FlatTerms) and terms.price_paisa <= budget_paisa:
                platform = package.get("platform")
                views = row.median_views(platform) if platform else None
                found.append((terms.price_paisa, row, package, views))
    if not found:
        return []
    quotes = await OfferService(db, settings).hire_quotes(shop, (price for price, *_ in found))
    fits = [f for f in found if quotes[f[0]]["seller_total_paisa"] <= budget_paisa]
    fits.sort(key=lambda f: (-(f[3] or 0), f[0], f[1].handle))
    chosen: dict[str, dict[str, Any]] = {}
    for price, row, package, views in fits:
        if row.handle not in chosen:
            chosen[row.handle] = {
                "row": row,
                "package": package,
                "median_views": views,
                "quote": quotes[price],
            }
        if len(chosen) == CREATORS:
            break
    return list(chosen.values())


def usual_prices(rows: Sequence[Row], fmt: str, niche: str | None) -> dict[str, Any] | None:
    """P25 to P75 of each creator's lowest price for ``fmt``: in this niche, or with too few
    there in all niches, or ``None``."""
    for wanted in (niche, None) if niche else (None,):
        prices = [
            price
            for row in rows
            if (wanted is None or wanted in row.niches)
            and (price := lowest_prices(row.packages).get(fmt)) is not None
        ]
        if len(prices) >= MIN_DATA_POINTS:
            low, mid, high = (round(percentile(prices, q)) for q in (0.25, 0.5, 0.75))
            return {"niche": wanted, "low_paisa": low, "mid_paisa": mid, "high_paisa": high}
    return None
