"""Seller Home (Q-7): its reads stay few, however many deals and creators a shop has.

Every statement is a ~180 ms round trip from the API to the database, and Home sends
about fifteen reads at once over five connections. Each test counts a read's own
statements (the sign-in's are measured on a read that does nothing else).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.db.session import get_engine
from app.discovery import recommend
from tests.test_auth_flow import auth_header
from tests.test_discovery_api import _deal
from tests.test_market_analytics import _days_ago, _seed
from tests.test_market_attribution import _deal as _deal_with_creator
from tests.test_market_deals import _live, _ready, _take
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("market_flags")


@pytest.fixture
def reads(settings: Any) -> Iterator[list[str]]:
    seen: list[str] = []
    engine = get_engine(settings).sync_engine

    def record(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        # Feature flags come from the process cache in production (off in tests).
        if statement.lstrip().upper().startswith(("SELECT", "WITH")) and (
            "FROM feature_flags" not in statement
        ):
            seen.append(statement)

    sa.event.listen(engine, "after_cursor_execute", record)
    yield seen
    sa.event.remove(engine, "after_cursor_execute", record)


async def _get(client: AsyncClient, reads: list[str], shop: Any, path: str) -> tuple[Any, int]:
    reads.clear()
    answer = await client.get(f"/v1{path}", headers=auth_header(shop))
    assert answer.status_code == 200, answer.text
    return answer.json(), len(reads)


async def test_lists_cost_the_same_for_one_row_or_three(
    client: AsyncClient, reads: list[str]
) -> None:
    shop = await _seller(client)
    creator = await _ready(client)
    first = await _live(client, shop)
    assert (await _take(client, creator, first)).status_code < 300
    _, listings_one = await _get(client, reads, shop, "/market/listings")
    _, contracts_one = await _get(client, reads, shop, "/market/contracts")
    for _ in range(2):
        another = await _live(client, shop)
        assert (await _take(client, creator, another)).status_code < 300

    listings, n = await _get(client, reads, shop, "/market/listings")
    assert n == listings_one and len(listings["items"]) == 3
    assert all(row["terms"] for row in listings["items"])
    contracts, n = await _get(client, reads, shop, "/market/contracts")
    assert n == contracts_one and len(contracts["items"]) == 3
    # Each contract keeps its own link and code.
    links = {row["links"][0]["code"] for row in contracts["items"]}
    codes = {row["promo_code"]["code"] for row in contracts["items"]}
    assert len(links) == 3 and len(codes) == 3


async def test_recommended_without_a_listing_is_the_newest_live_deal(
    client: AsyncClient,
) -> None:
    shop = await _seller(client)
    url = "/v1/discovery/creators/recommended"
    none = (await client.get(url, headers=auth_header(shop))).json()
    assert none["listing_id"] is None and none["items"] == []
    await _deal(client, shop)
    newest = await _deal(client, shop)
    creator = await _ready(client)
    body = (await client.get(url, headers=auth_header(shop))).json()
    assert body["listing_id"] == newest["id"]
    asked = await client.get(url, params={"listing_id": newest["id"]}, headers=auth_header(shop))
    assert asked.json() == body
    assert creator["handle"] in [row["handle"] for row in body["items"]]


async def test_creator_pool_is_kept_but_the_deal_is_read_fresh(
    client: AsyncClient, settings: Any, reads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    shop = await _seller(client)
    listing = await _deal(client, shop)
    creator, other = await _ready(client), await _ready(client)
    monkeypatch.setattr(type(settings), "read_cache_ttl", property(lambda _: 30))
    monkeypatch.setattr(recommend, "_POOL", None)
    path = f"/discovery/creators/recommended?listing_id={listing['id']}"

    body, cold = await _get(client, reads, shop, path)
    assert {creator["handle"], other["handle"]} <= {row["handle"] for row in body["items"]}
    again, warm = await _get(client, reads, shop, path)
    assert again == body and warm <= cold - 4
    # A creator who takes the deal leaves the next answer at once, pool or not.
    assert (await _take(client, creator, listing)).status_code < 300
    after, _ = await _get(client, reads, shop, path)
    assert creator["handle"] not in {row["handle"] for row in after["items"]}
    # Another shop ranks from the same pool with its own scores: no shared picks.
    assert recommend._POOL is not None
    assert all(not p.chips and not p.score for p in recommend._POOL[1].creators)


async def test_overview_in_three_reads_with_the_same_numbers(
    client: AsyncClient, reads: list[str]
) -> None:
    deal = await _deal_with_creator(client)
    shop = deal["shop"]
    _, base = await _get(client, reads, shop, "/early-access")  # sign-in and one read
    await _seed(
        deal,
        [
            {"at": _days_ago(1), "status": "DELIVERED", "commission": 1_000},
            {"at": _days_ago(2), "status": "RETURNED", "commission": 0},
            {"at": _days_ago(9), "status": "DELIVERED", "commission": 700},
        ],
    )
    body, n = await _get(client, reads, shop, "/market/seller/overview?days=7")
    assert n <= base - 1 + 3
    assert (body["current"]["orders"], body["current"]["delivered"]) == (2, 1)
    assert body["current"]["delivery_rate_bps"] == 5000
    assert body["previous"]["orders"] == 1
    assert len(body["series"]) == 7 and sum(p["orders"] for p in body["series"]) == 2
    assert body["team_size"] == 1 and uuid.UUID(body["best"]["creator_tenant_id"])


async def test_today_is_home_in_fewer_reads(client: AsyncClient, reads: list[str]) -> None:
    shop = await _seller(client)
    home, many = await _get(client, reads, shop, "/analytics/home")
    today, few = await _get(client, reads, shop, "/analytics/today")
    assert few <= many - 6
    assert today == {key: home[key] for key in today}
