"""Analytics A-1: the A2 definitions, ``/market/seller/analytics`` (B2), the creator panel
(B3) and the CSV (B4)."""

from __future__ import annotations

import csv
import io
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.attribution.models import MarketOrderAttribution
from app.commissions.models import MarketCommission
from app.consignments.models import ConsignmentStatus
from app.core.clock import DHAKA
from app.db.session import system_session
from app.market import analytics as an
from app.market.analytics_report import platform_of_host, weekday_sat_first
from app.orders.models import Order
from tests.review_support import change, review
from tests.review_support import shop as other_shop
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _deal, _order, _ship_and_finish
from tests.test_market_supply import market_flags  # noqa: F401  (fixture)

URL = "/v1/market/seller/analytics"


# --------------------------------------------------------------------------- definitions


def test_delivery_rate_is_delivered_over_finished() -> None:
    t = an.Totals(orders=10, delivered=6, returned=2, cancelled=1)
    assert t.finished == 8 and t.on_way == 1
    assert t.rate == 7500
    # U12 (A2): a LOST, DAMAGED or FAILED parcel is finished and not delivered.
    lost = an.Totals(orders=10, delivered=6, returned=1, lost=1, cancelled=1)
    assert lost.finished == 8 and lost.on_way == 1 and lost.rate == 7500
    assert an.Totals(orders=3).rate is None  # nothing finished yet: no rate, not 0 %


def test_money_ratios() -> None:
    v = an.Totals(orders=4, delivered=4, sales_paisa=400_000, commission_paisa=40_000).view()
    assert v["back_per_taka_x100"] == 1000  # ৳10 back per ৳1
    assert v["cost_per_delivered_paisa"] == 10_000
    assert an.Totals().view()["back_per_taka_x100"] is None


def test_change_new_when_previous_is_zero_and_colours() -> None:
    assert an.change(5, 0) == {"pct": None, "points": None, "new": True, "good": None}
    assert an.change(0, 0)["new"] is False
    assert an.change(15, 10) == {"pct": 50, "points": None, "new": False, "good": True}
    # Lower commission or cost is green.
    assert an.change(8, 10, lower_is_better=True)["good"] is True
    assert an.change(12, 10, lower_is_better=True)["good"] is False
    assert an.change(9000, 8000, points=True)["points"] == 10
    assert an.change(None, 10)["pct"] is None


def test_period_edges_are_dhaka_days() -> None:
    # 00:30 in Dhaka on 15 Dec is 18:30 UTC on 14 Dec.
    now = datetime(2026, 12, 14, 18, 30, tzinfo=UTC)
    w = an.window(7, now)
    assert w.first_day == date(2026, 12, 9) and w.last_day == date(2026, 12, 15)
    assert w.start == datetime(2026, 12, 9, tzinfo=DHAKA)
    assert w.prev_start == datetime(2026, 12, 2, tzinfo=DHAKA)
    assert w.end == datetime(2026, 12, 16, tzinfo=DHAKA)
    assert an.dhaka_day_number(w.start) == an.dhaka_day_number(
        datetime(2026, 12, 9, 23, 59, tzinfo=DHAKA)
    )
    assert an.dhaka_day_number(w.start - timedelta(seconds=1)) == an.dhaka_day_number(w.start) - 1
    # 9 Dec 2026 is a Wednesday: Saturday-first index 4.
    assert weekday_sat_first(an.dhaka_day_number(w.start)) == 4


def test_quality_chips_in_order() -> None:
    assert an.chip(4, 4, 4, 6) == "TOO_EARLY"
    assert an.chip(8, 8, 5, 6) == "CHECK_RETURNS"  # 62.5 %
    assert an.chip(8, 8, 7, 6) == "STAR"  # 87.5 % and over the median
    assert an.chip(5, 5, 5, 6) == "PROMISING"  # 100 % but under the median
    assert an.chip(8, 10, 8, 6) == "STEADY"  # 80 %
    assert an.chip(6, 0, 0, 6) == "STEADY"  # nothing finished yet
    assert an.median([5, 9, 7]) == 7 and an.median([5, 9]) == 7 and an.median([]) is None


