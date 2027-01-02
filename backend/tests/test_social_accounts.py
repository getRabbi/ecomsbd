"""Connecting an account on any platform by signing in there: one list of accounts, the last
step after the login, numbers that update by themselves, and leaving (also when Meta asks).

Recorded answers only (:mod:`tests.test_social_connected`), no network.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

import app.social.connections as connections_module
from app.common.feature_flags import FeatureFlag
from app.core.clock import utc_now
from app.creator_profiles import jobs
from app.creator_profiles.models import PortfolioItem
from app.db.session import system_session
from app.social import registry
from app.social.connections import ConnectionService
from app.social.fakes import FakePlatform
from app.social.leaving import parse_signed_request
from app.social.models import SocialChannel, SocialConnection
from app.social.port import QuotaExhaustedError
from app.social.youtube import YouTubePublic
from tests.hire_support import set_flags
from tests.test_auth_flow import auth_header
from tests.test_market_supply import _creator, market_flags  # noqa: F401
from tests.test_social_connected import (  # noqa: F401
    FIX,
    IG,
    PAGE,
    REVOKED,
    _route,
    _settings,
    connected_settings,
)

FLAGS = ["hire_enabled", "social_meta_enabled", "social_youtube_enabled", "social_tiktok_enabled"]
YT = FIX["google_channels"]["items"][0]["id"]

pytestmark = pytest.mark.usefixtures("market_flags", "connected_settings", "accounts_open")


@pytest_asyncio.fixture(name="accounts_open")
async def accounts_open_fixture() -> AsyncIterator[FakePlatform]:
    """Every platform on, and only YouTube's public numbers from a double. The recorded
    accounts are the same in every test, so nobody keeps them."""
    youtube = FakePlatform("youtube")
    youtube.add_channel(YT, title="Rima Styles", handle="@rimastyles", followers=12000)
    for n in range(3):
        youtube.add_video(f"acctvideo0{n}", YT, views=1000 * (n + 1))
    registry.override("youtube", youtube)
    await _clean()
    await set_flags(FLAGS)
    try:
        yield youtube
    finally:
        registry.clear_overrides()
        await _clean()
        async with system_session("test cleanup: flags") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key.in_(FLAGS)))


async def _clean() -> None:
    async with system_session("test cleanup: the recorded accounts") as db:
        ids = sa.select(SocialChannel.id).where(SocialChannel.channel_id.in_([YT, IG, PAGE]))
        await db.execute(sa.delete(PortfolioItem).where(PortfolioItem.channel_row_id.in_(ids)))
        await db.execute(sa.delete(SocialChannel).where(SocialChannel.id.in_(ids)))
        await db.execute(
            sa.delete(SocialConnection).where(SocialConnection.external_account_id.in_([IG, PAGE]))
        )


async def _login(
    http: AsyncClient, creator: dict[str, Any], platform: str, **body: Any
) -> dict[str, list[str]]:
    """Start, sign in at the platform, come back: the callback's answer to the browser."""
    started = await http.post(
        f"/v1/social/connections/{platform}/start", json=body or None, headers=auth_header(creator)
    )
    assert started.status_code == 200, started.text
    query = parse_qs(urlsplit(started.json()["authorize_url"]).query)
    provider = query["redirect_uri"][0].split("/")[-2]
    landed = await http.get(
        f"/v1/social/oauth/{provider}/callback?state={query['state'][0]}&code=abc"
    )
    assert landed.status_code == 302
    url = urlsplit(landed.headers["location"])
    return {"to": [f"{url.scheme}://{url.netloc}{url.path}"], **parse_qs(url.query)}


async def _connect(client: AsyncClient, creator: dict[str, Any], platform: str) -> dict[str, Any]:
    back = await _login(client, creator, platform)
    done = await client.post(
        "/v1/social/connections/finish",
        json={"ticket": back["ticket"][0]},
        headers=auth_header(creator),
    )
    assert done.status_code == 200, done.text
    return done.json()


async def _platforms(client: AsyncClient, creator: dict[str, Any]) -> dict[str, dict[str, Any]]:
    answer = await client.get("/v1/social/accounts", headers=auth_header(creator))
    assert answer.status_code == 200, answer.text
    assert "token" not in answer.text
    return {p["code"]: p for p in answer.json()["platforms"]}


