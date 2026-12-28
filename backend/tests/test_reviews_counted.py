"""Which reviews count, what readers see of them, and what staff decide.

One rule for every number (``app.reviews.counted``): shown, not removed, no test
workspace, the 3 newest per author and workspace. The average, the bars, the count, the
nightly stats and the cards agree. A reader learns the kind of author and the month, never
who. Public pages wait for 5 reviews and never show a text or a reply.
"""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.api.v1 import network_access
from app.common.audit import AuditLog
from app.core.clock import utc_now
from app.creator_profiles.growth import _said_late
from app.db.session import system_session
from app.discovery.models import DiscoveryEntityStats
from app.hires.reviews import hire_record
from app.market.deal_models import Party
from app.market.models import MarketPublicCreator
from app.market.projections import sync_creator
from app.reviews.counted import PAIR_LIMIT, counted
from app.reviews.nightly import hire_ratings, ratings, refresh_numbers
from app.reviews.summary import page, summary
from tests.review_support import change, creator, load, review, shop
from tests.test_admin import admin_client, admin_header  # noqa: F401  (fixture)
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _deal
from tests.test_market_deals import _ready
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_market_test_shops import _mark_test

APP = Path(__file__).resolve().parents[1] / "app"


async def _sum(
    tenant_id: uuid.UUID, about: Party = Party.CREATOR, *, include_test: bool = False
) -> dict[str, Any]:
    async with system_session("test: summary") as db:
        return await summary(db, utc_now(), about, tenant_id, include_test=include_test)


async def _count(tenant_id: uuid.UUID, about: Party = Party.CREATOR) -> int:
    return (await _sum(tenant_id, about))["count"]


