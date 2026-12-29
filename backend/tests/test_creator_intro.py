"""A creator's intro video, a YouTube link: what YouTube is asked before it is saved, who may
add and see it, reports, staff, the rule that a decision cannot be walked around, the
switch, a file left from the time of uploads, and a closed account."""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

from app.common.feature_flags import FlagKey
from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.config import Settings
from app.core.errors import ValidationError
from app.core.logging import JsonFormatter
from app.creator_profiles import intro
from app.creator_profiles.intro import HIDE_AT
from app.creator_profiles.models import CreatorIntroReport, CreatorIntroVideo
from app.db.session import system_session
from app.market.models import MarketPublicCreator
from app.social.quota import QuotaBucket
from app.social.youtube import YouTubePublic
from app.tenants.models import NetworkStatus, Tenant, TenantRole
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401  (fixture)
from tests.test_admin import admin_client, admin_header  # noqa: F401  (fixture)
from tests.test_auth_flow import auth_header
from tests.test_listing_video import Bucket, bucket  # noqa: F401  (fixture)
from tests.test_market_deals import _ready
from tests.test_market_supply import _seller, market_flags  # noqa: F401  (fixture)
from tests.test_team import _member_session

pytestmark = pytest.mark.usefixtures("market_flags", "intro_on")
URL = "/v1/market/creator/profile/intro"
WHY = "Checked by the team"
VID = "dQw4w9WgXcQ"
KEY = "test-key-123"


def _video(**changed: Any) -> dict[str, Any]:
    """A finished, unlisted video of 90 seconds, as ``videos.list`` says it.
    ``status__embeddable=False`` changes one field."""
    video: dict[str, Any] = {
        "status": {"uploadStatus": "processed", "privacyStatus": "unlisted", "embeddable": True},
        "contentDetails": {"duration": "PT1M30S", "contentRating": {}},
        "snippet": {"title": "A title nobody keeps", "liveBroadcastContent": "none"},
    }
    for path, value in changed.items():
        part, field = path.split("__")
        video[part][field] = value
    return video


class YouTube:
    """YouTube without the network. Every id is a good video, unless ``videos`` says
    otherwise (``None``: it does not exist)."""

    def __init__(self) -> None:
        self.asked: list[httpx.Request] = []
        self.videos: dict[str, dict[str, Any] | None] = {}
        self.fails: Callable[[httpx.Request], httpx.Response] | None = None
        self.key: str | None = KEY

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        if self.fails is not None:
            return self.fails(request)
        youtube_id = request.url.params["id"]
        video = self.videos.get(youtube_id, _video())
        return httpx.Response(200, json={"items": [{"id": youtube_id, **video}] if video else []})

    def client(self, settings: Settings) -> YouTubePublic:
        key = SecretStr(self.key) if self.key else None
        return YouTubePublic(
            settings.model_copy(update={"youtube_api_key": key}),
            http=httpx.AsyncClient(transport=httpx.MockTransport(self)),
        )


@pytest.fixture
def youtube(monkeypatch: pytest.MonkeyPatch) -> YouTube:
    fake = YouTube()
    monkeypatch.setattr(intro, "YouTubePublic", fake.client)
    return fake


@pytest_asyncio.fixture
async def intro_on(youtube: YouTube) -> AsyncIterator[None]:
    await set_flags([str(FlagKey.CREATOR_INTRO_ENABLED)])
    yield
    await set_flags([str(FlagKey.CREATOR_INTRO_ENABLED)], enabled=False)


# ------------------------------------------------------------------ helpers ---


async def _set(tenant: Any, **values: Any) -> None:
    async with system_session("test: a workspace") as db:
        await db.execute(
            sa.update(Tenant).where(Tenant.id == uuid.UUID(str(tenant))).values(**values)
        )


async def _saved(who: dict[str, Any]) -> None:
    """What the dispatcher does after a change of this creator is committed."""
    from app.market.jobs import on_public_profile_changed

    async with system_session("test: profile events") as db:
        events = await db.scalars(
            sa.select(OutboxEvent)
            .where(
                OutboxEvent.topic == str(OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED),
                OutboxEvent.tenant_id == uuid.UUID(str(who["tenant_id"])),
            )
            .order_by(OutboxEvent.created_at)
        )
        for event in events.all():
            await on_public_profile_changed(db, event)
            await db.delete(event)


