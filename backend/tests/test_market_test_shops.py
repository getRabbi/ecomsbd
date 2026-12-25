"""Pilot prep: a test shop's deal (``tenants.is_test``) is hidden from real creators and
visitors (Opportunities, the deals feed, the deal page, the public site) and still
shown to test creators, as Explore does for test creators."""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

from app.common.feature_flags import FeatureFlag, FlagKey
from app.consignments.models import ConsignmentStatus
from app.core.clock import utc_now
from app.db.session import system_session
from app.discovery.stats import trending_scores
from app.market.links import PREVIEW_SECONDS, preview_ok, preview_token
from app.tenants.models import Tenant
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _deal, _order, _ship_and_finish
from tests.test_market_deals import _go, _live, _ready, _take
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


# ---------------------------------------------------------------- preview ---

KEY = SecretStr("l" * 40)


def test_a_preview_opens_one_deal_for_an_hour(settings: Any) -> None:
    signed = settings.model_copy(update={"market_link_hmac_key": KEY})
    token = preview_token(signed, "panjabi-1", now=1_000_000)
    assert token is not None
    assert preview_ok(signed, token, "panjabi-1", now=1_000_000)
    assert preview_ok(signed, token, "panjabi-1", now=1_000_000 + PREVIEW_SECONDS - 1)
    assert not preview_ok(signed, token, "panjabi-1", now=1_000_000 + PREVIEW_SECONDS)
    assert not preview_ok(signed, token, "panjabi-2", now=1_000_000)
    expires, _, mac = token.partition(".")
    for bad in (
        None,
        "",
        expires,
        f"{int(expires) + 60}.{mac}",
        f"{expires}.{'0' * 64}",
        f"x.{mac}",
        f"{expires}.é",
    ):
        assert not preview_ok(signed, bad, "panjabi-1", now=1_000_000)
    # A token signed for later than an hour was not made here.
    assert not preview_ok(signed, token, "panjabi-1", now=1_000_000 - 60)
    other = settings.model_copy(update={"market_link_hmac_key": SecretStr("z" * 40)})
    assert not preview_ok(other, token, "panjabi-1", now=1_000_000)
    none = settings.model_copy(update={"market_link_hmac_key": None})
    assert preview_token(none, "panjabi-1") is None and not preview_ok(none, token, "panjabi-1")


async def test_the_links_of_a_test_shop_open_its_page(
    client: AsyncClient, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "market_link_hmac_key", KEY)
    async with system_session("test: the order form is on") as db:
        db.add(
            FeatureFlag(
                key=str(FlagKey.MARKET_LANDING_ORDERS_ENABLED), enabled=True, rollout_percentage=100
            )
        )
    try:
        shop = await _seller(client)
        deal = await _live(client, shop)
        other = await _live(client, shop)
        await _project(deal["id"])
        await _project(other["id"])
        creator = await _ready(client)
        code = (await _take(client, creator, deal)).json()["links"][0]["code"]
        own = f"/v1/market/listings/{deal['id']}"
        real = await _go(client, code)
        assert real.json()["url"] == f"/o/{deal['slug']}?r={code}"
        assert "preview" not in (await client.get(own, headers=auth_header(shop))).json()

        await _mark_test(shop["tenant_id"])
        url = (await _go(client, code)).json()["url"]
        query = parse_qs(urlsplit(url).query)
        assert urlsplit(url).path == f"/o/{deal['slug']}" and query["r"] == [code]
        seller = (await client.get(own, headers=auth_header(shop))).json()["preview"]
        page = f"/v1/public/market/deals/{deal['slug']}"
        for token in (query["preview"][0], seller):
            shown = await client.get(page, params={"preview": token})
            assert shown.status_code == 200 and shown.json()["test_shop"] is True
            assert shown.headers["cache-control"] == "private, no-store"
            # Only this deal, and nothing without the key.
            wrong = f"/v1/public/market/deals/{other['slug']}"
            assert (await client.get(wrong, params={"preview": token})).status_code == 404
        assert (await client.get(page)).status_code == 404
        assert (await client.get(page, params={"preview": "1.2"})).status_code == 404
    finally:
        async with system_session("test cleanup: the order form") as db:
            await db.execute(
                sa.delete(FeatureFlag).where(
                    FeatureFlag.key == str(FlagKey.MARKET_LANDING_ORDERS_ENABLED)
                )
            )


