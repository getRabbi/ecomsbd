"""V6 WP-H1.2: Facebook Page, Instagram and TikTok adapters and OAuth connections.

Recorded fixtures only (``tests/fixtures/social/recorded.json``): no network.
The manifests say ``verified_views: false``: nothing is paid by these views. Google's login
and the accounts screen are in ``test_social_accounts.py``.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from pydantic import SecretStr

import app.social.connections as connections_module
from app.core.clock import utc_now
from app.core.config import Settings
from app.db.session import system_session
from app.social.connected import (
    InstagramAdapter,
    MetaPageAdapter,
    ScopeMissingError,
    TikTokAdapter,
    TokenExpiredError,
    parse_facebook_url,
    parse_instagram_url,
    parse_tiktok_url,
)
from app.social.connections import ConnectionService
from app.social.models import ConnectionStatus, SocialChannel, SocialConnection
from app.social.oauth import (
    GrantRefusedError,
    exchange_code,
    refresh_grant,
    refresh_instagram,
)
from app.social.port import Connection, ContentRef, PlatformUnavailableError, UnsupportedUrlError
from app.social.tokens import TokenCipher, token_context
from tests.hire_support import hire_fakes_fixture, set_flags  # noqa: F401
from tests.test_auth_flow import auth_header
from tests.test_market_supply import _creator, market_flags  # noqa: F401

FIX = json.loads(
    (Path(__file__).parent / "fixtures" / "social" / "recorded.json").read_text("utf-8")
)
PAGE = "104000000000001"
IG = "17841400000000001"
OPEN_ID = "-000tiktokopenid"


#: The logins taken back at Facebook: the person's path and the token used for it.
REVOKED: list[tuple[str, str | None]] = []


def _instagram(request: httpx.Request) -> httpx.Response:
    path, params = request.url.path, request.url.params
    if request.url.host == "api.instagram.com":
        assert parse_qs(request.content.decode())["client_id"] == ["5550001112"]
        return httpx.Response(200, json=FIX["ig_short_token"])
    if path == "/access_token":
        return httpx.Response(200, json=FIX["ig_long_token"])
    if path == "/refresh_access_token":
        if params.get("access_token") == "IGQrevoked":
            return httpx.Response(400, json=FIX["meta_error_190"])
        return httpx.Response(200, json=FIX["ig_refreshed_token"])
    if path.endswith("/me"):
        return httpx.Response(200, json=FIX["ig_me"])
    if path.endswith(f"/{IG}/media"):
        if params.get("access_token") == "IGQold" and "insights" in str(params.get("fields")):
            return httpx.Response(400, json=FIX["meta_error_100"])
        full = "insights" in str(params.get("fields"))
        return httpx.Response(200, json=FIX["ig_media_full" if full else "ig_media_list"])
    if path.endswith("/17900000000000002/insights"):
        return httpx.Response(400, json=FIX["meta_error_100"])
    if path.endswith("/insights"):
        return httpx.Response(200, json=FIX["ig_insights"])
    if path.endswith("/17900000000000001"):
        return httpx.Response(200, json=FIX["ig_media"])
    return httpx.Response(400, json=FIX["meta_error_100"])


def _route(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    params = request.url.params
    if "graph.facebook.com" in str(request.url):
        if path.endswith("/oauth/access_token"):
            name = (
                "meta_long_token"
                if params.get("grant_type") == "fb_exchange_token"
                else "meta_short_token"
            )
            return httpx.Response(200, json=FIX[name])
        if path.endswith("/me"):
            return httpx.Response(200, json=FIX["meta_me"])
        if path.endswith("/permissions"):
            if request.method == "DELETE":
                REVOKED.append((path, params.get("access_token")))
                return httpx.Response(200, json={"success": True})
            return httpx.Response(200, json=FIX["meta_permissions"])
        if path.endswith("/me/accounts"):
            return httpx.Response(200, json=FIX["meta_accounts"])
        if path.endswith("/video_insights"):
            return httpx.Response(200, json=FIX["meta_video_insights"])
        if path.endswith(f"/{PAGE}/videos"):
            return httpx.Response(200, json=FIX["meta_page_videos"])
        if path.endswith(f"/{PAGE}/video_reels"):
            return httpx.Response(200, json=FIX["meta_page_reels"])
        if path.endswith("/1200000000000001"):
            if params.get("access_token") == "EAAexpired":
                return httpx.Response(400, json=FIX["meta_error_190"])
            return httpx.Response(200, json=FIX["meta_video"])
        if path.endswith(f"/{PAGE}") or path.endswith("/rimastyles"):
            return httpx.Response(200, json=FIX["meta_page"])
        return httpx.Response(400, json=FIX["meta_error_100"])
    if "instagram.com" in str(request.url):
        return _instagram(request)
    if request.url.host == "oauth2.googleapis.com":
        form = parse_qs(request.content.decode())
        if path == "/revoke":
            REVOKED.append((path, form["token"][0]))
            return httpx.Response(200, json={})
        return httpx.Response(200, json=FIX["google_token"])
    if path == "/youtube/v3/channels":
        assert request.headers["authorization"] == "Bearer ya29.youtube000"
        assert (params.get("mine"), params.get("key")) == ("true", None)
        return httpx.Response(200, json=FIX["google_channels"])
    if "open.tiktokapis.com" in str(request.url):
        if path.endswith("/oauth/token/"):
            form = parse_qs(request.content.decode())
            if form.get("grant_type") == ["refresh_token"]:
                if form.get("refresh_token") == ["rft.revoked"]:
                    return httpx.Response(401, json=FIX["tiktok_token_invalid"])
                return httpx.Response(200, json=FIX["tiktok_refresh"])
            return httpx.Response(200, json=FIX["tiktok_token"])
        if request.headers.get("authorization") == "Bearer act.expired":
            return httpx.Response(401, json=FIX["tiktok_token_invalid"])
        if path.endswith("/user/info/"):
            return httpx.Response(200, json=FIX["tiktok_user_info"])
        if path.endswith("/video/query/"):
            ids = json.loads(request.content)["filters"]["video_ids"]
            assert len(ids) <= 20
            return httpx.Response(200, json=FIX["tiktok_video_query"])
        if path.endswith("/video/list/"):
            return httpx.Response(200, json=FIX["tiktok_video_list"])
    return httpx.Response(404, json={})


def _http() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(_route))


def _settings() -> Settings:
    return Settings(_env_file=None).model_copy(
        update={  # type: ignore[call-arg]
            "meta_app_id": "1234567890",
            "meta_app_secret": SecretStr("meta-secret-test"),
            "instagram_app_id": "5550001112",
            "instagram_app_secret": SecretStr("instagram-secret-test"),
            "tiktok_client_key": "awtestkey",
            "tiktok_client_secret": SecretStr("tiktok-secret-test"),
            "tiktok_mode": "production",
            "social_token_enc_key": SecretStr("s" * 40),
        }
    )


# ------------------------------------------------------------ URL forms ---


@pytest.mark.parametrize(
    ("parse", "url", "expected"),
    [
        (
            parse_facebook_url,
            "https://www.facebook.com/rimastyles/videos/1200000000000001/",
            ("video", "1200000000000001"),
        ),
        (
            parse_facebook_url,
            "facebook.com/rimastyles/videos/eid-haul/1200000000000001",
            ("video", "1200000000000001"),
        ),
        (
            parse_facebook_url,
            "https://m.facebook.com/watch/?v=1200000000000001",
            ("video", "1200000000000001"),
        ),
        (
            parse_facebook_url,
            "https://www.facebook.com/reel/987654321012345",
            ("reel", "987654321012345"),
        ),
        (parse_facebook_url, "https://www.facebook.com/rimastyles", ("page", "rimastyles")),
        (
            parse_instagram_url,
            "https://www.instagram.com/reel/C1aBcDeFgHi/",
            ("reel", "C1aBcDeFgHi"),
        ),
        (parse_instagram_url, "instagram.com/p/C2xYzXyZxYz/?igsh=abc", ("post", "C2xYzXyZxYz")),
        (parse_instagram_url, "https://www.instagram.com/rimastyles/", ("account", "rimastyles")),
        (
            parse_tiktok_url,
            "https://www.tiktok.com/@rimastyles/video/7310000000000000001?lang=en",
            ("video", "7310000000000000001"),
        ),
        (
            parse_tiktok_url,
            "https://www.tiktok.com/@rimastyles/photo/7310000000000000001?_r=1",
            ("photo", "7310000000000000001"),
        ),
        (parse_tiktok_url, "https://www.tiktok.com/@rimastyles", ("account", "@rimastyles")),
    ],
)
def test_url_forms(
    parse: Callable[[str], tuple[str, str]], url: str, expected: tuple[str, str]
) -> None:
    assert parse(url) == expected


@pytest.mark.parametrize(
    ("parse", "url"),
    [
        (parse_facebook_url, "https://www.facebook.com/groups/123/permalink/456"),
        (parse_facebook_url, "https://fb.watch/abcd/"),
        (parse_facebook_url, "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        (parse_instagram_url, "https://www.instagram.com/stories/rimastyles/123/"),
        (parse_tiktok_url, "https://vm.tiktok.com/ZMabc/"),
        (parse_tiktok_url, "https://www.tiktok.com/@x/music/7310000000000000001"),
    ],
)
def test_url_refusals(parse: Callable[[str], tuple[str, str]], url: str) -> None:
    with pytest.raises(UnsupportedUrlError):
        parse(url)


# -------------------------------------------------------------- tokens ---


def test_token_cipher_binds_each_token_to_its_row() -> None:
    cipher = TokenCipher(_settings())
    ctx = token_context("t1", "tiktok", OPEN_ID, "access")
    sealed = cipher.encrypt("act.secret", context=ctx)
    assert "act.secret" not in sealed and sealed.startswith("s1.")
    assert cipher.decrypt(sealed, context=ctx) == "act.secret"
    with pytest.raises(Exception):  # noqa: B017 - any AEAD failure
        cipher.decrypt(sealed, context=token_context("t2", "tiktok", OPEN_ID, "access"))
    with pytest.raises(PlatformUnavailableError) as exc:
        TokenCipher(Settings(_env_file=None))  # type: ignore[call-arg]
    assert exc.value.reason == "SOCIAL_TOKEN_ENC_KEY_REQUIRED"


# --------------------------------------------------------------- OAuth ---


async def test_facebook_grant_gives_the_pages_whose_numbers_the_person_may_see() -> None:
    grant = await exchange_code("facebook_page", "code123", _settings(), _http())
    accounts = {(a.platform, a.external_account_id): a for a in grant.accounts}
    assert set(accounts) == {("facebook_page", PAGE)}  # no ANALYZE task: skipped
    page = accounts[("facebook_page", PAGE)]
    assert (page.access_token, page.provider_user_id) == ("EAApage001", "9000000000000001")
    # Only what was really given, not what was asked.
    assert grant.scopes == ("pages_show_list", "pages_read_engagement", "read_insights")


async def test_instagram_has_its_own_login() -> None:
    grant = await exchange_code("instagram", "code123#_", _settings(), _http())
    [account] = grant.accounts
    assert (account.platform, account.external_account_id) == ("instagram", IG)
    assert (account.access_token, account.handle, account.followers) == (
        "IGQlong000",
        "rimastyles",
        8450,
    )
    assert account.expires_in == 5183944
    assert grant.scopes == ("instagram_business_basic", "instagram_business_manage_insights")
    renewed = await refresh_instagram("IGQlong000", _http())
    assert renewed.access_token == "IGQlong111"
    with pytest.raises(GrantRefusedError):
        await refresh_instagram("IGQrevoked", _http())


async def test_tiktok_grant_and_refresh() -> None:
    grant = await exchange_code("tiktok", "code123", _settings(), _http())
    [account] = grant.accounts
    assert (account.external_account_id, account.followers, account.expires_in) == (
        OPEN_ID,
        51000,
        86400,
    )
    assert account.refresh_token == "rft.tiktok000"
    renewed = await refresh_grant("tiktok", "rft.tiktok000", _settings(), _http())
    assert renewed.access_token == "act.tiktok111"
    with pytest.raises(PlatformUnavailableError):
        await refresh_grant("tiktok", "rft.revoked", _settings(), _http())


def test_missing_app_credentials_are_blocked_codes() -> None:
    from app.social.oauth import authorize_url

    with pytest.raises(PlatformUnavailableError) as meta:
        authorize_url("facebook_page", "s", Settings(_env_file=None))  # type: ignore[call-arg]
    assert meta.value.reason == "META_APP_REVIEW_REQUIRED"
    with pytest.raises(PlatformUnavailableError) as tiktok:
        authorize_url("tiktok", "s", Settings(_env_file=None))  # type: ignore[call-arg]
    assert tiktok.value.reason == "TIKTOK_APP_APPROVAL_REQUIRED"
    url = urlsplit(authorize_url("tiktok", "st4te", _settings()))
    query = parse_qs(url.query)
    assert query["state"] == ["st4te"]
    assert query["scope"] == ["user.info.basic,user.info.profile,user.info.stats,video.list"]


# ------------------------------------------------------------ adapters ---


async def test_facebook_page_adapter() -> None:
    meta = MetaPageAdapter(
        Connection("facebook_page", PAGE, "EAApage001"), http=_http(), pace=False
    )
    ref = await meta.resolve("https://www.facebook.com/rimastyles/videos/1200000000000001/")
    assert (ref.channel_id, ref.kind) == (PAGE, "video")
    [reading] = await meta.read_stats([ref])
    assert (reading.views, reading.likes, reading.comments, reading.available) == (
        42300,
        320,
        41,
        True,
    )
    gone = await meta.read_stats([ContentRef("facebook_page", "999", "video", "u")])
    assert gone[0].available is False
    page = await meta.channel_profile(None, PAGE)
    assert (page.followers, page.handle) == (15300, "rimastyles")
    # Videos and Reels, newest first. A Reel's views are its plays with replays.
    newest = await meta.recent_readings(PAGE, 5)
    assert newest[0].ref.content_id == "1200000000000002"
    assert (newest[0].views, newest[0].likes, newest[0].title) == (9900, 610, "Winter look")
    assert (newest[0].duration_seconds, newest[0].cover_url) == (
        21,
        "https://scontent.example/v2.jpg",
    )
    assert {r.content_id for r in await meta.recent_items(None, PAGE, 5)} == {
        "1200000000000001",
        "1200000000000002",
    }
    expired = MetaPageAdapter(
        Connection("facebook_page", PAGE, "EAAexpired"), http=_http(), pace=False
    )
    with pytest.raises(TokenExpiredError):
        await expired.read_stats([ref])


async def test_instagram_adapter_resolves_shortcodes_to_media_ids() -> None:
    ig = InstagramAdapter(Connection("instagram", IG, "IGQlong000"), http=_http(), pace=False)
    ref = await ig.resolve("https://www.instagram.com/reel/C1aBcDeFgHi/")
    assert (ref.content_id, ref.channel_id, ref.kind) == ("17900000000000001", IG, "reel")
    [reading] = await ig.read_stats([ref])
    assert (reading.views, reading.likes, reading.comments) == (18800, 900, 77)
    user = await ig.channel_profile(None, IG)
    assert (user.followers, user.video_count) == (8450, 230)
    recent = await ig.recent_items(None, IG, 10)
    assert [r.kind for r in recent] == ["reel", "post"]
    reel, photo = await ig.recent_readings(IG, 10)
    assert (reel.views, reel.likes, reel.title) == (18800, 900, "#ad with Noor Fashion")
    # A film's own file is never taken for its picture; hidden likes are not zero likes.
    assert (reel.cover_url, photo.cover_url) == (
        "https://scontent.example/r1.jpg",
        "https://scontent.example/p2.jpg",
    )
    assert (photo.likes, photo.views, photo.comments) == (None, None, 5)
    # An old post without insights refuses the whole list: then each post is asked by itself.
    old = InstagramAdapter(Connection("instagram", IG, "IGQold"), http=_http(), pace=False)
    assert [r.views for r in await old.recent_readings(IG, 10)] == [18800, None]


async def test_meta_errors_say_what_happened() -> None:
    def adapter(name: str) -> MetaPageAdapter:
        async def answer(request: httpx.Request) -> httpx.Response:
            return httpx.Response(400, json=FIX[name])

        client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
        return MetaPageAdapter(
            Connection("facebook_page", PAGE, "EAApage001"), http=client, pace=False
        )

    with pytest.raises(PlatformUnavailableError) as busy:
        await adapter("meta_error_4").channel_profile(None, PAGE)
    assert busy.value.reason == "RATE_LIMITED"
    with pytest.raises(ScopeMissingError):
        await adapter("meta_error_10").channel_profile(None, PAGE)


async def test_tiktok_adapter_batches_twenty() -> None:
    tt = TikTokAdapter(Connection("tiktok", OPEN_ID, "act.tiktok000"), http=_http(), pace=False)
    refs = [ContentRef("tiktok", f"7320000000000{n:06d}", "video", "u") for n in range(45)]
    refs[0] = ContentRef("tiktok", "7310000000000000001", "video", "u")
    readings = await tt.read_stats(refs)
    assert readings[0].views == 120500 and readings[0].shares == 220
    assert sum(r.available for r in readings) == 1
    ref = await tt.resolve("https://www.tiktok.com/@rimastyles/video/7310000000000000001")
    assert ref.channel_id == OPEN_ID
    assert (await tt.channel_profile(None, OPEN_ID)).followers == 51000
    expired = TikTokAdapter(Connection("tiktok", OPEN_ID, "act.expired"), http=_http(), pace=False)
    with pytest.raises(TokenExpiredError):
        await expired.read_stats(refs[:1])


def test_an_adapter_refuses_another_platforms_connection() -> None:
    with pytest.raises(ValueError):
        TikTokAdapter(Connection("instagram", IG, "x"), http=_http())


# ------------------------------------------------------- the API flow ---


@pytest.fixture
def connected_settings(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.core.config import get_settings

    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "meta_app_id", "1234567890")
        monkeypatch.setattr(target, "meta_app_secret", SecretStr("meta-secret-test"))
        monkeypatch.setattr(target, "youtube_api_key", SecretStr("youtube-key-test"))
        monkeypatch.setattr(target, "youtube_oauth_client_id", "77.apps.googleusercontent.com")
        monkeypatch.setattr(target, "youtube_oauth_client_secret", SecretStr("google-secret-test"))
        monkeypatch.setattr(target, "instagram_app_id", "5550001112")
        monkeypatch.setattr(target, "instagram_app_secret", SecretStr("instagram-secret-test"))
        monkeypatch.setattr(target, "tiktok_client_key", "awtestkey")
        monkeypatch.setattr(target, "tiktok_client_secret", SecretStr("tiktok-secret-test"))
        monkeypatch.setattr(target, "tiktok_mode", "production")
        monkeypatch.setattr(target, "social_token_enc_key", SecretStr("s" * 40))
    monkeypatch.setattr(connections_module, "_http_client", _http)
    yield


@pytest.mark.usefixtures("market_flags", "hire_fakes", "connected_settings")
async def test_connect_list_and_revoke(client: AsyncClient) -> None:
    await set_flags(["social_meta_enabled", "social_tiktok_enabled"])
    creator = await _creator(client)
    headers = auth_header(creator)
    started = await client.post("/v1/social/connections/facebook_page/start", headers=headers)
    assert started.status_code == 200, started.text
    query = parse_qs(urlsplit(started.json()["authorize_url"]).query)
    state = query["state"][0]
    assert "read_insights" in query["scope"][0]

    landed = await client.get(f"/v1/social/oauth/meta/callback?state={state}&code=abc")
    back = parse_qs(urlsplit(landed.headers["location"]).query)
    assert landed.status_code == 302 and back["social"] == ["finish"]
    # The browser alone connects nothing: the person who started finishes it, signed in.
    assert (await client.get("/v1/social/connections", headers=headers)).json()["items"] == []
    done = await client.post(
        "/v1/social/connections/finish", json={"ticket": back["ticket"][0]}, headers=headers
    )
    assert (done.json()["outcome"], done.json()["platform"]) == ("connected", "facebook_page")
    replay = await client.get(f"/v1/social/oauth/meta/callback?state={state}&code=abc")
    assert replay.headers["location"].endswith("social=expired")  # a state works once

    listed = (await client.get("/v1/social/connections", headers=headers)).json()["items"]
    assert {(c["platform"], c["status"]) for c in listed} == {("facebook_page", "LIVE")}
    assert "EAApage001" not in json.dumps(listed) and "token" not in json.dumps(listed)
    channels = (await client.get("/v1/social/channels", headers=headers)).json()["items"]
    assert {(c["platform"], c["verified_level"], c["ownership_method"]) for c in channels} == {
        ("facebook_page", "L2", "OAUTH"),
    }

    async with system_session("test: read the stored token") as db:
        row = await db.scalar(
            sa.select(SocialConnection).where(
                SocialConnection.tenant_id == uuid.UUID(str(creator["tenant_id"])),
                SocialConnection.platform == "facebook_page",
            )
        )
        assert row is not None and row.token_enc and "EAApage001" not in row.token_enc
        conn = ConnectionService(db, _settings()).connection(row)
        assert conn.access_token == "EAApage001"

    other = await _creator(client, "Other")
    page_row = next(c for c in listed if c["platform"] == "facebook_page")
    assert (
        await client.delete(f"/v1/social/connections/{page_row['id']}", headers=auth_header(other))
    ).status_code == 404
    gone = await client.delete(f"/v1/social/connections/{page_row['id']}", headers=headers)
    assert gone.status_code == 204
    # Taken off the person's apps at Facebook with the app's own key, and gone here.
    assert REVOKED[-1] == ("/v26.0/9000000000000001/permissions", "1234567890|meta-secret-test")
    async with system_session("test: revoked") as db:
        assert await db.get(SocialConnection, uuid.UUID(page_row["id"])) is None
        chan = await db.scalar(
            sa.select(SocialChannel).where(
                SocialChannel.channel_id == PAGE,
                SocialChannel.tenant_id == uuid.UUID(str(creator["tenant_id"])),
            )
        )
        assert chan is None


@pytest.mark.usefixtures("market_flags", "hire_fakes", "connected_settings")
async def test_callback_refuses_unknown_state_and_declines(client: AsyncClient) -> None:
    await set_flags(["social_tiktok_enabled"])
    bad = await client.get("/v1/social/oauth/tiktok/callback?state=nope&code=abc")
    assert bad.headers["location"].endswith("social=expired")
    creator = await _creator(client)
    started = await client.post("/v1/social/connections/tiktok/start", headers=auth_header(creator))
    state = parse_qs(urlsplit(started.json()["authorize_url"]).query)["state"][0]
    wrong_provider = await client.get(f"/v1/social/oauth/meta/callback?state={state}&code=x")
    assert wrong_provider.headers["location"].endswith("social=expired")
    started = await client.post("/v1/social/connections/tiktok/start", headers=auth_header(creator))
    state = parse_qs(urlsplit(started.json()["authorize_url"]).query)["state"][0]
    declined = await client.get(
        f"/v1/social/oauth/tiktok/callback?state={state}&error=access_denied"
    )
    assert declined.headers["location"].endswith("social=declined")
    await set_flags(["social_tiktok_enabled"], enabled=False)
    off = await client.post("/v1/social/connections/tiktok/start", headers=auth_header(creator))
    assert off.status_code == 503 and off.json()["details"]["reason"] == "FLAG_OFF"


@pytest.mark.usefixtures("market_flags", "hire_fakes", "connected_settings")
async def test_refresh_job_refreshes_and_expires(client: AsyncClient) -> None:
    await set_flags(["social_tiktok_enabled"])
    creator = await _creator(client)
    tenant = uuid.UUID(str(creator["tenant_id"]))
    cipher = TokenCipher(_settings())
    now = utc_now()

    def _row(open_id: str, refresh: str, refresh_left: timedelta) -> SocialConnection:
        ctx = token_context(tenant, "tiktok", open_id, "access")
        return SocialConnection(
            tenant_id=tenant,
            platform="tiktok",
            external_account_id=open_id,
            token_enc=cipher.encrypt("act.old", context=ctx),
            refresh_token_enc=cipher.encrypt(refresh, context=ctx.replace(":access", ":refresh")),
            scopes=["user.info.basic"],
            status=ConnectionStatus.LIVE,
            expires_at=now + timedelta(minutes=30),
            refresh_expires_at=now + refresh_left,
        )

    rows: dict[str, Any] = {}
    async with system_session("test: tiktok connections") as db:
        for name, refresh, left in (
            ("ok", "rft.tiktok000", timedelta(days=200)),
            ("revoked", "rft.revoked", timedelta(days=200)),
            ("old", "rft.tiktok000", timedelta(seconds=-1)),
        ):
            row = _row(f"open-{name}-{uuid.uuid4().hex[:8]}", refresh, left)
            db.add(row)
            rows[name] = row
        await db.flush()
        counts = await ConnectionService(db, _settings(), http=_http()).refresh_due()
    await set_flags(["social_tiktok_enabled"], enabled=False)
    assert counts["refreshed"] >= 1 and counts["failed"] >= 1 and counts["expired"] >= 1
    async with system_session("test: after refresh") as db:
        ok = await db.get(SocialConnection, rows["ok"].id)
        assert ok is not None and ok.status == "LIVE" and ok.expires_at > now + timedelta(hours=20)
        conn = ConnectionService(db, _settings()).connection(ok)
        assert conn.access_token == "act.tiktok111"
        revoked = await db.get(SocialConnection, rows["revoked"].id)
        old = await db.get(SocialConnection, rows["old"].id)
        assert revoked is not None and revoked.status == "EXPIRED"
        assert old is not None and (old.status, old.last_error) == ("EXPIRED", "REFRESH_EXPIRED")