async def _creator(client: AsyncClient, *, test: bool = False, approved: bool = True) -> Any:
    creator = await _ready(client)
    status = NetworkStatus.APPROVED if approved else NetworkStatus.REQUESTED
    await _set(creator["tenant_id"], network_status=str(status), is_test=test)
    await _saved(creator)
    return creator


async def _shop(client: AsyncClient, *, test: bool = False) -> dict[str, Any]:
    shop = await _seller(client)
    await _set(shop["tenant_id"], network_status=str(NetworkStatus.APPROVED), is_test=test)
    return shop


async def _save(client: AsyncClient, who: dict[str, Any], url: str) -> Any:
    done = await client.put(URL, json={"url": url}, headers=auth_header(who))
    if done.status_code == 200:
        await _saved(who)
    return done


async def _add(client: AsyncClient, who: dict[str, Any]) -> str:
    """A new video; returns its state."""
    done = await _save(client, who, f"https://youtu.be/{uuid.uuid4().hex[:11]}")
    assert done.status_code == 200, done.text
    return str(done.json()["intro"]["state"])


async def _own(client: AsyncClient, who: dict[str, Any]) -> Any:
    answer = await client.get("/v1/market/creator/profile", headers=auth_header(who))
    assert answer.status_code == 200, answer.text
    return answer.json()["intro"]


async def _seen(client: AsyncClient, shop: dict[str, Any], creator: dict[str, Any]) -> Any:
    answer = await client.get(
        f"/v1/network/creators/{creator['handle']}", headers=auth_header(shop)
    )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert "intro" not in (body["channel"] or {}) and "intro" not in body["profile"]
    return body["intro"]


async def _public(client: AsyncClient, creator: dict[str, Any]) -> Any:
    answer = await client.get(f"/v1/public/market/creators/{creator['handle']}")
    assert answer.status_code == 200, answer.text
    return answer.json()["intro"]


async def _report(
    client: AsyncClient, shop: dict[str, Any], creator: dict[str, Any], reason: str = "FAKE"
) -> int:
    answer = await client.post(
        f"/v1/network/creators/{creator['handle']}/intro/report",
        json={"reason": reason},
        headers=auth_header(shop),
    )
    await _saved(creator)
    return answer.status_code


async def _row(creator: dict[str, Any]) -> CreatorIntroVideo | None:
    async with system_session("test: the row") as db:
        row: CreatorIntroVideo | None = await db.scalar(
            sa.select(CreatorIntroVideo).where(
                CreatorIntroVideo.tenant_id == uuid.UUID(str(creator["tenant_id"]))
            )
        )
        return row


async def _decide(client: AsyncClient, creator: dict[str, Any], decision: str) -> Any:
    row = await _row(creator)
    assert row is not None
    answer = await client.post(
        f"/v1/admin/market/intros/{row.id}/decide",
        json={"decision": decision, "reason": WHY},
        headers=admin_header(),
    )
    await _saved(creator)
    return answer


async def _queue(client: AsyncClient, creator: dict[str, Any]) -> dict[str, Any]:
    """Where this creator is in the staff answer."""
    answer = await client.get("/v1/admin/market/intros", headers=admin_header())
    assert answer.status_code == 200, answer.text
    body, me = answer.json(), str(creator["tenant_id"])
    return {
        key: [row for row in body[key] if row["tenant_id"] == me]
        for key in ("items", "decided", "recent")
    }


# ----------------------------------------------------------------- the link ---


async def _check(settings: Settings, url: str) -> str:
    """The id that would be saved, or why nothing is."""
    try:
        return await intro._checked_id(settings, url)
    except ValidationError as refused:
        assert refused.details is not None and refused.details["field"] == "url"
        assert url not in f"{refused.message_en} {refused.message_bn} {refused.details}"
        return str(refused.details["reason"])


