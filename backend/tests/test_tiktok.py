"""TikTok, end to end against a stand-in for TikTok's servers (``FakeTikTok``): connecting
through the right app, tokens, choosing videos, following their numbers, a paid post, and
leaving. The stand-in answers in the shapes of TikTok's v2 documentation. Nothing here talks
to TikTok, so nothing here proves that the real service answers the same way.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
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
from app.core.config import Settings, get_settings
from app.creator_profiles.jobs import sync_channel
from app.creator_profiles.models import PortfolioItem
from app.db.session import system_session
from app.hires.money import HireMoney
from app.metrics import tracking
from app.metrics.models import MetricSnapshot, VideoReading
from app.metrics.tracking import Point, tiktok_track
from app.social import oauth, registry, tiktok
from app.social.connected import TikTokAdapter, expand_tiktok_url, parse_tiktok_url
from app.social.models import SocialChannel, SocialConnection
from app.social.port import (
    Connection,
    ContentNotFoundError,
    ContentRef,
    PlatformUnavailableError,
    UnsupportedUrlError,
    get_manifest,
)
from app.social.tokens import TokenCipher
from app.tenants.models import Tenant
from tests.hire_support import HIRE_GLOBAL, set_flags
from tests.test_auth_flow import auth_header
from tests.test_hire_bids import ready_creator
from tests.test_hire_deliverables import _due, _funded, _row
from tests.test_market_money import escrow_on  # noqa: F401
from tests.test_market_supply import _creator, _seller, market_flags  # noqa: F401

ALL = "user.info.basic,user.info.profile,user.info.stats,video.list"
SANDBOX, PRODUCTION = "sbawsandboxkey", "awproductionkey"
FLAG = "social_tiktok_enabled"


# ------------------------------------------------------ the stand-in ---


@dataclass
class FakeTikTok:
    """One TikTok account behind each code; tokens rotate as TikTok's do."""

    scopes: str = ALL
    account: str = "open-1"
    username: str = "scary.tester"
    #: account → video id → its fields.
    videos: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    #: ``(status, body)`` answered instead, by path ending.
    broken: dict[str, tuple[int, Any]] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)
    keys: list[str] = field(default_factory=list)
    revoked: list[str] = field(default_factory=list)
    live: dict[str, str] = field(default_factory=dict)
    refresh: dict[str, str] = field(default_factory=dict)
    issued: int = 0

    def add(self, video_id: str, account: str | None = None, **changes: Any) -> None:
        self.videos.setdefault(account or self.account, {})[video_id] = {
            "id": video_id,
            "title": f"Video {video_id[-3:]}",
            "video_description": "Haul",
            "create_time": int((utc_now() - timedelta(hours=3)).timestamp()),
            "duration": 21,
            "cover_image_url": f"https://p16.tiktokcdn.test/{video_id}?x-expires=1",
            "share_url": f"https://www.tiktok.com/@{self.username}/video/{video_id}?utm_campaign=x",
            "view_count": 100,
            "like_count": 10,
            "comment_count": 2,
            "share_count": 1,
            **changes,
        }

    def _token(self, account: str) -> dict[str, Any]:
        self.issued += 1
        access, refresh = f"act.{account}.{self.issued}", f"rft.{account}.{self.issued}"
        self.live[access], self.refresh[refresh] = account, account
        return {
            "access_token": access,
            "expires_in": 7200,
            "refresh_token": refresh,
            "refresh_expires_in": 15_552_000,
            "open_id": account,
            "scope": self.scopes,
            "token_type": "Bearer",
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        for ending, (status, body) in self.broken.items():
            if path.endswith(ending):
                return httpx.Response(status, json=body)
        if "/oauth/" in path:
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.keys.append(form["client_key"])
            self.calls.append(("oauth", form.get("grant_type") or "revoke"))
            if path.endswith("/revoke/"):
                self.revoked.append(form["token"])
                return httpx.Response(200, json={})
            if form["grant_type"] == "authorization_code":
                return httpx.Response(200, json=self._token(self.account))
            account = self.refresh.pop(form["refresh_token"], None)
            if account is None:
                return httpx.Response(
                    400, json={"error": "invalid_grant", "error_description": "x", "log_id": "1"}
                )
            return httpx.Response(200, json=self._token(account))
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        account = self.live.get(token)
        if account is None:
            return self._error(401, "access_token_invalid")
        fields = str(request.url.params.get("fields") or "").split(",")
        granted = set(self.scopes.split(","))
        self.calls.append((path.rsplit("/v2/", 1)[-1].strip("/"), account))
        if path.endswith("/user/info/"):
            needed = {
                scope
                for scope, names in oauth.TIKTOK_USER_FIELDS.items()
                if set(names) & set(fields)
            }
            if not needed <= granted:
                return self._error(401, "scope_not_authorized")
            user = {
                "open_id": account,
                "avatar_url": "https://p16.tiktokcdn.test/me.jpg",
                "display_name": "Scary Tester",
                "bio_description": "Test bio",
                "profile_deep_link": "https://vm.tiktok.com/me",
                "is_verified": False,
                "username": self.username,
                "follower_count": 1200,
                "following_count": 34,
                "likes_count": 5600,
                "video_count": len(self.videos.get(account, {})),
            }
            return self._ok({"user": {k: v for k, v in user.items() if k in fields}})
        if "video.list" not in granted:
            return self._error(401, "scope_not_authorized")
        mine = self.videos.get(account, {})
        body = json.loads(request.content or b"{}")
        if path.endswith("/video/query/"):
            ids = body["filters"]["video_ids"]
            assert 0 < len(ids) <= 20
            return self._ok({"videos": [mine[i] for i in ids if i in mine]})
        size, start = int(body["max_count"]), int(body.get("cursor") or 0)
        assert size <= 20
        rows = sorted(mine.values(), key=lambda v: str(v["id"]), reverse=True)
        page = rows[start : start + size]
        more = start + size < len(rows)
        return self._ok({"videos": page, "cursor": start + size, "has_more": more})

    @staticmethod
    def _ok(data: Any) -> httpx.Response:
        return httpx.Response(200, json={"data": data, "error": {"code": "ok", "message": ""}})

    @staticmethod
    def _error(status: int, code: str) -> httpx.Response:
        return httpx.Response(status, json={"data": {}, "error": {"code": code, "message": "x"}})


@pytest_asyncio.fixture
async def tt(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakeTikTok]:
    """The Sandbox app only (``TIKTOK_MODE`` as it ships), the flag on for everyone."""
    fake = FakeTikTok(account=f"open-{uuid.uuid4().hex[:10]}")

    async def may_hire(*_args: Any) -> None:
        return None

    monkeypatch.setattr("app.hire_campaigns.service.require_hiring", may_hire)
    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "tiktok_sandbox_client_key", SANDBOX)
        monkeypatch.setattr(target, "tiktok_sandbox_client_secret", SecretStr("sandbox-secret"))
        monkeypatch.setattr(target, "social_token_enc_key", SecretStr("s" * 40))
    monkeypatch.setattr(
        connections_module,
        "_http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake)),
    )
    monkeypatch.setattr(TikTokAdapter, "_wait", _no_wait)
    registry.clear_overrides()
    flags = [*HIRE_GLOBAL, FLAG]
    await set_flags(flags)
    try:
        yield fake
    finally:
        async with system_session("test cleanup: tiktok flags") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key.in_(flags)))
            # The suite shares one database: no due video may be left for another test.
            await db.execute(sa.update(PortfolioItem).values(next_read_at=None))


async def _no_wait(_self: Any) -> None:
    return None


@pytest.fixture
def production(tt: FakeTikTok, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "tiktok_client_key", PRODUCTION)
        monkeypatch.setattr(target, "tiktok_client_secret", SecretStr("production-secret"))
        monkeypatch.setattr(target, "tiktok_mode", "production")