def test_referrer_hosts_map_to_platforms() -> None:
    assert platform_of_host("l.facebook.com") == "FACEBOOK"
    assert platform_of_host("m.facebook.com") == "FACEBOOK"
    assert platform_of_host("www.tiktok.com") == "TIKTOK"
    assert platform_of_host("youtu.be") == "YOUTUBE"
    assert platform_of_host(None) == "OTHER"


# --------------------------------------------------------------------------- insights


def _t(orders: int = 0, delivered: int = 0, returned: int = 0, sales: int = 0) -> an.Totals:
    return an.Totals(orders=orders, delivered=delivered, returned=returned, sales_paisa=sales)


def _facts(**over: Any) -> an.InsightFacts:
    base: dict[str, Any] = {
        "days": 30,
        "total": _t(40, 30, 6, 1_000_000),
        "creators": [],
        "code": _t(),
        "link": _t(),
        "best_slot": None,
        "districts": [],
        "quiet": [],
    }
    base.update(over)
    return an.InsightFacts(**base)


def _cf(orders: int, delivered: int, returned: int, sales: int, prev: int = 0) -> an.CreatorFacts:
    return an.CreatorFacts(uuid.uuid4(), "C", _t(orders, delivered, returned, sales), _t(prev))


def _codes(facts: an.InsightFacts) -> list[str]:
    return [i["code"] for i in an.insights(facts)]


def test_too_few_orders_gives_one_line() -> None:
    out = an.insights(_facts(total=_t(9, 9, 0, 100)))
    assert [i["code"] for i in out] == ["TOO_FEW"] and out[0]["action"]["days"] == 90
    assert an.insights(_facts(days=7, total=_t(9)))[0]["action"]["days"] == 30
    assert "TOO_FEW" not in _codes(_facts(total=_t(10, 8, 1, 100)))


def test_top_share_threshold() -> None:
    total = _t(10, 8, 1, 1_000)
    over = _facts(total=total, creators=[_cf(4, 3, 0, 300)])
    under = _facts(total=total, creators=[_cf(4, 3, 0, 299)])
    assert "TOP_SHARE" in _codes(over) and "TOP_SHARE" not in _codes(under)
    assert "TOP_SHARE" not in _codes(_facts(total=_t(9, 8, 1, 1_000), creators=[_cf(9, 8, 1, 900)]))


def test_code_vs_link_threshold() -> None:
    # code 10/10 = 100 %; link 92 % (gap 8) vs 93 % (gap 7), each with enough finished.
    over = _facts(code=_t(10, 10, 0), link=_t(25, 23, 2))
    under = _facts(code=_t(10, 10, 0), link=_t(100, 93, 7))
    assert "CODE_VS_LINK" in _codes(over) and "CODE_VS_LINK" not in _codes(under)
    few = _facts(code=_t(9, 9, 0), link=_t(25, 10, 15))
    assert "CODE_VS_LINK" not in _codes(few)


def test_best_time_needs_twenty_orders() -> None:
    assert "BEST_TIME" in _codes(_facts(total=_t(20, 10, 2), best_slot=(6, 3)))
    assert "BEST_TIME" not in _codes(_facts(total=_t(19, 10, 2), best_slot=(6, 3)))


def test_district_returns_threshold() -> None:
    total = _t(100, 80, 20)  # 80 %
    over = _facts(total=total, districts=[("Khulna", _t(8, 5, 3))])  # 62.5 %, 8 finished
    under_gap = _facts(total=total, districts=[("Khulna", _t(10, 71, 29))])  # 71 %
    under_n = _facts(total=total, districts=[("Khulna", _t(7, 4, 3))])  # 7 finished
    assert "DISTRICT_RETURNS" in _codes(over)
    assert "DISTRICT_RETURNS" not in _codes(under_gap)
    assert "DISTRICT_RETURNS" not in _codes(under_n)