async def test_every_form_of_a_video_link_and_nothing_else(
    settings: Settings, youtube: YouTube
) -> None:
    for link in (
        f"https://www.youtube.com/watch?v={VID}",
        f"youtube.com/watch?v={VID}&t=42s",
        f"https://m.youtube.com/watch?feature=share&v={VID}",
        f"https://youtu.be/{VID}?si=abc_DEF-123",
        f"https://www.youtube.com/shorts/{VID}?feature=share",
        f"https://www.youtube.com/live/{VID}?si=abc",
        f"https://www.youtube.com/embed/{VID}",
        f"  https://youtu.be/{VID}\n",
    ):
        assert await _check(settings, link) == VID, link
    [first, *_] = youtube.asked
    assert first.url.path == "/youtube/v3/videos" and first.url.params["id"] == VID
    assert first.url.params["part"] == "status,contentDetails,snippet"
    asked = len(youtube.asked)
    for link in (
        f"https://youtube.com.example.com/watch?v={VID}",
        f"https://www.youtube.com@example.com/watch?v={VID}",
        f"https://notyoutube.com/watch?v={VID}",
        f"https://example.com/?u=https://youtu.be/{VID}",
        f"https://vimeo.com/{VID}",
        "javascript:alert(1)",
        f"javascript://www.youtube.com/watch?v={VID}",
        f"My video: https://youtu.be/{VID}",
        f"https://youtu.be/{VID} is my video",
        f'https://youtu.be/{VID}"><script>',
        f"https://www.youtube.com/watch?v={VID}%0A",
        VID,
        "https://www.youtube.com/@RimaStyles",
        "https://www.youtube.com/user/rimastyles",
        "https://www.youtube.com/channel/UC" + "a" * 22,
        "https://www.youtube.com/playlist?list=PL1234567890",
        "https://www.youtube.com/",
        "https://[bad",
        "   ",
    ):
        assert await _check(settings, link) == "link", link
    # None of these is worth a question to YouTube.
    assert len(youtube.asked) == asked


@pytest.mark.parametrize(
    ("video", "said"),
    [
        (_video(), VID),
        (_video(status__privacyStatus="public"), VID),
        (_video(snippet__liveBroadcastContent="live", status__uploadStatus="uploaded"), "live"),
        (_video(snippet__liveBroadcastContent="upcoming"), "live"),
        (_video(contentDetails__duration="P0D"), "live"),
        (_video(contentDetails__duration=None), "live"),
        (None, "missing"),
        (_video(status__privacyStatus="private"), "missing"),
        (_video(status__uploadStatus="deleted"), "missing"),
        (_video(status__uploadStatus="failed"), "missing"),
        (_video(status__uploadStatus="rejected"), "missing"),
        (_video(status__uploadStatus="uploaded"), "processing"),
        (_video(status__embeddable=False), "embed"),
        (_video(contentDetails__contentRating={"ytRating": "ytAgeRestricted"}), "age"),
        (_video(contentDetails__regionRestriction={"blocked": ["IN", "BD"]}), "region"),
        (_video(contentDetails__regionRestriction={"blocked": ["IN"]}), VID),
        (_video(contentDetails__regionRestriction={"blocked": []}), VID),
        (_video(contentDetails__regionRestriction={"allowed": ["IN", "US"]}), "region"),
        (_video(contentDetails__regionRestriction={"allowed": []}), "region"),
        (_video(contentDetails__regionRestriction={"allowed": ["BD"]}), VID),
        (_video(contentDetails__duration="PT3M"), VID),
        (_video(contentDetails__duration="PT3M1S"), VID),
        (_video(contentDetails__duration="PT3M2S"), "length"),
        (_video(contentDetails__duration="PT1H"), "length"),
        (_video(contentDetails__duration="P1DT1S"), "length"),
        (_video(contentDetails__duration="PT15S"), VID),
    ],
)
async def test_what_youtube_says_decides(
    settings: Settings, youtube: YouTube, video: dict[str, Any] | None, said: str
) -> None:
    youtube.videos[VID] = video
    assert await _check(settings, f"https://youtu.be/{VID}") == said
    assert len(youtube.asked) == 1


