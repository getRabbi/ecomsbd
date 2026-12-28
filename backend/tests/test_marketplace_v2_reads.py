"""Marketplace V2, the reads both homes need: five a day (D9), the budget finder (D10), the
price range, the payment strip (D6), profile views (D7), rates with hiring off (D3) and a
shop's deals."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.cache import get_cache
from app.common.feature_flags import FlagKey
from app.core.clock import utc_now
from app.core.config import get_settings
from app.creator_profiles import budget
from app.creator_profiles.explore import Row
from app.db.session import system_session
from app.discovery import daily, seller_feed
from app.discovery.models import DiscoveryEntityStats
from app.market_ledger.models import MarketStatement, StatementState
from app.reviews.nightly import payment_strip, seller_trust
from app.social.fakes import FakePlatform
from app.tenants.models import NetworkStatus, Tenant
from tests.conftest_commerce import grant_plan
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401  (fixture)
from tests.review_support import creator as plain_creator
from tests.review_support import shop as plain_shop
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import _project as _project_creator
from tests.test_creator_explore import _hireable, _row
from tests.test_discovery_api import _deal
from tests.test_market_deals import _ready
from tests.test_market_supply import _project, _seller, market_flags  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("market_flags")


async def _approve(who: dict[str, Any], *, test: bool = False) -> uuid.UUID:
    tenant = uuid.UUID(str(who["tenant_id"]))
    async with system_session("test: verified") as db:
        await db.execute(
            sa.update(Tenant)
            .where(Tenant.id == tenant)
            .values(network_status=str(NetworkStatus.APPROVED), is_test=test)
        )
    return tenant


# ---------------------------------------------------------------- five a day ---


def test_the_day_starts_at_nine_in_dhaka() -> None:
    before = datetime(2026, 12, 28, 2, 59, tzinfo=UTC)  # 08:59 in Dhaka
    day, next_at = daily.match_day(before)
    assert day.isoformat() == "2026-12-27" and next_at == datetime(2026, 12, 28, 3, tzinfo=UTC)
    day, next_at = daily.match_day(before + timedelta(minutes=1))
    assert day.isoformat() == "2026-12-28" and next_at == datetime(2026, 12, 29, 3, tzinfo=UTC)


async def test_nobody_comes_back_within_a_week_while_others_are_left() -> None:
    viewer, start = uuid.uuid4(), datetime(2027, 3, 1, 4, tzinfo=UTC)
    read = 0

    async def ranked(names: str) -> AsyncIterator[dict[str, Any]]:
        nonlocal read
        for name in names:
            read += 1
            yield {"id": name}

    async def day(n: int, names: str = "abcdefghijkl") -> str:
        found, _next = await daily.picks(viewer, start + timedelta(days=n), ranked(names))
        return "".join(item["id"] for item in found)

    assert await day(0) == "abcde" and read == 5
    # The same list all day, whatever the feed says by then, and the feed is not read.
    assert await day(0, "zyx") == "abcde" and read == 5
    assert await day(1) == "fghij"
    assert await day(2) == "kl"  # fewer than five is fine
    assert await day(3) == "abcde"  # nobody new is left
    assert await day(3 + 8, "abc") == "abc"
    assert (await daily.picks(uuid.uuid4(), start, ranked("")))[0] == []


async def test_a_shop_gets_the_same_creators_all_day_with_what_it_did(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop, creator, closed = await _seller(client), await _ready(client), await _ready(client)
    listing = await _deal(client, shop)
    await _approve(shop)
    who, without_page = str(await _approve(creator)), str(await _approve(closed))
    await _project_creator(creator)
    # Only these two in the feed: other tests leave creators in the same database. The
    # second has no public page and must not take a place of the five.
    everyone = seller_feed._creators

    async def two(db: Any, exclude: set[str], **more: Any) -> list[Any]:
        found = await everyone(db, exclude, **more)
        return [c for c in found if c.tenant_id in (who, without_page)]

    monkeypatch.setattr(seller_feed, "_creators", two)
    async with system_session("test: the pick itself") as db:
        ranked = daily.creators_for(db, get_settings(), uuid.UUID(str(shop["tenant_id"])))
        assert [item["id"] async for item in ranked] == [who]

    async def matches() -> list[dict[str, Any]]:
        body = await client.get("/v1/market/today", headers=auth_header(shop))
        assert body.status_code == 200, body.text
        assert body.json()["matches"]["event_surface"] == "seller_matches"
        return body.json()["matches"]["items"]

    items = await matches()
    ids = [i["creator"]["creator_tenant_id"] for i in items]
    assert ids == [who]
    item, target = items[0], who
    assert item["invite_listing_id"] == listing["id"] and item["why"]
    assert (item["saved"], item["passed"], item["invited"]) == (False, False, False)
    for action in ("save", "hide"):
        body = {"action": action, "creator_tenant_id": target}
        body |= {"reason": "TOO_SMALL"} if action == "hide" else {}
        done = await client.post(
            "/v1/discovery/seller/actions", json=body, headers=auth_header(shop)
        )
        assert done.status_code == 200, done.text
    again = await matches()
    assert [i["creator"]["creator_tenant_id"] for i in again] == ids  # passed, still in its place
    marked = again[ids.index(target)]
    assert marked["passed"] is True and marked["saved"] is True


async def test_a_creator_gets_deals_with_what_they_pay(client: AsyncClient) -> None:
    shop, creator = await _seller(client), await _ready(client)
    await _approve(shop)
    await _approve(creator)
    listing = await _deal(client, shop)
    body = (await client.get("/v1/market/today", headers=auth_header(creator))).json()
    items = body["matches"]["items"]
    assert body["matches"]["event_surface"] == "matches" and 1 <= len(items) <= daily.PER_DAY
    assert all(i["deal"]["per_delivered_paisa"] is not None for i in items)
    assert body["sold"] == [] and listing["id"]


# -------------------------------------------------------- budget and prices ---


def _priced(handle: str, price: int, views: int | None, **kw: Any) -> Row:
    stats = [{"platform": "youtube", "median_views": views, "level": "L1"}] if views else []
    package = {
        "id": handle,
        "format": "SHORT_VIDEO",
        "platform": "youtube",
        "terms": {"model": "FLAT", "price_paisa": price},
    }
    return _row(handle=handle, stats=stats, packages=[package], **kw)


@pytest.mark.parametrize("plan", ["free", "starter", "pro"])
async def test_a_budget_has_the_plans_own_fee_in_it(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, plan: str
) -> None:
    from app.fees import rates

    shop = await _seller(client)
    if plan != "free":
        await grant_plan(str(shop["tenant_id"]), plan)
    async with system_session("test: the plan's fee") as db:
        rate = (await rates.current(db, uuid.UUID(str(shop["tenant_id"])))).seller_fee_bps
    # The Pricing Book decides, never this test: the edge is where price + its fee = budget.
    limit = 1_000_000
    edge = next(p for p in range(limit, 0, -100) if p + (p * rate + 5_000) // 10_000 <= limit)
    rows = [
        _priced("edge", edge, 9_000),
        _priced("over", edge + 20_000, 90_000),
        _priced("small", 200_000, 5_000),
        _priced("unread", 150_000, None),
        _priced("fourth", 900_000, 100),
        _priced("busy", 100_000, 99_000, availability={"status": "PAUSED", "until": None}),
    ]

    async def load(_db: Any, **_: Any) -> list[Row]:
        return rows

    monkeypatch.setattr(budget, "load", load)
    head = auth_header(shop)
    found = await client.get(f"/v1/creators/budget?amount_paisa={limit}", headers=head)
    assert found.status_code == 200, found.text
    items = found.json()["items"]
    assert [i["creator"]["handle"] for i in items] == ["edge", "small", "fourth"]
    assert all(i["quote"]["seller_total_paisa"] <= limit for i in items)
    # The very answer the fee quote gives for that price.
    quote = await client.get(f"/v1/promotions/quote?type=HIRE&amount={edge}", headers=head)
    assert quote.status_code == 200 and quote.json() == items[0]["quote"]
    assert (items[0]["quote"]["seller_total_paisa"] > edge) is (rate > 0)
    small = await client.get("/v1/creators/budget?amount_paisa=149999", headers=head)
    assert small.status_code == 422


def test_usual_prices_wait_for_thirty_creators() -> None:
    rows = [_priced(f"c{n}", 100_000 + n * 1_000, None) for n in range(29)]
    assert budget.usual_prices(rows, "SHORT_VIDEO", None) is None
    rows.append(_priced("c29", 129_000, None, niches=["kids"]))
    usual = budget.usual_prices(rows, "SHORT_VIDEO", "kids")
    assert usual is not None and usual["niche"] is None  # one in the niche: all niches
    assert usual["low_paisa"] < usual["mid_paisa"] < usual["high_paisa"]
    assert budget.usual_prices(rows, "LIVE_STREAM", None) is None


async def test_the_price_range_says_when_it_does_not_know(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    _creator, handle = await _hireable(client, hire_fakes)
    for query in ("format=SHORT_VIDEO", f"format=SHORT_VIDEO&platform=youtube&handle={handle}"):
        answer = await client.get(f"/v1/creators/price-range?{query}", headers=auth_header(shop))
        assert answer.status_code == 200, answer.text
        assert answer.json()["status"] == "NOT_ENOUGH_DATA" and answer.json()["low_paisa"] is None
    nobody = await client.get(
        "/v1/creators/price-range?format=SHORT_VIDEO&platform=youtube&handle=no-such-one",
        headers=auth_header(shop),
    )
    assert nobody.status_code == 404


# ------------------------------------------------------------- payment strip ---


def test_the_strip_is_the_last_twelve_from_five_on() -> None:
    at = datetime(2026, 12, 1, tzinfo=UTC)
    paid = [(at + timedelta(days=n), n != 2) for n in range(5)]
    assert payment_strip(paid[:4]) is None
    assert payment_strip(paid[::-1]) == [True, True, False, True, True]
    many = [(at + timedelta(days=n), n >= 3) for n in range(15)]
    assert payment_strip(many) == [True] * 12


async def test_a_statement_counts_once_its_answer_is_known(client: AsyncClient) -> None:
    now = utc_now()
    seller, creator = await plain_shop(), await plain_creator()

    def one(days_ago: float, state: StatementState, paid_after: float | None, amount: int) -> Any:
        issued = now - timedelta(days=days_ago)
        return MarketStatement(
            seller_tenant_id=seller,
            creator_tenant_id=creator,
            period_start=issued - timedelta(days=7),
            period_end=issued - timedelta(seconds=days_ago),
            due_at=issued + timedelta(days=3),
            created_at=issued,
            state=str(state),
            amount_paisa=amount,
            marked_at=None if paid_after is None else issued + timedelta(days=paid_after),
        )

    async with system_session("test: statements") as db:
        db.add_all(
            [
                one(70, StatementState.SETTLED, 1, 5_000),
                one(63, StatementState.SETTLED, 9, 5_000),  # late
                one(56, StatementState.SETTLED, 2, 5_000),
                one(49, StatementState.OVERDUE, None, 5_000),  # late: never paid
                one(42, StatementState.SETTLED, None, 0),  # nothing to pay: says nothing
                one(35, StatementState.DISPUTED, None, 5_000),  # nobody knows yet
                one(28, StatementState.PAID_MARKED, 1, 5_000),
                one(1, StatementState.OPEN, None, 5_000),  # still inside its days
            ]
        )
    async with system_session("test: trust") as db:
        trust = (await seller_trust(db, {seller}, {}, now))[str(seller)]
        assert trust["payment_strip"] is None  # four are known: not enough yet
        db.add(one(14, StatementState.SETTLED, 0.5, 5_000))
        await db.flush()
        trust = (await seller_trust(db, {seller}, {}, now))[str(seller)]
    assert trust["payment_strip"] == [True, False, True, False, True]
    assert "5000" not in str(trust) and trust["overdue_now"] is True


# ---------------------------------------------------------- a shop, a creator ---


async def test_a_creator_reads_a_shops_strip_and_what_its_deals_pay(client: AsyncClient) -> None:
    shop, creator = await _seller(client), await _ready(client)
    tenant = await _approve(shop)
    listing = await _deal(client, shop)
    await _project(listing["id"])
    strip = [True] * 5 + [False]
    async with system_session("test: the nightly numbers") as db:
        db.add(
            DiscoveryEntityStats(
                entity_type="SELLER",
                entity_id=str(tenant),
                params={"badges": ["PAYS_ON_TIME"], "payment_strip": strip},
            )
        )
    body = await client.get(f"/v1/network/brands/{tenant}", headers=auth_header(creator))
    assert body.status_code == 200, body.text
    card = body.json()
    assert card["payment_strip"] == strip and card["badges"] == ["PAYS_ON_TIME"]
    [deal] = card["deals"]
    assert deal["id"] == listing["id"] and deal["per_delivered_paisa"] > 0
    assert deal["display_price_paisa"] and deal["commission"] and "image_url" in deal


async def test_a_shop_sees_rates_with_hiring_off_and_cannot_hire(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    creator, handle = await _hireable(client, hire_fakes)
    path, head = f"/v1/network/creators/{handle}", auth_header(shop)
    on = (await client.get(path, headers=head)).json()
    assert on["hire_open"] is True and on["profile"] == on["channel"]
    public = f"/v1/public/creators/{handle}"
    seen = await client.get(public, headers={"X-Forwarded-For": "198.51.100.71"})
    assert seen.json()["channel"] is not None

    await set_flags([str(FlagKey.HIRE_ENABLED)], enabled=False)
    await _project_creator(creator)
    off = (await client.get(path, headers=head)).json()
    # What installed apps read stays as it was; the new field has the rates.
    assert off["channel"] is None and off["hire_open"] is False
    assert off["profile"]["rate_card"] == on["profile"]["rate_card"]
    assert off["profile"]["availability"]["status"] == "OPEN"
    found = await client.get(f"/v1/creators/explore?q={handle}", headers=head)
    [card] = found.json()["items"]
    assert card["hire_open"] is False and card["prices"] == {"SHORT_VIDEO": 300_000}
    # Logged out nothing changes: no rates while hiring is off.
    seen = await client.get(public, headers={"X-Forwarded-For": "198.51.100.72"})
    assert seen.status_code == 200 and seen.json()["channel"] is None
    assert "hire_open" not in seen.json() and "profile" not in seen.json()


async def test_a_creator_learns_how_many_shops_looked_from_five_on(client: AsyncClient) -> None:
    await set_flags([str(FlagKey.PRODUCT_EVENTS_ENABLED)])
    creator = await _ready(client)
    await _approve(creator)
    await _project_creator(creator)

    async def look(shop: dict[str, Any]) -> None:
        for _ in range(2):
            seen = await client.get(
                f"/v1/network/creators/{creator['handle']}", headers=auth_header(shop)
            )
            assert seen.status_code == 200, seen.text

    async def views() -> dict[str, Any]:
        body = await client.get("/v1/network/profile-views", headers=auth_header(creator))
        assert body.status_code == 200, body.text
        return body.json()

    for _ in range(4):
        await look(await _seller(client))
    test_shop = await _seller(client)
    await _approve(test_shop, test=True)
    await get_cache().delete(f"tenant:is_test:{test_shop['tenant_id']}")
    await look(test_shop)
    four = await views()
    assert four["shops"] is None and isinstance(four["suggested"], list)
    await look(await _seller(client))
    assert await views() == {"days": 7, "shops": 5, "suggested": []}
    denied = await client.get("/v1/network/profile-views", headers=auth_header(test_shop))
    assert denied.status_code == 403
