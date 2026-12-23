"""The bridge between two Supabase projects: phone apps installed before the move."""

from __future__ import annotations

import importlib
import json
import logging
import time
import uuid
from unittest.mock import AsyncMock

import httpx
import jwt
import pytest
import sqlalchemy as sa
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import SecretStr

from app.api import deps
from app.auth import supabase as module
from app.auth.identities import AuthIdentity, AuthProvider
from app.auth.supabase import SupabaseVerifier, delete_auth_identity, resolve_user
from app.core.config import get_settings
from app.core.errors import AuthenticationError, ErrorCode
from app.users.models import User

NEW = "https://new-project.supabase.co"
OLD = "https://old-project.supabase.co"
LEGACY_JWT_KEY = "eyJ.fake.jwt"


class Project:
    def __init__(self, url: str) -> None:
        self.issuer = url + "/auth/v1"
        self._key = ec.generate_private_key(ec.SECP256R1())
        self.jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(self._key.public_key()))
        # The same kid on both sides: only the issuer may decide whose key is used.
        self.jwk.update(kid="same", alg="ES256", use="sig")

    def token(self, subject: uuid.UUID | None = None, **overrides: object) -> str:
        claims = {
            "iss": self.issuer,
            "aud": "authenticated",
            "sub": str(subject or uuid.uuid4()),
            "session_id": str(uuid.uuid4()),
            "role": "authenticated",
            "iat": int(time.time()),
            "exp": int(time.time()) + 600,
            **overrides,
        }
        claims = {name: value for name, value in claims.items() if value is not None}
        return jwt.encode(claims, self._key, algorithm="ES256", headers={"kid": "same"})


def hold_keys(verifier: SupabaseVerifier, project: Project) -> None:
    verifier._keys, verifier._fetched = [project.jwk], time.monotonic()


@pytest.fixture
def bridge(settings, monkeypatch):
    monkeypatch.setattr(settings, "supabase_url", NEW)
    monkeypatch.setattr(settings, "supabase_legacy_url", OLD)
    monkeypatch.setattr(settings, "supabase_legacy_anon_key", SecretStr("public"))
    module._legacy_counted.clear()
    verifier, new, old = SupabaseVerifier(settings), Project(NEW), Project(OLD)
    hold_keys(verifier, new)
    assert verifier.legacy is not None
    hold_keys(verifier.legacy, old)
    verifier.verified_email = AsyncMock(return_value=f"{uuid.uuid4()}@example.com")
    monkeypatch.setattr(deps, "_supabase_verifier", verifier)
    return verifier, new, old


async def test_both_issuers_are_accepted_and_told_apart(bridge):
    verifier, new, old = bridge
    subject = uuid.uuid4()
    ours, theirs = (
        await verifier.verify(new.token(subject)),
        await verifier.verify(old.token(subject)),
    )
    assert (ours.subject, ours.legacy) == (subject, False)
    assert (theirs.subject, theirs.legacy) == (subject, True)


async def test_each_issuer_is_checked_with_its_own_keys_only(bridge):
    verifier, new, old = bridge
    for token in (
        new.token(iss=old.issuer),
        old.token(iss=new.issuer),
        new.token(iss="https://other.supabase.co/auth/v1"),
        new.token(iss=OLD),
        new.token(iss=old.issuer + "/"),
        new.token(iss=None),
        "not-a-token",
        "x" * 20000,
    ):
        with pytest.raises(AuthenticationError) as refused:
            await verifier.verify(token)
        assert refused.value.code == ErrorCode.INVALID_TOKEN


@pytest.mark.parametrize(
    "changes",
    [
        {"exp": 1},
        {"aud": "wrong"},
        {"role": "service_role"},
        {"is_anonymous": True},
        {"amr": [{"method": "sms"}]},
        {"app_metadata": {"provider": "phone"}},
    ],
)
async def test_a_legacy_token_passes_every_existing_check(bridge, changes):
    verifier, _new, old = bridge
    with pytest.raises(AuthenticationError):
        await verifier.verify(old.token(**changes))