async def test_a_real_deal_never_says_test_shop(client: AsyncClient) -> None:
    shop = await _seller(client)
    deal = await _live(client, shop)
    await _project(deal["id"])
    page = await client.get(f"/v1/public/market/deals/{deal['slug']}", params={"preview": "1.2"})
    assert page.status_code == 200 and page.json()["test_shop"] is False
    assert "s-maxage" in page.headers["cache-control"]


# ---------------------------------------------------------- shared numbers ---


def test_a_test_shops_deal_does_not_move_the_trend() -> None:
    real = {"a": 1.0, "b": 3.0}
    scores = trending_scores({**real, "t": 900.0}, apart=frozenset({"t"}))
    assert {key: scores[key] for key in real} == trending_scores(real)
    assert scores["t"] > scores["b"]
    assert set(trending_scores({"t": 5.0}, apart=frozenset({"t"}))) == {"t"}


async def test_a_test_shops_parcels_are_not_in_the_hold(
    client: AsyncClient, db: Any, settings: Any
) -> None:
    from app.commissions.hold import _observations

    deal = await _deal(client)

    async def counted() -> int:
        async with system_session("test: parcels in the hold") as session:
            segments = await _observations(session, utc_now())
            return sum(len(rows) for rows in segments.values())

    before = await counted()
    order = await _order(client, deal)
    await _ship_and_finish(
        db, settings, deal, order.json()["order"]["id"], ConsignmentStatus.DELIVERED
    )
    assert await counted() == before + 1
    await _mark_test(deal["shop"]["tenant_id"])
    assert await counted() == before


# ------------------------------------------------- who hears of a test shop ---


async def _told(tenant_id: Any) -> bool:
    from app.notifications.models import Notification

    async with system_session("test: new-match notices") as db:
        return bool(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(Notification)
                .where(
                    Notification.tenant_id == uuid.UUID(str(tenant_id)),
                    Notification.kind == "MARKET_NEW_MATCH",
                )
            )
        )


async def test_only_test_creators_hear_of_a_test_shops_deal(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.discovery import notify

    monkeypatch.setattr(notify, "decide", lambda *a, **k: "PUSH")
    monkeypatch.setattr(notify, "TOP_CREATORS_PER_LISTING", 10_000)
    real, tester = await _ready(client), await _ready(client)
    await _mark_test(tester["tenant_id"])
    shop = await _seller(client)
    deal = await _live(client, shop)
    await _project(deal["id"])
    await _mark_test(shop["tenant_id"])
    async with system_session("test: a test shop's new deal") as db:
        await notify._match_listing(db, uuid.UUID(deal["id"]))
    assert not await _told(real["tenant_id"])
    assert await _told(tester["tenant_id"])

    other = await _seller(client)
    listing = await _live(client, other)
    await _project(listing["id"])
    async with system_session("test: a real shop's new deal") as db:
        await notify._match_listing(db, uuid.UUID(listing["id"]))
    assert await _told(real["tenant_id"])


async def test_a_real_shop_is_not_recommended_test_creators(client: AsyncClient) -> None:
    from app.discovery.recommend import _seller_exclusions

    shop, tester = await _seller(client), await _ready(client)
    seller = uuid.UUID(str(shop["tenant_id"]))
    key = str(tester["tenant_id"])

    async def left_out() -> bool:
        async with system_session("test: who is left out") as db:
            return key in await _seller_exclusions(db, seller, None)

    assert not await left_out()
    await _mark_test(key)
    assert await left_out()
    await _mark_test(seller)
    assert not await left_out()
