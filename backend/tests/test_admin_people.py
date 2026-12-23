"""The staff panel's own door: who passes the login, who is let in, and what a stranger can do.

*   an e-mail address counts only when the login's signature, team and application match;
*   with the login required, a good admin token alone opens nothing;
*   wrong tries are stopped and cannot fill the audit log;
*   only a SUPERADMIN manages people, and one always stays.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

import httpx
import jwt
import pytest
import sqlalchemy as sa
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import AsyncClient

from app.admin import access
from app.admin.models import PlatformAdmin, PlatformAdminRole
from app.common.audit import AuditAction, AuditLog
from app.core.config import Settings, get_settings, reset_settings_cache
from app.db.session import system_session

TOKEN = "INSECURE_DEV_admin_bootstrap_token_for_tests_only_0123456789"
TEAM, AUD = "ecomsbd-tests", "a" * 64
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PANEL = "/staff-door-tests"
BOSS, HELPER = "boss@example.com", "helper@example.com"


@pytest.fixture(autouse=True)
async def nobody_yet(client: AsyncClient) -> None:
    """What one test commits stays for the next."""
    async with system_session("test: start with nobody") as db:
        await db.execute(sa.delete(PlatformAdmin))


@pytest.fixture
def door(settings: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The login is configured. ``door(required=True)`` also turns the switch on."""
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
    jwk.update(kid="current", alg="RS256", use="sig")
    verifier = access.access_verifier(TEAM, AUD)
    verifier._keys, verifier._fetched = [jwk], time.monotonic()

    def configure(**env: str) -> None:
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        reset_settings_cache()

    configure(ADMIN_API_TOKENS=json.dumps([TOKEN]), CF_ACCESS_TEAM=TEAM, CF_ACCESS_AUD=AUD)
    yield configure
    monkeypatch.undo()
    reset_settings_cache()


def login(email: str | None = BOSS, *, key: Any = KEY, **claims: Any) -> dict[str, str]:
    now = int(time.time())
    body = {
        "iss": f"https://{TEAM}.cloudflareaccess.com",
        "aud": [AUD],
        "type": "app",
        "sub": str(uuid.uuid4()),
        "iat": now,
        "nbf": now,
        "exp": now + 600,
        **({"email": email} if email else {"common_name": "a-script.access"}),
        **claims,
    }
    token = jwt.encode(body, key, algorithm="RS256", headers={"kid": "current"})
    return {"Cf-Access-Jwt-Assertion": token}


KEY_HEADER = {"X-Admin-Token": TOKEN}


async def person(email: str | None, role: PlatformAdminRole, **values: Any) -> uuid.UUID:
    async with system_session("test: a person") as db:
        row = PlatformAdmin(label=f"{role}-{uuid.uuid4().hex[:6]}", email=email, role=str(role))
        for name, value in values.items():
            setattr(row, name, value)
        db.add(row)
        await db.flush()
        return row.id


async def audits(action: AuditAction) -> int:
    async with system_session("test: count audits") as db:
        count = sa.select(sa.func.count()).select_from(AuditLog)
        return int(await db.scalar(count.where(AuditLog.action == str(action))) or 0)


class TestTheLogin:
    async def test_a_known_address_comes_in_with_its_role(self, client: AsyncClient, door) -> None:
        await person(HELPER, PlatformAdminRole.SUPPORT)
        me = await client.get("/v1/admin/me", headers=login("Helper@Example.com"))
        assert me.status_code == 200, me.text
        body = me.json()
        assert (body["role"], body["by_email"], body["is_bootstrap"]) == ("SUPPORT", True, False)
        # No money actions, no people.
        assert "admin.billing_grant" not in body["permissions"]
        assert "admin.people_manage" not in body["permissions"]
        assert (await client.get("/v1/admin/people", headers=login(HELPER))).status_code == 403

    async def test_an_unknown_ended_or_revoked_address_is_refused(
        self, client: AsyncClient, door
    ) -> None:
        from app.core.clock import utc_now

        await person("ended@example.com", PlatformAdminRole.OPS, expires_at=utc_now())
        await person("out@example.com", PlatformAdminRole.OPS, revoked_at=utc_now())
        for email in ("stranger@example.com", "ended@example.com", "out@example.com"):
            answer = await client.get("/v1/admin/me", headers=login(email))
            assert answer.status_code == 403, email

    @pytest.mark.parametrize(
        "changes",
        [
            {"iss": "https://someone-else.cloudflareaccess.com"},
            {"aud": ["b" * 64]},
            {"type": "org"},
            {"exp": int(time.time()) - 120},
            {"iat": int(time.time()) + 900},
            {"key": rsa.generate_private_key(public_exponent=65537, key_size=2048)},
        ],
    )
    async def test_a_login_for_anything_else_is_worth_nothing(
        self, client: AsyncClient, door, changes: dict[str, Any]
    ) -> None:
        await person(BOSS, PlatformAdminRole.SUPERADMIN)
        # Not even together with a good token.
        answer = await client.get("/v1/admin/me", headers=login(**changes) | KEY_HEADER)
        assert answer.status_code == 401

    async def test_a_header_without_a_configured_login_is_ignored(
        self, client: AsyncClient
    ) -> None:
        await person(BOSS, PlatformAdminRole.SUPERADMIN)
        assert (await client.get("/v1/admin/me", headers=login())).status_code == 401