async def test_a_legacy_outage_does_not_touch_the_new_project(bridge, monkeypatch):
    verifier, new, old = bridge
    verifier.legacy._keys, verifier.legacy._fetched = [], -float("inf")
    asked: list[str] = []

    def down(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.host)
        return httpx.Response(500)

    fake_http(monkeypatch, down)
    await verifier.warm_up()
    assert asked == []  # start-up never waits for the previous project
    with pytest.raises(AuthenticationError) as failed:
        await verifier.verify(old.token())
    assert failed.value.http_status == 503
    assert asked == ["old-project.supabase.co"]
    assert (await verifier.verify(new.token())).legacy is False


async def test_a_legacy_token_opens_an_existing_account(db, bridge):
    verifier, new, old = bridge
    subject = uuid.uuid4()
    raw = new.token(subject)
    user = await resolve_user(db, verifier, raw, await verifier.verify(raw))
    raw = old.token(subject)
    assert (await resolve_user(db, verifier, raw, await verifier.verify(raw))).id == user.id


async def test_a_legacy_token_never_creates_or_links(db, bridge):
    verifier, _new, old = bridge
    # An owner with the same verified e-mail: the new project would link to it.
    owner = User()
    db.add(owner)
    await db.flush()
    email = verifier.verified_email.return_value
    db.add(
        AuthIdentity(
            user_id=owner.id,
            provider=AuthProvider.PASSWORD,
            provider_subject=email,
            normalized_email=email,
            email_verified=True,
        )
    )
    await db.flush()

    async def rows() -> tuple[int, int]:
        count = sa.select(sa.func.count())
        users = await db.scalar(count.select_from(User))
        return users or 0, await db.scalar(count.select_from(AuthIdentity)) or 0

    before = await rows()
    raw = old.token()
    with pytest.raises(AuthenticationError) as refused:
        await resolve_user(db, verifier, raw, await verifier.verify(raw))
    assert refused.value.code == ErrorCode.UNSUPPORTED_APP_VERSION
    assert refused.value.http_status == 426
    assert await rows() == before
    verifier.verified_email.assert_not_awaited()


async def test_a_request_with_either_token_reaches_the_same_account(db, settings, bridge, caplog):
    _verifier, new, old = bridge
    subject = uuid.uuid4()
    first = await deps.authenticate_access_token(db, settings, new.token(subject))
    session = str(uuid.uuid4())
    with caplog.at_level(logging.INFO, logger="app.auth.supabase"):
        for _ in range(3):
            again = await deps.authenticate_access_token(
                db, settings, old.token(subject, session_id=session)
            )
            assert again.user_id == first.user_id
    counted = [r for r in caplog.records if getattr(r, "metric", None) == "legacy_sign_in"]
    assert [(r.count, r.accepted, r.app_version) for r in counted] == [(1, True, "unknown")]
    assert str(subject) not in str(counted[0].__dict__)
    assert session not in str(counted[0].__dict__)


def fake_http(monkeypatch, answer) -> None:
    real = httpx.AsyncClient
    monkeypatch.setattr(
        module.httpx,
        "AsyncClient",
        lambda **kwargs: real(transport=httpx.MockTransport(answer), **kwargs),
    )


@pytest.mark.parametrize(
    ("new_key", "bearer"),
    [("sb_secret_abc", None), (LEGACY_JWT_KEY, f"Bearer {LEGACY_JWT_KEY}")],
)
async def test_deletion_headers_for_both_kinds_of_key(settings, monkeypatch, new_key, bearer):
    monkeypatch.setattr(settings, "supabase_url", NEW)
    monkeypatch.setattr(settings, "supabase_service_role_key", SecretStr(new_key))
    seen: list[httpx.Request] = []
    fake_http(monkeypatch, lambda request: seen.append(request) or httpx.Response(200))
    subject = str(uuid.uuid4())
    await delete_auth_identity(subject, settings)
    assert [str(r.url) for r in seen] == [f"{NEW}/auth/v1/admin/users/{subject}"]
    assert seen[0].headers["apikey"] == new_key
    assert seen[0].headers.get("authorization") == bearer


