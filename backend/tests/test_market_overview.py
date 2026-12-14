"""Network-first P4: ``GET /v1/market/seller/overview`` on Seller Home."""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient

from app.consignments.models import ConsignmentStatus
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _deal, _order, _ship_and_finish
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)


@pytest.mark.usefixtures("market_flags")
async def test_overview_counts_creator_orders_delivery_and_commission(
    client: AsyncClient, db: Any, settings: Any
) -> None:
    deal = await _deal(client)
    shop = deal["shop"]
    empty = await client.get("/v1/market/seller/overview", headers=auth_header(shop))
    assert empty.status_code == 200, empty.text
    body = empty.json()
    assert body["current"]["orders"] == 0 and body["best"] is None and body["team"] == []
    assert len(body["series"]) == 7

    code = deal["contract"]["promo_code"]["code"]
    first = await _order(client, deal, code=code)
    second = await _order(client, deal, code=code, phone="01700000032")
    assert first.status_code == 201 and second.status_code == 201
    await _ship_and_finish(
        db, settings, deal, first.json()["order"]["id"], ConsignmentStatus.DELIVERED
    )

    got = await client.get("/v1/market/seller/overview?days=7", headers=auth_header(shop))
    assert got.status_code == 200, got.text
    week = got.json()
    assert week["current"]["orders"] == 2
    assert week["current"]["delivered"] == 1
    # Analytics A2: delivered / finished, so the order still on its way does not pull it down.
    assert week["current"]["delivery_rate_bps"] == 10000
    assert week["previous"]["orders"] == 0
    assert week["team_size"] == 1 and week["best"]["orders"] == 2
    assert week["best"]["handle"] == deal["creator"].get("handle", week["best"]["handle"])
    assert sum(p["orders"] for p in week["series"]) == 2

    month = (
        await client.get("/v1/market/seller/overview?days=30", headers=auth_header(shop))
    ).json()
    assert month["days"] == 30 and len(month["series"]) == 5
    assert (
        await client.get("/v1/market/seller/overview?days=9", headers=auth_header(shop))
    ).status_code == 422


@pytest.mark.usefixtures("market_flags")
async def test_a_creator_cannot_read_the_seller_overview(client: AsyncClient) -> None:
    deal = await _deal(client)
    refused = await client.get("/v1/market/seller/overview", headers=auth_header(deal["creator"]))
    assert refused.status_code == 403
