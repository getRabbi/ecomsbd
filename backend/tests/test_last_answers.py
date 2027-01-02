"""What a Home answered last: shown at once on the next visit, never the last word."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from httpx import AsyncClient

from app.common import last_answers
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _deal
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("market_flags")

SHOP = ["/v1/market/seller-home"]
STUDIO = [
    "/v1/market/creator/profile",
    "/v1/market/creator/counts",
    "/v1/market/trust",
    "/v1/market/contracts",
    "/v1/market/earnings/summary",
]


@pytest.fixture
def caches_on(settings: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(type(settings), "read_cache_ttl", property(lambda s: 30))


async def _tick() -> None:
    """A read counts as later than a change only on a later tick of the clock, and the clock
    of a Windows computer stands still for up to 16 ms."""
    await asyncio.sleep(0.03)


async def _last(client: AsyncClient, who: Any, asked: list[str]) -> dict[str, Any]:
    answer = await client.post("/v1/app/last", headers=auth_header(who), json={"requests": asked})
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


async def _batch(client: AsyncClient, who: Any, asked: list[str]) -> dict[str, Any]:
    answer = await client.post("/v1/app/batch", headers=auth_header(who), json={"requests": asked})
    parts = [json.loads(line) for line in answer.text.splitlines()]
    assert {p["status"] for p in parts} == {200}, parts
    return {asked[p["i"]]: p["body"] for p in parts}


@pytest.mark.usefixtures("caches_on")
async def test_both_homes_open_with_what_they_answered_last(client: AsyncClient) -> None:
    deal = await _deal(client)
    await _tick()
    shop, maker = deal["shop"], deal["creator"]
    assert await _last(client, shop, SHOP) == {} == await _last(client, maker, STUDIO)

    # Asked one by one (the phone) or in a batch (the web): the same place.
    home = (await client.get(SHOP[0], headers=auth_header(shop))).json()
    studio = await _batch(client, maker, STUDIO)
    assert await _last(client, shop, SHOP) == {SHOP[0]: home}
    assert await _last(client, maker, STUDIO) == studio
    page_before = await client.get(f"{SHOP[0]}/last", headers=auth_header(shop))
    assert page_before.json() == home

    # Nobody else's, and nothing outside the list.
    other = await _seller(client)
    assert await _last(client, other, SHOP) == {}
    assert await _last(client, shop, STUDIO) == {}
    await client.get("/v1/market/settings", headers=auth_header(shop))
    assert await _last(client, shop, ["/v1/market/settings", "/v1/me"]) == {}


@pytest.mark.usefixtures("caches_on")
async def test_a_change_drops_what_was_read_before_it(client: AsyncClient) -> None:
    deal = await _deal(client)
    await _tick()
    shop, maker = auth_header(deal["shop"]), auth_header(deal["creator"])
    await client.get(SHOP[0], headers=shop)
    await _batch(client, deal["creator"], STUDIO)

    # "This card was seen" is no change.
    seen = await client.post("/v1/discovery/events", headers=maker, json={"events": []})
    assert seen.status_code < 500
    assert len(await _last(client, deal["creator"], STUDIO)) == len(STUDIO)

    saved = await client.patch(
        "/v1/market/creator/profile", headers=maker, json={"bio_en": "I show scarves."}
    )
    assert saved.status_code == 200, saved.text
    assert await _last(client, deal["creator"], STUDIO) == {}
    assert SHOP[0] in await _last(client, deal["shop"], SHOP), "the shop changed nothing"

    await _tick()
    fresh = await _batch(client, deal["creator"], STUDIO[:1])
    assert await _last(client, deal["creator"], STUDIO) == fresh


@pytest.mark.usefixtures("caches_on")
async def test_a_question_is_the_same_in_any_order_and_only_good_answers_are_kept(
    client: AsyncClient,
) -> None:
    deal = await _deal(client)
    await _tick()
    maker = auth_header(deal["creator"])
    feed = await client.get("/v1/discovery/feed?surface=for_you&platform=web", headers=maker)
    asked = ["/v1/discovery/feed?platform=web&surface=for_you"]
    kept = await _last(client, deal["creator"], asked)
    assert kept == ({asked[0]: feed.json()} if feed.status_code == 200 else {})
    assert await _last(client, deal["creator"], ["/v1/discovery/feed?surface=home"]) == {}

    await client.get("/v1/market/contracts?limit=5", headers=maker)
    assert await _last(client, deal["creator"], ["/v1/market/contracts?limit=5"]) == {}

    refused = await client.get("/v1/discovery/feed?surface=nowhere", headers=maker)
    assert refused.status_code >= 400
    assert await _last(client, deal["creator"], ["/v1/discovery/feed?surface=nowhere"]) == {}


@pytest.mark.usefixtures("caches_on")
async def test_a_cache_that_is_down_costs_the_speed_not_the_page(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop = await _seller(client)

    class Down:
        async def get_many(self, keys: list[str]) -> list[str]:
            raise ConnectionError

        async def set(self, key: str, value: str, *, ttl_seconds: int) -> None:
            raise ConnectionError

    monkeypatch.setattr(last_answers, "get_cache", lambda _settings: Down())
    assert (await client.get(SHOP[0], headers=auth_header(shop))).status_code == 200
    assert await _last(client, shop, SHOP) == {}
    about = {"about_en": "We sell scarves."}
    saved = await client.patch("/v1/market/settings", headers=auth_header(shop), json=about)
    assert saved.status_code == 200, saved.text


async def test_nobody_reads_it_without_logging_in(client: AsyncClient) -> None:
    assert (await client.post("/v1/app/last", json={"requests": SHOP})).status_code == 401