async def test_deletion_covers_both_projects_and_can_be_repeated(settings, monkeypatch):
    for name, value in {
        "supabase_url": NEW,
        "supabase_service_role_key": SecretStr("sb_secret_abc"),
        "supabase_legacy_url": OLD,
        "supabase_legacy_service_role_key": SecretStr(LEGACY_JWT_KEY),
    }.items():
        monkeypatch.setattr(settings, name, value)
    status = {"new-project.supabase.co": 200, "old-project.supabase.co": 500}
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status[request.url.host])

    fake_http(monkeypatch, answer)
    subject = str(uuid.uuid4())
    with pytest.raises(RuntimeError, match="retry required"):
        await delete_auth_identity(subject, settings)
    status.update({"new-project.supabase.co": 404, "old-project.supabase.co": 200})
    await delete_auth_identity(subject, settings)
    assert [r.url.host for r in seen] == [*status, *status]
    assert "authorization" not in seen[0].headers
    assert seen[1].headers["authorization"] == f"Bearer {LEGACY_JWT_KEY}"

    monkeypatch.setattr(settings, "supabase_legacy_service_role_key", None)
    seen.clear()
    with pytest.raises(RuntimeError, match="SUPABASE_LEGACY_SERVICE_ROLE_KEY"):
        await delete_auth_identity(subject, settings)
    assert seen == []  # nothing is half deleted for want of a key


async def test_the_previous_project_is_kept_awake(settings, monkeypatch, caplog):
    monkeypatch.setattr(module, "get_settings", lambda: settings)
    seen: list[httpx.Request] = []
    answers = [httpx.Response(200, json={"users": [{"email": "someone@example.com"}]})]

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if not answers:
            raise httpx.ConnectError("no such host")
        return answers.pop()

    fake_http(monkeypatch, answer)
    monkeypatch.setattr(settings, "supabase_url", NEW)
    assert await module.legacy_keep_awake() == {"state": "NOT_CONFIGURED"}
    assert seen == []

    monkeypatch.setattr(settings, "supabase_legacy_url", OLD)
    monkeypatch.setattr(settings, "supabase_legacy_service_role_key", SecretStr(LEGACY_JWT_KEY))
    caplog.set_level(logging.INFO, logger=module.log.name)
    assert await module.legacy_keep_awake() == {"state": "OK"}
    assert [(r.method, str(r.url)) for r in seen] == [
        ("GET", f"{OLD}/auth/v1/admin/users?page=1&per_page=1")
    ]
    assert seen[0].headers["authorization"] == f"Bearer {LEGACY_JWT_KEY}"

    # Paused, or gone: an error line for the operator, never a crash of the worker.
    answers.append(httpx.Response(540))
    assert await module.legacy_keep_awake() == {"state": "FAILED", "failure": "http 540"}
    assert await module.legacy_keep_awake() == {"state": "FAILED", "failure": "ConnectError"}
    assert [r.levelname for r in caplog.records if r.name == module.log.name] == [
        "INFO",
        "ERROR",
        "ERROR",
    ]
    assert "someone@example.com" not in caplog.text and LEGACY_JWT_KEY not in caplog.text


def test_the_worker_runs_the_ping_every_hour(monkeypatch):
    # The worker module validates its Redis settings at import.
    monkeypatch.setattr(get_settings(), "redis_url", "redis://localhost:6379/0")
    worker = importlib.import_module("app.worker.main")
    jobs = [j for j in worker.WorkerSettings.cron_jobs if j.coroutine is module.legacy_keep_awake]
    assert [(j.hour, j.minute) for j in jobs] == [(None, {36})]


async def test_without_legacy_settings_nothing_changes(settings, monkeypatch):
    monkeypatch.setattr(settings, "supabase_url", NEW)
    verifier, new, old = SupabaseVerifier(settings), Project(NEW), Project(OLD)
    hold_keys(verifier, new)
    assert verifier.legacy is None
    assert (await verifier.verify(new.token())).legacy is False
    with pytest.raises(AuthenticationError) as refused:
        await verifier.verify(old.token())
    assert refused.value.code == ErrorCode.INVALID_TOKEN