def _tenant(who: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(str(who["tenant_id"]))


async def _test_workspace(*people: dict[str, Any]) -> None:
    async with system_session("test: test workspaces") as db:
        await db.execute(
            sa.update(Tenant)
            .where(Tenant.id.in_([_tenant(p) for p in people]))
            .values(is_test=True)
        )


async def _started(client: AsyncClient, who: dict[str, Any]) -> tuple[str, dict[str, list[str]]]:
    started = await client.post("/v1/social/connections/tiktok/start", headers=auth_header(who))
    assert started.status_code == 200, started.text
    query = parse_qs(urlsplit(started.json()["authorize_url"]).query)
    return query["state"][0], query


async def _ticket(client: AsyncClient, state: str) -> str:
    landed = await client.get(f"/v1/social/oauth/tiktok/callback?state={state}&code=c0de")
    query = parse_qs(urlsplit(landed.headers["location"]).query)
    assert query["social"] == ["finish"] and "c0de" not in landed.headers["location"]
    return query["ticket"][0]


async def _connect(client: AsyncClient, who: dict[str, Any]) -> dict[str, Any]:
    state, _ = await _started(client, who)
    done = await client.post(
        "/v1/social/tiktok/finish",
        json={"ticket": await _ticket(client, state)},
        headers=auth_header(who),
    )
    assert done.status_code == 200, done.text
    assert done.json()["outcome"] == "connected", done.text
    account: dict[str, Any] = done.json()["account"]
    return account


async def _connection(account: dict[str, Any]) -> SocialConnection | None:
    async with system_session("test: tiktok connection") as db:
        return await db.get(SocialConnection, uuid.UUID(account["id"]))


async def _items(who: dict[str, Any]) -> list[PortfolioItem]:
    async with system_session("test: tiktok items") as db:
        rows = await db.scalars(
            sa.select(PortfolioItem)
            .where(PortfolioItem.tenant_id == _tenant(who))
            .order_by(PortfolioItem.content_id)
        )
        return list(rows.all())


async def _set(model: Any, row_id: Any, **values: Any) -> None:
    async with system_session("test: change a row") as db:
        await db.execute(sa.update(model).where(model.id == row_id).values(**values))


async def _pick(
    client: AsyncClient, who: dict[str, Any], account: dict[str, Any], *ids: str
) -> dict[str, Any]:
    picked = await client.post(
        f"/v1/social/tiktok/{account['id']}/import",
        json={"video_ids": list(ids)},
        headers=auth_header(who),
    )
    assert picked.status_code == 200, picked.text
    body: dict[str, Any] = picked.json()
    return body


V1, V2, V3 = "7310000000000000001", "7310000000000000002", "7310000000000000003"


# --------------------------------------------------- settings and apps ---


def test_the_two_apps_have_their_own_keys_and_sandbox_is_the_default() -> None:
    base = Settings(_env_file=None)  # type: ignore[call-arg]
    assert base.tiktok_mode == "sandbox" and not tiktok.is_configured(base)

    def problems(**values: Any) -> str:
        return " | ".join(base.model_copy(update=values)._market_problems())

    assert "TIKTOK_SANDBOX_CLIENT_KEY and" in problems(tiktok_sandbox_client_key="a")
    assert "TIKTOK_MODE=production needs" in problems(tiktok_mode="production")
    same = {"tiktok_client_key": "k", "tiktok_sandbox_client_key": "k"}
    assert "are the same key" in problems(**same)
    # Production keys alone open nothing while the mode is Sandbox.
    keys = {"tiktok_client_key": "k", "tiktok_client_secret": SecretStr("s")}
    assert not tiktok.is_configured(base.model_copy(update=keys))
    assert tiktok.is_configured(base.model_copy(update={**keys, "tiktok_mode": "production"}))


@pytest.mark.usefixtures("market_flags")
async def test_sandbox_serves_test_workspaces_only(client: AsyncClient, tt: FakeTikTok) -> None:
    tester, normal = await _creator(client, "Tester"), await _creator(client, "Normal")
    await _test_workspace(tester)
    refused = await client.post("/v1/social/connections/tiktok/start", headers=auth_header(normal))
    assert refused.status_code == 503
    assert refused.json()["details"]["reason"] == "TIKTOK_APP_APPROVAL_REQUIRED"
    seen = (await client.get("/v1/social/tiktok", headers=auth_header(normal))).json()
    assert (seen["available"], seen["sandbox"], seen["accounts"]) == (False, False, [])
    mine = (await client.get("/v1/social/tiktok", headers=auth_header(tester))).json()
    assert (mine["available"], mine["sandbox"]) == (True, True)
    assert mine["scopes"] == ALL.split(",")

    _, query = await _started(client, tester)
    assert query["client_key"] == [SANDBOX] and query["scope"] == [ALL]
    assert query["redirect_uri"][0].endswith("/v1/social/oauth/tiktok/callback")
    assert query["disable_auto_auth"] == ["1"]
    # The platform list says the same per workspace.
    for who, open_ in ((tester, True), (normal, False)):
        listed = await client.get("/v1/social/platforms", headers=auth_header(who))
        entry = next(p for p in listed.json()["items"] if p["code"] == "tiktok")
        assert entry["available"] is open_


@pytest.mark.usefixtures("market_flags", "production")
async def test_production_mode_serves_everyone_and_testers_keep_the_sandbox(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    tester, normal = await _creator(client, "Tester"), await _creator(client, "Normal")
    await _test_workspace(tester)
    assert (await _started(client, normal))[1]["client_key"] == [PRODUCTION]
    assert (await _started(client, tester))[1]["client_key"] == [SANDBOX]


@pytest.mark.usefixtures("market_flags", "production")
async def test_a_test_workspace_never_falls_back_to_the_production_app(
    client: AsyncClient, tt: FakeTikTok, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    tester, normal = await _creator(client, "Tester"), await _creator(client, "Normal")
    await _test_workspace(tester)
    for target in {id(settings): settings, id(get_settings()): get_settings()}.values():
        monkeypatch.setattr(target, "tiktok_sandbox_client_key", None)
        monkeypatch.setattr(target, "tiktok_sandbox_client_secret", None)
    seen = (await client.get("/v1/social/tiktok", headers=auth_header(tester))).json()
    assert (seen["available"], seen["reason"]) == (False, "TIKTOK_APP_APPROVAL_REQUIRED")
    refused = await client.post("/v1/social/connections/tiktok/start", headers=auth_header(tester))
    assert refused.status_code == 503, refused.text
    assert (await _started(client, normal))[1]["client_key"] == [PRODUCTION]
    async with system_session("test: which app serves whom") as db:
        apps = await tiktok.serving(db, get_settings(), {_tenant(tester), _tenant(normal)})
    assert apps == {_tenant(normal): "PRODUCTION"}


@pytest.mark.usefixtures("market_flags")
async def test_the_flag_can_be_on_for_one_workspace(client: AsyncClient, tt: FakeTikTok) -> None:
    one, other = await _creator(client, "One"), await _creator(client, "Other")
    await _test_workspace(one, other)
    await set_flags([FLAG], enabled=False)
    async with system_session("test: the flag for one workspace") as db:
        db.add(FeatureFlag(key=FLAG, enabled=True, tenant_id=_tenant(one), rollout_percentage=0))
    assert (await client.get("/v1/social/tiktok", headers=auth_header(one))).json()["available"]
    off = (await client.get("/v1/social/tiktok", headers=auth_header(other))).json()
    assert (off["available"], off["reason"]) == (False, "FLAG_OFF")


# ---------------------------------------------------------- connecting ---


@pytest.mark.usefixtures("market_flags")
async def test_only_the_person_who_started_can_finish(
    client: AsyncClient, tt: FakeTikTok, caplog: pytest.LogCaptureFixture
) -> None:
    mine, thief = await _creator(client, "Mine"), await _creator(client, "Thief")
    await _test_workspace(mine, thief)
    state, _ = await _started(client, thief)
    ticket = await _ticket(client, state)
    # The victim's browser brings the thief's ticket to the victim's session.
    stolen = await client.post(
        "/v1/social/tiktok/finish", json={"ticket": ticket}, headers=auth_header(mine)
    )
    assert stolen.json() == {"outcome": "expired", "account": None}
    # And it is used up for the thief too.
    again = await client.post(
        "/v1/social/tiktok/finish", json={"ticket": ticket}, headers=auth_header(thief)
    )
    assert again.json()["outcome"] == "expired"
    replay = await client.get(f"/v1/social/oauth/tiktok/callback?state={state}&code=x")
    assert replay.headers["location"].endswith("social=expired")
    assert tt.calls == []  # TikTok was never asked

    account = await _connect(client, mine)
    assert account["status"] == "LIVE" and account["sandbox"] is True
    assert account["missing_scopes"] == [] and account["last_synced_at"]
    assert account["profile"] == account["profile"] | {
        "display_name": "Scary Tester",
        "username": "scary.tester",
        "avatar_url": "https://p16.tiktokcdn.test/me.jpg",
        "bio": "Test bio",
        "is_verified": False,
        "followers": 1200,
        "following": 34,
        "likes_total": 5600,
        "video_count": 0,
        "profile_url": "https://www.tiktok.com/@scary.tester",
    }
    row = await _connection(account)
    assert row is not None and row.environment == "SANDBOX"
    assert "act." not in str(row.token_enc) and row.expires_at is not None
    assert row.expires_at.replace(tzinfo=None) < utc_now().replace(tzinfo=None) + timedelta(hours=3)
    everything = (await client.get("/v1/social/tiktok", headers=auth_header(mine))).text
    everything += (await client.get("/v1/social/connections", headers=auth_header(mine))).text
    for secret in ("act.", "rft.", "sandbox-secret"):
        assert secret not in everything and secret not in caplog.text


async def test_a_state_and_a_ticket_work_once(tt: FakeTikTok) -> None:
    tenant, user = uuid.uuid4(), uuid.uuid4()
    state = await oauth.new_state(tenant, user, "tiktok", "SANDBOX")
    found = await oauth.consume_state(state)
    assert found is not None and (found.tenant_id, found.environment) == (tenant, "SANDBOX")
    assert await oauth.consume_state(state) is None
    ticket = await oauth.park_code(found, "c0de", get_settings())
    taken = await oauth.take_ticket(ticket, tenant_id=tenant, user_id=user, settings=get_settings())
    assert taken is not None and taken[1] == "c0de"
    assert (
        await oauth.take_ticket(ticket, tenant_id=tenant, user_id=user, settings=get_settings())
        is None
    )


@pytest.mark.usefixtures("market_flags")
async def test_an_account_serves_one_workspace(client: AsyncClient, tt: FakeTikTok) -> None:
    first, second = await _creator(client, "First"), await _creator(client, "Second")
    await _test_workspace(first, second)
    account = await _connect(client, first)
    state, _ = await _started(client, second)
    claimed = await client.post(
        "/v1/social/tiktok/finish",
        json={"ticket": await _ticket(client, state)},
        headers=auth_header(second),
    )
    assert claimed.json()["outcome"] == "claimed"
    assert tt.revoked == []  # revoking would cut off the first workspace
    assert (await client.get("/v1/social/tiktok", headers=auth_header(second))).json()[
        "accounts"
    ] == []
    # Connecting again from the same workspace renews the same connection.
    assert (await _connect(client, first))["id"] == account["id"]


@pytest.mark.usefixtures("market_flags")
async def test_a_permission_left_out_is_not_an_ended_token(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    tt.scopes = "user.info.basic"
    creator = await _creator(client)
    await _test_workspace(creator)
    account = await _connect(client, creator)
    assert account["missing_scopes"] == ["user.info.profile", "user.info.stats", "video.list"]
    profile = account["profile"]
    assert profile["display_name"] == "Scary Tester"
    # Not allowed is unknown: not 0, not "no".
    for key in ("username", "bio", "is_verified", "followers", "likes_total", "profile_url"):
        assert profile[key] is None, key
    videos = await client.get(
        f"/v1/social/tiktok/{account['id']}/videos", headers=auth_header(creator)
    )
    assert videos.status_code == 503
    assert videos.json()["details"]["reason"] == "SOCIAL_SCOPE_MISSING"
    again = await client.post(
        f"/v1/social/tiktok/{account['id']}/refresh", headers=auth_header(creator)
    )
    assert again.status_code == 200 and again.json()["status"] == "LIVE"


# -------------------------------------------------------------- tokens ---


@pytest.mark.usefixtures("market_flags")
async def test_tokens_rotate_survive_outages_and_end_only_when_tiktok_says_so(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    creator = await _creator(client)
    await _test_workspace(creator)
    tt.add(V1)
    account = await _connect(client, creator)
    row_id = uuid.UUID(account["id"])
    before = await _connection(account)
    assert before is not None
    videos = f"/v1/social/tiktok/{account['id']}/videos"

    # Ending: renewed before use, and the new refresh token is the one kept.
    await _set(SocialConnection, row_id, expires_at=utc_now() + timedelta(minutes=1))
    assert (await client.get(videos, headers=auth_header(creator))).status_code == 200
    renewed = await _connection(account)
    assert renewed is not None and renewed.refresh_token_enc != before.refresh_token_enc
    assert set(tt.keys) == {SANDBOX}
    assert len(tt.refresh) == 1  # TikTok holds one valid refresh token: ours

    # Refused in the middle of its life: renewed once, the call goes on.
    tt.live.clear()
    assert (await client.get(videos, headers=auth_header(creator))).status_code == 200

    # TikTok's token service is down: nothing ends, the next run tries again.
    await _set(SocialConnection, row_id, expires_at=utc_now() + timedelta(minutes=1))
    tt.broken["/oauth/token/"] = (503, {"error": "internal_error"})
    async with system_session("test: refresh in an outage") as db:
        counts = await connections_module.ConnectionService(db, get_settings()).refresh_due()
    assert counts["retry"] >= 1
    waiting = await _connection(account)
    assert waiting is not None
    assert (waiting.status, waiting.last_error) == ("LIVE", "INTERNAL_ERROR")
    down = await client.get(videos, headers=auth_header(creator))
    assert down.status_code == 503 and down.json()["details"]["reason"] == "NETWORK"
    tt.broken.clear()
    assert (await client.get(videos, headers=auth_header(creator))).status_code == 200

    # The creator took ecomsbd off at TikTok: both tokens are refused.
    tt.live.clear()
    tt.refresh.clear()
    ended = await client.get(videos, headers=auth_header(creator))
    assert ended.json()["details"]["reason"] == "SOCIAL_TOKEN_EXPIRED"
    gone = await _connection(account)
    assert gone is not None and (gone.status, gone.last_error) == ("EXPIRED", "INVALID_GRANT")
    # Connecting again brings the same account back.
    assert (await _connect(client, creator))["id"] == account["id"]


async def _refresh_due() -> dict[str, int]:
    async with system_session("test: the hourly refresh") as db:
        return await connections_module.ConnectionService(db, get_settings()).refresh_due()


@pytest.mark.usefixtures("market_flags")
async def test_the_hourly_refresh_leaves_a_closed_workspace_alone(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    creator = await _creator(client)
    await _test_workspace(creator)
    account = await _connect(client, creator)
    row_id = uuid.UUID(account["id"])
    await _set(SocialConnection, row_id, expires_at=utc_now() - timedelta(days=30))
    before = await _connection(account)
    assert before is not None

    async def untouched() -> None:
        assert (await _refresh_due())["skipped"] >= 1
        row = await _connection(account)
        assert row is not None and row.last_error is None
        assert (row.status, row.refresh_token_enc) == ("LIVE", before.refresh_token_enc)

    # The flag is off; then the workspace belongs to the other app.
    await set_flags([FLAG], enabled=False)
    await untouched()
    await set_flags([FLAG])
    await _set(Tenant, _tenant(creator), is_test=False)
    await untouched()

    # Open again after a month: renewed, nobody has to connect again.
    await _set(Tenant, _tenant(creator), is_test=True)
    assert (await _refresh_due())["refreshed"] >= 1
    renewed = await _connection(account)
    assert renewed is not None and renewed.status == "LIVE"
    assert renewed.refresh_token_enc != before.refresh_token_enc


@pytest.mark.usefixtures("market_flags")
@pytest.mark.parametrize(
    ("status", "body"),
    [
        (503, {"error": "internal_error"}),
        (429, {"error": "rate_limit_exceeded"}),
        (401, {"error": "invalid_client"}),
        (502, None),
    ],
)
async def test_an_outage_of_any_length_keeps_the_connection(
    client: AsyncClient, tt: FakeTikTok, status: int, body: Any
) -> None:
    creator = await _creator(client)
    await _test_workspace(creator)
    account = await _connect(client, creator)
    row_id = uuid.UUID(account["id"])
    await _set(SocialConnection, row_id, expires_at=utc_now() - timedelta(days=9))
    tt.broken["/oauth/token/"] = (status, body)
    assert (await _refresh_due())["retry"] >= 1
    kept = await _connection(account)
    assert kept is not None and kept.status == "LIVE" and kept.last_error is not None
    tt.broken.clear()
    assert (await _refresh_due())["refreshed"] >= 1
    # Only the end of the refresh token's own life needs the creator.
    past = utc_now() - timedelta(minutes=1)
    await _set(SocialConnection, row_id, expires_at=past, refresh_expires_at=past)
    assert (await _refresh_due())["expired"] >= 1
    over = await _connection(account)
    assert over is not None and (over.status, over.last_error) == ("EXPIRED", "REFRESH_EXPIRED")


@pytest.mark.usefixtures("market_flags")
async def test_a_new_token_refused_for_a_moment_does_not_end_the_connection(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    from app.creator_profiles.jobs import portfolio_sync

    creator = await _creator(client)
    await _test_workspace(creator)
    account = await _connect(client, creator)
    row_id = uuid.UUID(account["profile"]["channel_row_id"])
    await _set(SocialChannel, row_id, stats_read_at=utc_now() - timedelta(days=3650))
    refused = {"data": {}, "error": {"code": "access_token_invalid", "message": "x"}}
    tt.broken["/user/info/"] = (401, refused)
    assert (await portfolio_sync())["failed"] >= 1
    kept = await _connection(account)
    assert kept is not None and kept.status == "LIVE"


# -------------------------------------------------------------- videos ---


def _at(value: str) -> datetime:
    when = datetime.fromisoformat(value)
    return when if when.tzinfo is not None else when.replace(tzinfo=UTC)


@pytest.mark.usefixtures("market_flags")
async def test_browse_choose_feature_and_remove_videos(client: AsyncClient, tt: FakeTikTok) -> None:
    creator = await _creator(client)
    headers = auth_header(creator)
    await _test_workspace(creator)
    ids = [f"73100000000000001{n:02d}" for n in range(23)]
    for video_id in ids:
        tt.add(video_id)
    tt.add(V3, account="someone-else")
    account = await _connect(client, creator)
    base = f"/v1/social/tiktok/{account['id']}/videos"
    first = (await client.get(base, headers=headers)).json()
    assert len(first["items"]) == 20 and first["cursor"]
    second = (await client.get(f"{base}?cursor={first['cursor']}", headers=headers)).json()
    assert len(second["items"]) == 3 and second["cursor"] is None
    seen = [v["video_id"] for v in first["items"] + second["items"]]
    assert sorted(seen) == ids
    video = first["items"][0]
    assert video["url"] == f"https://www.tiktok.com/@scary.tester/video/{video['video_id']}"
    assert (video["views"], video["shares"], video["duration_seconds"]) == (100, 1, 21)
    assert video["item_id"] is None and video["cover_url"].startswith("https://p16.")
    # Looking stores nothing.
    assert await _items(creator) == []

    # Someone else's video is not on this account: TikTok does not answer for it.
    picked = await _pick(client, creator, account, ids[0], ids[1], V3)
    assert len(picked["added"]) == 2 and picked["missing"] == [V3]
    assert len((await _pick(client, creator, account, ids[0]))["added"]) == 1  # twice is once
    shown = (await client.get("/v1/portfolio", headers=headers)).json()["items"]
    assert sorted(i["content_id"] for i in shown) == ids[:2]
    item = next(i for i in shown if i["content_id"] == ids[0])
    assert (item["source"], item["source_level"], item["views"], item["shares"]) == (
        "PICK",
        "T2",
        100,
        1,
    )
    featured = await client.patch(
        f"/v1/portfolio/{item['id']}", json={"featured": True}, headers=headers
    )
    assert featured.json()["featured"] is True

    # A pasted link: the phone's short form, and a video of another account.
    link = await client.post(
        "/v1/portfolio",
        json={"platform": "tiktok", "url": f"https://www.tiktok.com/@scary.tester/video/{ids[2]}"},
        headers=headers,
    )
    assert link.status_code == 201, link.text
    foreign = await client.post(
        "/v1/portfolio",
        json={"platform": "tiktok", "url": f"https://www.tiktok.com/@other/video/{V3}"},
        headers=headers,
    )
    assert foreign.status_code == 422 and foreign.json()["details"]["reason"] == "not_found"
    assert "TikTok account you connected" in foreign.json()["message_en"]
    # A photo post is shared as /photo/: the same item, and still only the creator's own.
    for name, post, status in (("scary.tester", ids[2], 201), ("other", V3, 422)):
        photo = await client.post(
            "/v1/portfolio",
            json={"platform": "tiktok", "url": f"https://www.tiktok.com/@{name}/photo/{post}"},
            headers=headers,
        )
        assert photo.status_code == status, photo.text
    assert len(await _items(creator)) == 3

    # The nightly sync reads the chosen videos and collects no others.
    tt.videos[tt.account][ids[0]]["view_count"] = 250

    # The account and its videos each have their own time. Reading a video says nothing
    # about the followers, so it does not move the account's.
    async with system_session("test: the account was read yesterday") as db:
        yesterday = utc_now() - timedelta(days=1)
        await db.execute(
            sa.update(SocialChannel)
            .where(SocialChannel.tenant_id == _tenant(creator))
            .values(stats_read_at=yesterday)
        )
        await db.execute(
            sa.update(PortfolioItem)
            .where(PortfolioItem.tenant_id == _tenant(creator))
            .values(next_read_at=utc_now() - timedelta(minutes=1))
        )
    assert (await tiktok_track())["read"] >= 3
    (one,) = (await client.get("/v1/social/tiktok", headers=headers)).json()["accounts"]
    assert one["videos"]["count"] == 3
    assert _at(one["profile"]["read_at"]) == yesterday < _at(one["videos"]["read_at"])
    listed = (await client.get("/v1/social/accounts", headers=headers)).json()["platforms"]
    (same,) = next(p for p in listed if p["code"] == "tiktok")["accounts"]
    assert (same["id"], same["read_at"]) == (
        one["profile"]["channel_row_id"],
        one["profile"]["read_at"],
    )
    async with system_session("test: the tiktok channel") as db:
        channel = await db.scalar(
            sa.select(SocialChannel.id).where(SocialChannel.tenant_id == _tenant(creator))
        )
    assert channel is not None and await sync_channel(channel) == 3
    rows = {r.content_id: r for r in await _items(creator)}
    assert set(rows) == set(ids[:3]) and rows[ids[0]].views == 250

    gone = await client.delete(f"/v1/portfolio/{item['id']}", headers=headers)
    assert gone.status_code == 204
    assert {r.content_id for r in await _items(creator)} == set(ids[1:3])
    stranger = await _creator(client, "Stranger")
    other = rows[ids[1]].id
    for method, path in (
        ("DELETE", f"/v1/portfolio/{other}"),
        ("GET", f"/v1/portfolio/{other}/performance"),
        ("GET", base),
        ("POST", f"/v1/social/tiktok/{account['id']}/refresh"),
    ):
        answer = await client.request(method, path, headers=auth_header(stranger))
        assert answer.status_code == 404, path


@pytest.mark.usefixtures("market_flags", "production")
async def test_sandbox_numbers_are_never_published_and_none_go_to_an_ai(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    from app.api.v1.hire_ai import _me
    from app.creator_profiles.public import channel_projection
    from app.creators.models import CreatorProfile
    from app.hire_campaigns.eligibility import facts_for

    tester, normal = await ready_creator(client, "Tester"), await ready_creator(client, "Normal")
    await _test_workspace(tester)
    shown: dict[str, tuple[Any, Any, Any]] = {}
    for name, who in (("tester", tester), ("normal", normal)):
        tt.account = f"open-{uuid.uuid4().hex[:10]}"
        tt.add(V1)
        await _pick(client, who, await _connect(client, who), V1)
        async with system_session("test: what others see") as db:
            profile = await db.scalar(
                sa.select(CreatorProfile).where(CreatorProfile.tenant_id == _tenant(who))
            )
            assert profile is not None
            public = await channel_projection(db, profile)
            shown[name] = (
                [c["source"] for c in public["channel_stats"] if c["platform"] == "tiktok"],
                [v["views"] for v in public["videos"]],
                (await facts_for(db, _tenant(who))).followers.get("tiktok"),
            )
            me, videos = await _me(db, _tenant(who))
            assert "tiktok" not in {x["platform"] for x in [*me["channels"], *videos]}
    assert shown == {"tester": ([], [], None), "normal": (["L2"], [100], 1200)}


@pytest.mark.usefixtures("market_flags")
async def test_two_accounts_are_read_with_their_own_tokens(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    creator = await _creator(client)
    await _test_workspace(creator)
    one = tt.account
    tt.add(V1, title="One")
    await _connect(client, creator)
    tt.account, tt.username = f"{one}-b", "second.tester"
    tt.add(V2, title="Two")
    second = await _connect(client, creator)
    link = await client.post(
        "/v1/portfolio",
        json={"platform": "tiktok", "url": f"https://www.tiktok.com/@scary.tester/video/{V1}"},
        headers=auth_header(creator),
    )
    assert link.status_code == 201 and link.json()["title"] == "One"
    await _pick(client, creator, second, V2)
    async with system_session("test: both accounts") as db:
        adapter = await tiktok.open_accounts(db, get_settings(), _tenant(creator))
    refs = [
        ContentRef("tiktok", V1, "video", "u", one),
        ContentRef("tiktok", V2, "video", "u", f"{one}-b"),
        ContentRef("tiktok", V3, "video", "u", "an-account-that-left"),
    ]
    readings = {r.ref.content_id: r for r in await adapter.read_stats(refs)}
    # The third is left out, not reported as removed.
    assert set(readings) == {V1, V2} and all(r.available for r in readings.values())


@pytest.mark.usefixtures("market_flags")
async def test_disconnect_revokes_and_deletes(client: AsyncClient, tt: FakeTikTok) -> None:
    creator = await _creator(client)
    headers = auth_header(creator)
    await _test_workspace(creator)
    tt.add(V1)
    account = await _connect(client, creator)
    await _pick(client, creator, account, V1)
    (item,) = await _items(creator)
    left = await client.delete(f"/v1/social/connections/{account['id']}", headers=headers)
    assert left.status_code == 204
    assert len(tt.revoked) == 1 and tt.revoked[0].startswith("act.")
    assert await _connection(account) is None and await _items(creator) == []
    async with system_session("test: nothing left") as db:
        for model, where in (
            (SocialChannel, SocialChannel.tenant_id == _tenant(creator)),
            (VideoReading, VideoReading.item_id == item.id),
        ):
            assert await db.scalar(sa.select(sa.func.count()).select_from(model).where(where)) == 0

    # TikTok not answering does not keep the creator connected.
    account = await _connect(client, creator)
    tt.broken["/oauth/revoke/"] = (500, {})
    left = await client.delete(f"/v1/social/connections/{account['id']}", headers=headers)
    assert left.status_code == 204 and await _connection(account) is None


@pytest.mark.usefixtures("market_flags")
async def test_refresh_by_hand_is_limited(client: AsyncClient, tt: FakeTikTok) -> None:
    creator = await _creator(client)
    await _test_workspace(creator)
    tt.add(V1)
    account = await _connect(client, creator)
    await _pick(client, creator, account, V1)
    tt.videos[tt.account][V1]["view_count"] = 180
    path = f"/v1/social/tiktok/{account['id']}/refresh"
    done = await client.post(path, headers=auth_header(creator))
    assert done.status_code == 200 and done.json()["videos_read"] == 1
    assert (await _items(creator))[0].views == 180
    soon = await client.post(path, headers=auth_header(creator))
    assert soon.status_code == 429 and soon.json()["code"] == "RATE_LIMITED"


# ------------------------------------------------------- links and answers ---


def _redirects(targets: dict[str, str | None]) -> tuple[httpx.AsyncClient, list[str]]:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        target = targets.get(str(request.url))
        if target is None:
            return httpx.Response(200, text="page")
        return httpx.Response(301, headers={"location": target})

    return httpx.AsyncClient(transport=httpx.MockTransport(answer)), asked


async def test_short_links_are_followed_on_tiktoks_hosts_only() -> None:
    full = f"https://www.tiktok.com/@a.b/video/{V1}?_r=1"
    http, asked = _redirects(
        {
            "https://vm.tiktok.com/ZMabc/": full,
            "https://vt.tiktok.com/photo/": f"https://www.tiktok.com/@a.b/photo/{V1}?_r=1",
            "https://vt.tiktok.com/evil/": "https://evil.example/x",
            "https://vt.tiktok.com/plain/": "http://www.tiktok.com/@a.b/video/1",
            "https://www.tiktok.com/t/loop/": "https://www.tiktok.com/t/loop/",
        }
    )
    assert await expand_tiktok_url("vm.tiktok.com/ZMabc/", http) == full
    assert await expand_tiktok_url(full, http) == full and len(asked) == 1
    photo = await expand_tiktok_url("https://vt.tiktok.com/photo/", http)
    assert parse_tiktok_url(photo) == ("photo", V1)
    for bad in ("https://vt.tiktok.com/evil/", "https://vt.tiktok.com/plain/"):
        with pytest.raises(UnsupportedUrlError):
            await expand_tiktok_url(bad, http)
    with pytest.raises(UnsupportedUrlError):
        await expand_tiktok_url("https://www.tiktok.com/t/loop/", http)
    with pytest.raises(ContentNotFoundError):
        await expand_tiktok_url("https://vm.tiktok.com/dead/", http)
    before = len(asked)
    for other in ("https://vm.tiktok.com.evil.example/ZMabc/", "http://169.254.169.254/t/x"):
        assert await expand_tiktok_url(other, http) == other
    assert len(asked) == before


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (429, {"error": {"code": "rate_limit_exceeded"}}, "RATE_LIMITED"),
        (500, {"error": {"code": "internal_error"}}, "HTTP_500"),
        (200, {"error": {"code": "ok"}}, "HTTP_BAD"),
        (200, ["what"], "HTTP_BAD"),
    ],
)
async def test_an_answer_we_cannot_use_is_never_no_such_video(
    status: int, body: Any, reason: str
) -> None:
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(status, json=body))
    )
    adapter = TikTokAdapter(Connection("tiktok", "o", "act.x"), http=http, pace=False)
    with pytest.raises(PlatformUnavailableError) as exc:
        await adapter.read_stats([ContentRef("tiktok", V1, "video", "u")])
    assert exc.value.reason == reason


# ----------------------------------------------------------- following ---


def test_how_often_a_video_is_read() -> None:
    settings, now = Settings(_env_file=None), utc_now()  # type: ignore[call-arg]

    def minutes(age: timedelta, paid: bool = False) -> int | None:
        wait = tracking.interval(now - age, now, settings, paid=paid)
        return None if wait is None else int(wait.total_seconds() // 60)

    assert minutes(timedelta(hours=2)) == 10
    assert minutes(timedelta(days=2)) == 45
    assert minutes(timedelta(days=8)) == 240
    assert minutes(timedelta(days=30)) is None
    assert minutes(timedelta(days=30), paid=True) == 240  # until its recheck


def test_what_we_work_out_is_missing_when_a_number_is() -> None:
    now = utc_now()
    row = PortfolioItem(
        views=1000, likes=80, comments=15, shares=5, stats_read_at=now, published_at=None
    )
    points = [
        Point(now - timedelta(days=8), 100),
        Point(now - timedelta(hours=25), 700),
        Point(now - timedelta(minutes=10), 990),
        Point(now, 1000),
    ]
    out = tracking.derived(row, points)
    assert out["engagement_bps"] == 1000
    assert (out["views_since_previous"], out["previous_read_at"]) == (10, points[2].read_at)
    assert (out["views_24h"], out["views_7d"]) == (300, 900)
    # No reading that old: not a guess.
    fresh = tracking.derived(row, points[2:])
    assert (fresh["views_24h"], fresh["views_7d"]) == (None, None)
    row.published_at = now - timedelta(hours=5)
    assert tracking.derived(row, points[2:])["views_24h"] == 1000
    row.shares = None
    assert tracking.derived(row, points)["engagement_bps"] is None
    row.views = 0
    assert tracking.engagement_bps(0, 0, 0, 0) is None


@pytest.mark.usefixtures("market_flags")
async def test_following_keeps_the_last_good_numbers(client: AsyncClient, tt: FakeTikTok) -> None:
    creator = await _creator(client)
    await _test_workspace(creator)
    tt.add(V1)
    tt.add(V2)
    account = await _connect(client, creator)
    await _pick(client, creator, account, V1, V2)
    first, second = await _items(creator)
    assert first.next_read_at is not None and first.source_level == "T2"

    async def due() -> dict[str, Any]:
        past = utc_now() - timedelta(minutes=1)
        for item in (first, second):
            await _set(PortfolioItem, item.id, next_read_at=past)
        before = len(tt.calls)
        counts = await tiktok_track()
        assert len(tt.calls) - before <= 1  # both videos in one call
        return counts

    # A new number, and one TikTok left out: the old value stays, never 0.
    tt.videos[tt.account][V1].update(view_count=300, like_count=None)
    assert (await due())["read"] == 2
    one, two = await _items(creator)
    assert (one.views, one.likes, two.views) == (300, 10, 100)
    async with system_session("test: readings") as db:
        rows = (
            await db.scalars(
                sa.select(VideoReading)
                .where(VideoReading.tenant_id == _tenant(creator))
                .order_by(VideoReading.read_at)
            )
        ).all()
    of_first = [(r.views, r.likes) for r in rows if r.item_id == first.id]
    assert of_first == [(100, 10), (300, None)]
    assert len([r for r in rows if r.item_id == second.id]) == 1  # nothing changed: not again

    # An outage: every number and its time stay, and the wait grows.
    good = one.stats_read_at
    waits = []
    for _ in range(3):
        tt.broken["/video/query/"] = (500, {})
        assert (await due())["failed"] == 1
        one = (await _items(creator))[0]
        assert one.next_read_at is not None
        waits.append(one.next_read_at.replace(tzinfo=None) - utc_now().replace(tzinfo=None))
    assert (one.views, one.stats_read_at, one.available) == (300, good, True)
    assert (one.read_failures, one.read_error) == (3, "HTTP_500")
    assert waits[0] < waits[1] < waits[2] <= timedelta(hours=6)

    # The rate limit is the app's: the run stops.
    tt.broken["/video/query/"] = (429, {"error": {"code": "rate_limit_exceeded"}})
    assert (await due())["stopped"] == "RATE_LIMITED"

    # Private or deleted: unavailable, with the last numbers. Back again: read again.
    tt.broken.clear()
    hidden = tt.videos[tt.account].pop(V1)
    await due()
    one = (await _items(creator))[0]
    assert (one.available, one.views, one.read_error) == (False, 300, "NOT_RETURNED")
    seen = await client.get(f"/v1/portfolio/{one.id}/performance", headers=auth_header(creator))
    assert seen.json()["health"]["status"] == "UNAVAILABLE"
    assert seen.json()["tiktok"]["views"] == 300
    tt.videos[tt.account][V1] = hidden | {"view_count": 320, "like_count": 12}
    await due()
    one = (await _items(creator))[0]
    assert (one.available, one.views, one.read_failures, one.read_error) == (True, 320, 0, None)
    body = (
        await client.get(f"/v1/portfolio/{one.id}/performance", headers=auth_header(creator))
    ).json()
    assert body["health"]["status"] == "FRESH" and body["health"]["every_minutes"] == 10
    assert [p["views"] for p in body["series"]] == [100, 300, 320]
    assert body["derived"]["views_since_previous"] == 20
    assert body["tiktok"]["sandbox"] is True

    # Old numbers say so; after the window nothing is due any more.
    await _set(PortfolioItem, one.id, stats_read_at=utc_now() - timedelta(hours=2))
    stale = await client.get(f"/v1/portfolio/{one.id}/performance", headers=auth_header(creator))
    assert stale.json()["health"]["status"] == "STALE"
    for video in tt.videos[tt.account].values():
        video["create_time"] = int((utc_now() - timedelta(days=40)).timestamp())
    await due()
    assert [i.next_read_at for i in await _items(creator)] == [None, None]


@pytest.mark.usefixtures("market_flags")
async def test_a_token_we_cannot_read_stops_only_its_own_account(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    creator = await _creator(client)
    await _test_workspace(creator)
    tt.add(V1)
    broken = await _connect(client, creator)
    await _pick(client, creator, broken, V1)
    (lost,) = await _items(creator)
    tt.account = "second-open-id"
    tt.add(V2)
    good = await _connect(client, creator)
    await _pick(client, creator, good, V2)
    fine = next(i for i in await _items(creator) if i.id != lost.id)

    # Written with another key. It is the oldest of both, so every job meets it first.
    other = get_settings().model_copy(update={"social_token_enc_key": SecretStr("k" * 40)})
    sealed = TokenCipher(other).encrypt("act.lost", context="any")
    now = utc_now()
    await _set(
        SocialConnection,
        uuid.UUID(broken["id"]),
        token_enc=sealed,
        refresh_token_enc=sealed,
        expires_at=now + timedelta(minutes=30),
    )
    await _set(SocialConnection, uuid.UUID(good["id"]), expires_at=now + timedelta(minutes=40))
    await _set(PortfolioItem, lost.id, next_read_at=now - timedelta(minutes=9))
    await _set(PortfolioItem, fine.id, next_read_at=now - timedelta(minutes=1))

    counts = await tiktok_track()
    assert (counts["read"], counts["failed"]) == (1, 1)
    items = {i.id: i for i in await _items(creator)}
    assert (items[lost.id].read_error, items[lost.id].views) == ("TOKEN_UNREADABLE", lost.views)

    async with system_session("test: refresh past a broken token") as db:
        await connections_module.ConnectionService(db, get_settings()).refresh_due()
    kept, renewed = await _connection(broken), await _connection(good)
    assert kept is not None and (kept.status, kept.last_error) == ("LIVE", "TOKEN_UNREADABLE")
    assert renewed is not None and renewed.last_refreshed_at is not None

    # The creator can still leave.
    left = await client.delete(
        f"/v1/social/connections/{broken['id']}", headers=auth_header(creator)
    )
    assert left.status_code == 204 and await _connection(broken) is None


async def test_ten_minutes_are_not_fifteen(client: AsyncClient, tt: FakeTikTok) -> None:
    """Runs start every five minutes and store a reading seconds later: the second run after
    it must take the video, not the third."""
    creator = await _creator(client)
    await _test_workspace(creator)
    tt.add(V1)
    account = await _connect(client, creator)
    await _pick(client, creator, account, V1)
    (item,) = await _items(creator)
    assert item.next_read_at is not None
    run = item.next_read_at.replace(tzinfo=UTC) - timedelta(minutes=10, seconds=3)

    async def taken(minutes: int) -> bool:
        jobs = await tracking._due(run + timedelta(minutes=minutes), 100)
        return any(item.id in job.items for job in jobs)

    assert [await taken(m) for m in (0, 5, 10)] == [False, False, True]


async def test_one_run_per_account_at_a_time(client: AsyncClient, tt: FakeTikTok) -> None:
    from app.common.cache import RateLimiter

    creator = await _creator(client)
    await _test_workspace(creator)
    tt.add(V1)
    account = await _connect(client, creator)
    await _pick(client, creator, account, V1)
    (item,) = await _items(creator)
    await _set(PortfolioItem, item.id, next_read_at=utc_now() - timedelta(minutes=1))
    before = len(tt.calls)
    name = f"social:tiktok:track:{account['id']}"
    async with RateLimiter().lock(name, ttl_seconds=60) as mine:
        assert mine
        counts = await tiktok_track()
    assert (counts["busy"], counts["calls"], len(tt.calls)) == (1, 0, before)


@pytest.mark.usefixtures("market_flags")
async def test_old_readings_keep_one_a_day(client: AsyncClient, tt: FakeTikTok) -> None:
    creator = await _creator(client)
    await _test_workspace(creator)
    tt.add(V1)
    account = await _connect(client, creator)
    await _pick(client, creator, account, V1)
    (item,) = await _items(creator)
    noon = utc_now().replace(hour=12, minute=0, second=0, microsecond=0)
    async with system_session("test: old readings") as db:
        for days in (20, 21):
            for hour in (1, 5, 9):
                db.add(
                    VideoReading(
                        tenant_id=item.tenant_id,
                        item_id=item.id,
                        views=days * 10 + hour,
                        read_at=noon - timedelta(days=days) + timedelta(hours=hour),
                    )
                )
    async with system_session("test: thin") as db:
        assert await tracking.thin_readings(db) >= 4
        kept = (
            await db.scalars(
                sa.select(VideoReading.views)
                .where(VideoReading.item_id == item.id)
                .order_by(VideoReading.read_at)
            )
        ).all()
    assert kept == [219, 209, 100]


# --------------------------------------------------------- a paid post ---


async def _published(
    client: AsyncClient,
    shop: dict[str, Any],
    creator: dict[str, Any],
    video: str,
) -> dict[str, Any]:
    hire = await _funded(client, shop, creator, platform="tiktok")
    path, studio = f"/v1/hires/{hire['id']}", auth_header(creator)
    await client.post(f"{path}/drafts", json={"url": "https://a.test/draft"}, headers=studio)
    work = (await client.get(path, headers=studio)).json()["deliverable"]
    ok = await client.post(f"{path}/drafts/{work['id']}/approve", headers=auth_header(shop))
    assert ok.status_code == 200, ok.text
    live = await client.post(
        f"{path}/publish",
        json={"url": f"https://www.tiktok.com/@scary.tester/video/{video}", "disclosure": True},
        headers=studio,
    )
    assert live.status_code == 200, live.text
    body: dict[str, Any] = live.json()
    return body


@pytest.mark.usefixtures("market_flags", "escrow_on", "production")
async def test_a_photo_post_is_not_the_video_a_shop_paid_for(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    tt.add(V1)
    await _connect(client, creator)
    hire = await _funded(client, shop, creator, platform="tiktok")
    path, studio = f"/v1/hires/{hire['id']}", auth_header(creator)
    await client.post(f"{path}/drafts", json={"url": "https://a.test/draft"}, headers=studio)
    work = (await client.get(path, headers=studio)).json()["deliverable"]
    await client.post(f"{path}/drafts/{work['id']}/approve", headers=auth_header(shop))
    answer = await client.post(
        f"{path}/publish",
        json={"url": f"https://www.tiktok.com/@scary.tester/photo/{V1}", "disclosure": True},
        headers=studio,
    )
    assert answer.status_code == 422 and answer.json()["details"]["reason"] == "unsupported"
    after = (await client.get(path, headers=studio)).json()["deliverable"]
    assert after["published_url"] is None and after["published_at"] is None


async def _ledger_rows(hire_id: str) -> int:
    from app.market_ledger.models import MarketJournalEntry

    async with system_session("test: ledger rows") as db:
        return int(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketJournalEntry)
                .where(MarketJournalEntry.ref_id == uuid.UUID(hire_id))
            )
            or 0
        )


async def _settle(hire_id: str, days: int = 40) -> dict[str, int]:
    async with system_session("test: settle") as db:
        return await HireMoney(db, get_settings()).run_due(utc_now() + timedelta(days=days))


async def _staff_alerts(hire_id: str) -> int:
    from app.common.outbox import OutboxEvent, OutboxTopic

    async with system_session("test: staff alerts") as db:
        rows = await db.scalars(
            sa.select(OutboxEvent.payload).where(OutboxEvent.topic == str(OutboxTopic.STAFF_ALERT))
        )
        return sum((p or {}).get("id") == hire_id for p in rows.all())


@pytest.mark.usefixtures("market_flags", "escrow_on", "production")
async def test_a_price_per_view_waits_for_support_and_is_announced_at_both_steps(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    """Such a hire cannot be made while ``verified_views`` is false. One made before (or
    after an approval that was withdrawn) must not wait in silence."""
    from app.admin.alerts import alert_staff
    from app.hires.models import Hire, HireSettlement

    shop, creator = await _seller(client), await ready_creator(client)
    tt.add(V1, view_count=5000)
    await _connect(client, creator)
    hire = await _published(client, shop, creator, V1)
    await _due(utc_now() + timedelta(hours=2))
    hire_id, path = uuid.UUID(hire["id"]), f"/v1/hires/{hire['id']}"
    flat = (await _row_of(Hire, hire_id)).terms
    await _set(
        Hire, hire_id, terms={"model": "CPM", "rate_per_1000_paisa": 100, "cap_paisa": 100_000}
    )
    before = await _ledger_rows(hire["id"])
    for _ in range(2):
        await _settle(hire["id"])
    for who in (shop, creator):
        view = (await client.get(path, headers=auth_header(who))).json()
        assert view["state"] == "MEASURING"
        assert [e["event"] for e in view["timeline"]].count("MONEY_HELD") == 1
    assert (await _staff_alerts(hire["id"]), await _ledger_rows(hire["id"])) == (1, before)
    assert await alert_staff("HIRE_HELD", hire_id) != "GONE"

    # A fixed price settles as before; its recheck, priced per view by now, waits aloud too.
    await _set(Hire, hire_id, terms=flat)
    await _settle(hire["id"], days=10)  # before the recheck, on day 30
    async with system_session("test: the settlement") as db:
        record = await db.scalar(sa.select(HireSettlement).where(HireSettlement.hire_id == hire_id))
    assert record is not None and record.recheck_state is None
    await _set(
        Hire, hire_id, terms={"model": "CPM", "rate_per_1000_paisa": 100, "cap_paisa": 100_000}
    )
    paid = await _ledger_rows(hire["id"])
    for _ in range(2):
        await _settle(hire["id"], days=90)
    view = (await client.get(path, headers=auth_header(shop))).json()
    assert [e["event"] for e in view["timeline"]].count("MONEY_HELD") == 2
    assert (await _staff_alerts(hire["id"]), await _ledger_rows(hire["id"])) == (2, paid)


async def _row_of(model: Any, row_id: uuid.UUID) -> Any:
    async with system_session("test: one row") as db:
        return await db.get(model, row_id)


@pytest.mark.usefixtures("market_flags", "escrow_on")
async def test_a_sandbox_post_keeps_its_numbers_from_the_shop_and_moves_no_money(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    await _test_workspace(shop, creator)
    tt.add(V1, view_count=5000, like_count=400, comment_count=60, share_count=40)
    tt.add(V2)
    account = await _connect(client, creator)
    hire = await _published(client, shop, creator, V1)
    path = f"/v1/hires/{hire['id']}"
    assert hire["deliverable"]["live_check"] == "API"
    # Another account's video cannot be handed in.
    assert (await _row(hire["id"])).content_ref["sandbox"] is True

    # The paid post is followed at once, and is not on the profile.
    (item,) = await _items(creator)
    assert (item.source, item.hidden, str(item.hire_id)) == ("HIRE", True, hire["id"])
    assert (await client.get("/v1/portfolio", headers=auth_header(creator))).json()["items"] == []
    assert (await tiktok_track())["read"] >= 1

    mine = await client.get(f"{path}/performance", headers=auth_header(creator))
    assert mine.status_code == 200, mine.text
    body = mine.json()
    assert (
        body["tiktok"] | {"views": 5000, "likes": 400, "shares": 40, "sandbox": True}
        == (body["tiktok"])
    )
    assert body["derived"]["engagement_bps"] == 1000 and body["money_held"] == "SANDBOX"
    assert body["health"]["status"] == "FRESH" and body["video"]["content_id"] == V1
    assert body["sales"] is None and body["withheld"] is None
    outsider = await _seller(client)
    assert (
        await client.get(f"{path}/performance", headers=auth_header(outsider))
    ).status_code == 404

    await _due(utc_now() + timedelta(hours=2))
    view = (await client.get(path, headers=auth_header(shop))).json()
    assert view["state"] == "MEASURING"
    async with system_session("test: the hire's snapshots") as db:
        levels = (
            await db.scalars(
                sa.select(MetricSnapshot.source_level).where(
                    MetricSnapshot.hire_id == uuid.UUID(hire["id"])
                )
            )
        ).all()
    assert set(levels) == {"T2"}

    # The shop: its post and that the numbers are kept back. Not one number, on any screen.
    again = f"{path}/performance/refresh"
    seen = await client.get(f"{path}/performance", headers=auth_header(shop))
    body = seen.json()
    assert (body["tiktok"], body["series"]) == (None, [])
    assert body["withheld"] == "TIKTOK_APP_APPROVAL_REQUIRED"
    assert (body["video"]["content_id"], body["video"]["title"]) == (V1, None)
    assert body["video"]["url"] and body["video"]["available"] and body["checked_at"]
    refused = await client.post(again, headers=auth_header(shop))
    assert refused.json()["details"]["reason"] == "TIKTOK_APP_APPROVAL_REQUIRED"
    for route in (path, f"{path}/performance", f"{path}/snapshots"):
        answer = await client.get(route, headers=auth_header(shop))
        assert answer.status_code == 200, answer.text
        # Without ids and parts of a second: any four digits may stand in those.
        shown = re.sub(
            r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|\.\d+(?=Z|\+)", "", answer.text
        )
        for private in ("5000", "Test bio", "open-", V2, "5600", "Video 001"):
            assert private not in shown, (route, private)
    async with system_session("test: the shop's campaign results") as db:
        from app.hires.dashboard import campaign_dashboard
        from app.hires.models import Hire

        found = await db.get(Hire, uuid.UUID(hire["id"]))
        assert found is not None
        (row,) = (await campaign_dashboard(db, [found], {}))["items"]
    assert (row["views"], row["views_read_at"], row["likes"]) == (0, None, None)
    own = (await client.get(f"{path}/snapshots", headers=auth_header(creator))).json()["items"]
    assert {r["views"] for r in own} == {5000}

    # The settle day passes: no settlement, not one ledger row, and both sides are told once.
    before = await _ledger_rows(hire["id"])
    await _settle(hire["id"])
    await _settle(hire["id"])
    view = (await client.get(path, headers=auth_header(shop))).json()
    assert view["state"] == "MEASURING" and await _ledger_rows(hire["id"]) == before
    assert [e["event"] for e in view["timeline"]].count("MONEY_HELD") == 1
    assert await _staff_alerts(hire["id"]) == 0  # a test needs nobody

    # The creator reads it again, once in five minutes.
    assert (await client.post(again, headers=auth_header(creator))).status_code == 200
    assert (await client.post(again, headers=auth_header(creator))).status_code == 429

    # The creator leaves: the hire keeps its own last reading and says so.
    await client.delete(f"/v1/social/connections/{account['id']}", headers=auth_header(creator))
    left = (await client.get(f"{path}/performance", headers=auth_header(creator))).json()
    assert left["health"]["status"] == "DISCONNECTED" and left["tiktok"]["views"] == 5000


@pytest.mark.usefixtures("market_flags", "escrow_on")
async def test_sandbox_never_serves_a_real_shop(client: AsyncClient, tt: FakeTikTok) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    await _test_workspace(creator)
    tt.add(V1)
    await _connect(client, creator)
    hire = await _published(client, shop, creator, V1)
    # Like a platform without an API: the shop confirms the post itself.
    assert hire["deliverable"]["live_check"] == "SELLER"
    assert await _items(creator) == []
    none = await client.get(f"/v1/hires/{hire['id']}/performance", headers=auth_header(shop))
    assert none.status_code == 404


@pytest.mark.usefixtures("market_flags", "escrow_on", "production")
async def test_an_approved_app_settles_a_fixed_price_as_before(
    client: AsyncClient, tt: FakeTikTok
) -> None:
    shop, creator = await _seller(client), await ready_creator(client)
    tt.add(V1, view_count=5000)
    await _connect(client, creator)
    hire = await _published(client, shop, creator, V1)
    await _due(utc_now() + timedelta(hours=2))
    # Following the post often adds nothing to what settlement reads.
    for _ in range(3):
        (item,) = await _items(creator)
        await _set(PortfolioItem, item.id, next_read_at=utc_now() - timedelta(minutes=1))
        await tiktok_track()
    async with system_session("test: contractual readings") as db:
        count = await db.scalar(
            sa.select(sa.func.count())
            .select_from(MetricSnapshot)
            .where(MetricSnapshot.hire_id == uuid.UUID(hire["id"]))
        )
    assert count == 1
    await _settle(hire["id"])
    await _settle(hire["id"])  # twice pays once
    view = (await client.get(f"/v1/hires/{hire['id']}", headers=auth_header(shop))).json()
    assert view["state"] == "SETTLED"


def _hire(terms: dict[str, Any], platform: str = "tiktok") -> Any:
    from app.hires.models import Hire

    return Hire(platform=platform, terms=terms)


def test_a_price_per_tiktok_view_never_settles_by_itself() -> None:
    from app.hires.models import HireDeliverable

    assert get_manifest("tiktok").verified_views is False
    cpm = {"model": "CPM", "rate_per_1000_paisa": 100, "cap_paisa": 1000}
    flat = {"model": "FLAT", "price_paisa": 1000}
    held: Callable[..., str | None] = HireMoney.held_for
    assert held(_hire(cpm), None) == "TIKTOK_APP_APPROVAL_REQUIRED"
    assert held(_hire(flat), None) is None
    assert held(_hire(cpm, "youtube"), None) is None
    sandbox = HireDeliverable(content_ref={"platform": "tiktok", "sandbox": True})
    assert held(_hire(flat), sandbox) == "SANDBOX"
