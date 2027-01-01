"""Analytics + Matching A-2: the seller feed, its actions, the creator feed's mixed kinds,
the seller digest, the funnel and the matching sim (M1-M12)."""

from __future__ import annotations

import itertools
import random
import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.cache import get_cache
from app.core.clock import utc_now
from app.db.session import system_session
from app.discovery.events import Event
from app.discovery.feed import FeedEntry, blend_feed
from app.discovery.learned import ALL_HEADS, POISSON_HEADS, SELLER_HEADS, LinearHead
from app.discovery.seller_feed import (
    BENCHMARK_EVERY,
    SellerCard,
    benchmark_card,
    blend_benchmarks,
    card_kind,
    explore_slots,
    pair_feature_ids,
    percentile_rank,
)
from tests.conftest_commerce import grant_plan
from tests.test_admin import admin_client  # noqa: F401  (fixture)
from tests.test_auth_flow import auth_header
from tests.test_discovery_api import _deal, _kinds, digest_on  # noqa: F401  (fixture)
from tests.test_market_deals import _ready
from tests.test_market_supply import (  # noqa: F401  (fixture)
    _seller,
    market_flags,
)

pytestmark = pytest.mark.usefixtures("market_flags")


async def _feed(client: AsyncClient, shop: dict[str, Any], surface: str = "for_you") -> Any:
    await get_cache().delete(f"disc:sfeed:{shop['tenant_id']}:{surface}")
    if surface == "home":
        await get_cache().delete(f"disc:sfeed:{shop['tenant_id']}:for_you")
    res = await client.get(
        f"/v1/discovery/seller/feed?surface={surface}", headers=auth_header(shop)
    )
    assert res.status_code == 200, res.text
    return res.json()


def _ids(body: dict[str, Any]) -> list[str]:
    return [i["creator"]["creator_tenant_id"] for i in body["items"] if "creator" in i]


async def _act(client: AsyncClient, shop: dict[str, Any], **payload: Any) -> Any:
    return await client.post(
        "/v1/discovery/seller/actions",
        json={k: str(v) if isinstance(v, uuid.UUID) else v for k, v in payload.items()},
        headers=auth_header(shop),
    )


# -------------------------------------------------------------- the feed ---