async def test_a_refusal_says_what_to_do_and_saves_nothing(
    client: AsyncClient, youtube: YouTube
) -> None:
    creator = await _creator(client)
    youtube.videos = {
        "embed000000": _video(status__embeddable=False),
        "private0000": _video(status__privacyStatus="private"),
    }
    secret = "0170-my-own-words"
    for link, reason, words in (
        (f"https://youtu.be/embed000000?si={secret}", "embed", "Allow embedding"),
        (f"https://youtu.be/private0000?si={secret}", "missing", "Unlisted"),
        (f"https://www.youtube.com/@{secret}", "link", "Copy link"),
        ("https://[bad", "link", "Copy link"),
    ):
        refused = await _save(client, creator, link)
        assert refused.status_code == 422
        body = refused.json()
        assert body["details"] == {"field": "url", "reason": reason}
        assert words in body["message_en"] and words in body["message_bn"]
        assert body["message_en"] != body["message_bn"] and secret not in refused.text
    for wrong in ("", f"https://youtu.be/{VID}?x=" + secret * 40):
        refused = await _save(client, creator, wrong)
        assert refused.status_code == 422 and secret not in refused.text
    assert await _own(client, creator) is None and await _row(creator) is None


async def test_without_an_answer_from_youtube_nothing_is_saved(
    client: AsyncClient,
    youtube: YouTube,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    creator = await _creator(client)
    assert await _add(client, creator) == "LIVE"
    before = await _own(client, creator)

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"timed out: {request.url}", request=request)

    quota = {"error": {"errors": [{"reason": "quotaExceeded"}]}}
    said = set()
    # The client's own request lines hold the whole address, the key too.
    with caplog.at_level(logging.INFO, logger="httpx"):
        for fails in (
            slow,
            lambda _: httpx.Response(403, json=quota),
            lambda _: httpx.Response(403, json={"error": {"message": f"bad key {KEY}"}}),
            lambda _: httpx.Response(500, text="oops"),
            lambda _: httpx.Response(200, text="<html>"),
        ):
            youtube.fails = fails
            answer = await _save(client, creator, f"https://youtu.be/{VID}")
            assert answer.status_code == 503 and KEY not in answer.text
            said.add((answer.json()["message_en"], answer.json()["message_bn"]))
        youtube.fails, youtube.key = None, None
        answer = await _save(client, creator, f"https://youtu.be/{VID}")
        assert answer.status_code == 503
        said.add((answer.json()["message_en"], answer.json()["message_bn"]))

        async def used_up(*_: Any, **__: Any) -> int:
            from app.social.port import QuotaExhaustedError

            raise QuotaExhaustedError("used up")

        youtube.key = KEY
        monkeypatch.setattr(QuotaBucket, "take", used_up)
        answer = await _save(client, creator, f"https://youtu.be/{VID}")
        assert answer.status_code == 503
        said.add((answer.json()["message_en"], answer.json()["message_bn"]))
    assert len(said) == 1  # one text for all of it
    assert "googleapis.com" in caplog.text
    lines = [JsonFormatter().format(record) for record in caplog.records]
    assert not [line for line in lines if KEY in line]
    assert await _own(client, creator) == before


async def test_saving_again_replacing_and_removing(client: AsyncClient, youtube: YouTube) -> None:
    creator, shop = await _creator(client), await _shop(client)
    first = await _save(client, creator, f"https://www.youtube.com/shorts/{VID}?feature=share")
    assert first.status_code == 200, first.text
    assert first.json()["intro"] == {"youtube_id": VID, "state": "LIVE"}
    assert await _seen(client, shop, creator) == {"youtube_id": VID}
    assert await _public(client, creator) == {"youtube_id": VID}
    # Only the id is kept: no pasted text and nothing of what YouTube said.
    row = await _row(creator)
    assert row is not None and row.video_key is None and row.video_seconds is None
    kept = " ".join(str(getattr(row, column.key)) for column in sa.inspect(type(row)).columns)
    for word in ("shorts", "feature", "http", "A title", "unlisted"):
        assert word not in kept and word not in first.text.split('"intro"')[1][:80]

    assert await _report(client, shop, creator) == 204
    was = await _row(creator)
    # The same video under another form of its link: its state and its reports stay.
    again = await _save(client, creator, f"https://youtu.be/{VID}")
    assert again.status_code == 200 and again.json()["intro"]["state"] == "LIVE"
    now = await _row(creator)
    assert was is not None and now is not None and now.report_count == 1
    assert now.uploaded_at == was.uploaded_at and not now.needs_check
    assert await _seen(client, shop, creator) is None

    fresh, other = await _creator(client), await _shop(client)
    await _add(client, fresh)
    second = await _save(client, fresh, "https://youtu.be/second00000")
    assert second.json()["intro"] == {"youtube_id": "second00000", "state": "LIVE"}
    assert await _seen(client, other, fresh) == {"youtube_id": "second00000"}
    gone = await client.delete(URL, headers=auth_header(fresh))
    assert gone.status_code == 200 and gone.json()["intro"] is None
    # Gone at once, before the public row follows.
    assert await _public(client, fresh) is None
    await _saved(fresh)
    assert await _seen(client, other, fresh) is None
    assert (await client.delete(URL, headers=auth_header(fresh))).status_code == 200


