"""Pilot prep: a test shop's deal (``tenants.is_test``) is hidden from real creators and
visitors (Opportunities, the deals feed, the deal page, the public site) and still
shown to test creators, as Explore does for test creators."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.db.session import system_session
from app.tenants.models import Tenant
from tests.test_auth_flow import auth_header
from tests.test_market_deals import _live, _ready
from tests.test_market_supply import (  # noqa: F401  (fixture)
    _project,
    _seller,
    market_flags,
)

pytestmark = pytest.mark.usefixtures("market_flags")


async def _mark_test(tenant_id: Any) -> None:
    async with system_session("test: mark a test workspace") as db:
        await db.execute(
            sa.update(Tenant).where(Tenant.id == uuid.UUID(str(tenant_id))).values(is_test=True)
        )


async def _seen(
    client: AsyncClient, creator: dict[str, Any], deal: dict[str, Any]
) -> dict[str, bool]:
    headers = auth_header(creator)
    feed = (await client.get("/v1/market/deals", headers=headers)).json()["items"]
    opportunities = (await client.get("/v1/discovery/feed?surface=new", headers=headers)).json()[
        "items"
    ]
    page = await client.get(f"/v1/market/deals/{deal['slug']}", headers=headers)
    one = await client.get(f"/v1/market/listings/{deal['id']}", headers=headers)
    return {
        "feed": deal["id"] in [item["id"] for item in feed],
        "opportunities": deal["id"] in [item["id"] for item in opportunities],
        "deal_page": page.status_code == 200,
        "listing": one.status_code == 200,
    }


async def test_a_test_shops_deal_is_hidden_from_real_people(client: AsyncClient) -> None:
    shop = await _seller(client)
    marker = uuid.uuid4().hex[:8]
    deal = await _live(client, shop, title_en=f"Test shop panjabi {marker}")
    await _project(deal["id"])
    creator = await _ready(client)
    assert set((await _seen(client, creator, deal)).values()) == {True}
    before = await client.get("/v1/public/market/deals", params={"q": marker})
    assert [item["slug"] for item in before.json()["items"]] == [deal["slug"]]

    await _mark_test(shop["tenant_id"])
    assert set((await _seen(client, creator, deal)).values()) == {False}
    public = await client.get("/v1/public/market/deals", params={"q": marker})
    assert public.status_code == 200 and public.json()["items"] == []
    assert (await client.get(f"/v1/public/market/deals/{deal['slug']}")).status_code == 404

    await _mark_test(creator["tenant_id"])
    assert set((await _seen(client, creator, deal)).values()) == {True}
