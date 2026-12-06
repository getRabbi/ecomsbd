"""V5 WP-M6.1: reviews, levels, badges and the leaderboard.

* Pure rules: the Bayesian rating (C = 5), level thresholds with the Wilson
  lower bound and upheld disputes, seller badges, rate bands, leaderboard order,
  the review window.
* Double-blind reviews through the API: not before the deal ends, blind until
  both sides wrote (or the window closed), one final review per side, masked
  text, fixed tags, the flag, a third workspace gets 404.
* The nightly trust step: due reviews revealed, ratings, a level change with
  its history row, outbox event, notice and storefront, the fast-reply number,
  the opt-in leaderboard (no amounts), the public projections.
* Isolation and realtime for the new tables.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (registers the market handlers, as the worker does)
from app.common.feature_flags import FlagKey
from app.common.outbox import OutboxTopic
from app.consignments.models import ConsignmentStatus
from app.core.clock import utc_now
from app.core.context import use_context
from app.creators.models import CreatorLevelHistory, CreatorProfile, MarketReferral
from app.db.session import session_scope, system_session
from app.discovery.models import DiscoveryEntityStats
from app.discovery.scoring import wilson_lower_bound
from app.market.deal_models import MarketContract
from app.market.models import MarketPublicCreator
from app.realtime.topics import TABLE_TOPICS, RealtimeTopic
from app.reviews import nightly
from app.reviews.models import MarketReview
from app.reviews.service import window_of
from app.reviews.trust import (
    FAST_REPLY,
    HIGH_DELIVERY,
    PAYS_ON_TIME,
    LevelRule,
    bayesian_rating,
    creator_level,
    level_progress,
    rank_leaderboard,
    rate_band,
    rating_text,
    seller_badges,
)
from tests.conftest import _global_flag_on
from tests.test_auth_flow import auth_header
from tests.test_market_attribution import _deal, _order, _ship_and_finish
from tests.test_market_deals import _events, _handle, _notifications, _ready
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)

# ======================================================================= pure


def test_bayesian_rating_shrinks_towards_the_platform_mean() -> None:
    assert bayesian_rating(0, 0, 4.0) is None
    # (5·4.0 + 15) / (5 + 3) = 4.375
    assert bayesian_rating(15, 3, 4.0) == pytest.approx(4.375)
    assert rating_text(4.375) == "4.4" and rating_text(4.25) == "4.3" and rating_text(4.0) == "4.0"
    # One 1-star review barely moves a 4.2 platform mean: (21 + 1) / 6.
    assert rating_text(bayesian_rating(1, 1, 4.2)) == "3.7"
    assert rating_text(None) is None


def test_creator_levels_follow_the_table() -> None:
    assert creator_level(0, 0, 0) == (1, 0.0)
    # 5 of 5 delivered: LB 0.566 ≥ 0.50 → Rising.
    level, lb = creator_level(5, 0, 0)
    assert level == 2 and lb == pytest.approx(wilson_lower_bound(5, 5))
    # 5 of 6: LB 0.436 < 0.50 → still New.
    assert creator_level(5, 1, 0)[0] == 1
    assert creator_level(4, 0, 0)[0] == 1
    # 50 of 55: LB ≈ 0.80 → Pro, unless 2 upheld disputes (then Rising).
    assert creator_level(50, 5, 1)[0] == 3
    assert creator_level(50, 5, 2)[0] == 2
    # 300 of 330: Star; with 2 upheld disputes only Rising (Star includes Pro's limit).
    assert creator_level(300, 30, 0)[0] == 4
    assert creator_level(300, 30, 2)[0] == 2
    # 300 of 460 (65%): LB below 0.65 and 0.70 → Rising only.
    assert creator_level(300, 160, 0)[0] == 2
    progress = level_progress(1, 3, 0, 0)
    assert progress["next"]["level"] == 2 and progress["next"]["delivered_to_go"] == 2
    assert level_progress(4, 400, 0, 0)["next"] is None


def test_seller_badges() -> None:
    base: dict[str, Any] = {
        "on_time_statements": 0,
        "overdue_now": False,
        "escrow_funded": False,
        "parcels": 0,
        "delivered": 0,
        "reply_minutes": [],
    }
    assert seller_badges(**base) == []
    assert seller_badges(**{**base, "on_time_statements": 3}) == [PAYS_ON_TIME]
    assert seller_badges(**{**base, "on_time_statements": 2}) == []
    assert seller_badges(**{**base, "escrow_funded": True}) == [PAYS_ON_TIME]
    # An overdue statement withholds it.
    assert seller_badges(**{**base, "on_time_statements": 9, "overdue_now": True}) == []
    # 48 of 50: LB 0.865 ≥ 0.75; 40 of 50: LB 0.67 < 0.75; 49 parcels: too few.
    assert seller_badges(**{**base, "parcels": 50, "delivered": 48}) == [HIGH_DELIVERY]
    assert seller_badges(**{**base, "parcels": 50, "delivered": 40}) == []
    assert seller_badges(**{**base, "parcels": 49, "delivered": 49}) == []
    fast = [30.0] * 6 + [600.0] * 4
    assert seller_badges(**{**base, "reply_minutes": fast}) == [FAST_REPLY]
    assert seller_badges(**{**base, "reply_minutes": fast[:9]}) == []
    slow = [30.0] * 4 + [float("inf")] * 6
    assert seller_badges(**{**base, "reply_minutes": slow}) == []


def test_rate_bands_and_leaderboard_order() -> None:
    assert rate_band(4, 4) is None  # below k = 5
    assert rate_band(5, 5) == "90%+"
    assert rate_band(17, 20) == "80–90%" and rate_band(14, 20) == "70–80%"
    assert rate_band(12, 20) == "60–70%" and rate_band(11, 20) == "<60%"
    ranked = rank_leaderboard({"b": (5_000, 2), "a": (5_000, 2), "c": (9_000, 1), "d": (0, 0)})
    assert [row[0] for row in ranked] == ["c", "a", "b"]


def test_the_review_window() -> None:
    now = utc_now()
    contract = MarketContract(ended_at=None)
    assert window_of(contract, None) == (None, None)
    opens, closes = window_of(contract, now)
    assert opens == now + timedelta(days=14) and closes == now + timedelta(days=28)
    contract.ended_at = now + timedelta(days=3)
    assert window_of(contract, now) == (now + timedelta(days=3), now + timedelta(days=17))


# ================================================================== reviews


@pytest.fixture
async def reviews_on(settings: Any) -> AsyncIterator[None]:
    async for _ in _global_flag_on(settings, str(FlagKey.MARKET_REVIEWS_ENABLED)):
        yield


async def _end(client: AsyncClient, deal: dict[str, Any]) -> None:
    ended = await client.post(
        f"/v1/market/contracts/{deal['contract']['id']}/end",
        json={"reason": "Campaign over"},
        headers=auth_header(deal["shop"]),
    )
    assert ended.status_code == 200, ended.text


async def _review(client: AsyncClient, who: dict[str, Any], contract_id: str, **body: Any) -> Any:
    return await client.post(
        "/v1/market/reviews",
        json={"contract_id": contract_id, "stars": 5, "tags": [], **body},
        headers=auth_header(who),
    )


async def _state(client: AsyncClient, who: dict[str, Any], contract_id: str) -> Any:
    return await client.get(f"/v1/market/contracts/{contract_id}/review", headers=auth_header(who))


async def _shift(contract_id: str, *, ended_days_ago: int) -> None:
    async with system_session("test: move a contract's end back") as db:
        await db.execute(
            sa.update(MarketContract)
            .where(MarketContract.id == uuid.UUID(contract_id))
            .values(ended_at=utc_now() - timedelta(days=ended_days_ago))
        )


@pytest.mark.usefixtures("market_flags", "reviews_on")
async def test_double_blind_reviews_end_to_end(client: AsyncClient) -> None:
    deal = await _deal(client)
    shop, creator = deal["shop"], deal["creator"]
    contract_id = deal["contract"]["id"]

    early = await _review(client, shop, contract_id)
    assert early.status_code == 409 and early.json()["code"] == "MARKET_REVIEW_NOT_YET"
    assert (await _state(client, creator, contract_id)).json()["state"] == "NOT_YET"

    await _end(client, deal)
    pending = (await client.get("/v1/market/reviews/pending", headers=auth_header(shop))).json()
    assert [p["contract_id"] for p in pending["items"]] == [contract_id]
    assert pending["items"][0]["counterpart"]["handle"] == creator["handle"]
    assert "GREAT_CONTENT" in pending["tags"] and "PAYS_ON_TIME" not in pending["tags"]

    bad_tag = await _review(client, shop, contract_id, tags=["PAYS_ON_TIME"])
    assert bad_tag.status_code == 422 and bad_tag.json()["details"]["field"] == "tags"

    written = await _review(
        client,
        shop,
        contract_id,
        stars=4,
        tags=["great_content", "GREAT_CONTENT", "POSTED_ON_TIME"],
        text="Great posts!  Call me on 01700000042 for the next one",
    )
    assert written.status_code == 201, written.text
    mine = written.json()["mine"]
    assert mine["stars"] == 4 and mine["tags"] == ["GREAT_CONTENT", "POSTED_ON_TIME"]
    assert "01700000042" not in mine["text"] and mine["text_masked"] is True
    assert mine["revealed"] is False and written.json()["theirs"] is None

    again = await _review(client, shop, contract_id)
    assert again.status_code == 409 and again.json()["code"] == "MARKET_REVIEW_EXISTS"

    # Blind: the creator knows a review exists, not what it says.
    blind = (await _state(client, creator, contract_id)).json()
    assert blind["theirs_submitted"] is True and blind["theirs"] is None
    assert blind["can_write"] is True and "PAYS_ON_TIME" in blind["tags"]
    received = (await client.get("/v1/market/reviews", headers=auth_header(creator))).json()
    assert received["items"] == []

    back = await _review(client, creator, contract_id, stars=5, tags=["PAYS_ON_TIME"])
    assert back.status_code == 201, back.text
    assert back.json()["theirs"]["stars"] == 4 and back.json()["mine"]["revealed"] is True
    seller_view = (await _state(client, shop, contract_id)).json()
    assert seller_view["theirs"]["tags"] == ["PAYS_ON_TIME"] and seller_view["can_write"] is False
    got = (await client.get("/v1/market/reviews", headers=auth_header(shop))).json()["items"]
    assert [r["stars"] for r in got] == [5] and got[0]["counterpart"]["handle"] == creator["handle"]
    given = (
        await client.get("/v1/market/reviews?scope=given", headers=auth_header(creator))
    ).json()["items"]
    assert [r["author_side"] for r in given] == ["CREATOR"]
    assert (await client.get("/v1/market/reviews/pending", headers=auth_header(shop))).json()[
        "items"
    ] == []

    # Another seller choosing creators reads the review, with no seller name.
    other = await _seller(client)
    about = await client.get(
        f"/v1/market/creators/{creator['handle']}/reviews", headers=auth_header(other)
    )
    assert about.status_code == 200, about.text
    (item,) = about.json()["items"]
    assert item["stars"] == 4 and set(item) == {"stars", "tags", "text", "submitted_at"}

    # A third workspace cannot read or write the contract's reviews.
    outsider = await _ready(client, "Outsider")
    assert (await _state(client, outsider, contract_id)).status_code == 404
    refused = await _review(client, outsider, contract_id)
    assert refused.status_code == 404


@pytest.mark.usefixtures("market_flags", "reviews_on")
async def test_the_window_closes_and_reveals_a_lone_review(client: AsyncClient) -> None:
    deal = await _deal(client)
    shop, creator = deal["shop"], deal["creator"]
    contract_id = deal["contract"]["id"]
    await _end(client, deal)
    assert (await _review(client, creator, contract_id, stars=2)).status_code == 201
    # 15 days later the window is closed: the lone review shows, nobody writes.
    await _shift(contract_id, ended_days_ago=15)
    async with system_session("test: close the window") as db:
        await db.execute(
            sa.update(MarketReview)
            .where(MarketReview.contract_id == uuid.UUID(contract_id))
            .values(reveal_due_at=utc_now() - timedelta(days=1))
        )
    view = (await _state(client, shop, contract_id)).json()
    assert view["state"] == "CLOSED" and view["theirs"]["stars"] == 2
    late = await _review(client, shop, contract_id)
    assert late.status_code == 409 and late.json()["code"] == "MARKET_REVIEW_CLOSED"
    async with system_session("test: nightly reveal") as db:
        assert await nightly.reveal_due(db, utc_now()) == 1
        row = await db.scalar(
            sa.select(MarketReview).where(MarketReview.contract_id == uuid.UUID(contract_id))
        )
        assert row is not None and row.revealed_at is not None


@pytest.mark.usefixtures("market_flags")
async def test_reviews_need_the_flag(client: AsyncClient) -> None:
    deal = await _deal(client)
    await _end(client, deal)
    off = await _review(client, deal["shop"], deal["contract"]["id"])
    assert off.status_code == 403 and off.json()["code"] == "FEATURE_DISABLED"
    pending = await client.get("/v1/market/reviews/pending", headers=auth_header(deal["shop"]))
    assert pending.json() == {**pending.json(), "enabled": False, "items": []}
    trust = (await client.get("/v1/market/trust", headers=auth_header(deal["shop"]))).json()
    assert trust["reviews_enabled"] is False and trust["kind"] == "SELLER"


# ================================================================== nightly


async def _stats(entity_type: str, entity_id: str) -> dict[str, Any]:
    async with system_session("test: stats") as db:
        params = await db.scalar(
            sa.select(DiscoveryEntityStats.params).where(
                DiscoveryEntityStats.entity_type == entity_type,
                DiscoveryEntityStats.entity_id == entity_id,
            )
        )
    return dict(params or {})


# The nightly job sweeps every creator in the shared test database (other
# files' creators included); ``nightly_state_rollback`` undoes its stats and
# levels after each test so later files do not rank on them.
@pytest.mark.usefixtures("nightly_state_rollback", "market_flags", "reviews_on")
async def test_nightly_trust_levels_ratings_replies_and_leaderboard(
    client: AsyncClient, db: Any, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.discovery.stats import discovery_stats_nightly

    deal = await _deal(client)
    shop, creator = deal["shop"], deal["creator"]
    creator_id = str(creator["tenant_id"])
    promo = deal["contract"]["promo_code"]["code"]
    created = await _order(client, deal, code=promo)
    assert created.status_code == 201, created.text
    await _ship_and_finish(
        db, settings, deal, created.json()["order"]["id"], ConsignmentStatus.DELIVERED
    )

    # A creator asks in the deal chat; the seller answers.
    thread = await client.post(
        "/v1/market/threads",
        json={"listing_id": deal["listing"]["id"]},
        headers=auth_header(creator),
    )
    assert thread.status_code == 200, thread.text
    for who, body in ((creator, "Is the blue one in stock?"), (shop, "Yes, all sizes")):
        sent = await client.post(
            f"/v1/market/threads/{thread.json()['id']}/messages",
            json={"body": body},
            headers=auth_header(who),
        )
        assert sent.status_code == 201, sent.text

    # Both sides reviewed an ended contract.
    await _end(client, deal)
    contract_id = deal["contract"]["id"]
    assert (await _review(client, shop, contract_id, stars=5)).status_code == 201
    assert (await _review(client, creator, contract_id, stars=3)).status_code == 201

    opt_in = await client.patch(
        "/v1/market/creator/profile",
        json={"leaderboard_opt_in": True},
        headers=auth_header(creator),
    )
    assert opt_in.status_code == 200 and opt_in.json()["leaderboard_opt_in"] is True

    # One delivered order is enough for "Rising" under a test rule.
    monkeypatch.setattr(nightly, "LEVEL_RULES", (LevelRule(2, "RISING", 1, 0.0, None),))
    report = await discovery_stats_nightly()
    # Other tests' creators may move too under the test rule: count ours below.
    assert report["levels_changed"] >= 1, report

    creator_stats = await _stats("CREATOR", creator_id)
    assert creator_stats["level"] == 2 and creator_stats["delivered_all"] == 1
    # One 5-star review, shrunk towards the platform mean of reviews about creators.
    assert creator_stats["reviews"] == 1
    assert float(creator_stats["rating"]) == pytest.approx(
        bayesian_rating(5, 1, creator_stats["rating_mean"]), abs=0.051
    )
    assert creator_stats["leaderboard"]["rank"] == 1
    seller_stats = await _stats("SELLER", str(shop["tenant_id"]))
    assert seller_stats["reviews"] == 1
    assert float(seller_stats["rating"]) == pytest.approx(
        bayesian_rating(3, 1, seller_stats["rating_mean"]), abs=0.051
    )
    assert seller_stats["reply_threads"] == 1 and seller_stats["reply_median_minutes"] < 5
    assert seller_stats["badges"] == []

    async with system_session("test: level") as check:
        profile = await check.scalar(
            sa.select(CreatorProfile).where(CreatorProfile.tenant_id == uuid.UUID(creator_id))
        )
        assert profile is not None and profile.level == 2 and profile.level_changed_at
        history = (
            await check.scalars(
                sa.select(CreatorLevelHistory).where(
                    CreatorLevelHistory.tenant_id == uuid.UUID(creator_id)
                )
            )
        ).all()
        assert [(h.from_level, h.to_level, h.delivered) for h in history] == [(1, 2, 1)]

    (event,) = await _events(creator_id, OutboxTopic.MARKET_CREATOR_LEVEL_CHANGED)
    await _handle(event)
    notes = [
        n
        for n in await _notifications(creator_id)
        if n.payload["params"].get("event") == "LEVEL_UP"
    ]
    assert len(notes) == 1 and notes[0].title == "Level up: Level 2"
    assert notes[0].payload["target"] == {"route": "market_studio_level"}
    async with system_session("test: storefront") as check:
        public = await check.scalar(
            sa.select(MarketPublicCreator).where(MarketPublicCreator.handle == creator["handle"])
        )
        # Level shown; one review is below k = 5, so no public rating yet.
        assert public is not None and public.level == 2 and public.rating is None

    # A second run changes nothing.
    assert (await discovery_stats_nightly())["levels_changed"] == 0

    trust = (await client.get("/v1/market/trust", headers=auth_header(creator))).json()
    assert trust["level"] == 2 and trust["level_name"] == "RISING"
    assert trust["rating"] == creator_stats["rating"]
    assert [h["to"] for h in trust["history"]] == [2] and trust["reviews_enabled"] is True
    board = (await client.get("/v1/market/leaderboard", headers=auth_header(creator))).json()
    assert board["opted_in"] is True and board["me"]["rank"] == 1
    entry = next(e for e in board["entries"] if e["handle"] == creator["handle"])
    assert set(entry) == {"rank", "handle", "display_name", "level", "orders_band"}
    assert entry["orders_band"] is None  # one order: below k = 5
    seller_trust = (await client.get("/v1/market/trust", headers=auth_header(shop))).json()
    assert seller_trust["rating"] == seller_stats["rating"]
    assert seller_trust["progress"]["FAST_REPLY"]["threads"] == 1


@pytest.mark.usefixtures("nightly_state_rollback", "market_flags")
async def test_a_creator_who_did_not_opt_in_is_not_on_the_board(
    client: AsyncClient, db: Any, settings: Any
) -> None:
    from app.discovery.stats import discovery_stats_nightly

    deal = await _deal(client)
    created = await _order(client, deal, code=deal["contract"]["promo_code"]["code"])
    await _ship_and_finish(
        db, settings, deal, created.json()["order"]["id"], ConsignmentStatus.DELIVERED
    )
    await discovery_stats_nightly()
    board = (
        await client.get("/v1/market/leaderboard", headers=auth_header(deal["creator"]))
    ).json()
    assert board["opted_in"] is False and board["me"] is None
    assert deal["creator"]["handle"] not in {e["handle"] for e in board["entries"]}


# ========================================================= isolation, realtime


def test_new_tables_publish_market_changes() -> None:
    for table in ("market_reviews", "creator_level_history", "market_referrals"):
        assert TABLE_TOPICS[table] is RealtimeTopic.MARKET


@pytest.mark.usefixtures("market_flags")
async def test_level_history_and_referrals_stay_in_their_workspace(client: AsyncClient) -> None:
    one, two = await _ready(client, "One"), await _ready(client, "Two")
    first, second = uuid.UUID(str(one["tenant_id"])), uuid.UUID(str(two["tenant_id"]))
    with use_context(tenant_id=first):
        async with session_scope() as db:
            db.add(
                CreatorLevelHistory(
                    tenant_id=first,
                    from_level=1,
                    to_level=2,
                    delivered=5,
                    failed=0,
                    lower_bound_bp=5655,
                    upheld_disputes=0,
                    changed_at=utc_now(),
                )
            )
            db.add(MarketReferral(tenant_id=first, referred_tenant_id=second))
    with use_context(tenant_id=second):
        async with session_scope() as db:
            assert (await db.scalars(sa.select(CreatorLevelHistory))).all() == []
            assert (await db.scalars(sa.select(MarketReferral))).all() == []
    with use_context(tenant_id=first):
        async with session_scope() as db:
            assert len((await db.scalars(sa.select(CreatorLevelHistory))).all()) == 1
            assert len((await db.scalars(sa.select(MarketReferral))).all()) == 1
    # The level shows in the second creator's own trust view only.
    trust = (await client.get("/v1/market/trust", headers=auth_header(two))).json()
    assert trust["history"] == [] and trust["level"] == 1