def test_creator_check_threshold() -> None:
    assert "CREATOR_CHECK" in _codes(_facts(creators=[_cf(5, 3, 2, 0)]))  # 60 %
    assert "CREATOR_CHECK" not in _codes(_facts(creators=[_cf(4, 2, 2, 0)]))  # 4 finished
    assert "CREATOR_CHECK" not in _codes(_facts(creators=[_cf(8, 6, 2, 0)]))  # 75 %


def test_quiet_and_rising_and_three_at_most() -> None:
    quiet = _facts(quiet=[(uuid.uuid4(), "Q", 20)])
    assert "CREATOR_QUIET" in _codes(quiet)
    assert "RISING" in _codes(_facts(creators=[_cf(6, 6, 0, 0, prev=4)]))  # +50 %
    assert "RISING" not in _codes(_facts(creators=[_cf(5, 5, 0, 0, prev=4)]))  # +25 %
    assert "RISING" not in _codes(_facts(creators=[_cf(4, 4, 0, 0, prev=2)]))  # < 5 orders
    busy = _facts(
        total=_t(40, 30, 6, 1_000),
        creators=[_cf(20, 3, 7, 900, prev=2)],
        code=_t(10, 10, 0),
        link=_t(25, 20, 5),
        best_slot=(0, 0),
        quiet=[(uuid.uuid4(), "Q", 20)],
    )
    out = an.insights(busy)
    assert len(out) == 3 and [i["code"] for i in out] == ["TOP_SHARE", "CODE_VS_LINK", "BEST_TIME"]
    for item in out:
        assert set(item) == {"code", "params", "action"}


# --------------------------------------------------------------------------- seeding


async def _seed(
    deal: dict[str, Any],
    rows: list[dict[str, Any]],
) -> None:
    """Creator orders straight into the tables (orders, attributions, commissions)."""
    seller = uuid.UUID(str(deal["shop"]["tenant_id"]))
    creator = uuid.UUID(str(deal["creator"]["tenant_id"]))
    contract = uuid.UUID(str(deal["contract"]["id"]))
    listing = uuid.UUID(str(deal["contract"]["listing_id"]))
    orders, attributions, commissions = [], [], []
    now = datetime.now(UTC)
    for i, r in enumerate(rows):
        oid, aid = uuid.uuid4(), uuid.uuid4()
        at = r["at"]
        number = f"AN-{uuid.uuid4().hex[:10]}-{i}"
        orders.append(
            {
                "id": oid,
                "tenant_id": seller,
                "order_number": number,
                "client_id": uuid.uuid4(),
                "status": r.get("order_status", "CONFIRMED"),
                "channel": "MANUAL",
                "business_date": at.astimezone(DHAKA).date(),
                "created_at": at,
                "updated_at": now,
            }
        )
        attributions.append(
            {
                "id": aid,
                "seller_tenant_id": seller,
                "creator_tenant_id": r.get("creator", creator),
                "order_id": oid,
                "active_order_id": oid,
                "contract_id": r.get("contract", contract),
                "listing_id": r.get("listing", listing),
                "method": r.get("method", "CODE"),
                "evidence": {},
                "rule_version": 1,
                "status": "ACTIVE",
                "terms_version": 1,
                "terms_snapshot": {},
                "order_number": number,
                "order_created_at": at,
                "district": r.get("district", "Dhaka"),
                "items_summary": [],
                "item_revenue_paisa": r.get("revenue", 100_000),
                "last_consignment_status": r.get("status"),
                "created_at": at,
                "updated_at": now,
            }
        )
        if r.get("commission"):
            commissions.append(
                {
                    "id": uuid.uuid4(),
                    "seller_tenant_id": seller,
                    "creator_tenant_id": r.get("creator", creator),
                    "attribution_id": aid,
                    "contract_id": r.get("contract", contract),
                    "order_id": oid,
                    "state": r.get("commission_state", "EARNED"),
                    "commission_paisa": r["commission"],
                    "bonus_paisa": 0,
                    "terms_version": 1,
                    "created_at": at + timedelta(minutes=1),
                    "updated_at": now,
                }
            )
    async with system_session("test: seed analytics") as db:
        for table, values in (
            (Order.__table__, orders),
            (MarketOrderAttribution.__table__, attributions),
            (MarketCommission.__table__, commissions),
        ):
            for k in range(0, len(values), 1000):
                if values[k : k + 1000]:
                    await db.execute(sa.insert(table), values[k : k + 1000])
        await db.commit()
    if len(rows) > 1000:
        # A bulk insert into a near-empty test table leaves PostgreSQL without stats (a
        # cold plan took 29 s once); production tables are analysed by autovacuum.
        async with system_session("test: analyse") as db:
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                for name in ("orders", "market_order_attributions", "market_commissions"):
                    await db.execute(sa.text(f"ANALYZE {name}"))
                await db.commit()


