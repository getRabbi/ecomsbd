"""Writing, answering and hearing about reviews, for deals and hires alike.

A hire called off after the work began can be reviewed; one called off before it cannot.
``items`` of the pending answer stay what installed phone apps read; hires are in
``hire_items``. The reviewed side replies once and reports once. A side is asked at most
three times and never after it wrote; no notice carries the stars or a word.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

import app.market.jobs  # noqa: F401  (registers the market handlers, as the worker does)
from app.common.feature_flags import FlagKey
from app.core.clock import DHAKA, utc_now
from app.core.config import get_settings
from app.db.session import system_session
from app.disputes.models import MarketDispute
from app.hires.models import Hire
from app.hires.reviews import open_hires, review_window
from app.notifications import review_templates
from app.notifications.models import NotificationKind
from app.notifications.templates import render
from app.reviews import notify
from app.reviews.nightly import reveal_due
from app.reviews.notify import due_step, reviews_due
from app.reviews.service import OpenJob
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.review_support import (
    change,
    creator,
    deliver_reviews,
    events_of,
    hire,
    load,
    review,
    reviews_on_fixture,  # noqa: F401
    shop,
    told,
)
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import ready_creator
from tests.test_hire_deliverables import _funded
from tests.test_hires import _offer_body
from tests.test_market_attribution import _deal
from tests.test_market_deals import _ready
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_market_trust import _end

NOW = datetime(2026, 12, 9, 6, 0, tzinfo=UTC)
DAY = timedelta(days=1)


def _tenant(row: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(str(row["tenant_id"]))


# -------------------------------------------------------------- the window ---


def test_a_hire_called_off_after_the_start_opens_when_it_ended() -> None:
    fortnight = 14 * DAY
    window = review_window("CANCELLED", None, None, written=False, started_at=NOW, ended_at=NOW)
    assert window == (NOW, NOW + fortnight)
    # Never started, or not over: nothing to say yet.
    assert review_window("CANCELLED", None, None, written=False, ended_at=NOW) == (None, None)
    assert review_window("FUNDED", None, None, written=False, started_at=NOW) == (None, None)
    for state in ("DECLINED", "WITHDRAWN", "EXPIRED"):
        assert review_window(state, None, None, written=False, ended_at=NOW) == (None, None)
    # A later settlement or decision: a new window only while nobody wrote.
    late = {"started_at": NOW, "ended_at": NOW}
    settled, decided = NOW + 3 * DAY, NOW + 9 * DAY
    assert review_window("CANCELLED", settled, None, written=False, **late)[0] == settled
    assert review_window("CANCELLED", settled, None, written=True, **late)[0] == NOW
    assert review_window("RESOLVED", settled, decided, written=False, **late)[0] == decided
    assert review_window("RESOLVED", settled, decided, written=True, **late)[0] == settled


@pytest.mark.usefixtures("market_flags", "hire_fakes", "escrow_on", "reviews_on")
async def test_cancelling_before_and_after_the_start(client: AsyncClient) -> None:
    seller, studio = await _seller(client), await ready_creator(client)
    shop_h, studio_h = auth_header(seller), auth_header(studio)

    async def cancel(hire_id: str) -> dict[str, Any]:
        done = await client.post(
            f"/v1/hires/{hire_id}/cancel", json={"reason": "Plans changed"}, headers=shop_h
        )
        assert done.status_code == 200, done.text
        assert done.json()["state"] == "CANCELLED"
        return (await client.get(f"/v1/hires/{hire_id}", headers=studio_h)).json()["review"]

    made = await client.post("/v1/hires", json=await _offer_body(studio), headers=shop_h)
    accepted = await client.post(f"/v1/hires/{made.json()['id']}/accept", json={}, headers=studio_h)
    assert accepted.status_code == 200, accepted.text
    before = await cancel(made.json()["id"])  # accepted, never paid
    assert (before["state"], before["can_write"]) == ("NOT_YET", False)

    funded = await _funded(client, seller, studio)
    after = await cancel(funded["id"])
    assert (after["state"], after["can_write"]) == ("OPEN", True)
    wrote = await client.post(
        f"/v1/hires/{funded['id']}/review", json={"stars": 2, "tags": []}, headers=studio_h
    )
    assert wrote.status_code == 201, wrote.text
    pending = (await client.get("/v1/market/reviews/pending", headers=shop_h)).json()
    assert [row["hire_id"] for row in pending["hire_items"]] == [funded["id"]]


# ------------------------------------------------------------ what is waiting ---


@pytest.mark.usefixtures("market_flags", "reviews_on")
async def test_pending_keeps_items_for_old_phones_and_adds_hires(client: AsyncClient) -> None:
    deal = await _deal(client)
    seller, studio = deal["shop"], deal["creator"]
    await _end(client, deal)
    now = utc_now()
    soon = await hire(_tenant(seller), _tenant(studio), settled_at=now - 9 * DAY)
    later = await hire(_tenant(seller), _tenant(studio), settled_at=now - 2 * DAY)
    await hire(_tenant(seller), _tenant(studio), settled_at=now - 15 * DAY)  # closed
    await hire(_tenant(seller), _tenant(studio), state="MEASURING")
    await hire(_tenant(seller), await creator(), settled_at=now - DAY)  # the shop's only

    body = (await client.get("/v1/market/reviews/pending", headers=auth_header(studio))).json()
    assert set(body) == {"enabled", "tags", "items", "hire_items"}
    (item,) = body["items"]
    # The released app reads ``contract_id as String`` from every item.
    assert set(item) == {
        "contract_id",
        "listing_id",
        "seller_tenant_id",
        "creator_tenant_id",
        "opens_at",
        "closes_at",
        "deal",
        "counterpart",
    }
    assert item["contract_id"] == deal["contract"]["id"]
    assert [row["hire_id"] for row in body["hire_items"]] == [str(soon), str(later)]
    first = body["hire_items"][0]
    assert first["title"] == "Secret Eid video" and first["counterpart"]["name"]
    assert "CLEAR_BRIEF" in first["tags"] and first["opens_at"] < first["closes_at"]
    assert "contract_id" not in first

    async def count(who: dict[str, Any]) -> int:
        answer = await client.get("/v1/market/reviews/count", headers=auth_header(who))
        assert answer.status_code == 200 and set(answer.json()) == {"pending"}
        return answer.json()["pending"]

    assert await count(studio) == 3 and await count(seller) == 4
    await review(_tenant(seller), _tenant(studio), by="CREATOR", hire_id=soon, at=now, shown=False)
    assert await count(studio) == 2 and await count(seller) == 4
    await set_flags([str(FlagKey.MARKET_REVIEWS_ENABLED)], enabled=False)
    off = (await client.get("/v1/market/reviews/pending", headers=auth_header(studio))).json()
    assert (off["enabled"], off["items"], off["hire_items"]) == (False, [], [])
    assert await count(studio) == 0


# ---------------------------------------------------------- reply and report ---


async def _post(
    client: AsyncClient, who: dict[str, Any], review_id: Any, what: str, **b: Any
) -> Any:
    return await client.post(
        f"/v1/market/reviews/{review_id}/{what}", json=b, headers=auth_header(who)
    )


@pytest.mark.usefixtures("market_flags", "reviews_on")
async def test_the_reviewed_side_replies_once(client: AsyncClient) -> None:
    seller, studio, stranger = await _seller(client), await _ready(client), await _ready(client)
    pair = (_tenant(seller), _tenant(studio))
    about_shop = await review(*pair, by="CREATOR", stars=2, text="Late payment")
    blind = await review(*pair, by="CREATOR", shown=False)

    assert (await _post(client, stranger, about_shop, "reply", text="Hi")).status_code == 404
    assert (await _post(client, seller, blind, "reply", text="Hi")).status_code == 404
    author = await _post(client, studio, about_shop, "reply", text="Me again")
    assert author.status_code == 403 and author.json()["code"] == "MARKET_REVIEW_NOT_ABOUT_YOU"
    assert author.json()["message_bn"]
    for text in ("   ", "x" * 301):
        assert (await _post(client, seller, about_shop, "reply", text=text)).status_code == 422

    done = await _post(client, seller, about_shop, "reply", text="Sorry!  Call 01700000042 please")
    assert done.status_code == 201, done.text
    view = done.json()
    assert view["reply"]["text_masked"] and "01700000042" not in view["reply"]["text"]
    assert view["can_reply"] is False and view["can_report"] is True
    again = await _post(client, seller, about_shop, "reply", text="One more")
    assert again.status_code == 409 and again.json()["code"] == "MARKET_REVIEW_REPLY_EXISTS"

    # The author reads the reply, in their own list, and hears about it once.
    given = await client.get("/v1/market/reviews?scope=given", headers=auth_header(studio))
    shown = next(row for row in given.json()["items"] if row["id"] == str(about_shop))
    assert shown["reply"]["text"].startswith("Sorry!") and shown["can_reply"] is False
    await deliver_reviews(pair[0])
    await deliver_reviews(pair[0])
    (notice,) = await told(pair[1])
    assert notice.payload["params"]["event"] == "REVIEW_REPLY" and "Sorry" not in notice.body
    assert await told(pair[0]) == []

    # 30 days after the review was shown it is too late; a removed one takes no reply.
    old = await review(*pair, by="CREATOR", at=utc_now() - 31 * DAY)
    late = await _post(client, seller, old, "reply", text="Hello")
    assert late.status_code == 409 and late.json()["code"] == "MARKET_REVIEW_REPLY_CLOSED"
    gone = await review(*pair, by="CREATOR", moderation_state="REMOVED")
    refused = await _post(client, seller, gone, "reply", text="Hello")
    assert refused.json()["code"] == "MARKET_REVIEW_REPLY_CLOSED"


@pytest.mark.usefixtures("market_flags", "reviews_on")
async def test_the_reviewed_side_reports_once(client: AsyncClient) -> None:
    deal = await _deal(client)  # a deal's review, where the reply test has a hire's
    seller, studio = deal["shop"], deal["creator"]
    about_creator = await review(
        _tenant(seller),
        _tenant(studio),
        contract_id=uuid.UUID(deal["contract"]["id"]),
        stars=1,
        text="Awful words",
    )
    stranger = await _seller(client)
    assert (
        await _post(client, stranger, about_creator, "report", reason="ABUSE")
    ).status_code == 404
    author = await _post(client, seller, about_creator, "report", reason="ABUSE")
    assert author.json()["code"] == "MARKET_REVIEW_NOT_ABOUT_YOU"
    wrong = await _post(client, studio, about_creator, "report", reason="LOW_RATING")
    assert wrong.status_code == 422 and wrong.json()["details"]["field"] == "reason"
    done = await _post(client, studio, about_creator, "report", reason="ABUSE", note=" Rude ")
    assert done.status_code == 201, done.text
    assert done.json()["reported"] is True and done.json()["can_report"] is False
    again = await _post(client, studio, about_creator, "report", reason="FAKE")
    assert again.status_code == 409 and again.json()["code"] == "MARKET_REVIEW_REPORTED"
    row = await load(about_creator)
    assert (row.report_reason, row.report_note, row.moderated_at) == ("ABUSE", "Rude", None)

    # It still counts and shows until staff decide; the author is not told of the report.
    listed = "/v1/market/reviews?scope="
    mine = (await client.get(f"{listed}given", headers=auth_header(seller))).json()["items"][0]
    assert (mine["reported"], mine["text"]) == (False, "Awful words")
    for state, text in (("TEXT_HIDDEN", None), ("REMOVED", None), ("VISIBLE", "Awful words")):
        await change(about_creator, moderation_state=state)
        got = await client.get(f"{listed}received", headers=auth_header(studio))
        (item,) = got.json()["items"]
        assert (item["moderation"], item["text"], item["stars"]) == (state, text, 1)

    # The kill switch stops replies and reports; reading goes on.
    await set_flags([str(FlagKey.MARKET_REVIEWS_ENABLED)], enabled=False)
    for what, body in (("reply", {"text": "Hi"}), ("report", {"reason": "FAKE"})):
        off = await _post(client, studio, about_creator, what, **body)
        assert off.status_code == 403 and off.json()["code"] == "FEATURE_DISABLED"
    still = await client.get(f"{listed}received", headers=auth_header(studio))
    assert len(still.json()["items"]) == 1


# ------------------------------------------------------------------- notices ---


def test_every_review_notice_has_both_languages() -> None:
    assert set(review_templates.EN) == set(review_templates.BN)
    steps = {step for step, _ in notify.STEPS}
    assert steps | {"REVIEW_WRITTEN", "REVIEWS_IN", "REVIEW_SHOWN", "REVIEW_REPLY"} == set(
        review_templates.EN
    )
    for event in review_templates.EN:
        for locale in ("en", "bn"):
            for kind, subject in (
                (NotificationKind.HIRE_UPDATE, {"job": "Eid video"}),
                (NotificationKind.MARKET_DEAL_UPDATE, {"deal": "Eid video", "deal_bn": ""}),
            ):
                params = {"event": event, "who": "Rima", "days": 3, **subject}
                title, body = render(kind, params, locale) or ("", "")
                assert title and body and "{" not in title + body, (event, locale)
                assert "Eid video" in title + body
    last = {"event": "REVIEW_LAST", "who": "Rima", "job": "Eid video", "days": 3}
    assert render(NotificationKind.HIRE_UPDATE, last, "en")[0] == "3 days left to review Rima"  # type: ignore[index]
    assert "৩ দিন" in render(NotificationKind.HIRE_UPDATE, last, "bn")[0]  # type: ignore[index]
    # A settled hire asks for the rating only while reviews can be written.
    settled = {"event": "HIRE_SETTLED", "who": "Rima", "job": "Eid video"}
    assert "rate Rima" not in render(NotificationKind.HIRE_UPDATE, settled, "en")[1]  # type: ignore[index]
    asks = render(NotificationKind.HIRE_UPDATE, {**settled, "review": True}, "en")
    assert asks is not None and asks[1] == "Eid video: see what was paid, then rate Rima."


def _job(opens_at: datetime, *, announced: bool = False) -> OpenJob:
    return OpenJob(
        kind="HIRE",
        id=uuid.uuid4(),
        seller_tenant_id=uuid.uuid4(),
        creator_tenant_id=uuid.uuid4(),
        opens_at=opens_at,
        closes_at=opens_at + 14 * DAY,
        written=frozenset(),
        announced=announced,
    )


def test_a_step_is_due_on_its_day_or_the_day_after() -> None:
    run = datetime(2026, 12, 20, 11, 0, tzinfo=DHAKA)
    expected = {
        0: "REVIEW_OPEN",
        1: "REVIEW_OPEN",
        2: None,
        3: "REVIEW_DAY3",
        4: "REVIEW_DAY3",
        5: None,
        10: None,
        11: "REVIEW_LAST",
        12: "REVIEW_LAST",
        13: None,
    }
    for days, step in expected.items():
        assert due_step(_job(run - days * DAY - timedelta(hours=1)), run) == step, days
    # The settled notice was the first request already.
    assert due_step(_job(run - DAY, announced=True), run) is None
    assert due_step(_job(run - 3 * DAY, announced=True), run) == "REVIEW_DAY3"


async def _run_on(monkeypatch: pytest.MonkeyPatch, at: datetime) -> dict[str, Any]:
    monkeypatch.setattr(notify, "utc_now", lambda: at)
    return await reviews_due()


@pytest.mark.usefixtures("reviews_on")
async def test_a_side_is_asked_three_times_and_not_after_it_wrote(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seller, who = await shop(name="Noor"), await creator(name="Mina")
    opened = (utc_now() - 14 * DAY).astimezone(DHAKA).replace(hour=15, minute=0)
    ended = {"state": "CANCELLED", "started_at": opened - DAY, "ended_at": opened}
    job = await hire(seller, who, **ended)
    eleven = opened.replace(hour=11)
    # Every morning of the window, twice, as a retried job would.
    for day in range(14):
        for _ in range(2):
            await _run_on(monkeypatch, eleven + day * DAY)
        if day == 5:
            await review(seller, who, by="CREATOR", hire_id=job, shown=False)
    assert events_of(await told(seller)) == ["REVIEW_OPEN", "REVIEW_DAY3", "REVIEW_LAST"]
    assert events_of(await told(who)) == ["REVIEW_OPEN", "REVIEW_DAY3"]
    last = (await told(seller))[-1]
    assert last.payload["params"] == {
        "event": "REVIEW_LAST",
        "who": "Mina",
        "days": 3,
        "job": "Secret Eid video",
    }
    assert last.payload["target"] == {"route": "hire_seller", "id": str(job)}
    assert last.entity_id == job and last.title == "3 days left to review Mina"


@pytest.mark.usefixtures("reviews_on")
async def test_no_backlog_when_the_switch_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    run = utc_now().astimezone(DHAKA).replace(hour=11, minute=0)
    seller, who = await shop(), await creator()
    for days in (2, 5, 7, 9, 13):
        await hire(seller, who, settled_at=run - days * DAY)
    settled = await hire(seller, who, settled_at=run - timedelta(hours=2))  # its notice asked
    kill_fee = await hire(seller, who, settled_at=run - timedelta(hours=2), kind="KILL_FEE")
    await set_flags([str(FlagKey.MARKET_REVIEWS_ENABLED)], enabled=False)
    assert (await _run_on(monkeypatch, run)).get("skipped") == "market_reviews_enabled off"
    assert await told(seller) == []
    await set_flags([str(FlagKey.MARKET_REVIEWS_ENABLED)])
    monkeypatch.setattr(notify, "CHUNK", 3)  # more rows than one chunk holds
    report = await _run_on(monkeypatch, run)
    assert report["hires"] >= 2 and not report.get("skipped")
    for tenant in (seller, who):
        (only,) = await told(tenant)
        assert only.payload["target"]["id"] == str(kill_fee) != str(settled)


@pytest.mark.usefixtures("reviews_on")
async def test_a_reopened_window_and_a_dispute(monkeypatch: pytest.MonkeyPatch) -> None:
    run = utc_now().astimezone(DHAKA).replace(hour=11, minute=0)
    seller, who = await shop(), await creator()
    disputed = await hire(seller, who, state="DISPUTED", settled_at=run - 3 * DAY)
    decided = await hire(seller, who, state="RESOLVED", settled_at=run - 40 * DAY)
    async with system_session("test: a decided dispute") as db:
        db.add(
            MarketDispute(
                seller_tenant_id=seller,
                creator_tenant_id=who,
                hire_id=decided,
                kind="OTHER",
                state="RESOLVED",
                opened_by_side="SELLER",
                summary="Views",
                respond_by=run,
                resolved_at=run - 3 * DAY,
            )
        )
    async with system_session("test: open windows") as db:
        found, _ = await open_hires(db, run, limit=100_000)
    ours = {job.id: job for job in found if job.seller_tenant_id == seller}
    assert set(ours) == {decided} and disputed not in ours
    assert ours[decided].opens_at == run - 3 * DAY
    await _run_on(monkeypatch, run)
    assert events_of(await told(seller)) == ["REVIEW_DAY3"]


@pytest.mark.usefixtures("market_flags", "reviews_on")
async def test_a_deal_is_announced_like_a_hire_and_both_reviews_are_in_once(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    deal = await _deal(client)
    seller, studio = deal["shop"], deal["creator"]
    contract_id = deal["contract"]["id"]
    await _end(client, deal)

    async def write(who: dict[str, Any], **body: Any) -> None:
        done = await client.post(
            "/v1/market/reviews",
            json={"contract_id": contract_id, "stars": 1, "tags": [], **body},
            headers=auth_header(who),
        )
        assert done.status_code == 201, done.text

    # In the first two days the job asks both sides.
    await _run_on(monkeypatch, utc_now() + timedelta(minutes=1))
    (asked,) = await told(_tenant(studio))
    assert asked.kind == "MARKET_DEAL_UPDATE"
    assert asked.payload["target"] == {
        "route": "market_studio",
        "event": "REVIEW_OPEN",
        "contract_id": contract_id,
    }
    assert deal["listing"]["title_en"] in asked.body

    await write(seller, text="Terrible words")
    await deliver_reviews(_tenant(seller))
    assert events_of(await told(_tenant(studio))) == ["REVIEW_OPEN", "REVIEW_WRITTEN"]
    assert events_of(await told(_tenant(seller))) == ["REVIEW_OPEN"]
    # "The other side wrote" was the second request: day 3 stays quiet.
    await _run_on(monkeypatch, utc_now() + 3 * DAY)
    assert events_of(await told(_tenant(studio))) == ["REVIEW_OPEN", "REVIEW_WRITTEN"]

    await write(studio, stars=5)
    for _ in range(2):  # the outbox may deliver an event again
        await deliver_reviews(_tenant(seller))
    assert events_of(await told(_tenant(seller))) == ["REVIEW_OPEN", "REVIEWS_IN"]
    # The second writer read the first review on pressing Send.
    assert events_of(await told(_tenant(studio))) == ["REVIEW_OPEN", "REVIEW_WRITTEN"]
    for tenant in (seller, studio):
        for notice in await told(_tenant(tenant)):
            words = f"{notice.title} {notice.body} {notice.payload}"
            assert "Terrible" not in words and "stars': " not in words


async def test_a_review_shown_because_the_window_closed_is_told_once() -> None:
    seller, who = await shop(name="Noor"), await creator()
    now = utc_now()
    lone = await review(seller, who, stars=2, text="Hidden until now", shown=False)
    stale = await review(seller, who, shown=False)
    await change(lone, reveal_due_at=now - timedelta(hours=3))
    await change(stale, reveal_due_at=now - 5 * DAY)
    async with system_session("test: nightly reveal") as db:
        assert await reveal_due(db, now) >= 2
    async with system_session("test: nightly reveal again") as db:
        assert await reveal_due(db, now) == 0
    assert (await load(lone)).revealed_at == (await load(lone)).reveal_due_at
    (event,) = await deliver_reviews(seller)
    # 02:00 is quiet: the news waits for the morning instead of losing its push.
    due = event.available_at.astimezone(DHAKA)
    assert due >= now and (due.hour, due.minute) >= (9, 5)
    await deliver_reviews(seller)
    (notice,) = await told(who)
    assert notice.payload["params"]["event"] == "REVIEW_SHOWN"
    assert notice.payload["params"]["who"] == "Noor" and "Hidden" not in notice.body
    assert await told(seller) == []


# ------------------------------------------------------------------ deletion ---


async def test_a_deleted_account_takes_its_words_with_it() -> None:
    from app.privacy.market import close_marketplace

    seller, who, other = await shop(), await creator(), await creator()
    written = await review(seller, who, text="By the shop", reply_text="By Mina", stars=4)
    answered = await review(
        seller,
        who,
        by="CREATOR",
        text="By Mina",
        reply_text="By the shop",
        report_reason="FAKE",
        report_note="Told by the shop",
        reported_at=utc_now(),
        reply_at=utc_now(),
    )
    elsewhere = await review(await shop(), other, text="Someone else", reply_text="Not touched")
    async with system_session("test: deletion") as db:
        steps = await close_marketplace(db, get_settings(), seller)
    assert steps["review_text_erased"] == 1 and steps["review_replies_erased"] == 1
    mine, theirs = await load(written), await load(answered)
    assert (mine.text, mine.reply_text, mine.stars) == (None, "By Mina", 4)
    assert (theirs.text, theirs.reply_text, theirs.report_note) == ("By Mina", None, None)
    assert theirs.reported_at is not None  # staff still see that it was reported
    untouched = await load(elsewhere)
    assert (untouched.text, untouched.reply_text) == ("Someone else", "Not touched")
    async with system_session("test: hires stay") as db:
        assert await db.scalar(
            sa.select(sa.func.count()).select_from(Hire).where(Hire.seller_tenant_id == seller)
        )