async def _age(platform: str, by: timedelta) -> None:
    async with system_session("test: an hour later") as db:
        await db.execute(
            sa.update(SocialChannel)
            .where(SocialChannel.channel_id.in_([YT, IG, PAGE]), SocialChannel.platform == platform)
            .values(stats_read_at=utc_now() - by)
        )


async def test_every_platform_connects_by_signing_in(client: AsyncClient) -> None:
    creator = await _creator(client)
    before = await _platforms(client, creator)
    assert list(before) == ["facebook_page", "youtube", "instagram", "tiktok"]
    assert {p["connect"] for p in before.values()} == {"login"}
    assert all(p["accounts"] == [] for p in before.values())

    for platform in ("facebook_page", "youtube", "instagram"):
        done = await _connect(client, creator, platform)
        assert (done["outcome"], done["platform"]) == ("connected", platform)
        assert len(done["account_ids"]) == 1
    after = {code: p["accounts"] for code, p in (await _platforms(client, creator)).items()}
    [page], [channel], [insta] = after["facebook_page"], after["youtube"], after["instagram"]
    assert (page["state"], page["name"], page["followers"]) == ("LIVE", "Rima Styles", 15200)
    assert (channel["state"], channel["username"], channel["followers"]) == (
        "LIVE",
        "@rimastyles",
        12000,
    )
    assert (insta["state"], insta["username"], insta["followers"], insta["following"]) == (
        "LIVE",
        "rimastyles",
        8450,
        310,
    )
    assert page["missing_scopes"] == channel["missing_scopes"] == insta["missing_scopes"] == []

    # Google only says whose channel it is: its permission is handed back, no token is kept.
    assert ("/revoke", "ya29.youtube000") in REVOKED
    async with system_session("test: what is stored") as db:
        mine = uuid.UUID(str(creator["tenant_id"]))
        kept = (
            await db.scalars(
                sa.select(SocialConnection.platform).where(SocialConnection.tenant_id == mine)
            )
        ).all()
        proof = await db.scalar(
            sa.select(SocialChannel).where(
                SocialChannel.tenant_id == mine, SocialChannel.platform == "youtube"
            )
        )
    assert sorted(kept) == ["facebook_page", "instagram"]
    assert proof is not None
    assert (proof.ownership_method, proof.verified_level) == ("OAUTH", "L1")


async def test_a_connected_account_is_the_onboardings_channel(client: AsyncClient) -> None:
    creator = await _creator(client)
    headers = auth_header(creator)
    tail = uuid.uuid4().hex[:8]
    for body in (
        {"handle": f"acct_{tail}"},
        {"niches": ["mens-fashion", "beauty-skincare", "kids"]},
    ):
        saved = await client.patch("/v1/market/creator/profile", json=body, headers=headers)
        assert saved.status_code == 200, saved.text

    async def step() -> str:
        found = await client.get("/v1/market/creator/onboarding", headers=headers)
        return str(found.json()["next_step"])

    assert await step() == "CHANNELS"
    await _connect(client, creator, "youtube")
    assert await step() != "CHANNELS"


async def test_one_account_serves_one_creator(client: AsyncClient) -> None:
    first, second = await _creator(client), await _creator(client, "Second")
    for platform in ("youtube", "instagram"):
        assert (await _connect(client, first, platform))["outcome"] == "connected"
        assert (await _connect(client, second, platform))["outcome"] == "claimed"
        # The owner may sign in again.
        assert (await _connect(client, first, platform))["outcome"] == "connected"
    assert (await _platforms(client, second))["instagram"]["accounts"] == []


async def test_a_ticket_is_for_the_person_who_started(client: AsyncClient) -> None:
    thief, victim = await _creator(client), await _creator(client, "Victim")
    back = await _login(client, thief, "instagram")
    for who in (victim, thief):
        answer = await client.post(
            "/v1/social/connections/finish",
            json={"ticket": back["ticket"][0]},
            headers=auth_header(who),
        )
        assert answer.json()["outcome"] == "expired"
    assert (await _platforms(client, victim))["instagram"]["accounts"] == []