def _days_ago(n: float) -> datetime:
    return datetime.now(UTC) - timedelta(days=n)


async def _uncache(deal: dict[str, Any]) -> None:
    """Drop the 5-minute page cache after seeding rows straight into the tables."""
    from app.api.v1.market_analytics import cache_key
    from app.common.cache import get_cache

    seller = uuid.UUID(str(deal["shop"]["tenant_id"]))
    for days in (7, 30, 90):
        await get_cache().delete(cache_key(seller, days, None))


# --------------------------------------------------------------------------- endpoints


@pytest.mark.usefixtures("market_flags")
async def test_report_counts_with_the_definitions(client: AsyncClient) -> None:
    deal = await _deal(client)
    shop = deal["shop"]
    empty = await client.get(URL, headers=auth_header(shop))
    assert empty.status_code == 200, empty.text
    body = empty.json()
    assert body["empty"] is True and body["current"]["orders"] == 0
    assert body["insights"][0]["code"] == "TOO_FEW"
    assert len(body["series"]) == 5  # 30 days → weeks

    await _seed(
        deal,
        [
            *[{"at": _days_ago(1), "status": "DELIVERED", "commission": 10_000} for _ in range(6)],
            *[
                {
                    "at": _days_ago(2),
                    "status": "RETURNED",
                    "commission": 10_000,
                    "commission_state": "VOID",
                    "district": "Khulna",
                }
                for _ in range(2)
            ],
            {"at": _days_ago(2), "status": "IN_TRANSIT"},
            {"at": _days_ago(2), "status": None, "order_status": "CANCELLED"},
            {
                "at": _days_ago(3),
                "status": "DELIVERED",
                "commission": 5_000,
                "commission_state": "SETTLED",
                "method": "REF_LINK",
            },
            # The previous period: 2 delivered.
            *[{"at": _days_ago(40), "status": "DELIVERED", "commission": 10_000} for _ in range(2)],
            # Outside both periods.
            {"at": _days_ago(70), "status": "DELIVERED", "commission": 10_000},
        ],
    )
    await _uncache(deal)
    got = await client.get(f"{URL}?days=30", headers=auth_header(shop))
    assert got.status_code == 200, got.text
    r = got.json()
    cur = r["current"]
    assert cur["orders"] == 11
    assert cur["delivered"] == 7 and cur["returned"] == 2 and cur["finished"] == 9
    assert cur["cancelled"] == 1 and cur["on_way"] == 1 and cur["lost"] == 0
    assert cur["delivery_rate_bps"] == round(7 * 10_000 / 9)
    assert cur["sales_paisa"] == 700_000
    # Commission on delivered orders only (the VOID ones on returns are not counted).
    assert cur["commission_paisa"] == 65_000
    assert cur["commission_paid_paisa"] == 5_000 and cur["commission_due_paisa"] == 60_000
    assert cur["back_per_taka_x100"] == round(700_000 * 100 / 65_000)
    assert r["previous"]["orders"] == 2 and r["previous"]["delivered"] == 2
    assert r["changes"]["delivered"]["pct"] == 250
    assert r["changes"]["commission_paisa"]["good"] is False  # more commission than before
    assert r["empty"] is False
    assert sum(p["orders"] for p in r["series"]) == 11
    # Each day of the chart adds up to the numbers above, and so do the days one period earlier.
    for rows, sums in ((r["daily"], cur), (r["daily_before"], r["previous"])):
        assert len(rows) == 30
        for key in ("orders", "sales_paisa", "commission_paisa"):
            assert sum(d[key] for d in rows) == sums[key], key
    assert r["daily"][-1]["day"] == r["last_day"] and r["daily"][0]["day"] == r["first_day"]
    assert r["daily_before"][-1]["day"] < r["first_day"]
    assert any(d["orders"] == 0 and d["sales_paisa"] == 0 for d in r["daily"])
    assert r["funnel"]["orders"] == 11 and r["funnel"]["people"] == 0
    assert r["funnel"]["orders_of_people_bps"] is None
    assert len(r["creators"]) == 1
    row = r["creators"][0]
    assert row["orders"] == 11 and row["chip"] in ("STAR", "STEADY", "PROMISING")
    assert row["code"] == deal["contract"]["promo_code"]["code"]
    methods = {m["key"]: m["orders"] for m in r["splits"]["method"]}
    assert methods == {"CODE": 10, "LINK": 1}
    assert {d["key"] for d in r["splits"]["district"]} == {"Dhaka", "Khulna"}
    assert sum(sum(row) for row in r["heatmap"]["cells"]) == 11
    assert r["heatmap"]["best"] is None  # under 20 orders
    assert r["listings"][0]["orders"] == 11 and r["listings"][0]["creators"] == 1
    assert next(i["code"] for i in r["insights"]) == "TOP_SHARE"
    # The overview counts the same way.
    ov = (await client.get("/v1/market/seller/overview?days=30", headers=auth_header(shop))).json()
    assert ov["current"]["orders"] == 11 and ov["current"]["delivered"] == 7
    assert ov["current"]["delivery_rate_bps"] == cur["delivery_rate_bps"]
    assert ov["current"]["commission_paisa"] == 65_000
    # 7 and 90 days, and a bad period.
    week = (await client.get(f"{URL}?days=7", headers=auth_header(shop))).json()
    assert len(week["series"]) == 7 and week["current"]["orders"] == 11
    quarter = (await client.get(f"{URL}?days=90", headers=auth_header(shop))).json()
    assert quarter["current"]["orders"] == 14 and len(quarter["series"]) == 13
    assert (await client.get(f"{URL}?days=14", headers=auth_header(shop))).status_code == 422


