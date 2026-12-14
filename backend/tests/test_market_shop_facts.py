"""Listings L9/L10: the shop facts on a creator's deal cards and deal page: ``shop_new``
(joined the network in the last 30 days) and ``shop_rating`` (from 5 reviews)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.core.clock import utc_now
from app.db.session import system_session
from app.discovery.models import DiscoveryEntityStats
from app.market.models import SellerMarketSettings
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _live, _ready
from tests.test_market_supply import (  # noqa: F401  (fixture)
    _project,
    _seller,
    market_flags,
)

pytestmark = pytest.mark.usefixtures("market_flags")


async def _trust(shop: dict[str, Any], **params: Any) -> None:
    async with system_session("test: seller trust numbers") as db:
        key = str(uuid.UUID(str(shop["tenant_id"])))
        await db.execute(
            sa.delete(DiscoveryEntityStats).where(
                DiscoveryEntityStats.entity_type == "SELLER", DiscoveryEntityStats.entity_id == key
            )
        )
        db.add(DiscoveryEntityStats(entity_type="SELLER", entity_id=key, params=params, windows={}))


async def _joined(shop: dict[str, Any], days_ago: int) -> None:
    async with system_session("test: when the shop joined") as db:
        await db.execute(
            sa.update(SellerMarketSettings)
            .where(SellerMarketSettings.tenant_id == uuid.UUID(str(shop["tenant_id"])))
            .values(terms_accepted_at=utc_now() - timedelta(days=days_ago))
        )


async def _facts(client: AsyncClient, creator: dict[str, Any], deal: dict[str, Any]) -> list[Any]:
    headers = auth_header(creator)
    page = (await client.get(f"/v1/market/deals/{deal['slug']}", headers=headers)).json()
    feed = (await client.get("/v1/market/deals", headers=headers)).json()["items"]
    card = next(item for item in feed if item["id"] == deal["id"])
    opportunities = (await client.get("/v1/discovery/feed?surface=new", headers=headers)).json()[
        "items"
    ]
    tile = next(item for item in opportunities if item["id"] == deal["id"])
    return [(view["shop_new"], view["shop_rating"]) for view in (page, card, tile)]


async def test_new_shop_and_rating_on_cards_and_the_deal_page(client: AsyncClient) -> None:
    shop = await _seller(client)
    deal = await _live(client, shop)
    await _project(deal["id"])
    creator = await _ready(client)

    # Just joined, no reviews yet.
    assert await _facts(client, creator, deal) == [(True, None)] * 3

    # Four reviews are not enough for a rating; five are.
    await _trust(shop, rating="4.6", reviews=4)
    assert await _facts(client, creator, deal) == [(True, None)] * 3
    await _trust(shop, rating="4.8", reviews=6)
    assert await _facts(client, creator, deal) == [(True, {"rating": "4.8", "reviews": 6})] * 3

    # Joined 40 days ago: no longer new.
    await _joined(shop, 40)
    assert await _facts(client, creator, deal) == [(False, {"rating": "4.8", "reviews": 6})] * 3
