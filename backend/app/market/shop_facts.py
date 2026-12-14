"""What a creator sees about the shop behind a live deal (Listings L9/L10).

* ``shop_new``: the shop joined the network (accepted the seller terms) in the last
  :data:`NEW_SHOP_DAYS` days: the Opportunities "New shops" filter.
* ``shop_rating``: the shop's rating from creators' revealed reviews (the nightly
  Bayesian rating, WP-M6.1), shown only from ``PUBLIC_MIN_REVIEWS`` reviews, as on
  the public pages: the deal page's trust line.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.db.tenancy import allow_cross_tenant
from app.market.models import MarketListing, SellerMarketSettings

#: A shop is "new" for this many days after it joined the network.
NEW_SHOP_DAYS = 30


async def shop_facts(
    db: AsyncSession, listing_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """``{listing_id: {"shop_new": bool, "shop_rating": {"rating", "reviews"} | None}}``."""
    from app.discovery.models import DiscoveryEntityStats
    from app.reviews.trust import PUBLIC_MIN_REVIEWS

    ids = list(dict.fromkeys(listing_ids))
    if not ids:
        return {}
    with allow_cross_tenant("deal cards: the shop behind each live deal"):
        owners = dict(
            (
                await db.execute(
                    sa.select(MarketListing.id, MarketListing.tenant_id).where(
                        MarketListing.id.in_(ids)
                    )
                )
            )
            .tuples()
            .all()
        )
        shops = set(owners.values())
        joined = dict(
            (
                await db.execute(
                    sa.select(
                        SellerMarketSettings.tenant_id, SellerMarketSettings.terms_accepted_at
                    ).where(SellerMarketSettings.tenant_id.in_(shops))
                )
            )
            .tuples()
            .all()
        )
    trust = dict(
        (
            await db.execute(
                sa.select(DiscoveryEntityStats.entity_id, DiscoveryEntityStats.params).where(
                    DiscoveryEntityStats.entity_type == "SELLER",
                    DiscoveryEntityStats.entity_id.in_([str(s) for s in shops]),
                )
            )
        )
        .tuples()
        .all()
    )
    since = utc_now() - timedelta(days=NEW_SHOP_DAYS)
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for listing_id, shop in owners.items():
        at = joined.get(shop)
        params = trust.get(str(shop)) or {}
        reviews = int(params.get("reviews") or 0)
        rating = params.get("rating")
        out[listing_id] = {
            "shop_new": at is not None and at >= since,
            "shop_rating": {"rating": str(rating), "reviews": reviews}
            if rating and reviews >= PUBLIC_MIN_REVIEWS
            else None,
        }
    return out