@pytest.mark.usefixtures("market_flags")
async def test_report_stays_within_its_round_trips(client: AsyncClient, settings: Any) -> None:
    """Every statement is ~180 ms from the API: the page took over 8 s at 25 of them."""
    from app.market.analytics_report import report

    deal = await _deal(client)
    seller = uuid.UUID(str(deal["shop"]["tenant_id"]))
    seen: list[str] = []

    async def count() -> int:
        async with system_session("test: report round trips") as db:
            assert db.bind is not None
            engine = db.bind.sync_engine  # type: ignore[union-attr]

            def record(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
                seen.append(statement)

            sa.event.listen(engine, "after_cursor_execute", record)
            try:
                seen.clear()
                body = await report(db, settings, seller, 30)
            finally:
                sa.event.remove(engine, "after_cursor_execute", record)
        assert body["empty"] is (len(seen) <= 2)
        return len([s for s in seen if s.lstrip().upper().startswith(("SELECT", "WITH"))])

    assert await count() <= 2  # no creator order yet: the first steps, at once
    await _seed(deal, [{"at": _days_ago(1), "status": "DELIVERED", "commission": 1_000}])
    assert await count() <= 13


@pytest.mark.usefixtures("market_flags")
async def test_lost_damaged_failed_are_finished_not_delivered(client: AsyncClient) -> None:
    """U12 (A2): a parcel that ended without a delivery is finished, never on the way."""
    deal = await _deal(client)
    await _seed(
        deal,
        [
            {"at": _days_ago(1), "status": "DELIVERED", "commission": 10_000},
            *[{"at": _days_ago(1), "status": s} for s in ("LOST", "DAMAGED", "FAILED")],
            {"at": _days_ago(1), "status": "IN_TRANSIT"},
        ],
    )
    await _uncache(deal)
    r = (await client.get(f"{URL}?days=7", headers=auth_header(deal["shop"]))).json()
    cur = r["current"]
    assert cur["orders"] == 5 and cur["delivered"] == 1 and cur["lost"] == 3
    assert cur["finished"] == 4 and cur["on_way"] == 1 and cur["cancelled"] == 0
    assert cur["delivery_rate_bps"] == 2500
    assert sum(p["lost"] for p in r["series"]) == 3
    ov = (
        await client.get("/v1/market/seller/overview?days=7", headers=auth_header(deal["shop"]))
    ).json()
    assert ov["current"]["delivery_rate_bps"] == 2500


@pytest.mark.usefixtures("market_flags")
async def test_period_edge_in_dhaka_time(client: AsyncClient) -> None:
    deal = await _deal(client)
    w = an.window(7)
    await _seed(
        deal,
        [
            {"at": w.start, "status": "DELIVERED"},
            {"at": w.start - timedelta(seconds=1), "status": "DELIVERED"},
        ],
    )
    r = (await client.get(f"{URL}?days=7", headers=auth_header(deal["shop"]))).json()
    assert r["current"]["orders"] == 1 and r["previous"]["orders"] == 1
    assert r["series"][0]["orders"] == 1 and r["series"][0]["start"] == w.first_day.isoformat()
    assert r["changes"]["delivered"] == {"pct": 0, "points": None, "new": False, "good": None}


@pytest.mark.usefixtures("market_flags")
async def test_previous_zero_shows_new(client: AsyncClient) -> None:
    deal = await _deal(client)
    await _seed(deal, [{"at": _days_ago(1), "status": "DELIVERED", "commission": 1_000}])
    r = (await client.get(f"{URL}?days=7", headers=auth_header(deal["shop"]))).json()
    assert r["changes"]["sales_paisa"]["new"] is True
    assert r["changes"]["sales_paisa"]["pct"] is None


@pytest.mark.usefixtures("market_flags")
async def test_listing_filter_and_another_sellers_rows_never_leak(client: AsyncClient) -> None:
    mine = await _deal(client)
    theirs = await _deal(client)
    await _seed(mine, [{"at": _days_ago(1), "status": "DELIVERED"} for _ in range(3)])
    await _seed(theirs, [{"at": _days_ago(1), "status": "DELIVERED"} for _ in range(5)])
    r = (await client.get(URL, headers=auth_header(mine["shop"]))).json()
    assert r["current"]["orders"] == 3
    assert [c["creator_tenant_id"] for c in r["creators"]] == [str(mine["creator"]["tenant_id"])]
    own = mine["contract"]["listing_id"]
    filtered = await client.get(f"{URL}?listing_id={own}", headers=auth_header(mine["shop"]))
    assert filtered.status_code == 200 and filtered.json()["listing"]["id"] == own
    other = theirs["contract"]["listing_id"]
    assert (
        await client.get(f"{URL}?listing_id={other}", headers=auth_header(mine["shop"]))
    ).status_code == 404
    panel = await client.get(
        f"{URL}/creators/{theirs['creator']['tenant_id']}", headers=auth_header(mine["shop"])
    )
    assert panel.status_code == 404
    csv_text = (await client.get(f"{URL}/export.csv", headers=auth_header(mine["shop"]))).text
    assert len(list(csv.reader(io.StringIO(csv_text)))) == 4
    # A creator cannot read a seller's analytics.
    assert (await client.get(URL, headers=auth_header(mine["creator"]))).status_code == 403


@pytest.mark.usefixtures("market_flags")
async def test_csv_has_no_personal_data(client: AsyncClient, db: Any, settings: Any) -> None:
    deal = await _deal(client)
    code = deal["contract"]["promo_code"]["code"]
    made = await _order(client, deal, code=code, phone="01711122233")
    assert made.status_code == 201, made.text
    await _ship_and_finish(
        db, settings, deal, made.json()["order"]["id"], ConsignmentStatus.DELIVERED
    )
    got = await client.get(f"{URL}/export.csv?days=7", headers=auth_header(deal["shop"]))
    assert got.status_code == 200, got.text
    assert got.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(got.text)))
    assert rows[0] == [
        "date",
        "order_number",
        "listing",
        "creator",
        "code",
        "how",
        "district",
        "status",
        "sale_bdt",
        "commission_bdt",
    ]
    assert len(rows) == 2 and rows[1][4] == code and rows[1][7] == "DELIVERED"
    assert rows[1][5] == "CODE" and float(rows[1][9]) > 0
    for secret in ("Karim", "01711122233", "1711122233", "House 3", "Mirpur"):
        assert secret not in got.text