class TestTheSwitch:
    async def test_off_the_token_works_by_itself(self, client: AsyncClient, door) -> None:
        assert (await client.get("/v1/admin/me", headers=KEY_HEADER)).status_code == 200

    async def test_on_a_good_token_alone_opens_nothing(self, client: AsyncClient, door) -> None:
        door(ADMIN_ACCESS_REQUIRED="true")
        for path in ("/v1/admin/me", "/v1/admin/tenants", "/v1/admin/people"):
            assert (await client.get(path, headers=KEY_HEADER)).status_code == 401, path
        # The emergency key and a script's service login still work behind the door.
        assert (await client.get("/v1/admin/me", headers=login() | KEY_HEADER)).status_code == 200
        script = login(None)
        assert (await client.get("/v1/admin/me", headers=script)).status_code == 401
        assert (await client.get("/v1/admin/me", headers=script | KEY_HEADER)).status_code == 200

    def test_on_needs_the_login_to_be_configured(self) -> None:
        with pytest.raises(ValueError, match="ADMIN_ACCESS_REQUIRED"):
            Settings(admin_access_required=True)
        with pytest.raises(ValueError, match="CF_ACCESS_TEAM"):
            Settings(cf_access_team="team.cloudflareaccess.com")


class TestWrongTries:
    async def test_they_are_stopped_and_leave_one_audit_row(
        self, client: AsyncClient, door
    ) -> None:
        before = await audits(AuditAction.ADMIN_ACCESS_DENIED)
        codes = [
            (await client.get("/v1/admin/me", headers={"X-Admin-Token": f"wrong-{n}"})).status_code
            for n in range(20)
        ]
        assert codes == [401] * 10 + [429] * 10
        assert await audits(AuditAction.ADMIN_ACCESS_DENIED) == before + 1
        # Even the right token waits now, but a person who passed the login is not locked out.
        assert (await client.get("/v1/admin/me", headers=KEY_HEADER)).status_code == 429
        await person(BOSS, PlatformAdminRole.SUPERADMIN)
        assert (await client.get("/v1/admin/me", headers=login())).status_code == 200

    async def test_forged_logins_are_stopped_too(self, client: AsyncClient, door) -> None:
        forged = {"Cf-Access-Jwt-Assertion": "a.b.c"}
        codes = [(await client.get("/v1/admin/me", headers=forged)).status_code for _ in range(12)]
        assert codes == [401] * 10 + [429] * 2


async def test_a_sign_in_is_recorded_once_and_a_page_view_is_not(client: AsyncClient, door) -> None:
    await person(BOSS, PlatformAdminRole.SUPERADMIN)
    before = await audits(AuditAction.ADMIN_AUTHENTICATED)
    session = login(iat=int(time.time()) - 5)
    for _ in range(3):
        assert (await client.get("/v1/admin/me", headers=session)).status_code == 200
    assert await audits(AuditAction.ADMIN_AUTHENTICATED) == before + 1
    # A later login of the same person is a new sign-in.
    assert (
        await client.get("/v1/admin/me", headers=login(iat=int(time.time()) + 20))
    ).status_code == 200
    assert await audits(AuditAction.ADMIN_AUTHENTICATED) == before + 2
    # The key: each time it is typed in.
    assert (await client.get("/v1/admin/me", headers=KEY_HEADER)).status_code == 200
    assert await audits(AuditAction.ADMIN_AUTHENTICATED) == before + 3