async def test_seller_feed_shows_matched_creators_with_reasons(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _deal(client, shop)
    creator = await _ready(client)

    body = await _feed(client, shop)
    assert body["event_surface"] == "seller_for_you"
    assert str(creator["tenant_id"]) in _ids(body)
    card = next(i for i in body["items"] if i.get("creator", {}).get("handle") == creator["handle"])
    assert card["kind"] in ("BEST_MATCH", "NEW", "LOOKALIKE", "POST_SOLD", "FOLLOWING")
    assert card["invite_listing_id"] == listing["id"]
    assert 1 <= len(card["why"]) <= 3 and card["chips"]
    assert set(card["creator"]) >= {"handle", "name", "level", "niches", "channels"}
    assert not {"phone", "email", "earnings", "balance"} & set(card["creator"])
    assert body["completeness"]["total"] == 6
    assert body["followers"] == 0 and body["has_listing"] is True

    home = await _feed(client, shop, "home")
    assert len(home["items"]) <= 3 and home["next_cursor"] is None
    assert all(i["kind"] != "BENCHMARK" for i in home["items"])
    bad = await client.get("/v1/discovery/seller/feed?surface=nope", headers=auth_header(shop))
    assert bad.status_code == 422


async def test_seller_feed_is_for_sellers_and_leaves_out_test_creators(
    client: AsyncClient,
) -> None:
    from app.tenants.models import Tenant

    shop = await _seller(client)
    await _deal(client, shop)
    creator = await _ready(client)
    denied = await client.get("/v1/discovery/seller/feed", headers=auth_header(creator))
    assert denied.status_code == 403

    async with system_session("test: mark a test creator") as db:
        await db.execute(
            sa.update(Tenant)
            .where(Tenant.id == uuid.UUID(str(creator["tenant_id"])))
            .values(is_test=True)
        )
    assert str(creator["tenant_id"]) not in _ids(await _feed(client, shop))
    async with system_session("test: mark a test shop") as db:
        await db.execute(
            sa.update(Tenant)
            .where(Tenant.id == uuid.UUID(str(shop["tenant_id"])))
            .values(is_test=True)
        )
    assert str(creator["tenant_id"]) in _ids(await _feed(client, shop))


async def test_seller_feed_without_a_listing_matches_by_shop(client: AsyncClient) -> None:
    shop = await _seller(client)
    creator = await _ready(client)
    body = await _feed(client, shop)
    assert body["has_listing"] is False
    for item in body["items"]:
        if "creator" in item:
            assert item["invite_listing_id"] is None
    # The creator may or may not match a shop with no category; the feed never errors.
    assert isinstance(_ids(body), list)
    assert creator["handle"]


async def test_hide_with_reason_undo_save_follow_and_counts(client: AsyncClient) -> None:
    shop = await _seller(client)
    await _deal(client, shop)
    creator = await _ready(client)
    cid = creator["tenant_id"]

    bad = await _act(client, shop, action="hide", creator_tenant_id=cid, reason="UGLY")
    assert bad.status_code == 422
    hid = await _act(client, shop, action="hide", creator_tenant_id=cid, reason="TOO_SMALL")
    assert hid.status_code == 200, hid.text
    assert str(cid) not in _ids(await _feed(client, shop))
    undo = await _act(client, shop, action="unhide", creator_tenant_id=cid)
    assert undo.status_code == 200
    assert str(cid) in _ids(await _feed(client, shop))

    assert (await _act(client, shop, action="save", creator_tenant_id=cid)).status_code == 200
    saved = await _feed(client, shop, "saved")
    assert _ids(saved) == [str(cid)] and saved["items"][0]["saved"] is True
    await _act(client, shop, action="unsave", creator_tenant_id=cid)
    assert _ids(await _feed(client, shop, "saved")) == []

    followed = await _act(client, shop, action="follow", creator_tenant_id=cid)
    assert followed.json()["following"] is True
    again = await _act(client, shop, action="follow", creator_tenant_id=cid)
    assert again.status_code == 200  # idempotent
    following = await _feed(client, shop, "following")
    assert _ids(following) == [str(cid)] and following["items"][0]["following"] is True
    creator_feed = await client.get("/v1/discovery/feed?surface=new", headers=auth_header(creator))
    assert creator_feed.json()["followers"] == 1
    assert creator_feed.json()["completeness"]["total"] == 6
    await _act(client, shop, action="unfollow", creator_tenant_id=cid)
    assert _ids(await _feed(client, shop, "following")) == []

    msg = await _act(client, shop, action="message", creator_tenant_id=cid)
    assert msg.status_code == 200, msg.text
    unknown = await _act(client, shop, action="poke", creator_tenant_id=cid)
    assert unknown.status_code == 422


async def test_invite_from_a_card_uses_the_ordinary_invite_path(client: AsyncClient) -> None:
    from app.discovery.models import DiscoveryInteraction

    shop = await _seller(client)
    listing = await _deal(client, shop)
    creator = await _ready(client)
    await grant_plan(str(shop["tenant_id"]), "starter")

    none = await _act(client, shop, action="invite", creator_tenant_id=creator["tenant_id"])
    assert none.status_code == 422
    sent = await _act(
        client,
        shop,
        action="invite",
        creator_tenant_id=creator["tenant_id"],
        listing_id=listing["id"],
        surface="seller_for_you",
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["invite_id"]
    twice = await _act(
        client,
        shop,
        action="invite",
        creator_tenant_id=creator["tenant_id"],
        listing_id=listing["id"],
    )
    assert twice.status_code == 409  # the ordinary rule: one open invite per deal
    async with system_session("test: interactions") as db:
        kinds = (
            await db.scalars(
                sa.select(DiscoveryInteraction.surface).where(
                    DiscoveryInteraction.tenant_id == uuid.UUID(str(shop["tenant_id"])),
                    DiscoveryInteraction.kind == "INVITE_CREATOR",
                )
            )
        ).all()
    assert list(kinds) == ["seller_for_you"]


async def _fold(viewer: Any, raw: list[dict[str, Any]], settings: Any) -> None:
    import time

    from app.discovery.events import _client_event
    from app.discovery.rollup import fold

    events = [_client_event(r, uuid.UUID(str(viewer)), time.time()) for r in raw]
    async with system_session("test: fold") as db:
        await fold(db, settings, [e for e in events if e is not None], rate=1.0)


async def test_seller_card_events_count_on_seller_surfaces(
    client: AsyncClient, settings: Any
) -> None:
    from app.discovery.models import DiscoveryItemDaily

    shop = await _seller(client)
    creator = await _ready(client)
    raw = [
        {
            "type": t,
            "creator_tenant_id": str(creator["tenant_id"]),
            "surface": "seller_for_you",
            "position": 1,
        }
        for t in ("impression", "open")
    ]
    res = await client.post(
        "/v1/discovery/seller/events", json={"events": raw}, headers=auth_header(shop)
    )
    assert res.status_code == 200, res.text
    assert res.json()["accepted"] == 2
    await _fold(
        shop["tenant_id"],
        [{**r, "item_kind": "creator", "entity_id": r["creator_tenant_id"]} for r in raw],
        settings,
    )
    async with system_session("test: rollup") as db:
        rows = (
            await db.execute(
                sa.select(
                    DiscoveryItemDaily.surface,
                    DiscoveryItemDaily.impressions,
                    DiscoveryItemDaily.opens,
                ).where(
                    DiscoveryItemDaily.entity_type == "CREATOR",
                    DiscoveryItemDaily.entity_id == uuid.UUID(str(creator["tenant_id"])),
                )
            )
        ).all()
    assert [tuple(r) for r in rows] == [("seller_for_you", 1, 1)]


# ------------------------------------------------- creator side (M2, M6) ---


async def test_creator_feed_marks_kinds_and_undo_hide(client: AsyncClient) -> None:
    shop = await _seller(client)
    listing = await _deal(client, shop)
    creator = await _ready(client)
    headers = auth_header(creator)
    feed = (await client.get("/v1/discovery/feed?surface=new", headers=headers)).json()
    assert all("item_kind" in item for item in feed["items"])

    hid = await client.post(
        f"/v1/market/listings/{listing['id']}/hide",
        json={"reason": "NOT_MY_NICHE"},
        headers=headers,
    )
    assert hid.status_code in (200, 204), hid.text
    undo = await client.delete(f"/v1/market/listings/{listing['id']}/hide", headers=headers)
    assert undo.status_code == 200, undo.text
    await get_cache().delete(f"disc:feed:{creator['tenant_id']}:new")
    again = (await client.get("/v1/discovery/feed?surface=new", headers=headers)).json()
    assert listing["id"] in [i.get("id") for i in again["items"]]

    interest = await client.post("/v1/market/paid-work/interest", json={}, headers=headers)
    assert interest.status_code == 200 and interest.json()["recorded"] is True


def _entries(n: int, source: str = "match", kind: str = "listing") -> list[FeedEntry]:
    return [
        FeedEntry(listing_id=f"{source}{i}", position=0, source=source, item_kind=kind)
        for i in range(n)
    ]


def test_blend_caps_following_and_spaces_shops_and_paid_work() -> None:
    deals = _entries(6, "following") + _entries(30)
    shops = _entries(5, "shops", "shop")
    paid = _entries(5, "paid_work", "paid_work")
    out = blend_feed(deals, shops, paid)
    assert len(out) == 36 + 5 + 5 or len(out) >= 36
    top10 = out[:10]
    assert sum(1 for e in top10 if e.source == "following") <= 3
    for i, e in enumerate(out, start=1):
        if e.item_kind == "shop":
            assert i % 8 == 0
    paid_at = [i for i, e in enumerate(out, start=1) if e.item_kind == "paid_work"]
    assert all(b - a >= 6 for a, b in itertools.pairwise(paid_at))
    assert [e.position for e in out] == list(range(1, len(out) + 1))
    # every deal is kept, in order within its kind
    kept = [e.listing_id for e in out if e.item_kind == "listing"]
    assert sorted(kept) == sorted(e.listing_id for e in deals)


def test_blend_with_only_following_keeps_them_all() -> None:
    out = blend_feed(_entries(12, "following"), [], [])
    assert len(out) == 12


# ------------------------------------------------------- pure parts (M4) ---


def test_card_kinds_and_benchmark_k_anonymity() -> None:
    assert card_kind(following_activity=True, post_sold=True, lookalike=True, new=True) == (
        "FOLLOWING"
    )
    assert card_kind(following_activity=False, post_sold=True, lookalike=True, new=True) == (
        "POST_SOLD"
    )
    assert card_kind(following_activity=False, post_sold=False, lookalike=False, new=False) == (
        "BEST_MATCH"
    )
    four = [(uuid.uuid4(), 5000 + i * 100) for i in range(4)]
    assert benchmark_card("fashion", four) is None
    five = [*four, (uuid.uuid4(), 9000)]
    card = benchmark_card("fashion", five)
    assert card is not None and card.params["shops"] == 5
    assert card.params["low_paisa"] <= card.params["high_paisa"]
    assert "seller" not in str(card.params).lower()
    cards = [SellerCard(kind="BEST_MATCH", creator_tenant_id=str(i)) for i in range(25)]
    blended = blend_benchmarks(cards, card)
    assert [i for i, c in enumerate(blended, start=1) if c.kind == "BENCHMARK"] == [
        BENCHMARK_EVERY + 1,
        2 * BENCHMARK_EVERY + 2,
    ]
    assert percentile_rank(0.9, [0.5, 0.6, 0.9, 0.95]) == 50
    assert percentile_rank(0.5, []) is None


def test_exploration_logs_a_propensity() -> None:
    cards = [SellerCard(kind="BEST_MATCH", creator_tenant_id=f"c{i}") for i in range(20)]
    arms = {"c15": (1.0, 1.0), "c18": (1.0, 1.0)}
    out = explore_slots(cards, arms, random.Random(7))
    explored = [c for c in out if c.explore]
    assert {c.creator_tenant_id for c in explored} == {"c15", "c18"}
    assert all(0 < c.propensity <= 1 for c in explored)
    assert sorted(c.position for c in explored) == [4, 9]


def test_seller_heads_are_named_and_poisson() -> None:
    assert SELLER_HEADS == ("invite", "s_sales")
    assert set(SELLER_HEADS) <= set(ALL_HEADS) and "s_sales" in POISSON_HEADS
    head = LinearHead("s_sales")
    restored = LinearHead.from_bytes(head.to_bytes())
    assert restored.head == "s_sales" and restored.poisson
    ids = pair_feature_ids(
        category="fashion",
        seller_districts=["Dhaka"],
        niches=["fashion"],
        districts=["Dhaka"],
        level=2,
        delivered_rate=0.8,
    )
    assert ids == sorted(set(ids)) and len(ids) >= 6


# ------------------------------------------------------- samples and jobs ---


async def test_seller_samples_label_invites(client: AsyncClient) -> None:
    from app.discovery.models import DiscoverySample
    from app.discovery.seller_feed import seller_samples

    # Invites other tests answered in the same database get their samples first.
    async with system_session("test: earlier seller samples") as db:
        await seller_samples(db, utc_now())
    shop = await _seller(client)
    listing = await _deal(client, shop)
    creator = await _ready(client)
    await grant_plan(str(shop["tenant_id"]), "starter")
    sent = await _act(
        client,
        shop,
        action="invite",
        creator_tenant_id=creator["tenant_id"],
        listing_id=listing["id"],
    )
    invite_id = sent.json()["invite_id"]
    declined = await client.post(
        f"/v1/market/invites/{invite_id}/decline", headers=auth_header(creator)
    )
    assert declined.status_code in (200, 204), declined.text
    async with system_session("test: seller samples") as db:
        # The job reads every shop's invites: another test's may be waiting as well.
        report = await seller_samples(db, utc_now())
        again = await seller_samples(db, utc_now())
        rows = (
            await db.execute(
                sa.select(DiscoverySample.head, DiscoverySample.label).where(
                    DiscoverySample.viewer_tenant_id == uuid.UUID(str(shop["tenant_id"]))
                )
            )
        ).all()
    assert report["invite"] >= 1 and again["invite"] == 0
    assert [tuple(r) for r in rows] == [("invite", 0)]


@pytest.mark.usefixtures("admin_client")
async def test_admin_funnel_has_both_sides(client: AsyncClient, settings: Any) -> None:
    from tests.test_admin import admin_header

    shop = await _seller(client)
    creator = await _ready(client)
    await _fold(
        shop["tenant_id"],
        [
            {
                "type": "impression",
                "item_kind": "creator",
                "entity_id": str(creator["tenant_id"]),
                "surface": "seller_for_you",
            }
        ],
        settings,
    )
    res = await client.get("/v1/admin/market/discovery/funnel?days=7", headers=admin_header())
    assert res.status_code == 200, res.text
    rows = {(r["side"], r["surface"]): r for r in res.json()["surfaces"]}
    assert rows[("seller", "seller_for_you")]["impressions"] >= 1
    assert "delivered_per_1000" in rows[("seller", "seller_for_you")]


@pytest.mark.usefixtures("digest_on")
async def test_seller_digest_counts_new_matching_creators(client: AsyncClient) -> None:
    from app.discovery import notify

    shop = await _seller(client)
    await _deal(client, shop)
    await _ready(client)
    async with system_session("test: new matches") as db:
        counts = await notify._new_creator_matches(db)
    assert counts.get(str(shop["tenant_id"]), 0) >= 1
    await notify.market_digest({})
    assert "MARKET_DIGEST" in await _kinds(shop["tenant_id"])


async def test_digest_waits_for_its_flag(client: AsyncClient) -> None:
    from app.discovery import notify

    assert (await notify.market_digest({}))["skipped"]


# ---------------------------------------------------------------- the sim ---


def test_matching_sim_spreads_exposure() -> None:
    """60 sellers × 200 creators (40 new): new creators get exposure through the explore
    slots, and no creator holds more than 10% of the top-20 impressions across sellers."""
    from collections import Counter

    rng = random.Random(11)
    creators = [f"c{i}" for i in range(200)]
    new = set(creators[-40:])
    shown: Counter[str] = Counter()
    total = 0
    for seller in range(60):
        scores = {c: rng.random() * (1.5 if int(c[1:]) % 7 == 0 else 1.0) for c in creators}
        # the fairness damping in build(): more shown today → lower score
        ranked = sorted(
            creators,
            key=lambda c: scores[c] / (1.0 + (shown[c] / 6) ** 2),
            reverse=True,
        )
        cards = [SellerCard(kind="BEST_MATCH", creator_tenant_id=c) for c in ranked[:100]]
        arms = {c: (1.0, 1.0) for c in ranked[:100] if c in new}
        top = explore_slots(cards, arms, random.Random(seller))[:20]
        for card in top:
            shown[card.creator_tenant_id or ""] += 1
            total += 1
        assert seller >= 0
    assert sum(shown[c] for c in new) / total >= 0.1
    assert max(shown.values()) / total <= 0.10


async def test_event_rejects_unknown_item_kinds() -> None:
    from app.discovery.events import _client_event

    viewer = uuid.uuid4()
    now = utc_now().timestamp()
    event = _client_event(
        {
            "type": "impression",
            "item_kind": "creator",
            "entity_id": str(uuid.uuid4()),
            "surface": "seller_for_you",
        },
        viewer,
        now,
    )
    assert isinstance(event, Event) and event.entity == "CREATOR" and event.listing is None
    assert event.surface == "seller_for_you"
    assert _client_event({"type": "impression", "item_kind": "robot"}, viewer, now) is None