async def _old_file(creator: dict[str, Any], store: Bucket, **values: Any) -> str:
    """The row as an upload left it, and its file."""
    key = f"market/{creator['tenant_id']}/profile/intro-{uuid.uuid4().hex}.mp4"
    store.files[key] = b"film"
    async with system_session("test: an uploaded video") as db:
        db.add(
            CreatorIntroVideo(
                tenant_id=uuid.UUID(str(creator["tenant_id"])),
                video_key=key,
                video_seconds=20,
                **({"state": "LIVE"} | values),
            )
        )
        await db.execute(
            sa.update(MarketPublicCreator)
            .where(MarketPublicCreator.handle == creator["handle"])
            .values(intro_video_key=key, intro_video_seconds=20)
        )
    return key


async def test_an_old_file_is_never_shown_and_goes_with_the_next_change(
    client: AsyncClient,
    bucket: Bucket,  # noqa: F811
    settings: Settings,
) -> None:
    from app.privacy.market import close_marketplace

    creator, shop = await _creator(client), await _shop(client)
    await _old_file(creator, bucket)
    assert await _own(client, creator) is None
    assert await _seen(client, shop, creator) is None and await _public(client, creator) is None
    assert await _report(client, shop, creator) == 404
    assert await _add(client, creator) == "LIVE"
    assert bucket.files == {}
    async with system_session("test: the public row") as db:
        public = await db.scalar(
            sa.select(MarketPublicCreator).where(MarketPublicCreator.handle == creator["handle"])
        )
    assert public is not None and public.intro_youtube_id
    assert public.intro_video_key is None and public.intro_video_seconds is None

    # What shops had reported, and nobody had decided, still makes the next one wait.
    reported = await _creator(client)
    await _old_file(reported, bucket, report_count=1)
    assert await _add(client, reported) == "HELD" and bucket.files == {}

    remover = await _creator(client)
    await _old_file(remover, bucket)
    assert (await client.delete(URL, headers=auth_header(remover))).status_code == 200
    await _saved(remover)
    assert bucket.files == {}

    closing = await _creator(client)
    await _old_file(closing, bucket)
    async with system_session("test: close the creator") as db:
        steps = await close_marketplace(db, settings, uuid.UUID(str(closing["tenant_id"])))
    assert steps["intro_videos_deleted"] == 1
    assert bucket.files == {} and await _row(closing) is None


# ------------------------------------------------------------------ who may ---


async def test_only_the_creator_reaches_their_video(client: AsyncClient) -> None:
    creator, other, shop = await _creator(client), await _creator(client), await _shop(client)
    await _save(client, creator, f"https://youtu.be/{VID}")
    assert (await client.delete(URL, headers=auth_header(other))).json()["intro"] is None
    assert await _own(client, other) is None
    assert (await _own(client, creator))["youtube_id"] == VID
    assert (await _save(client, shop, f"https://youtu.be/{VID}")).status_code == 403
    # Another creator may show the same video; each has their own row.
    assert (await _save(client, other, f"https://youtu.be/{VID}")).status_code == 200
    # The way of the uploads is gone.
    for path in (URL, f"{URL}/confirm"):
        gone = await client.post(path, json={}, headers=auth_header(creator))
        assert gone.status_code in (404, 405)


@pytest.mark.parametrize("role", [TenantRole.FINANCE, TenantRole.VIEWER])
async def test_a_role_that_cannot_manage_cannot_change_it(
    client: AsyncClient, youtube: YouTube, role: TenantRole
) -> None:
    creator = await _creator(client)
    phone = f"017{uuid.uuid4().int % 10**8:08d}"
    member = await _member_session(client, creator, phone, role)
    assert (await _save(client, member, f"https://youtu.be/{VID}")).status_code == 403
    assert (await client.delete(URL, headers=auth_header(member))).status_code == 403
    assert not youtube.asked


