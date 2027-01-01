"""Seller final, S5: Work's numbers, the products with their results, requests and jobs."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.core.clock import utc_now
from app.creators.models import CreatorProfile
from app.products.models import Product
from app.tenants.models import Tenant
from tests.hire_support import (  # noqa: F401  (fixtures)
    hire_fakes_fixture,
    unprotected_on_fixture,
)
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import _project
from tests.test_hire_bids import ready_creator
from tests.test_hires import _id, _offer_body, _system
from tests.test_market_analytics import _days_ago, _seed
from tests.test_market_attribution import _deal
from tests.test_market_deals import _live, _ready
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_seller_home import _read

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")

COUNTS = "/market/seller/counts"


async def test_products_with_their_last_month(client: AsyncClient) -> None:
    deal = await _deal(client)
    shop, listing = deal["shop"], deal["listing"]
    await _seed(
        deal,
        [
            {"at": _days_ago(2), "status": "DELIVERED", "revenue": 120_000, "commission": 12_000},
            {"at": _days_ago(3), "status": "RETURNED"},
            {"at": _days_ago(40), "status": "DELIVERED"},
        ],
    )
    plain = (await _read(client, shop, "/market/listings"))["items"]
    assert "results" not in plain[0]
    (item,) = (await _read(client, shop, "/market/listings?results=true"))["items"]
    made = item["results"]
    assert (made["orders"], made["delivered"], made["sales_paisa"]) == (2, 1, 120_000)
    assert (
        made["creators_count"] == 1 and made["creators"][0]["handle"] == deal["creator"]["handle"]
    )
    # A shop that does not count its stock hears nothing about it.
    product = Product.id == uuid.UUID(listing["product_id"])
    await _system(sa.update(Product).where(product).values(stock_tracking_enabled=False))
    (item,) = (await _read(client, shop, "/market/listings?results=true"))["items"]
    assert item["results"]["stock"] is None
    await _system(
        sa.update(Product).where(product).values(stock_tracking_enabled=True, stock_on_hand=4)
    )
    (item,) = (await _read(client, shop, "/market/listings?results=true"))["items"]
    assert item["results"]["stock"] == 4
    other = await _seller(client)
    assert (await _read(client, other, "/market/listings?results=true"))["items"] == []


async def test_a_request_says_who_asks_and_what_it_costs(client: AsyncClient) -> None:
    shop = await _seller(client)
    terms = {"basis": "PERCENT", "rate_bps": 1000, "samples_allowed": True}
    listing = await _live(client, shop, deal_mode="APPROVAL", terms=terms)
    creator = await _ready(client)
    await _project(creator)
    studio = auth_header(creator)
    path = f"/v1/market/listings/{listing['id']}"
    asked = await client.post(f"{path}/apply", json={"note": "Gift videos"}, headers=studio)
    assert asked.status_code == 201, asked.text
    sample = {
        "name": "Rima Akter",
        "phone": "01700000012",
        "address": "House 1, Road 2, Dhanmondi",
        "district": "Dhaka",
        "consent": True,
    }
    wanted = await client.post(f"{path}/sample-requests", json=sample, headers=studio)
    assert wanted.status_code == 201, wanted.text
    (item,) = (await _read(client, shop, "/market/applications?state=PENDING"))["items"]
    who = item["counterpart"]
    assert {"avatar_url", "platform", "followers", "median_views", "arrive_bps"} <= set(who)
    assert item["per_delivered_paisa"] > 0
    # The creator reads their own request as before: nothing about them is added to the shop's card.
    (mine,) = (await _read(client, creator, "/market/applications"))["items"]
    assert "arrive_bps" not in mine["counterpart"] and mine["per_delivered_paisa"] is None
    counts = await _read(client, shop, COUNTS)
    assert (counts["asked"], counts["live"], counts["jobs"]) == (2, 1, 0)


@pytest.mark.usefixtures("unprotected_on")
async def test_a_job_says_what_the_shop_owes(client: AsyncClient) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    shop_h, studio = auth_header(shop), auth_header(creator)
    long_ago = utc_now() - timedelta(days=40)
    await _system(sa.update(Tenant).where(Tenant.id == _id(shop)).values(created_at=long_ago))
    await _system(
        sa.update(CreatorProfile).where(CreatorProfile.tenant_id == _id(creator)).values(level=2)
    )
    body = await _offer_body(creator, accept_unprotected=True, advance_bps=2500)
    hire = (await client.post("/v1/hires", json=body, headers=shop_h)).json()
    path = f"/v1/hires/{hire['id']}"

    async def listed(who: Any) -> dict[str, Any]:
        (row,) = (await _read(client, who, "/hires"))["items"]
        return dict(row)

    row = await listed(shop)
    assert row["owed"] is None and row["kill_fee_paisa"] > 0 and row["kill_fee_bps"] > 0
    assert row["counterpart"]["avatar_url"] is None or row["counterpart"]["avatar_url"]
    await client.post(f"{path}/accept", json={"accept_unprotected": True}, headers=studio)
    row = await listed(shop)
    assert (row["owed"]["kind"], row["owed"]["state"]) == ("ADVANCE", "DUE")
    assert row["owed"]["amount_paisa"] == hire["advance_paisa"] and row["owed"]["due_at"]
    seen = await listed(creator)
    assert not {"owed", "kill_fee_paisa", "kill_fee_bps"} & set(seen)
    advance = (await client.get(path, headers=shop_h)).json()["milestones"][0]
    paid = f"{path}/milestones/{advance['id']}/paid"
    await client.post(paid, json={"trx_ref": "bKash TRX1"}, headers=shop_h)
    assert (await listed(shop))["owed"]["state"] == "MARKED"
    counts = await _read(client, shop, COUNTS)
    assert counts["jobs"] == 1
    # The creator says that it came: only then may anybody cancel.
    came = f"{path}/milestones/{advance['id']}/received"
    assert (await client.post(came, json={"received": True}, headers=studio)).status_code == 200
    assert (await client.post(f"{path}/cancel", json={}, headers=shop_h)).status_code == 200