def _tenant(row: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(str(row["tenant_id"]))


# ------------------------------------------------------------- one rule only ---


def test_nobody_else_spells_the_rule_out() -> None:
    """Outside ``app/reviews`` only the write path of a hire's review touches the reveal
    columns; every reader goes through ``counted`` or the service."""
    allowed = {APP / "hires" / "reviews.py"}
    found = [
        str(path.relative_to(APP))
        for path in APP.rglob("*.py")
        if (APP / "reviews") not in path.parents
        and path not in allowed
        and re.search(r"revealed_at|reveal_due_at", path.read_text(encoding="utf-8"))
    ]
    assert found == []
    # The write path sets them; it never filters on them.
    source = (APP / "hires" / "reviews.py").read_text(encoding="utf-8")
    assert not re.search(r"MarketReview\.(revealed_at|reveal_due_at)", source)


async def test_only_the_three_newest_of_a_pair_count() -> None:
    who, first, second = await creator(), await shop(), await shop()
    now = utc_now()
    for days, stars in enumerate((5, 4, 3, 1, 1), start=1):
        await review(first, who, stars=stars, at=now - timedelta(days=days))
    await review(second, who, stars=2)
    # What the creator says about the shop is another direction, with its own three.
    await review(first, who, by="CREATOR", stars=1)
    got = await _sum(who)
    assert PAIR_LIMIT == 3
    assert (got["count"], got["rating_avg"]) == (4, "3.5")  # 5 4 3 and 2, no 1
    assert got["bars"] == {"5": 1, "4": 1, "3": 1, "2": 1, "1": 0}
    assert await _count(first, Party.SELLER) == 1


async def test_hidden_removed_and_test_reviews_do_not_count_and_take_no_place() -> None:
    who, author = await creator(), await shop()
    now = utc_now()
    ids = [
        await review(author, who, stars=stars, at=now - timedelta(days=days), text=f"t{stars}")
        for days, stars in ((1, 1), (2, 5), (3, 5), (4, 4))
    ]
    assert (await _sum(who))["bars"]["1"] == 1
    # A blind one is newest: it neither counts nor pushes an older one out.
    blind = await review(author, who, stars=2, at=now, shown=False)
    assert await _count(who) == 3 and (await _sum(who))["bars"]["2"] == 0
    # Its window closed: it is readable at once, before the nightly job marks it.
    await change(blind, reveal_due_at=now - timedelta(minutes=1))
    assert (await _sum(who))["bars"]["2"] == 1
    await change(blind, moderation_state="REMOVED")
    await change(ids[0], moderation_state="REMOVED")
    after = await _sum(who)
    assert after["bars"] == {"5": 2, "4": 1, "3": 0, "2": 0, "1": 0}  # the 4th is back
    # Hidden text: the stars still count, the words are gone.
    await change(ids[1], moderation_state="TEXT_HIDDEN")
    assert await _count(who) == 3
    async with system_session("test: page") as db:
        items, _ = await page(db, utc_now(), Party.CREATOR, who)
    assert [(i["text"], i["text_hidden"]) for i in items] == [
        (None, True),
        ("t5", False),
        ("t4", False),
    ]
    # Reviews of a test workspace: only a test reader's live view has them.
    await review(await shop(test=True), who, stars=1)
    assert await _count(who) == 3
    assert (await _sum(who, include_test=True))["count"] == 4
    tested = await creator(test=True)
    await review(author, tested)
    assert await _count(tested) == 0


async def test_deals_and_hires_share_the_three_places(
    client: AsyncClient,
    market_flags: None,  # noqa: F811
) -> None:
    deal = await _deal(client)
    seller, who = _tenant(deal["shop"]), _tenant(deal["creator"])
    now = utc_now()
    await review(
        seller,
        who,
        stars=1,
        at=now - timedelta(days=9),
        contract_id=uuid.UUID(deal["contract"]["id"]),
    )
    for days in (1, 2):
        await review(seller, who, stars=5, at=now - timedelta(days=days))
    assert (await _sum(who))["rating_avg"] == "3.7"  # (5 + 5 + 1) / 3
    await review(seller, who, stars=5, at=now)
    assert (await _sum(who))["rating_avg"] == "5.0"  # the deal is the 4th now
    async with system_session("test: items") as db:
        items, _ = await page(db, utc_now(), Party.CREATOR, who)
    assert {item["work"] for item in items} == {"HIRE"}


async def test_average_bars_count_and_the_nightly_numbers_agree() -> None:
    who = await creator()
    assert await _sum(who) == {
        "rating_avg": None,
        "count": 0,
        "bars": {"5": 0, "4": 0, "3": 0, "2": 0, "1": 0},
        "top_tags": [],
        "is_new": False,
    }
    given = [5, 5, 4, 4, 2]
    for n, stars in enumerate(given):
        if n == 4:
            assert (await _sum(who))["is_new"] is True  # 1 to 4 reviews
        tags = ["GREAT_CONTENT", "GOOD_RESULTS"] if stars > 3 else ["SLOW_TO_POST"]
        await review(await shop(), who, stars=stars, tags=tags)
    got = await _sum(who)
    assert got["count"] == sum(got["bars"].values()) == 5 and got["is_new"] is False
    mean = sum(int(k) * n for k, n in got["bars"].items()) / got["count"]
    assert got["rating_avg"] == f"{mean:.1f}" == "4.0"
    assert got["top_tags"][0]["count"] == 4 and got["top_tags"][-1] == {
        "tag": "SLOW_TO_POST",
        "count": 1,
    }
    async with system_session("test: nightly numbers") as db:
        rated = (await ratings(db, utc_now()))["CREATOR"][str(who)]
        hired = (await hire_ratings(db, utc_now(), [who]))[who]
        record = await hire_record(db, who)
    assert (rated["rating_avg"], rated["reviews"]) == (got["rating_avg"], got["count"])
    assert (hired["rating_avg"], hired["reviews"]) == ("4.0", 5)
    assert record is not None and (record["rating_avg"], record["reviews"]) == ("4.0", 5)
    assert record["tags"] == ["GREAT_CONTENT", "GOOD_RESULTS"]


async def test_the_on_time_badge_reads_the_same_reviews() -> None:
    who = await creator()
    late = [await review(await shop(), who, tags=["SLOW_TO_POST"]) for _ in range(3)]
    await review(await shop(), who, tags=["SLOW_TO_POST"], shown=False)
    await review(await shop(test=True), who, tags=["SLOW_TO_POST"])
    await change(late[0], moderation_state="REMOVED")
    await change(late[1], moderation_state="TEXT_HIDDEN")  # its tags still count
    async with system_session("test: slow to post") as db:
        assert (await _said_late(db, utc_now()))[who] == 2


def test_a_filter_needs_its_side() -> None:
    with pytest.raises(ValueError, match="side"):
        counted(utc_now(), tenants=[uuid.uuid4()])


# ------------------------------------------------------------------- reading ---


async def test_a_shop_reads_a_creators_reviews_ten_at_a_time(
    client: AsyncClient,
    market_flags: None,  # noqa: F811
) -> None:
    reader, studio = await _seller(client), await _ready(client)
    who = _tenant(studio)
    path = f"/v1/network/creators/{studio['handle']}/reviews"
    async with system_session("test: the public row") as db:
        await sync_creator(db, who)
    empty = (await client.get(path, headers=auth_header(reader))).json()
    assert empty["summary"]["count"] == 0 and empty["items"] == []
    assert empty["next_cursor"] is None

    # Ties on purpose: many written in the same second.
    at = utc_now() - timedelta(days=40)
    authors = [await shop(category="COSMETICS", name=f"Hidden name {n}") for n in range(23)]
    ids = [
        await review(author, who, stars=n % 5 + 1, at=at + timedelta(days=n // 8), text=f"no {n}")
        for n, author in enumerate(authors)
    ]
    await change(ids[0], reply_text="Thank you", reply_at=utc_now())
    first = await client.get(path, headers=auth_header(reader))
    assert first.status_code == 200, first.text
    pages, cursor = [first.json()], first.json()["next_cursor"]
    # One of the first page is removed meanwhile, even the one the cursor names.
    newest = pages[0]["items"][-1]["text"]
    await change(ids[int(newest.split()[1])], moderation_state="REMOVED")
    while cursor:
        answer = await client.get(path, params={"cursor": cursor}, headers=auth_header(reader))
        assert answer.status_code == 200, answer.text
        pages.append(answer.json())
        cursor = answer.json()["next_cursor"]
    assert [len(p["items"]) for p in pages] == [10, 10, 3]
    texts = [item["text"] for p in pages for item in p["items"]]
    assert len(set(texts)) == 23 and pages[1]["summary"]["count"] == 22

    item = pages[2]["items"][-1]
    assert set(item) == {
        "stars",
        "tags",
        "text",
        "text_hidden",
        "month",
        "author_kind",
        "work",
        "reply",
    }
    assert item["author_kind"] == {"side": "SELLER", "category": "COSMETICS"}
    assert re.fullmatch(r"\d{4}-\d{2}", item["month"]) and item["work"] == "HIRE"
    assert "Thank you" in [i["reply"] for p in pages for i in p["items"]]
    # Not a name, an id, a job title or a day.
    raw = first.text
    assert "Hidden name" not in raw and "Secret Eid video" not in raw
    assert not any(str(x) in raw or x.hex in raw for x in [*authors, *ids])
    assert not re.search(r"\d{4}-\d{2}-\d{2}", raw)

    wrong = await client.get(path, params={"cursor": "a" * 24}, headers=auth_header(reader))
    assert wrong.status_code == 422 and wrong.json()["details"]["field"] == "cursor"
    # The old route keeps its shape and now follows the same rule.
    old = await client.get(
        f"/v1/market/creators/{studio['handle']}/reviews", headers=auth_header(reader)
    )
    assert set(old.json()["items"][0]) == {"stars", "tags", "text", "submitted_at"}


async def test_who_may_read_and_how_often(
    client: AsyncClient,
    market_flags: None,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.tenants.models import NetworkStatus, Tenant

    seller, studio = await _seller(client), await _ready(client)
    shop_id = _tenant(seller)
    await review(shop_id, _tenant(studio), by="CREATOR", stars=4, text="Paid on time")
    async with system_session("test: approved shop") as db:
        await db.execute(
            sa.update(Tenant)
            .where(Tenant.id == shop_id)
            .values(network_status=str(NetworkStatus.APPROVED))
        )
    brand, person = (
        f"/v1/network/brands/{shop_id}/reviews",
        f"/v1/network/creators/{studio['handle']}/reviews",
    )
    seen = await client.get(brand, headers=auth_header(studio))
    assert seen.status_code == 200, seen.text
    (item,) = seen.json()["items"]
    assert item["author_kind"]["side"] == "CREATOR" and item["text"] == "Paid on time"
    assert seen.json()["summary"]["rating_avg"] == "4.0" and seen.json()["summary"]["is_new"]
    # Each side reads the other side's page only.
    assert (await client.get(brand, headers=auth_header(seller))).status_code == 403
    assert (await client.get(person, headers=auth_header(studio))).status_code == 403
    assert (await client.get(person)).status_code == 401
    unknown = f"/v1/network/brands/{uuid.uuid4()}/reviews"
    assert (await client.get(unknown, headers=auth_header(studio))).status_code == 404

    # A test shop: gone for real creators, there with its reviews for a test creator.
    await _mark_test(shop_id)
    assert (await client.get(brand, headers=auth_header(studio))).status_code == 404
    tester = await _ready(client, "Tester")
    await _mark_test(_tenant(tester))
    inside = await client.get(brand, headers=auth_header(tester))
    assert inside.status_code == 200 and inside.json()["summary"]["count"] == 1

    monkeypatch.setattr(network_access, "PROFILES_PER_MINUTE", 1)
    limited = await client.get(brand, headers=auth_header(tester))
    assert limited.status_code == 429


async def test_cards_carry_the_average_from_the_first_review_and_public_pages_wait(
    client: AsyncClient,
    market_flags: None,  # noqa: F811
    settings: Any,
) -> None:
    from app.api.v1.explore import _card
    from app.creator_profiles.explore import load as load_cards

    reader, studio = await _seller(client), await _ready(client)
    who = _tenant(studio)
    for stars in (5, 4, 4, 5):
        await review(await shop(), who, stars=stars, text="secret words", reply_text="a reply")

    async def refresh() -> None:
        async with system_session("test: numbers") as db:
            await refresh_numbers(db, utc_now(), Party.CREATOR, who)
            await sync_creator(db, who)

    async def public() -> Any:
        return await client.get(
            f"/v1/public/creators/{studio['handle']}", headers={"X-Forwarded-For": "198.51.100.78"}
        )

    await refresh()
    profile = await client.get(
        f"/v1/network/creators/{studio['handle']}", headers=auth_header(reader)
    )
    assert profile.status_code == 200, profile.text
    body = profile.json()
    assert (body["rating_avg"], body["reviews"], body["rating"]) == ("4.5", 4, None)
    trust = (await client.get("/v1/market/trust", headers=auth_header(studio))).json()
    assert (trust["rating_avg"], trust["reviews"]) == ("4.5", 4)
    four = await public()
    assert four.json()["rating"] is None and four.json()["rating_avg"] is None

    await review(await shop(), who, stars=5, text="secret words", reply_text="a reply")
    await refresh()
    five = await public()
    assert five.json()["rating_avg"] == "4.6" and five.json()["rating"]
    for answer in (four, five):
        assert "secret words" not in answer.text and "a reply" not in answer.text

    # Explore, bids and matches read their cards here: in one statement, numbers included.
    # (The hiring switch is a second one only here: a server keeps the switches in memory.)
    asked: list[str] = []

    def note(_c: Any, _cur: Any, statement: str, *_a: Any) -> None:
        if "feature_flags" not in statement:
            asked.append(statement)

    async with system_session("test: a creator on the list") as db:
        await db.execute(
            sa.update(MarketPublicCreator)
            .where(MarketPublicCreator.handle == studio["handle"])
            .values(availability={"status": "OPEN", "until": None})
        )
    async with system_session("test: cards") as db:
        engine = db.get_bind()
        sa.event.listen(engine, "before_cursor_execute", note)
        try:
            (row,) = await load_cards(db, handles=[studio["handle"]])
        finally:
            sa.event.remove(engine, "before_cursor_execute", note)
        card = await _card(row, settings)
    assert (card["rating_avg"], card["reviews"]) == ("4.6", 5) and len(asked) == 1


async def test_a_creator_sees_the_shops_number_on_its_deal(
    client: AsyncClient,
    market_flags: None,  # noqa: F811
) -> None:
    from tests.test_market_deals import _live
    from tests.test_market_supply import _project

    seller, studio = await _seller(client), await _ready(client)
    listing = await _live(client, seller)
    await _project(listing["id"])
    path = f"/v1/market/deals/{listing['slug']}"
    before = await client.get(path, headers=auth_header(studio))
    assert before.status_code == 200 and before.json()["seller_rating"] is None
    await review(_tenant(seller), await creator(), by="CREATOR", stars=3)
    async with system_session("test: numbers") as db:
        await refresh_numbers(db, utc_now(), Party.SELLER, _tenant(seller))
    after = await client.get(path, headers=auth_header(studio))
    assert after.json()["seller_rating"] == {"rating_avg": "3.0", "reviews": 1}
    public = await client.get(f"/v1/public/market/deals/{listing['slug']}")
    assert public.json()["seller_rating"] is None


# --------------------------------------------------------------------- staff ---


async def _decide(client: AsyncClient, review_id: uuid.UUID, decision: str, **body: Any) -> Any:
    return await client.post(
        f"/v1/admin/market/reviews/{review_id}/decide",
        json={"decision": decision, "reason": "Read by two of us", **body},
        headers=admin_header(),
    )


async def _stored(tenant_id: uuid.UUID) -> dict[str, Any]:
    async with system_session("test: stats") as db:
        params = await db.scalar(
            sa.select(DiscoveryEntityStats.params).where(
                DiscoveryEntityStats.entity_type == "CREATOR",
                DiscoveryEntityStats.entity_id == str(tenant_id),
            )
        )
    return dict(params or {})


async def _public_average(handle: str) -> str | None:
    async with system_session("test: the public row") as db:
        row = await db.scalar(
            sa.select(MarketPublicCreator).where(MarketPublicCreator.handle == handle)
        )
    assert row is not None
    return row.rating_avg


@pytest.mark.usefixtures("market_flags", "admin_client")
async def test_staff_hide_remove_and_restore(client: AsyncClient) -> None:
    studio = await _ready(client)
    who = _tenant(studio)
    ids = [
        await review(await shop(), who, stars=stars, text=f"words {stars}")
        for stars in (5, 5, 5, 5, 1)
    ]
    bad = ids[-1]
    async with system_session("test: other stats stay") as db:
        db.add(
            DiscoveryEntityStats(
                entity_type="CREATOR", entity_id=str(who), params={"delivered_all": 7}, windows={}
            )
        )

    def waiting(body: dict[str, Any]) -> int:
        return next(row["count"] for row in body["waiting"] if row["key"] == "reviews")

    home = "/v1/admin/home"
    before = waiting((await client.get(home, headers=admin_header())).json())
    await change(bad, reported_at=utc_now(), report_reason="FAKE", report_note="Never worked here")
    assert waiting((await client.get(home, headers=admin_header())).json()) == before + 1

    queue = (await client.get("/v1/admin/market/reviews/reported", headers=admin_header())).json()
    (item,) = [row for row in queue["items"] if row["id"] == str(bad)]
    assert (item["report_reason"], item["report_note"]) == ("FAKE", "Never worked here")
    assert item["text"] == "words 1" and queue["shops"][str(who)]

    assert (await _decide(client, bad, "REMOVE", reason="no")).status_code == 422
    assert (await _decide(client, bad, "BURN")).status_code == 422
    assert (await _decide(client, uuid.uuid4(), "KEEP")).status_code == 404

    hidden = await _decide(client, bad, "HIDE_TEXT")
    assert hidden.status_code == 200 and hidden.json()["moderation"] == "TEXT_HIDDEN"
    stats = await _stored(who)
    assert (stats["rating_avg"], stats["reviews"], stats["delivered_all"]) == ("4.2", 5, 7)
    assert waiting((await client.get(home, headers=admin_header())).json()) == before

    assert (await _decide(client, bad, "REMOVE")).json()["moderation"] == "REMOVED"
    stats = await _stored(who)
    assert (stats["rating_avg"], stats["reviews"]) == ("5.0", 4)
    assert await _public_average(studio["handle"]) is None  # 4 left

    assert (await _decide(client, bad, "RESTORE")).json()["moderation"] == "VISIBLE"
    assert (await _stored(who))["reviews"] == 5
    assert await _public_average(studio["handle"]) == "4.2"
    queue = (await client.get("/v1/admin/market/reviews/reported", headers=admin_header())).json()
    assert str(bad) not in [row["id"] for row in queue["items"]]
    assert str(bad) in [row["id"] for row in queue["decided"]]

    async with system_session("test: audit") as db:
        rows = (
            await db.scalars(
                sa.select(AuditLog)
                .where(
                    AuditLog.action == "admin.market_review_decided",
                    AuditLog.entity_id == str(bad),
                )
                .order_by(AuditLog.created_at)
            )
        ).all()
    assert [row.context["decision"] for row in rows] == ["HIDE_TEXT", "REMOVE", "RESTORE"]
    assert all(row.reason == "Read by two of us" for row in rows)

    # The last review of a workspace goes: no number is left over from it.
    for review_id in ids:
        await _decide(client, review_id, "REMOVE")
    assert await _stored(who) == {"delivered_all": 7}
    # Staff do not read a review before its two sides can.
    blind = await review(await shop(), who, shown=False)
    assert (await _decide(client, blind, "REMOVE")).status_code == 404
    assert (await load(blind)).moderation_state == "VISIBLE"


@pytest.mark.usefixtures("admin_client")
async def test_moderation_is_for_staff(client: AsyncClient) -> None:
    """Every staff role may moderate today; nobody else can."""
    assert (await client.get("/v1/admin/market/reviews/reported")).status_code == 401
    decide = f"/v1/admin/market/reviews/{uuid.uuid4()}/decide"
    body = {"decision": "KEEP", "reason": "Read by two of us"}
    assert (await client.post(decide, json=body)).status_code == 401