async def test_twenty_tries_an_hour(client: AsyncClient) -> None:
    creator = await _creator(client)
    answers = [(await _save(client, creator, "https://[bad")).status_code for _ in range(21)]
    assert answers == [422] * 20 + [429]


async def test_who_sees_it_follows_the_profile(client: AsyncClient) -> None:
    """Hiring is off in these tests: the video does not need it."""
    shop, test_shop = await _shop(client), await _shop(client, test=True)
    waiting = await _creator(client, approved=False)
    assert await _add(client, waiting) == "LIVE"  # their own Studio shows it
    for path, headers in (
        (f"/v1/network/creators/{waiting['handle']}", auth_header(shop)),
        (f"/v1/public/market/creators/{waiting['handle']}", {}),
    ):
        assert (await client.get(path, headers=headers)).status_code == 404
    await _set(waiting["tenant_id"], network_status=str(NetworkStatus.APPROVED))
    async with system_session("test: approved") as db:
        from app.market.projections import sync_creator

        await sync_creator(db, uuid.UUID(str(waiting["tenant_id"])))
    body = (
        await client.get(f"/v1/network/creators/{waiting['handle']}", headers=auth_header(shop))
    ).json()
    assert body["channel"] is None and body["intro"]["youtube_id"]

    tester = await _creator(client, test=True)
    await _add(client, tester)
    assert (await _seen(client, test_shop, tester))["youtube_id"]
    assert (
        await client.get(f"/v1/network/creators/{tester['handle']}", headers=auth_header(shop))
    ).status_code == 404
    # A shop reports its own kind only.
    assert await _report(client, shop, tester) == 404
    assert await _report(client, test_shop, waiting) == 404
    assert await _report(client, test_shop, tester) == 204


async def test_the_switch_hides_it_and_removing_still_works(
    client: AsyncClient, youtube: YouTube
) -> None:
    creator, shop = await _creator(client), await _shop(client)
    await _add(client, creator)
    await set_flags([str(FlagKey.CREATOR_INTRO_ENABLED)], enabled=False)
    assert await _seen(client, shop, creator) is None and await _public(client, creator) is None
    assert await _report(client, shop, creator) == 404
    profile = await client.get("/v1/market/creator/profile", headers=auth_header(creator))
    assert profile.json()["intro_enabled"] is False and profile.json()["intro"] is not None
    asked = len(youtube.asked)
    off = await _save(client, creator, f"https://youtu.be/{VID}")
    assert off.status_code == 403 and off.json()["code"] == "FEATURE_DISABLED"
    assert len(youtube.asked) == asked
    gone = await client.delete(URL, headers=auth_header(creator))
    assert gone.status_code == 200 and gone.json()["intro"] is None


# --------------------------------------------------------- reports and staff ---


@pytest.mark.usefixtures("admin_client")
async def test_three_shops_hide_it_until_staff_decide(client: AsyncClient) -> None:
    creator = await _creator(client)
    shops = [await _shop(client) for _ in range(HIDE_AT + 1)]
    await _add(client, creator)
    assert not (await _queue(client, creator))["items"]
    assert len((await _queue(client, creator))["recent"]) == 1
    assert await _report(client, shops[0], creator, "WRONG_DEAL") == 422
    assert await _report(client, shops[0], creator, "PRIVATE_INFO") == 204
    # Gone for the reporter, once counted, there for the others.
    assert await _report(client, shops[0], creator) == 204
    assert await _seen(client, shops[0], creator) is None
    assert await _seen(client, shops[1], creator) is not None
    [item] = (await _queue(client, creator))["items"]
    assert item["report_count"] == 1 and item["report_reasons"] == {"PRIVATE_INFO": 1}
    home = await client.get("/v1/admin/home", headers=admin_header())
    assert "intros" in home.text

    for shop in shops[1:HIDE_AT]:
        assert await _report(client, shop, creator) == 204
    assert await _seen(client, shops[-1], creator) is None
    assert await _public(client, creator) is None
    assert (await _own(client, creator))["state"] == "HELD"
    assert await _report(client, shops[-1], creator) == 404

    kept = await _decide(client, creator, "KEEP")
    assert kept.status_code == 200 and kept.json()["state"] == "LIVE"
    assert await _seen(client, shops[0], creator) is None  # still for who reported it
    assert await _seen(client, shops[-1], creator) is not None
    # Decided: one more report hides it for that shop, and nobody else.
    assert await _report(client, shops[-1], creator) == 204
    assert await _public(client, creator) is not None
    assert not (await _queue(client, creator))["items"]


