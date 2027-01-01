"""V6 WP-H4: badges, niche leaderboards, Spotlight, result cards and the BD-calendar
campaign templates (spec §5).

Pure rules first (badges from facts, ranking, the weekly Spotlight order); then the
API: a proven new creator earns VERIFIED_VIEWS and RISING and shows in Spotlight; a
settled CPM hire puts its verified views on the opted-in creator's niche board; a
result card shows numbers only after the seller says yes.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from httpx import AsyncClient

from app.core.clock import utc_now
from app.creator_profiles.growth import (
    ALL,
    Facts,
    badges_for,
    has_verified_views,
    niche_boards,
    rank,
    spotlight,
    spotlight_order,
    write_badges,
)
from app.db.session import system_session
from app.discovery.stats import upsert_stats
from app.hire_campaigns.brief import templates
from app.hires.formats import get_formats
from app.social.fakes import FakePlatform
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_creator_explore import _hireable
from tests.test_hire_settle import CPM, _published, _published_at, _read, _settle
from tests.test_hires import _deliver, _id, _notices
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes")


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        (Facts(), []),
        (Facts(verified_views=True), ["VERIFIED_VIEWS"]),
        (Facts(verified_views=True, new=True), ["VERIFIED_VIEWS", "RISING"]),
        (Facts(new=True), []),  # new alone is not rising: it needs proven views
        (Facts(levelled_up=True), ["RISING"]),
        (Facts(rating=4.5), ["TOP_RATED"]),
        (Facts(rating=4.4), []),
        (Facts(handed_in=5, on_time=5), ["ON_TIME_PRO"]),
        (Facts(handed_in=10, on_time=9), ["ON_TIME_PRO"]),  # 90 %
        (Facts(handed_in=10, on_time=8), []),
        (Facts(handed_in=4, on_time=4), []),  # too few to tell
        (Facts(delivered_recent=1), ["LIVE_SELLER"]),
        (
            Facts(True, 4.9, 6, 6, True, True, 3),
            ["VERIFIED_VIEWS", "TOP_RATED", "ON_TIME_PRO", "RISING", "LIVE_SELLER"],
        ),
    ],
)
def test_badges_come_from_recorded_facts(facts: Facts, expected: list[str]) -> None:
    assert badges_for(facts) == expected


def test_tiktok_views_earn_no_verified_views_badge() -> None:
    read = {"source": "L2", "median_views": 5_000}
    assert has_verified_views([{**read, "platform": "youtube", "source": "L1"}])
    for platform in ("tiktok", "facebook_page", "instagram"):
        assert not has_verified_views([{**read, "platform": platform}]), platform


def test_boards_rank_and_spotlight_rotates_weekly() -> None:
    assert rank({"b": 5, "a": 5, "c": 9, "z": 0}) == [("c", 9), ("a", 5), ("b", 5)]
    handles = [f"creator{i}" for i in range(12)]
    week = spotlight_order(handles, "2026-W50")
    assert week == spotlight_order(list(reversed(handles)), "2026-W50")  # stable in a week
    assert week != spotlight_order(handles, "2026-W51")  # a new order next week
    assert sorted(week) == sorted(handles)


def test_bd_calendar_templates_fit_their_formats() -> None:
    keys = {t["key"] for t in templates()}
    for wanted in (
        "eid-sale",
        "puja-collection",
        "pohela-boishakh",
        "winter-season",
        "eleven-eleven",
        "clearance-sale",
        "product-launch-video",  # "New launch"
    ):
        assert wanted in keys
    formats = get_formats()
    for template in templates():
        assert template["name_bn"] and template["key_messages_bn"], template["key"]
        assert not [k for k in template if "price" in k or "paisa" in k]  # never a price
        for code in template["formats"]:
            allowed = formats.require(code).platforms
            for platform in template["platforms"]:
                assert not allowed or platform in allowed, (template["key"], code, platform)


async def test_a_new_proven_creator_is_rising_and_in_spotlight(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    creator, handle = await _hireable(client, hire_fakes)
    async with system_session("test: badges") as db:
        report = await write_badges(db)
    assert report["creators"] >= 1
    shop = await _seller(client)
    headers = auth_header(shop)
    found = await client.get(f"/v1/creators/explore?q={handle}", headers=headers)
    [card] = found.json()["items"]
    assert card["badges"] == ["VERIFIED_VIEWS", "RISING"]
    public = await client.get(f"/v1/public/creators/{handle}")
    assert public.json()["channel"]["badges"] == ["VERIFIED_VIEWS", "RISING"], public.text
    async with system_session("test: spotlight") as db:
        week, rows = await spotlight(db, limit=10_000)
    assert handle in [r.handle for r in rows] and week.startswith(str(utc_now().year)[:3])
    rail = await client.get("/v1/creators/spotlight", headers=headers)
    assert rail.status_code == 200 and rail.json()["week"] == week
    assert 1 <= len(rail.json()["items"]) <= 8
    studio = await client.get("/v1/creators/spotlight", headers=auth_header(creator))
    assert studio.status_code == 403  # a seller's Explore rail


@pytest.mark.usefixtures("escrow_on")
async def test_settled_views_lead_the_niche_board_and_a_card_needs_the_sellers_yes(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    creator, hire, video = await _published(client, shop, hire_fakes["youtube"], terms=CPM)
    studio, shop_h = auth_header(creator), auth_header(shop)
    path = f"/v1/hires/{hire['id']}"

    early = await client.post(f"{path}/result-card", headers=shop_h)
    assert early.status_code == 409  # the creator asks, not the seller
    opted = await client.patch(
        "/v1/market/creator/profile",
        json={"leaderboard_opt_in": True, "niches": ["mens-fashion", "kids", "beauty-skincare"]},
        headers=studio,
    )
    assert opted.status_code == 200, opted.text
    published = await _published_at(hire["id"])
    video.views = 42_300
    await _read(published + timedelta(days=7, minutes=1))
    await _settle(published + timedelta(days=7, minutes=2))

    async with system_session("test: niche boards") as db:
        boards = await niche_boards(db, published + timedelta(days=7, minutes=3))
        await upsert_stats(db, "GLOBAL", boards)
    month = next(iter(boards.values()))["month"]
    views = boards[f"niche_board:{month}:VIEWS"]["niches"]
    mine = [e for e in views[ALL]["entries"] if e["handle"] == creator["handle"]]
    assert mine and mine[0]["views"] >= 42_300
    assert creator["handle"] in [e["handle"] for e in views["mens-fashion"]["entries"]]
    served = await client.get(
        f"/v1/creators/leaderboards?metric=VIEWS&niche=mens-fashion&month={month}",
        headers=studio,
    )
    assert served.status_code == 200, served.text
    assert "mens-fashion" in served.json()["niches"]
    assert creator["handle"] in [e["handle"] for e in served.json()["entries"]]
    assert "tenant" not in served.text

    asked = await client.post(f"{path}/result-card", headers=studio)
    assert asked.status_code == 200 and asked.json()["result_card"] == "REQUESTED", asked.text
    hidden = await client.get(f"{path}/result-card", headers=studio)
    assert hidden.json() == {"state": "REQUESTED", "hire_id": hire["id"]}
    allowed = await client.post(f"{path}/result-card/consent", json={"allow": True}, headers=shop_h)
    assert allowed.json()["result_card"] == "ALLOWED", allowed.text
    card = (await client.get(f"{path}/result-card", headers=studio)).json()
    assert (card["state"], card["views"], card["format"]) == ("ALLOWED", 42_300, hire["format"])
    assert card["shop"] and card["creator"] and card["orders"] == 0
    stranger = await client.get(f"{path}/result-card", headers=auth_header(await _seller(client)))
    assert stranger.status_code == 404
    withdrawn = await client.post(
        f"{path}/result-card/consent", json={"allow": False}, headers=shop_h
    )
    assert withdrawn.json()["result_card"] == "REFUSED"
    assert "views" not in (await client.get(f"{path}/result-card", headers=studio)).json()
    again = await client.post(f"{path}/result-card", headers=studio)
    assert again.status_code == 409 and again.json()["details"]["reason"] == "refused"
    await _deliver(shop)
    await _deliver(creator)
    assert "HIRE_RESULT_CARD_REQUESTED" in await _notices(_id(shop))
    events = await _notices(_id(creator))
    assert "HIRE_RESULT_CARD_ALLOWED" in events and "HIRE_RESULT_CARD_REFUSED" in events