class TestPeople:
    async def test_invite_change_and_put_out(self, client: AsyncClient, door, monkeypatch) -> None:
        from app.api.v1 import people_admin
        from app.notifications.transport import MockEmailTransport

        mail = MockEmailTransport()
        monkeypatch.setattr(people_admin, "get_email_transport", lambda _settings: mail)
        await person(BOSS, PlatformAdminRole.SUPERADMIN)
        boss = login()
        added = await client.post(
            "/v1/admin/people",
            headers=boss,
            json={"name": "Helper", "email": " Helper@Example.com ", "role": "OPS", "panel": PANEL},
        )
        assert added.status_code == 200, added.text
        body = added.json()
        assert (body["email"], body["role"], body["door"]) == (HELPER, "OPS", "manual")
        assert mail.sent[0].to_address == HELPER
        assert PANEL in mail.sent[0].text_body
        assert (await client.get("/v1/admin/me", headers=login(HELPER))).json()["role"] == "OPS"

        again = await client.post(
            "/v1/admin/people",
            headers=boss,
            json={"name": "Helper 2", "email": HELPER, "role": "SUPPORT"},
        )
        assert again.status_code == 409

        changed = await client.put(
            f"/v1/admin/people/{body['id']}",
            headers=boss,
            json={"name": "Helper", "role": "SUPPORT", "ends_in_days": 30},
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["role"] == "SUPPORT" and changed.json()["ends_at"]
        assert (await client.get("/v1/admin/me", headers=login(HELPER))).json()["role"] == "SUPPORT"

        out = await client.post(
            f"/v1/admin/people/{body['id']}/revoke", headers=boss, json={"reason": "left the team"}
        )
        assert out.status_code == 200, out.text
        assert (await client.get("/v1/admin/me", headers=login(HELPER))).status_code == 403
        # Put out is not for ever: the same address can be let in again.
        back = await client.post(
            "/v1/admin/people",
            headers=boss,
            json={"name": "Helper", "email": HELPER, "role": "SUPPORT"},
        )
        assert back.status_code == 200, back.text
        rows = (await client.get("/v1/admin/people", headers=boss)).json()["items"]
        assert [r["live"] for r in rows if r["email"] == HELPER] == [True, False]

    async def test_the_last_superadmin_stays(self, client: AsyncClient, door) -> None:
        me = await person(BOSS, PlatformAdminRole.SUPERADMIN)
        boss = login()
        keep = {"name": "Boss", "role": "SUPERADMIN"}
        for call in (
            client.post(f"/v1/admin/people/{me}/revoke", headers=boss, json={"reason": "a try"}),
            client.put(f"/v1/admin/people/{me}", headers=boss, json=keep | {"role": "OPS"}),
            client.put(f"/v1/admin/people/{me}", headers=boss, json=keep | {"ends_in_days": 1}),
        ):
            assert (await call).status_code == 409
        assert (await client.get("/v1/admin/me", headers=boss)).json()["role"] == "SUPERADMIN"
        # With a second one, the first may go.
        await person("second@example.com", PlatformAdminRole.SUPERADMIN)
        gone = await client.post(
            f"/v1/admin/people/{me}/revoke", headers=boss, json={"reason": "handed over"}
        )
        assert gone.status_code == 200, gone.text

    async def test_ops_cannot_let_people_in(self, client: AsyncClient, door) -> None:
        await person(HELPER, PlatformAdminRole.OPS)
        answer = await client.post(
            "/v1/admin/people",
            headers=login(HELPER),
            json={"name": "Friend", "email": "friend@example.com", "role": "SUPERADMIN"},
        )
        assert answer.status_code == 403

    @pytest.mark.parametrize(
        "bad",
        [
            {"email": "not-an-address"},
            {"email": "a@example.com, b@example.com"},
            {"role": "OWNER"},
            {"name": "bootstrap:0"},
            {"panel": "//evil.example/x-long"},
        ],
    )
    async def test_bad_input_is_refused(
        self, client: AsyncClient, door, bad: dict[str, str]
    ) -> None:
        good = {"name": "Friend", "email": "friend@example.com", "role": "OPS", "panel": PANEL}
        answer = await client.post("/v1/admin/people", headers=KEY_HEADER, json=good | bad)
        assert answer.status_code == 422, answer.text

    async def test_the_outer_door_gets_exactly_the_live_people(
        self, client: AsyncClient, door, monkeypatch
    ) -> None:
        await person(BOSS, PlatformAdminRole.SUPERADMIN)
        door(CF_ACCESS_ACCOUNT_ID="acc", CF_ACCESS_GROUP_ID="grp", CF_ACCESS_API_TOKEN="cf-secret")
        seen: list[Any] = []
        status = 200

        def answer(request: httpx.Request) -> httpx.Response:
            seen.append((request.method, request.url.path, json.loads(request.content)["include"]))
            return httpx.Response(status, json={"success": True})

        real = httpx.AsyncClient
        monkeypatch.setattr(
            access.httpx,
            "AsyncClient",
            lambda **kwargs: real(transport=httpx.MockTransport(answer), **kwargs),
        )
        new = {"name": "Helper", "email": HELPER, "role": "OPS"}
        added = await client.post("/v1/admin/people", headers=login(), json=new)
        assert added.json()["door"] == "done", added.text
        assert seen == [
            (
                "PUT",
                "/client/v4/accounts/acc/access/groups/grp",
                [{"email": {"email": BOSS}}, {"email": {"email": HELPER}}],
            )
        ]
        # Cloudflare says no: the person still has access here, and the answer says so.
        status = 403
        path = f"/v1/admin/people/{added.json()['id']}/revoke"
        out = await client.post(path, headers=login(), json={"reason": "left the team"})
        assert out.json()["door"] == "failed"
        assert seen[-1][2] == [{"email": {"email": BOSS}}]


def test_the_defaults_change_nothing() -> None:
    settings = get_settings()
    assert settings.cf_access_team is None and settings.admin_access_required is False