async def test_a_login_without_an_account_says_so(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    creator = await _creator(client)
    monkeypatch.setitem(FIX, "google_channels", {"items": []})
    monkeypatch.setitem(FIX, "meta_accounts", {"data": []})
    assert (await _connect(client, creator, "youtube"))["outcome"] == "nothing"
    assert (await _connect(client, creator, "facebook_page"))["outcome"] == "nothing"
    monkeypatch.setitem(FIX, "ig_me", FIX["meta_error_100"])
    assert (await _connect(client, creator, "instagram"))["outcome"] == "failed"


async def test_the_phone_app_gets_its_browser_back(client: AsyncClient) -> None:
    creator = await _creator(client)
    back = await _login(client, creator, "instagram", client="app")
    assert back["to"] == ["com.ecomsbd.app://integrations/return"]
    assert back["social"] == ["finish"] and back["ticket"]
    web = await _login(client, creator, "instagram")
    assert web["to"][0].endswith("/studio/channels")


async def test_numbers_update_by_themselves(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, accounts_open: FakePlatform
) -> None:
    creator = await _creator(client)
    headers = auth_header(creator)
    for platform in ("facebook_page", "youtube", "instagram"):
        await _connect(client, creator, platform)

    async def numbers() -> dict[str, int]:
        found = await _platforms(client, creator)
        return {code: p["accounts"][0]["followers"] for code, p in found.items() if p["accounts"]}

    # Read a moment ago: the hourly run leaves them alone.
    await jobs.social_sync()
    assert (await client.get("/v1/portfolio", headers=headers)).json()["items"] == []

    monkeypatch.setitem(FIX, "ig_me", {**FIX["ig_me"], "followers_count": 9001})
    accounts_open.add_channel(YT, title="Rima Styles", followers=12500)
    for platform in ("facebook_page", "youtube", "instagram"):
        await _age(platform, timedelta(hours=2))
    report = await jobs.social_sync()
    assert report["channels"] >= 3
    assert await numbers() == {"facebook_page": 15300, "youtube": 12500, "instagram": 9001}
    items = (await client.get("/v1/portfolio", headers=headers)).json()["items"]
    reel = next(i for i in items if i["content_id"] == "17900000000000001")
    assert (reel["platform"], reel["views"], reel["likes"], reel["comments"]) == (
        "instagram",
        18800,
        900,
        77,
    )
    assert reel["cover_url"] == "https://scontent.example/r1.jpg"
    assert {i["platform"] for i in items} == {"facebook_page", "youtube", "instagram"}


async def test_refresh_by_hand_and_leaving(client: AsyncClient) -> None:
    creator, other = await _creator(client), await _creator(client, "Other")
    headers = auth_header(creator)
    done = await _connect(client, creator, "instagram")
    account = f"/v1/social/accounts/{done['account_ids'][0]}"
    assert (await client.post(f"{account}/refresh", headers=auth_header(other))).status_code == 404
    read = await client.post(f"{account}/refresh", headers=headers)
    assert read.status_code == 200 and read.json()["followers"] == 8450
    again = await client.post(f"{account}/refresh", headers=headers)
    assert again.status_code == 429
    assert len((await client.get("/v1/portfolio", headers=headers)).json()["items"]) == 2

    assert (await client.delete(account, headers=auth_header(other))).status_code == 404
    assert (await client.delete(account, headers=headers)).status_code == 204
    assert (await _platforms(client, creator))["instagram"]["accounts"] == []
    assert (await client.get("/v1/portfolio", headers=headers)).json()["items"] == []
    async with system_session("test: nothing is left") as db:
        left = await db.scalar(
            sa.select(sa.func.count())
            .select_from(SocialConnection)
            .where(SocialConnection.external_account_id == IG)
        )
    assert left == 0


def _real_youtube(numbers: dict[str, str], refused: tuple[int, str]) -> list[str]:
    """YouTube's own adapter on a channel with ``numbers``, whose uploads playlist is refused
    with ``(status, reason)``; the list of what it asked for."""
    asked: list[str] = []

    def route(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path.rsplit("/", 1)[-1])
        if asked[-1] == "channels":
            item = {
                "id": YT,
                "snippet": {"title": "Rima Styles", "customUrl": "@rimastyles"},
                "statistics": numbers,
                "contentDetails": {"relatedPlaylists": {"uploads": "UU" + YT[2:]}},
            }
            return httpx.Response(200, json={"items": [item]})
        status, reason = refused
        return httpx.Response(status, json={"error": {"errors": [{"reason": reason}]}})

    settings = _settings().model_copy(update={"youtube_api_key": SecretStr("youtube-key-test")})
    http = httpx.AsyncClient(transport=httpx.MockTransport(route))
    registry.override("youtube", YouTubePublic(settings, http=http))
    return asked


async def test_a_youtube_channel_without_videos_refreshes(client: AsyncClient) -> None:
    numbers = {"subscriberCount": "1", "videoCount": "0", "viewCount": "0"}
    asked = _real_youtube(numbers, (404, "playlistNotFound"))
    creator = await _creator(client)
    headers = auth_header(creator)
    done = await _connect(client, creator, "youtube")
    numbers["subscriberCount"] = "2"
    account = f"/v1/social/accounts/{done['account_ids'][0]}"
    read = await client.post(f"{account}/refresh", headers=headers)
    assert read.status_code == 200, read.text
    assert (read.json()["followers"], read.json()["video_count"]) == (2, 0)
    await _age("youtube", timedelta(hours=2))
    assert (await jobs.social_sync())["failed"] == 0
    assert "playlistItems" not in asked
    assert (await client.get("/v1/portfolio", headers=headers)).json()["items"] == []


@pytest.mark.parametrize(
    ("refused", "code"),
    [
        ((404, "playlistNotFound"), "SOCIAL_PLATFORM_UNAVAILABLE"),
        ((403, "playlistItemsNotAccessible"), "SOCIAL_PLATFORM_UNAVAILABLE"),
        ((403, "quotaExceeded"), "SOCIAL_QUOTA_EXHAUSTED"),
    ],
)
async def test_numbers_are_kept_when_only_the_posts_cannot_be_read(
    client: AsyncClient, refused: tuple[int, str], code: str
) -> None:
    numbers = {"subscriberCount": "12000", "videoCount": "5", "viewCount": "900"}
    _real_youtube(numbers, refused)
    creator = await _creator(client)
    done = await _connect(client, creator, "youtube")
    numbers["subscriberCount"] = "12500"
    read = await client.post(
        f"/v1/social/accounts/{done['account_ids'][0]}/refresh", headers=auth_header(creator)
    )
    # The creator hears that it failed, and still has the numbers that were read.
    assert read.status_code >= 400 and read.json()["code"] == code, read.text
    [account] = (await _platforms(client, creator))["youtube"]["accounts"]
    assert (account["state"], account["followers"]) == ("LIVE", 12500)


async def test_an_ended_login_asks_to_connect_again(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    creator = await _creator(client)
    await _connect(client, creator, "instagram")
    await _age("instagram", timedelta(hours=2))

    async def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json=FIX["meta_error_190"])

    monkeypatch.setattr(
        connections_module,
        "_http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(refused)),
    )
    assert (await jobs.social_sync())["failed"] >= 1
    [account] = (await _platforms(client, creator))["instagram"]["accounts"]
    # The last numbers stay on the screen, with when they were read.
    assert (account["state"], account["followers"]) == ("EXPIRED", 8450)


async def test_instagrams_token_renews_itself(client: AsyncClient) -> None:
    creator = await _creator(client)
    await _connect(client, creator, "instagram")

    async def refresh() -> tuple[dict[str, int], SocialConnection, str]:
        async with system_session("test: the hourly token job") as db:
            service = ConnectionService(
                db, _settings(), http=httpx.AsyncClient(transport=httpx.MockTransport(_route))
            )
            counts = await service.refresh_due()
            row = await db.scalar(
                sa.select(SocialConnection).where(SocialConnection.external_account_id == IG)
            )
            assert row is not None
            return counts, row, service.connection(row).access_token

    _, _, token = await refresh()
    assert token == "IGQlong000"  # 60 days left: nothing to do
    async with system_session("test: nine days left") as db:
        await db.execute(
            sa.update(SocialConnection)
            .where(SocialConnection.external_account_id == IG)
            .values(expires_at=utc_now() + timedelta(days=9))
        )
    counts, row, token = await refresh()
    assert counts["refreshed"] >= 1 and token == "IGQlong111"
    assert row.expires_at is not None and row.expires_at > utc_now() + timedelta(days=50)


def _signed(user_id: str, secret: str) -> str:
    def pack(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    payload = pack(json.dumps({"algorithm": "HMAC-SHA256", "user_id": user_id}).encode())
    return f"{pack(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())}.{payload}"


async def test_meta_asks_to_delete_a_persons_data(client: AsyncClient) -> None:
    creator = await _creator(client)
    await _connect(client, creator, "facebook_page")
    await _connect(client, creator, "instagram")
    person = FIX["meta_me"]["id"]

    async def ask(provider: str, what: str, signed: str) -> Any:
        return await client.post(
            f"/v1/social/oauth/{provider}/{what}", data={"signed_request": signed}
        )

    # Not signed with this app's secret: nothing happens.
    for bad in (_signed(person, "someone-else"), "abc", "a.b", _signed("", "meta-secret-test")):
        assert (await ask("meta", "data-deletion", bad)).status_code == 403
    assert (await ask("tiktok", "data-deletion", "a.b")).status_code == 404
    assert len((await _platforms(client, creator))["facebook_page"]["accounts"]) == 1

    done = await ask("meta", "data-deletion", _signed(person, "meta-secret-test"))
    assert done.status_code == 200, done.text
    code = done.json()["confirmation_code"]
    assert done.json()["url"].endswith(f"/v1/social/oauth/deletion/{code}")
    after = await _platforms(client, creator)
    assert after["facebook_page"]["accounts"] == [] and len(after["instagram"]["accounts"]) == 1
    receipt = await client.get(f"/v1/social/oauth/deletion/{code}")
    assert receipt.status_code == 200 and "deleted" in receipt.text and person not in receipt.text
    assert (await client.get(f"/v1/social/oauth/deletion/{'0' * 16}")).status_code == 404

    gone = await ask("instagram", "deauthorize", _signed(IG, "instagram-secret-test"))
    assert gone.status_code == 200
    assert (await _platforms(client, creator))["instagram"]["accounts"] == []


def test_a_signed_request_is_read_only_with_the_right_secret() -> None:
    signed = _signed("42", "right")
    assert (parse_signed_request(signed, "right") or {})["user_id"] == "42"
    assert parse_signed_request(signed, "wrong") is None
    assert parse_signed_request(signed + "x", "right") is None
    assert parse_signed_request("", "right") is None


async def test_a_platform_can_open_for_one_creator_first(client: AsyncClient) -> None:
    creator, other = await _creator(client), await _creator(client, "Other")
    await set_flags(["social_meta_enabled"], enabled=False)
    async with system_session("test: on for one workspace") as db:
        db.add(
            FeatureFlag(
                key="social_meta_enabled",
                tenant_id=uuid.UUID(str(creator["tenant_id"])),
                enabled=True,
                rollout_percentage=100,
            )
        )
    assert (await _platforms(client, creator))["instagram"]["connect"] == "login"
    assert (await _platforms(client, other))["instagram"]["connect"] is None
    assert (await _connect(client, creator, "instagram"))["outcome"] == "connected"
    refused = await client.post(
        "/v1/social/connections/instagram/start", headers=auth_header(other)
    )
    assert refused.status_code == 503 and refused.json()["details"]["reason"] == "FLAG_OFF"


async def test_youtube_without_a_google_client_keeps_the_code_way(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    creator = await _creator(client)
    monkeypatch.setattr(get_settings(), "youtube_oauth_client_id", None)
    monkeypatch.setattr(get_settings(), "youtube_oauth_client_secret", None)
    assert (await _platforms(client, creator))["youtube"]["connect"] == "code"


async def test_youtubes_units_never_stop_the_other_platforms(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    creator = await _creator(client)
    await _connect(client, creator, "youtube")
    await _connect(client, creator, "instagram")

    async def used_up(*_args: Any, **_kwargs: Any) -> Any:
        raise QuotaExhaustedError("used up")

    monkeypatch.setattr(FakePlatform, "channel_profile", used_up)
    async with system_session("test: only these two are due") as db:
        rows = await db.execute(
            sa.select(SocialChannel.id, SocialChannel.platform)
            .where(SocialChannel.tenant_id == uuid.UUID(str(creator["tenant_id"])))
            .order_by(SocialChannel.platform.desc())
        )
        due = rows.tuples().all()
    assert [platform for _, platform in due] == ["youtube", "instagram"]
    report = await jobs._run("social_sync", due, publish=False)
    assert (report["channels"], report["stopped"]) == (1, "QUOTA")