@pytest.mark.usefixtures("market_flags")
async def test_creator_panel(client: AsyncClient) -> None:
    deal = await _deal(client)
    creator = deal["creator"]["tenant_id"]
    await _seed(
        deal,
        [{"at": _days_ago(2), "status": "DELIVERED", "district": "Sylhet"} for _ in range(3)]
        + [{"at": _days_ago(1), "status": "RETURNED", "method": "REF_LINK"}],
    )
    got = await client.get(f"{URL}/creators/{creator}?days=30", headers=auth_header(deal["shop"]))
    assert got.status_code == 200, got.text
    p = got.json()
    assert len(p["daily"]) == 30 and sum(d["orders"] for d in p["daily"]) == 4
    assert p["districts"][0]["key"] == "Sylhet"
    assert {m["key"] for m in p["methods"]} == {"CODE", "LINK"}
    assert p["story"] is None  # no post: never a made-up story
    assert p["your_rating"] is None
    assert p["totals"]["delivered"] == 3 and p["totals"]["returned"] == 1

    # Your own reviews, by the one rule: shown and not removed, whoever else wrote.
    pair = (uuid.UUID(str(deal["shop"]["tenant_id"])), uuid.UUID(str(creator)))
    await review(*pair, stars=5)
    gone = await review(*pair, stars=2)
    await review(*pair, stars=1, shown=False)
    await review(await other_shop(), pair[1], stars=1)

    async def your_rating() -> Any:
        path = f"{URL}/creators/{creator}?days=30"
        panel = await client.get(path, headers=auth_header(deal["shop"]))
        return panel.json()["your_rating"]

    assert await your_rating() == {"stars": 3.5, "count": 2}
    await change(gone, moderation_state="REMOVED")
    assert await your_rating() == {"stars": 5.0, "count": 1}


