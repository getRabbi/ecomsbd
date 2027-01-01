"""V6 WP-H3.1: deliverables (spec §2.4-§2.6, §2.9, §2.10.6, H6, H7).

Drafts (a link or up to three images), at most ``revisions_allowed`` change requests,
approval (or auto-approval after 72 h), publish with the disclosure tick and the
ownership match, the API live check one hour later (or the seller's confirmation
without an API), a failed check fixed in time or sent to a dispute, ``min_live_days``,
UGC files instead of a post, and the seller's full refund when the post is 3 days late.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common import object_storage
from app.core.clock import utc_now
from app.core.config import Settings, get_settings
from app.db.session import system_session
from app.hires.deliverables import (
    DeliverableService,
    check_timestamps,
    image_key_ok,
    keep_live_days,
    reading_ok,
)
from app.hires.formats import get_formats
from app.hires.models import Hire, HireDeliverable
from app.hires.notify import RECIPIENTS
from app.notifications import hire_templates
from app.social import registry
from app.social.fakes import FakePlatform
from app.social.port import ContentRef, StatsReading
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import ready_creator
from tests.test_hires import _deliver, _id, _notices, _offer_body, _system
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_sponsored import _balances, _deposit, _invariants_ok
from tests.test_market_supply import _seller, market_flags  # noqa: F401

pytestmark = pytest.mark.usefixtures("market_flags", "hire_fakes", "escrow_on", "storage")

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def storage(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    files: dict[str, bytes] = {}

    class FakeStorage:
        def __init__(self, _settings: Any) -> None:
            pass

        async def put(self, key: str, content: bytes, content_type: str = "") -> None:
            files[key] = content

        async def presigned_get_url(self, key: str, *, expires_seconds: int = 600) -> str:
            return f"https://r2.example.test/{key}?ttl={expires_seconds}"

    monkeypatch.setattr(object_storage, "ObjectStorage", FakeStorage)
    monkeypatch.setattr(Settings, "r2_configured", property(lambda _self: True))
    return files


# ---------------------------------------------------------------- rules ---


def test_timestamps_follow_each_formats_proof() -> None:
    formats = get_formats()
    midroll, lower = formats.require("MIDROLL_SEGMENT"), formats.require("OVERLAY_LOWER_THIRD")
    end_card, short = formats.require("END_CARD"), formats.require("SHORT_VIDEO")
    assert check_timestamps(midroll, []) == ["timestamps_required"]
    assert check_timestamps(midroll, [{"start_s": 60, "end_s": 120}]) == []
    assert check_timestamps(midroll, [{"start_s": 60, "end_s": 70}]) == ["segment_length"]
    assert check_timestamps(midroll, [{"start_s": 0, "end_s": 91}]) == ["segment_length"]
    assert check_timestamps(lower, [{"start_s": 5, "end_s": 14}]) == ["on_screen_too_short"]
    two = [{"start_s": 5, "end_s": 10}, {"start_s": 30, "end_s": 35}]
    assert check_timestamps(lower, two) == []
    assert check_timestamps(end_card, [{"start_s": 300, "end_s": 307}]) == []
    assert check_timestamps(end_card, [{"start_s": 300, "end_s": 312}]) == ["segment_length"]
    assert check_timestamps(short, []) == []  # a Short is the whole video
    assert "timestamps_order" in check_timestamps(lower, [{"start_s": 40, "end_s": 20}])


def test_min_live_days_reading_rules_and_image_keys() -> None:
    assert keep_live_days({"model": "FLAT", "price_paisa": 1000}) == 30
    assert keep_live_days({"model": "FLAT", "price_paisa": 1000, "min_live_days": 60}) == 60
    cpm = {"model": "CPM", "rate_per_1000_paisa": 100, "cap_paisa": 1000}
    assert keep_live_days(cpm) is None
    plus = {"model": "FLAT_PLUS_CPM", "base_paisa": 10, "rate_per_1000_paisa": 1, "cap_paisa": 99}
    assert keep_live_days({**plus, "min_live_days": 14}) == 14

    ref = ContentRef("youtube", "abcdefghijk", "video", "https://youtu.be/abcdefghijk", "UC1")
    now = utc_now()
    assert reading_ok(StatsReading(ref, now, True, views=5, channel_id="UC1"), ref)
    assert not reading_ok(StatsReading(ref, now, False), ref)
    assert not reading_ok(None, ref)
    assert not reading_ok(StatsReading(ref, now, True, privacy="unlisted"), ref)
    assert not reading_ok(StatsReading(ref, now, True, channel_id="UC2"), ref)

    hire_id = uuid.uuid4()
    assert image_key_ok(hire_id, f"hires/{hire_id}/{uuid.uuid4().hex}.png")
    assert not image_key_ok(hire_id, f"hires/{uuid.uuid4()}/{uuid.uuid4().hex}.png")
    assert not image_key_ok(hire_id, f"market/threads/{hire_id}/{uuid.uuid4().hex}.png")
    assert not image_key_ok(hire_id, f"hires/{hire_id}/../x.png")


def test_every_deliverable_event_has_a_notice_in_both_languages() -> None:
    for event in (
        "DRAFT_SUBMITTED",
        "REVISION_REQUESTED",
        "DRAFT_APPROVED",
        "DRAFT_AUTO_APPROVED",
        "FILES_DELIVERED",
        "FILES_REPLACED",
        "PUBLISH_DUE",
        "PUBLISHED",
        "REPUBLISHED",
        "LIVE_CHECK_OK",
        "LIVE_CHECK_FAILED",
        "LIVE_CHECK_DISPUTED",
        "SELLER_CONFIRMED",
        "SELLER_AUTO_CONFIRMED",
        "LATE_CANCELLED",
    ):
        key = f"HIRE_{event}"
        assert key in RECIPIENTS and key in hire_templates.EN and key in hire_templates.BN


def test_publish_due_is_inside_the_brief_window() -> None:
    service = DeliverableService(None, get_settings())  # type: ignore[arg-type]
    approved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    hire = Hire(publish_from=None, publish_by=None)
    assert service.publish_due(hire, approved) == approved + timedelta(days=7)
    hire = Hire(publish_from=None, publish_by=approved + timedelta(days=3))
    assert service.publish_due(hire, approved) == approved + timedelta(days=3)
    later = approved + timedelta(days=10)
    hire = Hire(publish_from=later, publish_by=later + timedelta(days=4))
    assert service.publish_due(hire, approved) == later + timedelta(days=4)
    # The window closed before approval: seven days from approval, never in the past.
    hire = Hire(publish_from=None, publish_by=approved - timedelta(days=1))
    assert service.publish_due(hire, approved) == approved + timedelta(days=7)


# ------------------------------------------------------------- helpers ---


def _video_id() -> str:
    return "v" + uuid.uuid4().hex[:10]


async def _prove(client: AsyncClient, creator: dict[str, Any], yt: FakePlatform) -> str:
    """A YouTube channel this creator has proven (code in the channel description)."""
    channel = "UC" + uuid.uuid4().hex[:22]
    yt.add_channel(channel, title="Rima Styles", followers=5000)
    headers = auth_header(creator)
    added = await client.post(
        "/v1/social/channels",
        json={"platform": "youtube", "url": f"https://www.youtube.com/channel/{channel}"},
        headers=headers,
    )
    assert added.status_code == 201, added.text
    yt.add_channel(
        channel, title="Rima Styles", followers=5000, description=added.json()["ownership_code"]
    )
    ok = await client.post(
        f"/v1/social/channels/{added.json()['id']}/verify-ownership", json={}, headers=headers
    )
    assert ok.status_code == 200, ok.text
    return channel


async def _funded(
    client: AsyncClient, shop: dict[str, Any], creator: dict[str, Any], **changes: Any
) -> dict[str, Any]:
    shop_h, studio = auth_header(shop), auth_header(creator)
    made = await client.post(
        "/v1/hires", json=await _offer_body(creator, **changes), headers=shop_h
    )
    assert made.status_code == 201, made.text
    path = f"/v1/hires/{made.json()['id']}"
    accepted = await client.post(f"{path}/accept", json={}, headers=studio)
    assert accepted.status_code == 200, accepted.text
    await _deposit(client, shop, accepted.json()["funding_paisa"] * 2)
    funded = await client.post(f"{path}/fund", headers=shop_h)
    assert funded.json()["state"] == "FUNDED", funded.text
    return funded.json()


async def _due(now: datetime) -> dict[str, int]:
    async with system_session("test: deliverables due") as db:
        return await DeliverableService(db, get_settings()).run_due(now)


async def _row(hire_id: str) -> HireDeliverable:
    async with system_session("test: deliverable") as db:
        row = await db.scalar(
            sa.select(HireDeliverable).where(HireDeliverable.hire_id == uuid.UUID(hire_id))
        )
        assert row is not None
        return row


def _events(view: dict[str, Any]) -> list[str]:
    return [e["event"] for e in view["timeline"]]


# --------------------------------------------------------------- flows ---


async def test_drafts_revisions_publish_and_the_api_live_check(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform], storage: dict[str, bytes]
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    yt = hire_fakes["youtube"]
    channel = await _prove(client, creator, yt)
    hire = await _funded(client, shop, creator)
    shop_h, studio = auth_header(shop), auth_header(creator)
    path = f"/v1/hires/{hire['id']}"
    assert hire["deliverable"] is None

    # Images: the creator only, an image, under 20 MB; keys only for this hire.
    stored = await client.post(f"{path}/uploads", files={"image": ("a.png", PNG)}, headers=studio)
    assert stored.status_code == 201, stored.text
    key = stored.json()["key"]
    assert key in storage and key.startswith(f"hires/{hire['id']}/")
    not_image = await client.post(
        f"{path}/uploads", files={"image": ("a.txt", b"hi")}, headers=studio
    )
    assert not_image.json()["details"]["reason"] == "type"
    assert (
        await client.post(f"{path}/uploads", files={"image": ("a.png", PNG)}, headers=shop_h)
    ).status_code == 403
    foreign = f"hires/{uuid.uuid4()}/{uuid.uuid4().hex}.png"
    bad = await client.post(f"{path}/drafts", json={"images": [foreign]}, headers=studio)
    assert bad.status_code == 422 and bad.json()["details"]["reason"] == "images"
    empty = await client.post(f"{path}/drafts", json={}, headers=studio)
    assert empty.json()["details"]["reason"] == "required"
    plain = await client.post(f"{path}/drafts", json={"url": "http://x.test/a"}, headers=studio)
    assert plain.status_code == 422

    first = await client.post(
        f"{path}/drafts",
        json={
            "url": "https://drive.google.com/file/d/abc/view",
            "images": [key],
            "note": "Call me on 01711-223344 if anything",
        },
        headers=studio,
    )
    assert first.status_code == 201, first.text
    work = first.json()["deliverable"]
    assert (first.json()["state"], work["state"], work["revisions_left"]) == (
        "DRAFT_SUBMITTED",
        "IN_REVIEW",
        2,
    )
    assert "223344" not in work["draft_note"]
    assert work["draft_images"][0]["url"].startswith("https://r2.example.test/hires/")
    assert (
        await client.post(f"{path}/drafts", json={"url": "https://a.test/b"}, headers=studio)
    ).status_code == 409
    seller_view = (await client.get(path, headers=shop_h)).json()
    assert seller_view["deliverable"]["draft_url"] == work["draft_url"]

    did = work["id"]
    ask = f"{path}/drafts/{did}/request-revision"
    assert (await client.post(ask, json={"note": "Brighter"}, headers=studio)).status_code == 403
    for n in (1, 2):
        asked = await client.post(ask, json={"note": f"Show the collar, round {n}"}, headers=shop_h)
        assert asked.json()["state"] == "REVISION_REQUESTED", asked.text
        assert asked.json()["deliverable"]["revisions_left"] == 2 - n
        again = await client.post(
            f"{path}/drafts", json={"url": f"https://drive.google.com/r{n}"}, headers=studio
        )
        assert again.json()["deliverable"]["state"] == "IN_REVIEW"
    used = await client.post(ask, json={"note": "One more time please"}, headers=shop_h)
    assert used.status_code == 409 and used.json()["details"]["reason"] == "revisions_used"
    wrong = await client.post(f"{path}/drafts/{uuid.uuid4()}/approve", headers=shop_h)
    assert wrong.status_code == 404
    approved = (await client.post(f"{path}/drafts/{did}/approve", headers=shop_h)).json()
    assert approved["state"] == "DRAFT_APPROVED"
    assert approved["deliverable"]["approved_by"] == "SELLER"
    assert approved["deliverable"]["publish_due_at"] and approved["deliverable"]["late_cancel_from"]

    # Publish: the label tick, then a video on the creator's own proven channel.
    mine, theirs = _video_id(), _video_id()
    yt.add_video(mine, channel, views=120)
    yt.add_video(theirs, "UC" + "x" * 22, views=9000)
    publish = f"{path}/publish"
    no_label = await client.post(publish, json={"url": f"https://youtu.be/{mine}"}, headers=studio)
    assert no_label.json()["details"]["reason"] == "required"
    stolen = await client.post(
        publish, json={"url": f"https://youtu.be/{theirs}", "disclosure": True}, headers=studio
    )
    assert stolen.json()["code"] == "SOCIAL_OWNERSHIP_UNPROVEN", stolen.text
    live = await client.post(
        publish, json={"url": f"https://youtu.be/{mine}", "disclosure": True}, headers=studio
    )
    assert live.status_code == 200, live.text
    posted = live.json()["deliverable"]
    assert (live.json()["state"], posted["state"], posted["live_check"]) == (
        "PUBLISHED",
        "PUBLISHED",
        "API",
    )
    published_at = datetime.fromisoformat(posted["published_at"])
    keep = datetime.fromisoformat(posted["keep_live_until"])
    assert keep - published_at == timedelta(days=30)
    assert posted["seller_confirm_due_at"] is None  # a Short needs no seller confirmation

    # Other tests' hires share this database: assert on this hire's own rows.
    await _due(utc_now())
    assert (await _row(hire["id"])).state == "PUBLISHED"  # not one hour yet
    counts = await _due(utc_now() + timedelta(hours=2))
    assert counts["live_ok"] >= 1
    measuring = (await client.get(path, headers=studio)).json()
    assert (measuring["state"], measuring["deliverable"]["state"]) == ("MEASURING", "LIVE")
    assert measuring["settles_at"] > measuring["deliverable"]["published_at"]
    assert _events(measuring) == [
        "OFFERED",
        "ACCEPTED",
        "FUNDED",
        "DRAFT_SUBMITTED",
        "REVISION_REQUESTED",
        "DRAFT_SUBMITTED",
        "REVISION_REQUESTED",
        "DRAFT_SUBMITTED",
        "DRAFT_APPROVED",
        "PUBLISHED",
        "LIVE_CHECK_OK",
    ]
    await _due(utc_now() + timedelta(hours=3))

    outsider = await _seller(client)
    assert (await client.get(path, headers=auth_header(outsider))).status_code == 404
    hijack = await client.post(f"{path}/drafts/{did}/approve", headers=auth_header(outsider))
    assert hijack.status_code == 404
    listed = (await client.get("/v1/hires", headers=shop_h)).json()["items"]
    assert listed[0]["deliverable_state"] == "LIVE"

    await _deliver(shop)
    assert {"HIRE_DRAFT_SUBMITTED", "HIRE_PUBLISHED", "HIRE_LIVE_CHECK_OK"} <= set(
        await _notices(_id(shop))
    )
    assert {"HIRE_REVISION_REQUESTED", "HIRE_DRAFT_APPROVED", "HIRE_LIVE_CHECK_OK"} <= set(
        await _notices(_id(creator))
    )


async def test_notes_with_a_time_are_read_by_both_and_belong_to_a_round(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform], storage: dict[str, bytes]
) -> None:
    """Seller final, D13: "0:32 The border looks dark here"."""
    shop, creator = await _seller(client), await ready_creator(client)
    hire = await _funded(client, shop, creator)
    shop_h, studio = auth_header(shop), auth_header(creator)
    path = f"/v1/hires/{hire['id']}"
    handed = await client.post(f"{path}/drafts", json={"url": "https://a.test/1"}, headers=studio)
    did = handed.json()["deliverable"]["id"]
    home = (await client.get("/v1/market/seller-home", headers=shop_h)).json()
    assert (home["needs"][0]["kind"], home["needs"][0]["id"]) == ("DRAFT", hire["id"])
    assert home["needs"][0]["due_at"] == handed.json()["deliverable"]["review_due_at"]
    counts = (await client.get("/v1/market/seller/counts", headers=shop_h)).json()
    assert counts["work"] == 1
    notes = f"{path}/drafts/{did}/notes"

    said = await client.post(
        notes,
        json={"at_seconds": 32, "body": "The border looks dark, call 01711-223344"},
        headers=shop_h,
    )
    assert said.status_code == 201, said.text
    assert (said.json()["at_seconds"], said.json()["side"], said.json()["round"]) == (
        32,
        "SELLER",
        1,
    )
    assert "223344" not in said.json()["body"]
    whole = await client.post(notes, json={"body": "Lovely start"}, headers=shop_h)
    assert whole.json()["at_seconds"] is None
    for bad in ({"body": ""}, {"body": "   "}, {"body": "x", "at_seconds": -1}):
        assert (await client.post(notes, json=bad, headers=shop_h)).status_code == 422
    outsider = auth_header(await _seller(client))
    assert (await client.post(notes, json={"body": "Hi"}, headers=outsider)).status_code == 404

    ask = f"{path}/drafts/{did}/request-revision"
    await client.post(ask, json={"note": "Please see my notes"}, headers=shop_h)
    answer = await client.post(notes, json={"body": "Filming it again"}, headers=studio)
    assert (answer.json()["side"], answer.json()["round"]) == ("CREATOR", 1)
    await client.post(f"{path}/drafts", json={"url": "https://a.test/2"}, headers=studio)
    second = await client.post(notes, json={"body": "Much better"}, headers=shop_h)
    assert second.json()["round"] == 2
    for who in (shop_h, studio):
        seen = (await client.get(path, headers=who)).json()["deliverable"]["notes"]
        assert [n["round"] for n in seen] == [1, 1, 1, 2]

    await client.post(f"{path}/drafts/{did}/approve", headers=shop_h)
    late = await client.post(notes, json={"body": "One more"}, headers=shop_h)
    assert late.status_code == 409
    home = (await client.get("/v1/market/seller-home", headers=shop_h)).json()
    assert "DRAFT" not in {r["kind"] for r in home["needs"]}


async def test_a_failed_live_check_is_fixed_or_goes_to_a_dispute(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    yt = hire_fakes["youtube"]
    shop = await _seller(client)
    outcomes = []
    for fix in (True, False):
        creator = await ready_creator(client)
        channel = await _prove(client, creator, yt)
        hire = await _funded(client, shop, creator)
        studio, shop_h = auth_header(creator), auth_header(shop)
        path = f"/v1/hires/{hire['id']}"
        made = await client.post(
            f"{path}/drafts", json={"url": "https://drive.test/d"}, headers=studio
        )
        await client.post(
            f"{path}/drafts/{made.json()['deliverable']['id']}/approve", headers=shop_h
        )
        video = _video_id()
        clip = yt.add_video(video, channel, views=10)
        posted = await client.post(
            f"{path}/publish",
            json={"url": f"https://youtu.be/{video}", "disclosure": True},
            headers=studio,
        )
        assert posted.status_code == 200, posted.text
        clip.available = False  # set to private after publishing
        assert (await _due(utc_now() + timedelta(hours=2)))["live_failed"] >= 1
        failing = (await client.get(path, headers=studio)).json()
        assert (failing["state"], failing["deliverable"]["state"]) == ("PUBLISHED", "FIX_NEEDED")
        assert failing["deliverable"]["fix_by"]
        if fix:
            again = _video_id()
            yt.add_video(again, channel, views=11)
            fixed = await client.post(
                f"{path}/publish",
                json={"url": f"https://youtu.be/{again}", "disclosure": True},
                headers=studio,
            )
            assert fixed.json()["deliverable"]["state"] == "PUBLISHED", fixed.text
            await _due(utc_now() + timedelta(hours=2))
        else:
            assert (await _due(utc_now() + timedelta(hours=30)))["disputed"] >= 1
        done = (await client.get(path, headers=shop_h)).json()
        outcomes.append((done["state"], done["deliverable"]["state"], _events(done)[-1]))
    assert outcomes == [
        ("MEASURING", "LIVE", "LIVE_CHECK_OK"),
        ("DISPUTED", "FAILED", "LIVE_CHECK_DISPUTED"),
    ]


async def test_no_api_platform_needs_the_sellers_confirmation_or_72_hours(
    client: AsyncClient, storage: dict[str, bytes]
) -> None:
    shop = await _seller(client)
    shop_h = auth_header(shop)
    overlay = {"format": "OVERLAY_LOWER_THIRD", "platform": "facebook_profile"}
    results = []
    for confirm in (True, False):
        creator = await ready_creator(client)
        studio = auth_header(creator)
        hire = await _funded(client, shop, creator, **overlay)
        path = f"/v1/hires/{hire['id']}"
        short = await client.post(
            f"{path}/drafts",
            json={"url": "https://drive.test/o", "timestamps": [{"start_s": 5, "end_s": 9}]},
            headers=studio,
        )
        assert short.json()["details"]["reason"] == "on_screen_too_short"
        sent = await client.post(
            f"{path}/drafts",
            json={
                "url": "https://drive.test/o",
                "timestamps": [{"start_s": 5, "end_s": 20, "label": "bar"}],
            },
            headers=studio,
        )
        did = sent.json()["deliverable"]["id"]
        await client.post(f"{path}/drafts/{did}/approve", headers=shop_h)
        shot = (
            await client.post(f"{path}/uploads", files={"image": ("s.png", PNG)}, headers=studio)
        ).json()["key"]
        posted = await client.post(
            f"{path}/publish",
            json={
                "url": "https://facebook.com/rima/posts/1",
                "disclosure": True,
                "evidence": [shot],
            },
            headers=studio,
        )
        work = posted.json()["deliverable"]
        assert (work["live_check"], work["seller_confirm_due_at"] is not None) == ("SELLER", True)
        assert work["timestamps"] == [{"start_s": 5, "end_s": 20, "label": "bar"}]
        assert len(work["evidence"]) == 1
        await _due(utc_now() + timedelta(hours=2))
        assert (await _row(hire["id"])).state == "PUBLISHED"  # no API reads
        if confirm:
            assert (
                await client.post(f"{path}/deliverables/{did}/confirm", headers=studio)
            ).status_code == 403
            done = (await client.post(f"{path}/deliverables/{did}/confirm", headers=shop_h)).json()
            twice = await client.post(f"{path}/deliverables/{did}/confirm", headers=shop_h)
            assert twice.status_code == 409
        else:
            assert (await _due(utc_now() + timedelta(hours=73)))["auto_confirmed"] >= 1
            done = (await client.get(path, headers=shop_h)).json()
        results.append(
            (done["state"], done["deliverable"]["seller_confirmed_by"], _events(done)[-1])
        )
    assert results == [
        ("MEASURING", "SELLER", "SELLER_CONFIRMED"),
        ("MEASURING", "SYSTEM", "SELLER_AUTO_CONFIRMED"),
    ]


async def test_auto_approve_publish_window_and_the_late_cancel_refund(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    shop_h, studio = auth_header(shop), auth_header(creator)
    hire = await _funded(client, shop, creator)
    path = f"/v1/hires/{hire['id']}"
    await client.post(f"{path}/drafts", json={"url": "https://drive.test/a"}, headers=studio)
    await _due(utc_now() + timedelta(hours=71))
    assert (await _row(hire["id"])).state == "IN_REVIEW"
    assert (await _due(utc_now() + timedelta(hours=73)))["auto_approved"] >= 1
    approved = (await client.get(path, headers=studio)).json()
    assert (approved["state"], approved["deliverable"]["approved_by"]) == (
        "DRAFT_APPROVED",
        "SYSTEM",
    )

    # The brief's window has not opened: publishing waits.
    later = utc_now() + timedelta(days=2)
    await _system(
        sa.update(Hire).where(Hire.id == uuid.UUID(hire["id"])).values(publish_from=later)
    )
    early = await client.post(
        f"{path}/publish",
        json={"url": "https://youtu.be/abcdefghijk", "disclosure": True},
        headers=studio,
    )
    assert early.json()["details"]["reason"] == "window_not_open", early.text

    reminders = await _due(utc_now() + timedelta(days=8))
    assert reminders["publish_reminders"] >= 1
    assert (await _row(hire["id"])).publish_reminded_at is not None
    assert (await client.post(f"{path}/cancel", json={}, headers=shop_h)).status_code == 409
    past = utc_now() - timedelta(days=4)
    await _system(
        sa.update(HireDeliverable)
        .where(HireDeliverable.hire_id == uuid.UUID(hire["id"]))
        .values(publish_due_at=past)
    )
    assert (await client.post(f"{path}/cancel", json={}, headers=studio)).status_code == 409
    gone = (await client.post(f"{path}/cancel", json={"reason": "Too late"}, headers=shop_h)).json()
    assert (gone["state"], gone["refunded_paisa"], gone["reserved_paisa"]) == (
        "CANCELLED",
        hire["total_paisa"],
        0,
    )
    assert _events(gone)[-1] == "LATE_CANCELLED"
    balances = await _balances(_id(shop))
    assert balances["SELLER_RESERVE"] == 0
    await _invariants_ok()
    await _deliver(shop)
    assert {"HIRE_DRAFT_AUTO_APPROVED", "HIRE_PUBLISH_DUE", "HIRE_LATE_CANCELLED"} <= set(
        await _notices(_id(creator))
    )


async def test_ugc_ends_with_the_files_and_cpm_waits_for_an_api(
    client: AsyncClient, hire_fakes: dict[str, FakePlatform]
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    shop_h, studio = auth_header(shop), auth_header(creator)
    ugc = await _funded(
        client,
        shop,
        creator,
        format="UGC_ASSET",
        platform=None,
        terms={"model": "FLAT", "price_paisa": 200_000, "licence": "ORGANIC_90D"},
    )
    path = f"/v1/hires/{ugc['id']}"
    early = await client.post(f"{path}/files", json={"url": "https://drive.test/f"}, headers=studio)
    assert early.status_code == 409
    sent = await client.post(f"{path}/drafts", json={"url": "https://drive.test/w"}, headers=studio)
    await client.post(f"{path}/drafts/{sent.json()['deliverable']['id']}/approve", headers=shop_h)
    nothing_to_post = await client.post(
        f"{path}/publish",
        json={"url": "https://youtu.be/abcdefghijk", "disclosure": True},
        headers=studio,
    )
    assert nothing_to_post.status_code == 409
    files = (
        await client.post(f"{path}/files", json={"url": "https://drive.test/final"}, headers=studio)
    ).json()
    assert (files["state"], files["deliverable"]["state"]) == ("DRAFT_APPROVED", "FILES_DELIVERED")
    assert files["deliverable"]["files_url"] == "https://drive.test/final"
    assert (await client.post(f"{path}/cancel", json={}, headers=shop_h)).status_code == 409

    # CPM is paid only on API views: without a serving YouTube the post cannot go in.
    cpm_creator = await ready_creator(client)
    channel = await _prove(client, cpm_creator, hire_fakes["youtube"])
    cpm = await _funded(
        client,
        shop,
        cpm_creator,
        terms={"model": "CPM", "rate_per_1000_paisa": 15_000, "cap_paisa": 800_000},
    )
    cpm_path, cpm_studio = f"/v1/hires/{cpm['id']}", auth_header(cpm_creator)
    sent = await client.post(
        f"{cpm_path}/drafts", json={"url": "https://drive.test/c"}, headers=cpm_studio
    )
    await client.post(
        f"{cpm_path}/drafts/{sent.json()['deliverable']['id']}/approve", headers=shop_h
    )
    video = _video_id()
    hire_fakes["youtube"].add_video(video, channel, views=1)
    registry.clear_overrides()  # no key, no fake: YOUTUBE_API_KEY_REQUIRED
    waiting = await client.post(
        f"{cpm_path}/publish",
        json={"url": f"https://youtu.be/{video}", "disclosure": True},
        headers=cpm_studio,
    )
    assert waiting.json()["code"] == "SOCIAL_PLATFORM_UNAVAILABLE", waiting.text
    assert waiting.json()["details"]["reason"] == "YOUTUBE_API_KEY_REQUIRED"
    registry.override("youtube", hire_fakes["youtube"])
    posted = await client.post(
        f"{cpm_path}/publish",
        json={"url": f"https://youtu.be/{video}", "disclosure": True},
        headers=cpm_studio,
    )
    assert posted.json()["deliverable"]["live_check"] == "API", posted.text
    assert posted.json()["deliverable"]["keep_live_until"] is None
    row = await _row(cpm["id"])
    assert row.content_ref and row.content_ref["channel_id"] == channel
