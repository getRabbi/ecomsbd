"""V6 WP-H6.1: reviews of hires (spec §2.10.9, §3.1; V5 §3.12 double-blind).

The window (settled, disputed, resolved, 14 days), the double-blind flow through the
API, the flag, outsiders; the CPA contract a hire opened has no review of its own; hire
reviews feed the V5 rating, the "Top rated" and "On-time pro" badges and the public hire
record from k = 5, without a text, a shop or a job.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import FlagKey
from app.core.clock import utc_now
from app.creator_profiles.growth import Facts, badges_for
from app.db.session import system_session
from app.hires.models import Hire, HireDeliverable, HireSettlement, HireState
from app.hires.reviews import hire_record, review_window
from app.market.deal_models import ContractSource, MarketContract
from app.notifications.models import Notification
from app.reviews.models import MarketReview
from app.reviews.nightly import hire_ratings, ratings, reveal_due
from app.reviews.service import window_of
from app.reviews.trust import HIRE_TAGS, TAGS
from app.social.fakes import FakePlatform
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.review_support import deliver_reviews, events_of, told
from tests.review_support import shop as a_shop
from tests.test_auth_flow import auth_header
from tests.test_hire_settle import CPM, _published, _published_at, _read, _settle
from tests.test_hires import _deliver, _id, _notices, _system
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _seller, market_flags  # noqa: F401

NOW = datetime(2026, 12, 9, 6, 0, tzinfo=UTC)


@pytest.fixture
async def reviews_on() -> AsyncIterator[None]:
    await set_flags([str(FlagKey.MARKET_REVIEWS_ENABLED)])
    yield
    await set_flags([str(FlagKey.MARKET_REVIEWS_ENABLED)], enabled=False)


# ------------------------------------------------------------------ pure ---


def test_the_window_opens_with_the_money_and_never_reopens_after_a_review() -> None:
    settled, resolved = NOW, NOW + timedelta(days=31)
    fortnight = timedelta(days=14)
    assert review_window("MEASURING", None, None, written=False) == (None, None)
    assert review_window("SETTLED", settled, None, written=False) == (settled, settled + fortnight)
    assert review_window("DISPUTED", settled, None, written=False) == (None, None)
    # Decided before anyone wrote: both get the whole window again.
    assert review_window("RESOLVED", settled, resolved, written=False) == (
        resolved,
        resolved + fortnight,
    )
    # Someone wrote (and it may be revealed by now): no second chance to answer it.
    assert review_window("RESOLVED", settled, resolved, written=True)[0] == settled


def test_a_hires_own_contract_is_reviewed_through_the_hire() -> None:
    contract = MarketContract(source=ContractSource.HIRE, ended_at=NOW)
    assert window_of(contract, NOW) == (None, None)
    contract.source = ContractSource.OPEN_TAKE
    assert window_of(contract, None)[0] == NOW


def test_hire_tags_cover_the_four_subjects() -> None:
    seller = HIRE_TAGS["SELLER"]
    for tag in ("GREAT_CONTENT", "POSTED_ON_TIME", "EASY_TO_WORK_WITH", "GOOD_RESULTS"):
        assert tag in seller
    assert set(HIRE_TAGS) == set(TAGS)
    assert all(len(set(tags)) == 8 for tags in HIRE_TAGS.values())


def test_reviews_can_take_the_on_time_badge_away() -> None:
    good = Facts(handed_in=10, on_time=10)
    assert "ON_TIME_PRO" in badges_for(good)
    assert "ON_TIME_PRO" in badges_for(Facts(handed_in=10, on_time=10, hire_reviews=4, said_late=4))
    late = Facts(handed_in=10, on_time=10, hire_reviews=5, said_late=1)
    assert "ON_TIME_PRO" not in badges_for(late)
    assert "ON_TIME_PRO" in badges_for(Facts(handed_in=10, on_time=10, hire_reviews=6, said_late=1))


# ------------------------------------------------------------------- flow ---


async def _settled(
    client: AsyncClient, shop: dict[str, Any], yt: FakePlatform
) -> tuple[dict[str, Any], dict[str, Any]]:
    """A CPM hire settled now (its readings a week ahead, its settle day moved to now)."""
    creator, hire, video = await _published(client, shop, yt, terms=CPM)
    published = await _published_at(hire["id"])
    video.views = 42_300
    await _read(published + timedelta(days=7, minutes=1))
    await _settle(published + timedelta(days=7, minutes=2))
    await _settled_days_ago(hire["id"], 0)
    return creator, hire


async def _settled_days_ago(hire_id: str, days: int) -> None:
    await _system(
        sa.update(HireSettlement)
        .where(HireSettlement.hire_id == uuid.UUID(hire_id))
        .values(settled_at=utc_now() - timedelta(days=days, minutes=1))
    )


async def _write(client: AsyncClient, who: dict[str, Any], hire_id: str, **body: Any) -> Any:
    return await client.post(
        f"/v1/hires/{hire_id}/review",
        json={"stars": 5, "tags": [], **body},
        headers=auth_header(who),
    )


async def _review(client: AsyncClient, who: dict[str, Any], hire_id: str) -> dict[str, Any]:
    response = await client.get(f"/v1/hires/{hire_id}", headers=auth_header(who))
    assert response.status_code == 200, response.text
    return response.json()["review"]


@pytest.mark.usefixtures("market_flags", "hire_fakes", "escrow_on", "reviews_on")
async def test_both_sides_review_a_settled_hire_double_blind(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    creator, hire, video = await _published(client, shop, hire_fakes["youtube"], terms=CPM)
    early = await _write(client, shop, hire["id"])
    assert early.status_code == 409 and early.json()["code"] == "MARKET_REVIEW_NOT_YET"
    assert (await _review(client, creator, hire["id"]))["state"] == "NOT_YET"
    published = await _published_at(hire["id"])
    video.views = 42_300
    await _read(published + timedelta(days=7, minutes=1))
    await _settle(published + timedelta(days=7, minutes=2))
    await _settled_days_ago(hire["id"], 0)

    before = await _review(client, shop, hire["id"])
    assert (before["state"], before["can_write"], before["enabled"]) == ("OPEN", True, True)
    assert before["tags"] == list(HIRE_TAGS["SELLER"])
    wrong = await _write(client, shop, hire["id"], tags=["REAL_BUYERS"])
    assert wrong.status_code == 422  # a V5 deal's tag, not a hire's
    written = await _write(
        client,
        shop,
        hire["id"],
        stars=5,
        tags=["GREAT_CONTENT", "GOOD_RESULTS"],
        text="Great work, call me on 01700000042",
    )
    assert written.status_code == 201, written.text
    mine = written.json()["review"]["mine"]
    assert mine["text_masked"] and "01700000042" not in mine["text"]
    assert mine["hire_id"] == hire["id"] and mine["contract_id"] is None
    assert (await _write(client, shop, hire["id"])).json()["code"] == "MARKET_REVIEW_EXISTS"

    # The creator knows a review waits, and nothing of what it says.
    waiting = await client.get(f"/v1/hires/{hire['id']}", headers=auth_header(creator))
    blind = waiting.json()["review"]
    assert blind["theirs_submitted"] and blind["theirs"] is None
    assert "Great work" not in waiting.text
    received = await client.get("/v1/market/reviews?scope=received", headers=auth_header(creator))
    assert received.json()["items"] == []

    answered = await _write(client, creator, hire["id"], stars=4, tags=["CLEAR_BRIEF"])
    assert answered.status_code == 201, answered.text
    assert answered.json()["review"]["theirs"]["stars"] == 5
    assert (await _review(client, shop, hire["id"]))["theirs"]["tags"] == ["CLEAR_BRIEF"]
    listed = (
        await client.get("/v1/market/reviews?scope=received", headers=auth_header(creator))
    ).json()["items"]
    assert [i["hire_id"] for i in listed] == [hire["id"]]
    assert listed[0]["deal"]["title_en"] == hire["title"] and listed[0]["counterpart"]["name"]
    about = await client.get(
        f"/v1/market/creators/{creator['handle']}/reviews", headers=auth_header(shop)
    )
    assert about.json()["items"][0]["stars"] == 5

    outsider = await _seller(client)
    assert (await _write(client, outsider, hire["id"])).status_code == 404
    await _deliver(shop)
    await deliver_reviews(_id(shop))
    # Told late, after both had written: only the first writer has news (F4).
    assert events_of(await told(_id(shop))) == ["REVIEWS_IN"]
    assert events_of(await told(_id(creator))) == []
    for side in (shop, creator):
        events = await _notices(_id(side))
        assert "HIRE_REVIEWED" not in events and "HIRE_SETTLED" in events
    async with system_session("test: the settled notice asks for the rating") as db:
        settled = [
            row
            for row in (
                await db.scalars(
                    sa.select(Notification).where(Notification.tenant_id == _id(creator))
                )
            ).all()
            if row.payload["params"].get("event") == "HIRE_SETTLED"
        ]
    assert settled[0].payload["params"]["review"] is True and "then rate" in settled[0].body


@pytest.mark.usefixtures("market_flags", "hire_fakes", "escrow_on")
async def test_the_window_closes_disputes_pause_it_and_the_flag_gates_writing(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    creator, hire = await _settled(client, shop, hire_fakes["youtube"])
    off = await _write(client, shop, hire["id"])
    assert off.status_code == 403 and off.json()["code"] == "FEATURE_DISABLED"
    assert (await _review(client, shop, hire["id"]))["enabled"] is False
    await set_flags([str(FlagKey.MARKET_REVIEWS_ENABLED)])
    try:
        await _system(
            sa.update(Hire).where(Hire.id == uuid.UUID(hire["id"])).values(state=HireState.DISPUTED)
        )
        paused = await _write(client, shop, hire["id"])
        assert paused.json()["code"] == "MARKET_REVIEW_NOT_YET"
        await _system(
            sa.update(Hire).where(Hire.id == uuid.UUID(hire["id"])).values(state=HireState.SETTLED)
        )
        assert (await _write(client, creator, hire["id"], stars=2)).status_code == 201
        # Nobody answered for 14 days: the lone review is shown, and it is too late.
        await _system(
            sa.update(MarketReview)
            .where(MarketReview.hire_id == uuid.UUID(hire["id"]))
            .values(reveal_due_at=utc_now() - timedelta(hours=1))
        )
        await _settled_days_ago(hire["id"], 15)
        late = await _review(client, shop, hire["id"])
        assert late["state"] == "CLOSED" and late["theirs"]["stars"] == 2
        assert (await _write(client, shop, hire["id"])).json()["code"] == "MARKET_REVIEW_CLOSED"
        async with system_session("test: the nightly reveal") as db:
            assert await reveal_due(db, utc_now()) >= 1
    finally:
        await set_flags([str(FlagKey.MARKET_REVIEWS_ENABLED)], enabled=False)


# ------------------------------------------------------- badges and profile ---


async def _add(hire: Hire, number: int, **values: Any) -> None:
    """A copy of ``hire`` (handed in) with a revealed review from its seller."""
    now = utc_now()
    skip = {"id", "bid_id", "created_at", "updated_at"}
    copied = {c.key: getattr(hire, c.key) for c in Hire.__mapper__.columns if c.key not in skip}
    # A shop of its own each time: only three reviews of one shop count.
    copied["seller_tenant_id"] = await a_shop()
    async with system_session("test: reviewed hires") as db:
        row = Hire(**copied)
        db.add(row)
        await db.flush()
        parties = {
            "seller_tenant_id": row.seller_tenant_id,
            "creator_tenant_id": hire.creator_tenant_id,
            "hire_id": row.id,
        }
        db.add(
            HireDeliverable(
                **parties,
                format=hire.format,
                state="LIVE",
                published_at=now - timedelta(days=number),
                published_late=values.get("late", False),
            )
        )
        if "stars" in values:
            db.add(
                MarketReview(
                    **parties,
                    author_side="SELLER",
                    stars=values["stars"],
                    tags=values.get("tags", []),
                    text="private words",
                    reply_text="private reply",
                    submitted_at=now - timedelta(days=number),
                    reveal_due_at=now,
                    revealed_at=now - timedelta(days=number),
                )
            )


@pytest.mark.usefixtures("market_flags", "hire_fakes", "escrow_on")
async def test_hire_reviews_feed_the_rating_and_the_public_record_from_five(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop = await _seller(client)
    creator, hire = await _settled(client, shop, hire_fakes["youtube"])
    tenant = _id(creator)
    async with system_session("test: the hire") as db:
        row = await db.get(Hire, uuid.UUID(hire["id"]))
        assert row is not None
        assert await hire_record(db, tenant) is None  # one finished hire: nothing public
    for n in range(4):
        await _add(row, n + 1, stars=5, tags=["GREAT_CONTENT", "POSTED_ON_TIME"])
    async with system_session("test: four reviews") as db:
        four = await hire_record(db, tenant)
        assert four is not None and "rating" not in four and four["finished_band"] == "5+"
    await _add(row, 6, stars=4, tags=["SLOW_TO_POST"], late=True)
    async with system_session("test: five reviews") as db:
        record = await hire_record(db, tenant)
        rated = await hire_ratings(db, utc_now(), [tenant])
        both = await ratings(db, utc_now())
    assert record is not None
    assert record["reviews"] == 5 and record["rating"] == rated[tenant]["rating"]
    assert record["rating_avg"] == "4.8"  # (4 x 5 + 4) / 5, the plain mean
    assert record["on_time_bps"] == 8333  # 5 of 6
    assert record["tags"] == ["GREAT_CONTENT", "POSTED_ON_TIME"]  # one shop said "slow"
    assert len(record["recent"]) == 5 and set(record["recent"][0]) == {"stars", "tags", "month"}
    assert "private words" not in str(record) and str(_id(shop)) not in str(record)
    # The one V5 rating of the workspace counts the hire reviews too.
    assert both["CREATOR"][str(tenant)]["reviews"] == 5

    from app.creator_profiles.growth import write_badges
    from app.market.projections import sync_creator

    async with system_session("test: projection") as db:
        await sync_creator(db, tenant)
        await write_badges(db)
    public = await client.get(
        f"/v1/public/creators/{creator['handle']}", headers={"X-Forwarded-For": "198.51.100.77"}
    )
    assert public.status_code == 200, public.text
    channel = public.json()["channel"]
    assert channel["hire_record"]["reviews"] == 5
    assert "ON_TIME_PRO" not in channel["badges"]  # one review in five says "slow"
    assert "private words" not in public.text and "private reply" not in public.text
