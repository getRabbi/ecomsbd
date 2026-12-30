"""V6 WP-H1.2: Facebook Page, Instagram and TikTok adapters and OAuth connections.

Recorded fixtures only (``tests/fixtures/social/recorded.json``): no network.
Live use stays ``BLOCKED: META_APP_REVIEW_REQUIRED`` /
``BLOCKED: TIKTOK_APP_APPROVAL_REQUIRED`` (manifests: ``verified_views: false``).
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
    TikTokAdapter,
    TokenExpiredError,
    parse_facebook_url,
    parse_instagram_url,
    parse_tiktok_url,
)
from app.social.connections import ConnectionService
from app.social.models import ConnectionStatus, SocialChannel, SocialConnection
from app.social.oauth import exchange_code, refresh_grant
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
        if path.endswith("/me/accounts"):
            return httpx.Response(200, json=FIX["meta_accounts"])
        if path.endswith("/video_insights"):
            return httpx.Response(200, json=FIX["meta_video_insights"])
        if path.endswith(f"/{IG}/media"):
            return httpx.Response(200, json=FIX["ig_media_list"])
        if path.endswith("/insights"):
            return httpx.Response(200, json=FIX["ig_insights"])
        if path.endswith(f"/{PAGE}/videos"):
            return httpx.Response(200, json=FIX["meta_page_videos"])
        if path.endswith("/1200000000000001"):
            if params.get("access_token") == "EAAexpired":
                return httpx.Response(400, json=FIX["meta_error_190"])
            return httpx.Response(200, json=FIX["meta_video"])
        if path.endswith("/17900000000000001"):
            return httpx.Response(200, json=FIX["ig_media"])
        if path.endswith(f"/{IG}"):
            return httpx.Response(200, json=FIX["ig_user"])
        if path.endswith(f"/{PAGE}") or path.endswith("/rimastyles"):
            return httpx.Response(200, json=FIX["meta_page"])
        return httpx.Response(400, json=FIX["meta_error_100"])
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


async def test_meta_grant_gives_analyzable_pages_and_their_instagram() -> None:
    grant = await exchange_code("facebook_page", "code123", _settings(), _http())
    accounts = {(a.platform, a.external_account_id): a for a in grant.accounts}
    assert set(accounts) == {("facebook_page", PAGE), ("instagram", IG)}  # no ANALYZE task: skipped
    assert accounts[("facebook_page", PAGE)].access_token == "EAApage001"
    assert accounts[("instagram", IG)].handle == "rimastyles"
    assert "read_insights" in grant.scopes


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
    assert [r.content_id for r in await meta.recent_items(None, PAGE, 5)] == ["1200000000000001"]
    expired = MetaPageAdapter(
        Connection("facebook_page", PAGE, "EAAexpired"), http=_http(), pace=False
    )
    with pytest.raises(TokenExpiredError):
        await expired.read_stats([ref])


async def test_instagram_adapter_resolves_shortcodes_to_media_ids() -> None:
    ig = InstagramAdapter(Connection("instagram", IG, "EAApage001"), http=_http(), pace=False)
    ref = await ig.resolve("https://www.instagram.com/reel/C1aBcDeFgHi/")
    assert (ref.content_id, ref.channel_id, ref.kind) == ("17900000000000001", IG, "reel")
    [reading] = await ig.read_stats([ref])
    assert (reading.views, reading.likes, reading.comments) == (18800, 900, 77)
    user = await ig.channel_profile(None, IG)
    assert (user.followers, user.video_count) == (8450, 230)
    recent = await ig.recent_items(None, IG, 10)
    assert [r.kind for r in recent] == ["reel", "post"]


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
    assert landed.status_code == 302 and landed.headers["location"].endswith("social=connected")
    replay = await client.get(f"/v1/social/oauth/meta/callback?state={state}&code=abc")
    assert replay.headers["location"].endswith("social=expired")  # a state works once

    listed = (await client.get("/v1/social/connections", headers=headers)).json()["items"]
    assert {(c["platform"], c["status"]) for c in listed} == {
        ("facebook_page", "LIVE"),
        ("instagram", "LIVE"),
    }
    assert "EAApage001" not in json.dumps(listed) and "token" not in json.dumps(listed)
    channels = (await client.get("/v1/social/channels", headers=headers)).json()["items"]
    assert {(c["platform"], c["verified_level"], c["ownership_method"]) for c in channels} == {
        ("facebook_page", "L2", "OAUTH"),
        ("instagram", "L2", "OAUTH"),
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
    async with system_session("test: revoked") as db:
        row = await db.get(SocialConnection, uuid.UUID(page_row["id"]))
        assert row is not None and row.token_enc is None and row.status == ConnectionStatus.REVOKED
        chan = await db.scalar(
            sa.select(SocialChannel).where(
                SocialChannel.channel_id == PAGE, SocialChannel.tenant_id == row.tenant_id
            )
        )
        assert chan is not None and chan.status == "REMOVED"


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