@pytest.mark.usefixtures("market_flags")
async def test_five_thousand_orders_stay_fast(client: AsyncClient, settings: Any) -> None:
    deal = await _deal(client)
    statuses = ["DELIVERED"] * 7 + ["RETURNED", "IN_TRANSIT", None]
    districts = ["Dhaka", "Chattogram", "Khulna", "Sylhet", "Rajshahi", "Barishal", "Rangpur"]
    await _seed(
        deal,
        [
            {
                "at": _days_ago(i % 85 + (i % 24) / 24),
                "status": statuses[i % len(statuses)],
                "district": districts[i % len(districts)],
                "method": "CODE" if i % 3 else "REF_LINK",
                "commission": 5_000,
            }
            for i in range(5000)
        ],
    )
    from app.api.v1.market_analytics import cache_key
    from app.common.cache import get_cache

    seller = uuid.UUID(str(deal["shop"]["tenant_id"]))
    took = []
    for _ in range(3):
        await get_cache().delete(cache_key(seller, 90, None))
        started = time.perf_counter()
        got = await client.get(f"{URL}?days=90", headers=auth_header(deal["shop"]))
        took.append(time.perf_counter() - started)
        assert got.status_code == 200, got.text
        assert got.json()["cached"] is False
    assert got.json()["current"]["orders"] == 5000
    # The page target is p95 < 800 ms in production; the test machine gets headroom.
    print("analytics 5000 orders, seconds:", [round(t, 3) for t in took])
    assert sorted(took)[1] < 3.0, took
    cached = await client.get(f"{URL}?days=90", headers=auth_header(deal["shop"]))
    assert cached.json()["cached"] is True
    csv_rows = (
        await client.get(f"{URL}/export.csv?days=90", headers=auth_header(deal["shop"]))
    ).text.count("\n")
    assert csv_rows == 5001
