"""Seller final, S2: the first screen in one call, the orders from creators, what the shop
owes, and which creators a shop meets at all."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient

from app.commissions.models import MarketCommission
from app.common.feature_flags import FeatureFlag, FlagKey
from app.consignments.models import Consignment, ConsignmentStatus
from app.core.clock import DHAKA, utc_now
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.disputes.models import MarketDispute
from app.market import last_home
from app.market.models import SellerMarketSettings
from app.market.seller_home import SHOP_STEPS, needs, setup, start
from app.market_ledger.models import MarketStatement
from app.market_ledger.owed import Owed, days_late, split
from app.orders.models import Order
from app.tenants.models import Tenant
from tests.hire_support import set_flags
from tests.test_auth_flow import auth_header
from tests.test_market_analytics import _days_ago, _seed
from tests.test_market_attribution import _deal
from tests.test_market_deals import _live, _ready, _take
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_perf_home import _get, reads  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("market_flags")
HOME = "/market/seller-home"
ORDERS = "/market/seller-orders"
NOW = datetime(2027, 1, 7, 6, 0, tzinfo=UTC)


async def _read(client: AsyncClient, who: Any, path: str) -> Any:
    answer = await client.get(f"/v1{path}", headers=auth_header(who))
    assert answer.status_code == 200, answer.text
    return answer.json()


# ------------------------------------------------------------------ rules ---


def _owed(kind: str, days: float, amount: int, name: str = "Rima") -> Owed:
    return Owed(
        kind=kind,
        id=uuid.uuid4(),
        hire_id=uuid.uuid4() if kind == "JOB" else None,
        creator_tenant_id=uuid.uuid5(uuid.NAMESPACE_DNS, name),
        amount_paisa=amount,
        due_at=NOW + timedelta(days=days),
        name=name,
        handle=name.lower(),
    )


def test_what_needs_you_comes_in_one_order_with_every_kind_of_row() -> None:
    """D5: draft, late money, due money, orders, requests, messages, reviews."""
    draft = SimpleNamespace(
        state="IN_REVIEW",
        due_at=NOW + timedelta(hours=20),
        display_name="Farah",
        handle="farah",
        avatar_key=None,
        hire_id=uuid.uuid4(),
        title="Reel",
    )
    who = SimpleNamespace(
        display_name="Tania",
        handle="tania",
        avatar_key=None,
        title_en="Scarf",
        title_bn=None,
        channel_stats=[{"platform": "youtube", "median_views": 42_000}],
    )
    late, soon = _owed("WEEK", -6, 45_600, "Samira"), _owed("WEEK", 1, 97_200, "Farah")
    numbers = {
        "to_check": 1,
        "to_call": 2,
        "to_send": 4,
        "requests": 3,
        "samples": 1,
        "bids": 2,
        "unread": 5,
        "problems": 1,
    }
    rows = needs(
        now=NOW,
        numbers=numbers,
        draft_rows=[draft],
        problem=SimpleNamespace(statement_id=late.id, respond_by=soon.due_at, **vars(who)),
        owed=[late, _owed("JOB", -1, 10_000), soon, _owed("WEEK", 2, 91_200, "Maya")],
        bill=SimpleNamespace(id=uuid.uuid4(), amount_paisa=41_640, due_at=NOW + timedelta(days=9)),
        request=who,
        sample=who,
        unread_from="Maya",
        reviews=2,
    )
    assert [r["kind"] for r in rows] == [
        *("DRAFT", "PROBLEM", "PAY", "PAY_JOB", "PAY", "BILL", "CHECK", "CALL", "SEND"),
        *("REQUEST", "SAMPLE", "BID", "MESSAGE", "REVIEW"),
    ]
    assert (rows[1]["count"], rows[1]["name"], rows[1]["due_at"]) == (1, "Tania", soon.due_at)
    assert (rows[2]["name"], rows[2]["days_late"], rows[2]["id"]) == ("Samira", 6, late.id)
    # Two creators in one row: their sum, the first due date, and nobody to open.
    assert (rows[4]["count"], rows[4]["amount_paisa"], rows[4]["due_at"], rows[4]["id"]) == (
        2,
        188_400,
        soon.due_at,
        None,
    )
    assert (rows[9]["count"], rows[9]["views"], rows[9]["title_en"]) == (3, 42_000, "Scarf")
    assert rows[12]["name"] == "Maya" and rows[13]["count"] == 2
    assert needs(now=NOW, numbers={}) == []


def test_a_day_late_starts_the_dhaka_day_after() -> None:
    due = datetime(2027, 1, 5, 4, 0, tzinfo=UTC)  # 10:00 in Dhaka
    assert days_late(due, due) == 0
    assert days_late(due, due + timedelta(hours=1)) == 1
    midnight = datetime(2027, 1, 7, tzinfo=DHAKA)
    assert days_late(due, midnight - timedelta(seconds=1)) == 1
    assert days_late(due, midnight) == 2
    parts = split([_owed("WEEK", -2, 100), _owed("JOB", 0, 50)], NOW)
    assert (parts["late"]["count"], parts["due"]["amount_paisa"]) == (1, 50)
    assert split([], NOW)["late"]["due_at"] is None


def test_the_shop_page_reaches_a_hundred_and_the_tick_waits_for_the_rest() -> None:
    assert sum(gain for _key, gain in SHOP_STEPS) == 100
    tenant = Tenant(name="Nila", network_status="NONE")
    empty = setup(tenant, None)
    assert empty["score"] == 10  # only the name of the sign-up
    assert next(s for s in empty["steps"] if s["key"] == "blue_tick")["locked"]
    shop = SellerMarketSettings(
        logo_key="market/l.png",
        facebook_page="facebook.com/nila",
        shop_category="fashion",
        whatsapp_number_enc="x",
        about_bn="শাড়ি",
        cover_key="market/c.png",
        city="Dhaka",
    )
    almost = setup(tenant, shop)
    tick = next(s for s in almost["steps"] if s["key"] == "blue_tick")
    assert (almost["score"], tick["locked"], tick["waiting"]) == (90, False, False)
    tenant.network_status = "REQUESTED"
    assert next(s for s in setup(tenant, shop)["steps"] if s["key"] == "blue_tick")["waiting"]
    tenant.network_status = "APPROVED"
    assert setup(tenant, shop)["score"] == 100

    ready = setup(tenant, shop)
    first = start(ready, posted=1, invited=2, works=False)
    assert first["new_shop"] and [s["done"] for s in first["steps"]] == [True, True, True, False]
    assert not start(ready, posted=1, invited=3, works=False)["new_shop"]
    assert not start(empty, posted=0, invited=0, works=True)["new_shop"]


# ------------------------------------------------------------------- Home ---


async def test_the_shop_page_says_how_ready_it_is_as_home_does(client: AsyncClient) -> None:
    who = await _seller(client)
    home = (await _read(client, who, HOME))["setup"]
    page = await _read(client, who, "/market/settings")
    assert page["setup"] == home
    half = await client.patch(
        "/v1/market/settings",
        json={"city": "Dhaka", "about_en": "Hand made sarees"},
        headers=auth_header(who),
    )
    assert half.status_code == 200, half.text
    done = {step["key"] for step in half.json()["setup"]["steps"] if step["done"]}
    assert {"city", "about"} <= done
    # The answer of a save counts what the save changed.
    before = {step["key"] for step in home["steps"] if step["done"]}
    gains = {step["key"]: step["gain"] for step in home["steps"]}
    assert half.json()["setup"]["score"] == home["score"] + sum(gains[key] for key in done - before)
    assert (await _read(client, who, HOME))["setup"] == half.json()["setup"]
    # What our team asked to change is said only while it is open.
    async with system_session("test") as db:
        tenant = await db.get(Tenant, uuid.UUID(who["tenant_id"]))
        assert tenant is not None
        tenant.network_status = "DECLINED"
        tenant.network_reason = "The page does not open"
    asked = (await _read(client, who, "/market/settings"))["setup"]
    assert (asked["status"], asked["reason"]) == ("DECLINED", "The page does not open")


async def test_the_shops_own_page_opens_while_browsing_is_off(client: AsyncClient) -> None:
    who = await _seller(client)
    async with system_session("test") as db:
        db.add(FeatureFlag(key=FlagKey.CREATOR_EXPLORE_ENABLED.value, enabled=False))
    assert (await _read(client, who, "/network/my-shop"))["name"]
    closed = await client.get("/v1/creators/explore", headers=auth_header(who))
    assert closed.status_code == 403, closed.text


async def test_a_new_shop_sees_its_first_steps_and_real_creators(client: AsyncClient) -> None:
    creator = await _ready(client, "Nadia New")
    shop = await _seller(client)
    home = await _read(client, shop, HOME)
    assert home["start"]["new_shop"] and home["needs"] == [] and home["totals"] is None
    assert home["setup"]["score"] < 100 and home["in_market"] is True
    assert len(home["creators"]) <= 3
    assert len({c["handle"] for c in home["creators"]}) == len(home["creators"])
    assert all(c["avatar_urls"] == [] and not c["invited"] for c in home["creators"])
    refused = await client.get(f"/v1{HOME}", headers=auth_header(creator))
    assert refused.status_code == 403


async def test_an_ended_product_keeps_its_step_but_is_nothing_to_sell(client: AsyncClient) -> None:
    shop = await _seller(client)
    none = {"live": 0, "paused": 0, "review": 0, "drafts": 0}
    assert (await _read(client, shop, HOME))["selling"] == none
    listing = (await _live(client, shop))["id"]

    async def after(action: str | None) -> tuple[bool, dict[str, int]]:
        if action:
            done = await client.post(
                f"/v1/market/listings/{listing}/{action}", json={}, headers=auth_header(shop)
            )
            assert done.status_code == 200, done.text
        home = await _read(client, shop, HOME)
        return {s["key"]: s["done"] for s in home["start"]["steps"]}["product"], home["selling"]

    assert await after(None) == (True, none | {"live": 1})
    assert await after("pause") == (True, none | {"paused": 1})
    assert await after("resume") == (True, none | {"live": 1})
    # It was posted once: that stays true. Creators cannot be invited to it any more.
    assert await after("end") == (True, none)


async def test_home_counts_what_the_lists_show_and_another_shop_sees_nothing(
    client: AsyncClient,
    reads: list[str],  # noqa: F811
) -> None:
    deal = await _deal(client)
    shop = deal["shop"]
    tenant = uuid.UUID(str(shop["tenant_id"]))
    await _seed(
        deal,
        [
            {"at": _days_ago(1), "status": None, "order_status": "DRAFT"},
            {"at": _days_ago(2), "status": None},
            {"at": _days_ago(40), "status": None},
            {"at": _days_ago(3), "status": "DELIVERED", "commission": 10_000},
            {"at": _days_ago(4), "status": "RETURNED"},
        ],
    )
    asks = await _live(client, shop, deal_mode="APPROVAL")
    applied = await client.post(
        f"/v1/market/listings/{asks['id']}/apply",
        json={},
        headers=auth_header(await _ready(client, "Tania Asks")),
    )
    assert applied.status_code == 201, applied.text
    now = utc_now()
    async with system_session("test: what a shop owes") as db:
        db.add_all(
            MarketStatement(
                seller_tenant_id=tenant,
                creator_tenant_id=uuid.UUID(str(deal["creator"]["tenant_id"])),
                period_start=now - timedelta(days=7 * (i + 2)),
                period_end=now - timedelta(days=7 * (i + 1)),
                amount_paisa=amount,
                state=state,
                due_at=now + timedelta(days=due),
            )
            for i, (amount, state, due) in enumerate(
                [(45_600, "OVERDUE", -6), (97_200, "OPEN", 1), (60_000, "SETTLED", -9)]
            )
        )
        # The creator's word waits for the shop; its own word, and one it answered, do not.
        db.add_all(
            MarketDispute(
                seller_tenant_id=tenant,
                creator_tenant_id=uuid.UUID(str(deal["creator"]["tenant_id"])),
                kind="NON_PAYMENT",
                state=state,
                opened_by_side=side,
                summary="Nothing came",
                respond_by=now + timedelta(days=3),
            )
            for side, state in (("CREATOR", "OPEN"), ("SELLER", "OPEN"), ("CREATOR", "RESPONDED"))
        )

    _, base = await _get(client, reads, shop, "/early-access")
    home, n = await _get(client, reads, shop, HOME)
    # The shop, the numbers, a problem, who asked, the money, reviews, 30 days, the creators.
    assert n - base <= 15, n - base
    kinds = {r["kind"]: r for r in home["needs"]}
    assert [r["kind"] for r in home["needs"]][:6] == [
        *("PROBLEM", "PAY", "PAY", "CALL", "SEND", "REQUEST"),
    ]
    assert (kinds["PROBLEM"]["count"], kinds["PROBLEM"]["handle"]) == (1, deal["creator"]["handle"])
    assert home["needs"][1]["days_late"] == 6 and home["needs"][1]["amount_paisa"] == 45_600
    assert kinds["REQUEST"]["name"] == "Tania Asks" and kinds["REQUEST"]["count"] == 1
    assert not home["start"]["new_shop"]  # it works with a creator already

    # Each number is the length of the list it leads to.
    for kind, step in (("CALL", "confirm"), ("SEND", "ship")):
        listed = await _read(client, shop, f"{ORDERS}?status={step}&range=all")
        assert kinds[kind]["count"] == len(listed["items"]) == listed["counts"][step]["count"]
    counts = await _read(client, shop, "/market/seller/counts")
    assert (counts["work"], counts["payments"]) == (1, 2)
    money = await _read(client, shop, "/market/money/summary")
    assert money["late"]["amount_paisa"] + money["due"]["amount_paisa"] == 142_800
    listed = await _read(client, shop, "/market/statements?state=open,overdue")
    assert len(listed["items"]) == counts["payments"]
    totals = home["totals"]
    report = await _read(client, shop, "/market/seller/overview?days=30")
    assert totals["orders"] == report["current"]["orders"] == 4
    assert (totals["delivered"], totals["sales_paisa"], totals["back_per_taka_x100"]) == (
        1,
        100_000,
        1000,
    )
    assert len(totals["series"]) == 30
    assert sum(day["sales_paisa"] for day in totals["series"]) == 100_000
    # D7: who already works with the shop is not offered again.
    assert deal["creator"]["handle"] not in {c["handle"] for c in home["creators"]}

    other = await _seller(client)
    theirs = await _read(client, other, HOME)
    assert theirs["needs"] == [] and theirs["totals"] is None
    empty = await _read(client, other, f"{ORDERS}?range=all")
    assert empty["items"] == [] and empty["total"] == 0 and empty["creators"] == []
    nothing = await _read(client, other, "/market/money/summary")
    assert (
        nothing["late"]["count"] == nothing["due"]["count"] == nothing["paid"]["total_paisa"] == 0
    )


@pytest_asyncio.fixture(name="search_on")
async def search_on_fixture() -> AsyncIterator[None]:
    """Creator search is open for a shop with hires on."""
    key = str(FlagKey.HIRE_ENABLED)
    await set_flags([key])
    try:
        yield
    finally:
        async with system_session("test cleanup: creator search") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))


@pytest.mark.usefixtures("search_on")
async def test_unfinished_and_test_creators_are_in_no_list(client: AsyncClient) -> None:
    shop = await _seller(client)
    seen, no_photo, sample = [await _ready(client, n) for n in ("Has All", "No Photo", "Sample")]
    async with system_session("test: an unfinished and a test creator") as db:
        for creator, table, values in (
            (no_photo, CreatorProfile, {"avatar_key": None}),
            (sample, Tenant, {"is_test": True}),
        ):
            key = CreatorProfile.tenant_id if table is CreatorProfile else Tenant.id
            await db.execute(
                sa.update(table).where(key == uuid.UUID(str(creator["tenant_id"]))).values(**values)
            )
        from app.market.projections import sync_creator

        for creator in (seen, no_photo, sample):
            await sync_creator(db, uuid.UUID(str(creator["tenant_id"])))
        from app.creator_profiles import explore

        found = {r.handle for r in await explore.load(db, exclude_test=True)}
        asked = {r.handle for r in await explore.load(db, handles=[no_photo["handle"]])}
    assert seen["handle"] in found
    assert not {no_photo["handle"], sample["handle"]} & found
    assert asked == {no_photo["handle"]}  # a page opened by its link stays open
    listed = await _read(client, shop, "/discovery/creators/recommended?limit=50")
    handles = {c["handle"] for c in listed["items"]}
    assert not {no_photo["handle"], sample["handle"]} & handles
    # A test creator is nowhere for a real shop, its own page and the comparison included.
    found = await _read(client, shop, "/creators/explore?limit=48")
    assert sample["handle"] not in {c["handle"] for c in found["items"]}
    both = await _read(client, shop, f"/creators/compare?ids={seen['handle']},{sample['handle']}")
    assert [c["handle"] for c in both["items"]] == [seen["handle"]]
    assert both["items"][0]["videos"] == 0
    page = await client.get(f"/v1/network/creators/{sample['handle']}", headers=auth_header(shop))
    assert page.status_code == 404, page.text
    # The app says which workspace is the test one.
    told = {who["handle"]: (await _read(client, who, "/me"))["tenants"] for who in (seen, sample)}
    assert [t["is_test"] for t in told[seen["handle"]]] == [False]
    assert [t["is_test"] for t in told[sample["handle"]]] == [True]


async def test_the_usual_commission_needs_twenty_products(client: AsyncClient) -> None:
    from app.market.models import MarketListing, MarketPublicListing

    shop = await _seller(client)
    first = await _live(client, shop)
    category = f"c{uuid.uuid4().hex[:10]}"
    path = f"/market/usual-commission?category={category}"

    async def add(rates: list[int]) -> None:
        async with system_session("test: public rates") as db:
            like = await db.get(MarketListing, uuid.UUID(first["id"]))
            assert like is not None
            columns = {
                c.key: getattr(like, c.key) for c in sa.inspect(MarketListing).mapper.column_attrs
            }
            for rate in rates:
                key = uuid.uuid4()
                db.add(MarketListing(**columns | {"id": key, "slug": key.hex}))
                db.add(
                    MarketPublicListing(
                        id=key,
                        slug=key.hex,
                        seller_name="Shop",
                        title_en="Bag",
                        category=category,
                        display_price_paisa=100_000,
                        commission_display={"basis": "PERCENT", "rate_bps": rate},
                        deal_mode="OPEN",
                    )
                )

    await add([1_000] * 10 + [1_200] * 9)
    few = await _read(client, shop, path)
    assert (few["products"], few["low_bps"], few["high_bps"]) == (None, None, None)
    await add([1_500] * 9)
    usual = await _read(client, shop, path)
    assert (usual["products"], usual["low_bps"], usual["high_bps"]) == (28, 1_000, 1_500)


# ----------------------------------------------------------------- orders ---


async def test_seller_orders_filter_page_and_count(client: AsyncClient) -> None:
    deal = await _deal(client)
    second = await _ready(client, "Farah Second")
    contract = (await _take(client, second, deal["listing"])).json()
    midnight = datetime.now(DHAKA).replace(hour=0, minute=0, second=0, microsecond=0)
    edge = midnight - timedelta(days=6)  # the first moment of a 7-day range
    await _seed(
        deal,
        [
            {"at": edge.astimezone(UTC), "status": None},
            {"at": (edge - timedelta(seconds=1)).astimezone(UTC), "status": None},
            {"at": _days_ago(1), "status": None, "commission": 12_000},
            {
                "at": _days_ago(2),
                "status": None,
                "creator": uuid.UUID(str(second["tenant_id"])),
                "contract": uuid.UUID(str(contract["id"])),
                "commission": 9_000,
                "commission_state": "VOID",
            },
        ],
    )
    shop = deal["shop"]
    tenant = uuid.UUID(str(shop["tenant_id"]))
    async with system_session("test: a parcel that came back") as db:
        theirs = await db.scalar(
            sa.select(Order.id)
            .where(Order.tenant_id == tenant)
            .order_by(Order.created_at.desc())
            .offset(1)
            .limit(1)
        )
        row = Consignment(tenant_id=tenant, order_id=theirs, merchant_reference=uuid.uuid4().hex)
        row.status = str(ConsignmentStatus.RETURNED)
        db.add(row)

    week = await _read(client, shop, f"{ORDERS}?range=7")
    assert week["total"] == 3 and week["counts"]["ship"]["count"] == 2  # Dhaka midnight
    assert [o["step"] for o in week["items"]] == ["ship", "returned", "ship"]
    assert [o["commission_paisa"] for o in week["items"]] == [12_000, 0, None]
    async with system_session("test: the newest one is still on its way") as db:
        await db.execute(
            sa.update(MarketCommission)
            .where(
                MarketCommission.seller_tenant_id == tenant,
                MarketCommission.commission_paisa == 12_000,
            )
            .values(
                state="PENDING",
                commission_paisa=0,
                expected_quote={"commission_paisa": 11_000, "bonus_paisa": 500, "estimate": True},
            )
        )
    moving = await _read(client, shop, f"{ORDERS}?range=7")
    assert [o["commission_paisa"] for o in moving["items"]] == [11_500, 0, None]
    everything = await _read(client, shop, f"{ORDERS}?range=all&limit=3")
    assert everything["total"] == 4 and len(everything["items"]) == 3
    assert {c["name"] for c in everything["creators"]} == {"Rima Styles", "Farah Second"}
    rest = await _read(
        client, shop, f"{ORDERS}?range=all&limit=3&cursor={everything['next_cursor']}"
    )
    assert len(rest["items"]) == 1 and rest["next_cursor"] is None and rest["creators"] == []

    hers = await _read(client, shop, f"{ORDERS}?creator={second['handle']}&status=ship")
    assert hers["items"] == [] and hers["counts"]["returned"]["count"] == 1
    number = week["items"][0]["order_number"]
    found = await _read(client, shop, f"{ORDERS}?q={number}")
    assert [o["order_number"] for o in found["items"]] == [number]
    refused = await client.get(f"/v1{ORDERS}?status=nope", headers=auth_header(shop))
    assert refused.status_code == 422


# ------------------------------------------------------------------ money ---


async def test_paid_weeks_count_payments_and_jobs_in_dhaka_weeks(client: AsyncClient) -> None:
    from app.api.v1.market_money import _paid_by_week

    deal = await _deal(client)
    seller = uuid.UUID(str(deal["shop"]["tenant_id"]))
    creator = uuid.UUID(str(deal["creator"]["tenant_id"]))
    # Thursday 7 January: the week began on Friday 1 January, 00:00 in Dhaka.
    friday = datetime(2027, 1, 1, tzinfo=DHAKA).astimezone(UTC)
    async with system_session("test: paid weeks") as db:
        for i, (at, amount) in enumerate(
            [
                (friday, 1_000),
                (friday - timedelta(seconds=1), 200),
                (friday - timedelta(days=77), 30),
                (friday - timedelta(days=77, seconds=1), 4),  # older than twelve weeks
            ]
        ):
            db.add(
                MarketStatement(
                    seller_tenant_id=seller,
                    creator_tenant_id=creator,
                    period_start=at - timedelta(days=7 + i),
                    period_end=at - timedelta(days=i),
                    amount_paisa=amount,
                    state="PAID_MARKED",
                    marked_at=at,
                    due_at=at,
                )
            )
        await db.flush()
        paid = await _paid_by_week(db, seller, NOW)
        await db.rollback()
    amounts = [w["amount_paisa"] for w in paid["weeks"]]
    assert len(amounts) == 12 and paid["weeks"][-1]["start"] == "2027-01-01"
    assert (amounts[-1], amounts[-2], amounts[0]) == (1_000, 200, 30)
    assert (paid["total_paisa"], paid["month_paisa"]) == (1_230, 1_000)


async def test_the_last_home_is_shown_until_the_shop_changes_something(
    client: AsyncClient, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(type(settings), "read_cache_ttl", property(lambda s: 30))
    deal = await _deal(client)
    shop, last = deal["shop"], f"{HOME}/last"
    assert await _read(client, shop, last) is None
    home = await _read(client, shop, HOME)
    assert await _read(client, shop, last) == home

    # Only for the role it was read with, and never another shop's.
    tenant = uuid.UUID((await _read(client, shop, "/me"))["tenant_id"])
    assert await last_home.read(settings, tenant, "VIEWER") is None
    other = await _seller(client)
    assert await _read(client, other, last) is None

    # A change made in the shop: nobody sees their own change undone.
    about = {"about_en": "We sell scarves."}
    saved = await client.patch("/v1/market/settings", headers=auth_header(shop), json=about)
    assert saved.status_code == 200, saved.text
    assert await _read(client, shop, last) is None

    # A cache that is down costs the speed, not the page.
    class Down:
        async def get(self, key: str) -> str:
            raise ConnectionError

        set = delete = get

    monkeypatch.setattr(last_home, "get_cache", lambda _settings: Down())
    assert await _read(client, shop, last) is None
    assert (await _read(client, shop, HOME))["shop_name"] == home["shop_name"]


async def test_a_new_shops_first_steps_are_never_the_old_ones(
    client: AsyncClient, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(type(settings), "read_cache_ttl", property(lambda s: 30))
    shop = await _seller(client)
    assert (await _read(client, shop, HOME))["start"]["new_shop"]
    assert await _read(client, shop, f"{HOME}/last") is None
