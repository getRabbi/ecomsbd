"""V6 WP-H1.4: seller Explore, shortlists, compare (spec §3.2; gate G-H1).

Pure filters and sorts on fixed rows; then the API over the public projection:
an unproven or unpublished number never shows as verified, advanced filters are a
plan entitlement, shortlists are the seller's own, a hidden creator drops out.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient

from app.creator_profiles.explore import (
    Filters,
    Row,
    _delivered,
    _price,
    format_prices,
    matches,
    recommend,
)
from app.creator_profiles.jobs import sync_channel
from app.realtime.topics import TABLE_TOPICS
from app.social.fakes import FakePlatform
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.review_support import review
from tests.review_support import shop as reviewer
from tests.test_auth_flow import auth_header
from tests.test_channel_profile import FLAT, _project, _ready
from tests.test_market_supply import _creator, _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")


def _stat(platform: str = "youtube", **kw: Any) -> dict[str, Any]:
    return {"platform": platform, "followers": 10_000, "source": "L1", "median_views": 5_000, **kw}


def _row(**kw: Any) -> Row:
    values: dict[str, Any] = {
        "handle": "rima",
        "display_name": "Rima",
        "avatar_key": None,
        "niches": ["mens-fashion"],
        "level": 2,
        "rating": "4.6",
        "delivered_band": None,
        "stats": [_stat()],
        "packages": [
            {
                "format": "SHORT_VIDEO",
                "platform": "youtube",
                "terms": {"model": "FLAT", "price_paisa": 300_000},
            }
        ],
        "rate_from_paisa": 300_000,
        "availability": {"status": "OPEN", "until": None},
        "about": {"districts": ["Dhaka"], "languages": ["bn"], "style_tags": ["Studio"]},
        "created_at": datetime.now(UTC),
    }
    return Row(**{**values, **kw})


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        (Filters(), True),
        (Filters(q="studio"), True),
        (Filters(q="nobody"), False),
        (Filters(platform="youtube", verified=True), True),
        (Filters(platform="tiktok"), False),
        (Filters(niche="kids"), False),
        (Filters(district="Dhaka", language="bn"), True),
        (Filters(district="Sylhet"), False),
        (Filters(min_followers=10_001), False),
        (Filters(max_followers=10_000), True),
        (Filters(min_median_views=5_000, max_median_views=5_000), True),
        (Filters(max_price_paisa=299_999), False),
        (Filters(format="SHORT_VIDEO", pricing_model="FLAT"), True),
        (Filters(format="SHORT_VIDEO", pricing_model="CPM"), False),
        (Filters(format="GIVEAWAY"), False),
        (Filters(min_rating=4.5), True),
        (Filters(min_rating=4.7), False),
    ],
)
def test_filters(filters: Filters, expected: bool) -> None:
    assert matches(_row(), filters) is expected


def test_unknown_numbers_never_pass_a_range_and_declared_is_not_verified() -> None:
    bare = _row(stats=[_stat(source="L0", median_views=None)], rate_from_paisa=None, rating=None)
    assert not matches(bare, Filters(min_median_views=0))
    assert not matches(bare, Filters(max_price_paisa=10**9))
    assert not matches(bare, Filters(verified=True))
    assert not matches(bare, Filters(min_rating=1))
    later = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    past = (datetime.now(UTC) - timedelta(days=3)).isoformat()
    for availability, open_now in (
        ({"status": "BUSY", "until": later}, False),
        ({"status": "BUSY", "until": past}, True),
        ({"status": "CLOSED", "until": None}, False),
    ):
        assert matches(_row(availability=availability), Filters(available=True)) is open_now


def test_tiktok_views_are_no_shop_filter_order_or_comparison() -> None:
    tiktok = _stat("tiktok", source="L2", median_views=90_000)
    only = _row(stats=[tiktok])
    assert only.median_views(None) is None and only.median_views("tiktok") is None
    assert not matches(only, Filters(min_median_views=1))
    assert recommend(only, set(), None) == recommend(
        _row(stats=[{**tiktok, "median_views": None}]), set(), None
    )
    assert _row(stats=[tiktok, _stat()]).median_views(None) == 5_000


def test_recommended_explains_itself() -> None:
    fit, reasons = recommend(_row(), {"mens-fashion"}, None)
    other, _ = recommend(_row(niches=["kids"]), {"mens-fashion"}, None)
    assert fit > other
    assert reasons == ["NICHE_MATCH", "VERIFIED_CHANNEL", "TOP_RATED", "OPEN_FOR_WORK"]


def _flat(fmt: str, paisa: int) -> dict[str, Any]:
    terms = {"model": "FLAT", "price_paisa": paisa}
    return {"format": fmt, "platform": "youtube", "terms": terms}


def test_lowest_price_compares_one_format_and_most_delivered_reads_only_the_band() -> None:
    reel = _row(handle="reel", packages=[_flat("SHORT_VIDEO", 200_000)], rate_from_paisa=200_000)
    both = _row(
        handle="both",
        packages=[_flat("SHORT_VIDEO", 350_000), _flat("STORY_SET", 90_000)],
        rate_from_paisa=90_000,
        delivered_band="100+",
    )
    views = {"model": "CPM", "rate_per_1000_paisa": 5_000, "cap_paisa": 500_000}
    by_views = _row(
        handle="views",
        packages=[{"format": "SHORT_VIDEO", "platform": "youtube", "terms": views}],
        rate_from_paisa=None,
        delivered_band="25+",
    )
    rows = [by_views, both, reel]

    def order(fmt: str | None) -> list[str]:
        return [r.handle for r in sorted(rows, key=lambda r: _price(r, fmt))]

    assert order("SHORT_VIDEO") == ["reel", "both", "views"]
    assert order(None) == ["both", "reel", "views"]  # each creator's own lowest
    assert order("STORY_SET")[0] == "both"
    assert [_delivered(r) for r in rows] == [25, 100, 0]
    assert format_prices(rows) == {"SHORT_VIDEO": 200_000, "STORY_SET": 90_000}
    assert format_prices([by_views]) == {}


def test_shortlist_tables_are_mapped_for_realtime() -> None:
    assert {"seller_shortlists", "seller_shortlist_items"} <= set(TABLE_TOPICS)


async def _hireable(
    client: AsyncClient, fakes: dict[str, FakePlatform]
) -> tuple[dict[str, Any], str]:
    creator, handle, _ = await _ready(client, fakes)
    await sync_channel(uuid.UUID(creator["channel_row"]))
    await client.put(
        "/v1/rate-card", json={"published": True, "packages": [FLAT]}, headers=auth_header(creator)
    )
    await _project(creator)
    return creator, handle


async def test_explore_shortlist_and_compare(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, handle = await _hireable(client, hire_fakes)
    _, second = await _hireable(client, hire_fakes)
    shop = await _seller(client)
    headers = auth_header(shop)
    found = await client.get(f"/v1/creators/explore?q={handle}&verified=true", headers=headers)
    assert found.status_code == 200, found.text
    [card] = found.json()["items"]
    youtube = next(s for s in card["stats"] if s["platform"] == "youtube")
    assert (card["handle"], card["rate_from_paisa"]) == (handle, 300_000)
    assert youtube["source"] == "L1" and "VERIFIED_CHANNEL" in card["reasons"]
    # Nothing private reaches a seller (G-H1).
    assert str(creator["tenant_id"]) not in json.dumps(found.json())
    for word in ("token", "ownership", "payout", "phone", "tenant"):
        assert word not in json.dumps(found.json())

    # One review line per card: the newest words, the kind of shop and the month, no name.
    assert card["review"] is None and card["on_time_bps"] is None
    assert isinstance(card["districts"], list)
    writer = await reviewer(category="CLOTHING", name="Quiet Shop")
    await review(writer, uuid.UUID(str(creator["tenant_id"])), text="Posted on the day we agreed")
    reviewed = await client.get(f"/v1/creators/explore?q={handle}", headers=headers)
    line = reviewed.json()["items"][0]["review"]
    assert line["text"] == "Posted on the day we agreed"
    assert line["author_kind"] == {"side": "SELLER", "category": "CLOTHING"}
    assert "Quiet Shop" not in reviewed.text

    # "Lowest price" for a format orders, it hides nobody; the "from" covers every page.
    cheap = await client.get(
        "/v1/creators/explore?limit=1&sort=lowest_price&price_format=GIVEAWAY", headers=headers
    )
    assert cheap.status_code == 200, cheap.text
    assert cheap.json()["total"] >= 2 and len(cheap.json()["items"]) == 1
    assert cheap.json()["format_prices"][FLAT["format"]] <= 300_000
    delivered = await client.get("/v1/creators/explore?sort=most_delivered", headers=headers)
    assert delivered.status_code == 200, delivered.text

    page = await client.get("/v1/creators/explore?limit=1&sort=new", headers=headers)
    assert page.json()["next_offset"] == 1 and page.json()["total"] >= 2

    made = await client.post("/v1/shortlists", json={"name": "Eid campaign"}, headers=headers)
    assert made.status_code == 201, made.text
    path = f"/v1/shortlists/{made.json()['id']}"
    await client.post(f"{path}/items", json={"handle": handle, "note": "good"}, headers=headers)
    again = await client.post(f"{path}/items", json={"handle": f"@{handle}"}, headers=headers)
    assert [i["creator"]["handle"] for i in again.json()["items"]] == [handle]  # saved once
    missing = await client.post(f"{path}/items", json={"handle": "nobody-here"}, headers=headers)
    assert missing.status_code == 404

    both = await client.get(f"/v1/creators/compare?ids={second},{handle},gone1", headers=headers)
    assert [c["handle"] for c in both.json()["items"]] == [second, handle]
    assert both.json()["items"][0]["packages"][0]["terms"]["price_paisa"] == 300_000
    # The compared price has this shop's own fee in it, as the fee engine quotes it.
    quote = await client.get("/v1/promotions/quote?type=HIRE&amount=300000", headers=headers)
    total = quote.json()["seller_total_paisa"]
    for side in both.json()["items"]:
        deal, views = side["deals"][FLAT["format"]], side["median_views"]
        assert (deal["price_paisa"], deal["total_paisa"]) == (300_000, total)
        assert deal["per_1000_views_paisa"] == (round(total * 1000 / views) if views else None)
    five = await client.get("/v1/creators/compare?ids=a1a,b1b,c1c,d1d,e1e", headers=headers)
    assert five.status_code == 422
    alike = await client.get(f"/v1/creators/{handle}/similar", headers=headers)
    assert alike.status_code == 200
    assert handle not in [c["handle"] for c in alike.json()["items"]]

    # Another shop sees none of it; a creator has no Explore.
    other = await _seller(client)
    assert (await client.get("/v1/shortlists", headers=auth_header(other))).json()["items"] == []
    stolen = await client.delete(path, headers=auth_header(other))
    assert stolen.status_code == 404
    mine = await client.get("/v1/creators/explore", headers=auth_header(creator))
    assert mine.status_code in (403, 404)

    # The creator hides the storefront: gone from Explore, the saved row stays, empty.
    await client.patch(
        "/v1/market/creator/profile",
        json={"storefront_enabled": False},
        headers=auth_header(creator),
    )
    await _project(creator)
    after = await client.get(f"/v1/creators/explore?q={handle}", headers=headers)
    assert after.json()["items"] == []
    saved = (await client.get("/v1/shortlists", headers=headers)).json()["items"][0]["items"]
    assert [i["creator"] for i in saved] == [None]
    item = saved[0]["id"]
    assert (await client.delete(f"{path}/items/{item}", headers=headers)).status_code == 204
    assert (await client.delete(path, headers=headers)).status_code == 204


async def test_advanced_filters_are_open_and_flags_refuse(client: AsyncClient) -> None:
    shop = await _seller(client)
    headers = auth_header(shop)
    simple = await client.get("/v1/creators/explore?platform=youtube", headers=headers)
    assert simple.status_code == 200 and simple.json()["advanced_filters"] is True
    allowed = await client.get("/v1/creators/explore?min_followers=1000", headers=headers)
    assert allowed.status_code == 200 and allowed.json()["advanced_filters"] is True

    await set_flags(["creator_explore_enabled"], enabled=False)
    off = await client.get("/v1/creators/explore", headers=headers)
    assert off.status_code == 403 and off.json()["code"] == "HIRE_DISABLED"


async def test_a_shortlist_keeps_its_creator_and_note_when_another_list_drops_them(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    """QA-10: one list, one row. Undo puts the same note back; a second save keeps it."""
    _, handle = await _hireable(client, hire_fakes)
    shop = await _seller(client)
    headers = auth_header(shop)
    paths = []
    for name, note in (("A", "for Eid"), ("B", "ask about Reels")):
        made = await client.post("/v1/shortlists", json={"name": name}, headers=headers)
        paths.append(f"/v1/shortlists/{made.json()['id']}")
        body = {"handle": handle, "note": note}
        await client.post(f"{paths[-1]}/items", json=body, headers=headers)

    async def lists() -> dict[str, list[tuple[str, str | None]]]:
        rows = (await client.get("/v1/shortlists", headers=headers)).json()["items"]
        return {r["name"]: [(i["creator"]["handle"], i["note"]) for i in r["items"]] for r in rows}

    rows = (await client.get("/v1/shortlists", headers=headers)).json()["items"]
    in_a = next(r for r in rows if r["name"] == "A")["items"][0]["id"]
    # An id of list A is not a row of list B: nothing is removed by mistake.
    assert (await client.delete(f"{paths[1]}/items/{in_a}", headers=headers)).status_code == 404
    assert await lists() == {"A": [(handle, "for Eid")], "B": [(handle, "ask about Reels")]}

    assert (await client.delete(f"{paths[0]}/items/{in_a}", headers=headers)).status_code == 204
    assert await lists() == {"A": [], "B": [(handle, "ask about Reels")]}

    body = {"handle": handle, "note": "for Eid"}
    await client.post(f"{paths[0]}/items", json=body, headers=headers)
    await client.post(f"{paths[1]}/items", json={"handle": handle}, headers=headers)
    assert await lists() == {"A": [(handle, "for Eid")], "B": [(handle, "ask about Reels")]}


def test_the_highest_price_is_the_creators_own_price() -> None:
    """QA-05: at most ৳2,200 is ৳1,000, ৳2,100 and ৳2,200; the shop's fee is not counted."""
    rows = [
        _row(handle=f"c{taka}", rate_from_paisa=taka * 100)
        for taka in (1000, 2100, 2200, 2201, 5000)
    ]
    found = [r.handle for r in rows if matches(r, Filters(max_price_paisa=220_000))]
    assert found == ["c1000", "c2100", "c2200"]


async def test_a_test_creators_profile_says_it_has_no_public_page(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    """QA-11: only who may see the profile is told; the public answer stays "not found"."""
    from tests.test_market_test_shops import _mark_test

    creator, handle = await _hireable(client, hire_fakes)
    shop = await _seller(client)
    own, seen = "/v1/market/creator/profile", f"/v1/network/creators/{handle}"
    public = f"/v1/public/market/creators/{handle}"

    page = await client.get(public)
    assert page.status_code == 200 and "public_page" not in page.json()
    assert (await client.get(own, headers=auth_header(creator))).json()["public_page"] is True
    assert (await client.get(seen, headers=auth_header(shop))).json()["public_page"] is True

    await _mark_test(creator["tenant_id"])
    assert (await client.get(own, headers=auth_header(creator))).json()["public_page"] is False
    # A real shop does not even learn that the profile is there.
    assert (await client.get(seen, headers=auth_header(shop))).status_code == 404
    hidden = await client.get(public)
    assert hidden.status_code == 404 and "test" not in hidden.text.lower()

    await _mark_test(shop["tenant_id"])
    assert (await client.get(seen, headers=auth_header(shop))).json()["public_page"] is False
    assert (await client.get(public)).status_code == 404
