"""Analytics M12: the feed funnel per surface, for both sides.

impressions → opens → take or invite → accepted (a contract exists) → delivered, and
**delivered orders per 1,000 impressions** (the success measure; never clicks alone).

* Creator surfaces: listing counters (``discovery_item_daily``, entity LISTING) and the
  creators' TAKE / APPLY interactions on that surface.
* Seller surfaces: creator-card counters (entity CREATOR, ``seller_*`` surfaces) and the
  sellers' INVITE_CREATOR interactions.

Accepted and delivered follow the contract made from the action, with delivered orders
counted by the Analytics A2 definitions.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import business_date, utc_now
from app.discovery.models import DiscoveryInteraction, DiscoveryItemDaily, InteractionKind

__all__ = ["feed_funnel"]


async def feed_funnel(db: AsyncSession, *, days: int = 7) -> list[dict[str, Any]]:
    from app.attribution.models import AttributionStatus, MarketOrderAttribution
    from app.market import analytics as an
    from app.market.deal_models import MarketContract

    since_day = business_date() - timedelta(days=days)
    since = utc_now() - timedelta(days=days)
    rows: dict[tuple[str, str], dict[str, int]] = defaultdict(
        lambda: {"impressions": 0, "opens": 0, "actions": 0, "accepted": 0, "delivered": 0}
    )
    for entity_type, surface, impressions, opens, takes, applies in (
        await db.execute(
            sa.select(
                DiscoveryItemDaily.entity_type,
                DiscoveryItemDaily.surface,
                sa.func.sum(DiscoveryItemDaily.impressions),
                sa.func.sum(DiscoveryItemDaily.opens),
                sa.func.sum(DiscoveryItemDaily.takes),
                sa.func.sum(DiscoveryItemDaily.applies),
            )
            .where(
                DiscoveryItemDaily.day >= since_day,
                DiscoveryItemDaily.surface != "all",
                DiscoveryItemDaily.entity_type.in_(["LISTING", "CREATOR"]),
            )
            .group_by(DiscoveryItemDaily.entity_type, DiscoveryItemDaily.surface)
        )
    ).all():
        side = "seller" if str(surface).startswith("seller_") else "creator"
        if entity_type == "CREATOR" and side == "creator":
            continue  # creator rows on non-seller surfaces are server totals
        row = rows[(side, str(surface))]
        row["impressions"] += int(impressions or 0)
        row["opens"] += int(opens or 0)
        row["actions"] += int(takes or 0) + (int(applies or 0) if side == "creator" else 0)

    delivered = sa.func.sum(
        sa.case((MarketOrderAttribution.last_consignment_status.in_(an.DELIVERED), 1), else_=0)
    )
    for side, kinds, actor, other in (
        (
            "creator",
            [str(InteractionKind.TAKE), str(InteractionKind.APPLY)],
            MarketContract.creator_tenant_id,
            None,
        ),
        (
            "seller",
            [str(InteractionKind.INVITE_CREATOR)],
            MarketContract.seller_tenant_id,
            MarketContract.creator_tenant_id,
        ),
    ):
        conditions = [
            actor == DiscoveryInteraction.tenant_id,
            MarketContract.listing_id == DiscoveryInteraction.listing_id,
            MarketContract.started_at >= DiscoveryInteraction.occurred_at,
        ]
        if other is not None:
            conditions.append(other == DiscoveryInteraction.target_tenant_id)
        made = (
            sa.select(
                DiscoveryInteraction.surface.label("surface"),
                MarketContract.id.label("contract_id"),
            )
            .join(MarketContract, sa.and_(*conditions))
            .where(
                DiscoveryInteraction.kind.in_(kinds),
                DiscoveryInteraction.occurred_at >= since,
                DiscoveryInteraction.surface.is_not(None),
            )
            .distinct()
            .subquery()
        )
        for surface, accepted, got in (
            await db.execute(
                sa.select(
                    made.c.surface,
                    sa.func.count(sa.distinct(made.c.contract_id)),
                    delivered,
                )
                .select_from(made)
                .outerjoin(
                    MarketOrderAttribution,
                    sa.and_(
                        MarketOrderAttribution.contract_id == made.c.contract_id,
                        MarketOrderAttribution.status == AttributionStatus.ACTIVE.value,
                    ),
                )
                .group_by(made.c.surface)
            )
        ).all():
            row = rows[(side, str(surface))]
            row["accepted"] += int(accepted or 0)
            row["delivered"] += int(got or 0)
    out = []
    for (side, surface), row in sorted(rows.items()):
        impressions = row["impressions"]
        out.append(
            {
                "side": side,
                "surface": surface,
                **row,
                "delivered_per_1000": (
                    round(row["delivered"] * 1000 / impressions, 2) if impressions else None
                ),
            }
        )
    return out