@pytest.mark.usefixtures("admin_client")
async def test_a_removed_video_makes_the_next_one_wait(client: AsyncClient) -> None:
    creator, shop = await _creator(client), await _shop(client)
    await _add(client, creator)
    assert (await _decide(client, creator, "REMOVE")).json()["state"] == "REMOVED"
    assert await _own(client, creator) == {"youtube_id": None, "state": "REMOVED"}
    assert await _public(client, creator) is None
    assert (await _decide(client, creator, "KEEP")).status_code == 409
    # Removing "nothing" does not wipe it out, nor does one more replacement.
    await client.delete(URL, headers=auth_header(creator))
    assert await _add(client, creator) == "HELD"
    assert await _add(client, creator) == "HELD"
    assert await _seen(client, shop, creator) is None
    [item] = (await _queue(client, creator))["items"]
    assert item["hold_reason"] == "CHECK" and len(item["youtube_id"]) == 11
    assert not {"video_url", "video_seconds"} & item.keys()
    # A Keep clears it for good.
    assert (await _decide(client, creator, "KEEP")).json()["state"] == "LIVE"
    assert await _seen(client, shop, creator) is not None
    assert await _add(client, creator) == "LIVE"


@pytest.mark.usefixtures("admin_client")
@pytest.mark.parametrize("way", ["replace", "delete", "hidden_replace", "hidden_delete"])
async def test_a_report_cannot_be_walked_around(client: AsyncClient, way: str) -> None:
    creator = await _creator(client)
    shops = [await _shop(client) for _ in range(HIDE_AT if way.startswith("hidden") else 1)]
    await _add(client, creator)
    for shop in shops:
        assert await _report(client, shop, creator) == 204
    if way.endswith("delete"):
        gone = await client.delete(URL, headers=auth_header(creator))
        assert gone.json()["intro"] is None
        assert not (await _queue(client, creator))["items"]
    assert await _add(client, creator) == "HELD"
    row = await _row(creator)
    assert row is not None and row.report_count == 0 and row.needs_check
    async with system_session("test: reports") as db:
        assert not (
            await db.scalars(
                sa.select(CreatorIntroReport).where(CreatorIntroReport.intro_id == row.id)
            )
        ).all()
    assert await _public(client, creator) is None


@pytest.mark.usefixtures("admin_client")
async def test_a_decided_report_does_not_hold_the_next_one(client: AsyncClient) -> None:
    creator, shop = await _creator(client), await _shop(client)
    await _add(client, creator)
    await _report(client, shop, creator)
    await _decide(client, creator, "KEEP")
    assert await _add(client, creator) == "LIVE"
    # The new video was not reported: the shop sees it again.
    assert await _seen(client, shop, creator) is not None


# ---------------------------------------------------------- a closed account ---


async def test_a_closed_account_takes_its_video_along(
    client: AsyncClient, settings: Settings
) -> None:
    from app.privacy.market import close_marketplace

    mine, other, shop = await _creator(client), await _creator(client), await _shop(client)
    for creator in (mine, other):
        await _add(client, creator)
        assert await _report(client, shop, creator) == 204
    async with system_session("test: close the creator") as db:
        steps = await close_marketplace(db, settings, uuid.UUID(str(mine["tenant_id"])))
        shop_steps = await close_marketplace(db, settings, uuid.UUID(str(shop["tenant_id"])))
    assert steps["intro_videos_deleted"] == 1 and shop_steps["intro_videos_deleted"] == 0
    assert await _row(mine) is None and await _row(other) is not None
    async with system_session("test: reports") as db:
        assert not (
            await db.scalars(
                sa.select(CreatorIntroReport).where(
                    CreatorIntroReport.tenant_id == uuid.UUID(str(shop["tenant_id"]))
                )
            )
        ).all()
