"""Q-1 item 6 (L9): the public deal view carries the shop's review average, only from 5 reviews."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient

from app.db.session import system_session
from app.discovery.models import DiscoveryEntityStats
from tests.test_market_deals import _live
from tests.test_market_supply import (  # noqa: F401  (fixture)
    _seller,
    market_flags,
)

pytestmark = pytest.mark.usefixtures("market_flags")


async def _publish(client: AsyncClient, shop: dict) -> dict:
    from app.common.outbox import OutboxTopic
    from tests.test_market_deals import _events, _handle

    listing = await _live(client, shop)
    for event in await _events(shop["tenant_id"], OutboxTopic.MARKET_LISTING_CHANGED):
        await _handle(event)
    return listing


async def _stats(tenant_id: str, reviews: int) -> None:
    async with system_session("test: seed seller trust stats") as db:
        db.add(
            DiscoveryEntityStats(
                entity_type="SELLER",
                entity_id=str(uuid.UUID(str(tenant_id))),
                params={"rating": "4.6", "rating_avg": "4.8", "reviews": reviews},
            )
        )
        await db.commit()


async def test_deal_view_shows_the_shop_rating_only_from_five_reviews(client: AsyncClient) -> None:
    few = await _seller(client)
    listing = await _publish(client, few)
    await _stats(few["tenant_id"], 4)
    body = (await client.get(f"/v1/public/market/deals/{listing['slug']}")).json()
    assert body["seller_rating"] is None

    many = await _seller(client)
    listing = await _publish(client, many)
    await _stats(many["tenant_id"], 5)
    response = await client.get(f"/v1/public/market/deals/{listing['slug']}")
    assert response.status_code == 200, response.text
    assert response.json()["seller_rating"] == {
        "rating": "4.6",
        "rating_avg": "4.8",
        "reviews": 5,
    }
