"""P1/P2 speed fixes (2026-12-15): read caches, quiet session touch, timings, CORS on 500.

The read caches are off in the test environment (``read_cache_ttl`` is 0 there),
so these tests turn them on explicitly and check both the saving and that a
write in this process is seen by the very next request.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient

from app.api import deps
from app.auth import principal_cache
from app.auth import supabase as supabase_auth
from app.auth.models import AuthSession
from app.common.feature_flags import FeatureFlag, FeatureFlagService, FlagKey
from app.core.clock import utc_now
from app.db.session import get_engine, get_sessionmaker
from app.db.tenancy import mark_session_system
from app.main import create_app
from app.tenants.models import Tenant, TenantUser
from tests.test_supabase_auth import supabase  # noqa: F401

SHOP = {
    "name": "Speed shop",
    "business_category": "OTHER",
    "pickup_contact_name": "Seller",
    "pickup_phone": "01712345678",
    "pickup_address": "Dhaka",
    "pickup_district": "Dhaka",
    "pickup_area": "Dhanmondi",
}


@pytest.fixture
def caches_on(settings, monkeypatch):
    monkeypatch.setattr(type(settings), "read_cache_ttl", property(lambda s: 30))
    principal_cache.clear()
    yield
    principal_cache.clear()


@pytest.fixture
def statements(settings):
    seen: list[str] = []
    engine = get_engine(settings).sync_engine

    def record(conn, cursor, statement, params, context, executemany):
        seen.append(statement)

    sa.event.listen(engine, "after_cursor_execute", record)
    yield seen
    sa.event.remove(engine, "after_cursor_execute", record)


async def _system(settings):
    db = get_sessionmaker(settings)()
    mark_session_system(db.sync_session, "p1 test")
    return db


async def _client(settings) -> AsyncClient:
    app = create_app(settings)
    app.dependency_overrides[deps.get_app_settings] = lambda: settings
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")


async def test_me_from_cache_and_writes_seen_at_once(settings, supabase, caches_on, statements):  # noqa: F811
    _verifier, token = supabase
    headers = {"Authorization": f"Bearer {token()}"}
    async with await _client(settings) as client:
        assert (await client.get("/v1/me", headers=headers)).status_code == 200
        shop = await client.post("/v1/tenants", headers=headers, json=SHOP)
        assert shop.status_code == 201, shop.text
        tenant_id = uuid.UUID(shop.json()["tenant_id"])

        first = await client.get("/v1/me", headers=headers)
        assert first.json()["tenant_id"] == str(tenant_id)
        statements.clear()
        again = await client.get("/v1/me", headers=headers)
        assert again.status_code == 200 and again.json() == first.json()
        # Principal, memberships, flags and "workstation used" all from the process.
        assert statements == []
        timing = again.headers["server-timing"]
        assert "app;dur=" in timing and 'cache;desc="hit"' in timing

        # A rename and a role change in another session: the next request sees both.
        db = await _system(settings)
        try:
            (await db.get(Tenant, tenant_id)).name = "Renamed shop"
            member = (
                await db.execute(sa.select(TenantUser).where(TenantUser.tenant_id == tenant_id))
            ).scalar_one()
            member.role = "VIEWER"
            await db.commit()
        finally:
            await db.close()
        after = (await client.get("/v1/me", headers=headers)).json()
        assert after["role"] == "VIEWER"
        assert after["tenants"][0]["name"] == "Renamed shop"


async def test_revoked_session_refused_on_next_request(settings, supabase, caches_on):  # noqa: F811
    _verifier, token = supabase
    headers = {"Authorization": f"Bearer {token()}"}
    async with await _client(settings) as client:
        me = await client.get("/v1/me", headers=headers)
        assert me.status_code == 200
        assert (await client.get("/v1/me", headers=headers)).status_code == 200
        db = await _system(settings)
        try:
            row = (
                await db.execute(
                    sa.select(AuthSession).where(
                        AuthSession.user_id == uuid.UUID(me.json()["user_id"])
                    )
                )
            ).scalar_one()
            row.revoked_at = utc_now()
            await db.commit()
        finally:
            await db.close()
        assert (await client.get("/v1/me", headers=headers)).status_code == 401


async def _touches_written() -> None:
    while supabase_auth._touches:
        await asyncio.gather(*supabase_auth._touches)


async def test_session_touch_is_throttled(settings, supabase, statements, monkeypatch):  # noqa: F811
    monkeypatch.setattr(supabase_auth, "TOUCH_DELAY_SECONDS", 0)
    _verifier, token = supabase
    headers = {"Authorization": f"Bearer {token()}"}
    async with await _client(settings) as client:
        me = await client.get("/v1/me", headers=headers)
        assert me.status_code == 200
        statements.clear()
        await client.get("/v1/me", headers=headers)
        assert not [s for s in statements if s.lstrip().upper().startswith("UPDATE AUTH_SESSIONS")]

        db = await _system(settings)
        try:
            row = (
                await db.execute(
                    sa.select(AuthSession).where(
                        AuthSession.user_id == uuid.UUID(me.json()["user_id"])
                    )
                )
            ).scalar_one()
            row.last_seen_at = utc_now() - timedelta(minutes=6)
            await db.commit()
            session_id = row.id
        finally:
            await db.close()
        statements.clear()
        await client.get("/v1/me", headers=headers)
        await _touches_written()
        assert [s for s in statements if s.lstrip().upper().startswith("UPDATE AUTH_SESSIONS")]
        db = await _system(settings)
        try:
            fresh = await db.get(AuthSession, session_id)
            assert utc_now() - fresh.last_seen_at < timedelta(minutes=1)
        finally:
            await db.close()


async def test_a_new_login_is_read_once_and_written_once_for_the_whole_first_page(
    settings,
    supabase,  # noqa: F811
    caches_on,
    statements,
    monkeypatch,
):
    """The first page after a login asks five things together. Each of them made the session
    again, or waited for the first one to end: Home came after 7 s."""
    _verifier, token = supabase
    async with await _client(settings) as client:
        old = {"Authorization": f"Bearer {token()}"}
        shop = await client.post("/v1/tenants", headers=old, json=SHOP)
        tenant_id, login = shop.json()["tenant_id"], uuid.uuid4()
        headers = {"Authorization": f"Bearer {token(session_id=str(login))}"}
        statements.clear()
        page = await asyncio.gather(*(client.get("/v1/me", headers=headers) for _ in range(5)))
        assert {(r.status_code, r.json()["tenant_id"]) for r in page} == {(200, tenant_id)}
        about = [" ".join(s.split()).upper() for s in statements if "auth_sessions" in s]
        assert [s.split()[0] for s in about] == ["SELECT", "INSERT"], about
        assert not [s for s in statements if "tenant_users" in s and "auth_sessions" not in s]

        # The login itself changed nothing in the shop: what Home showed last stays kept.
        dropped: list[uuid.UUID] = []

        async def changed(_settings: object, tenant: uuid.UUID) -> None:
            dropped.append(tenant)

        monkeypatch.setattr(deps.last_answers, "changed", changed)
        role = {"role": "seller"}
        for _first_then_again in range(2):
            fresh = {"Authorization": f"Bearer {token(session_id=str(uuid.uuid4()))}"}
            done = await client.put("/v1/me/signup-intent", headers=fresh, json=role)
            assert done.status_code == 200
        assert len(dropped) == 1, "only the call that saved the role"

        # It is there for everyone at once, and a sign-out of it counts from the next request.
        db = await _system(settings)
        try:
            row = await db.get(AuthSession, login)
            assert str(row.tenant_id) == tenant_id
            row.revoked_at = utc_now()
            await db.commit()
        finally:
            await db.close()
        assert (await client.get("/v1/me", headers=headers)).status_code == 401
        principal_cache.clear()
        assert (await client.get("/v1/me", headers=headers)).status_code == 401
        assert (await client.get("/v1/me", headers=old)).status_code == 200


async def test_a_page_load_after_a_pause_writes_the_session_once(
    settings,
    supabase,  # noqa: F811
    caches_on,
    statements,
    monkeypatch,
):
    """Its reads arrive together, with a new token and a stale row. Each reading and updating
    it made them wait in line for the row: the first page after a pause took ~6 s longer."""
    monkeypatch.setattr(supabase_auth, "TOUCH_DELAY_SECONDS", 0.05)
    _verifier, token = supabase
    headers = {"Authorization": f"Bearer {token()}"}
    async with await _client(settings) as client:
        me = await client.get("/v1/me", headers=headers)
        db = await _system(settings)
        try:
            await db.execute(
                sa.update(AuthSession)
                .where(AuthSession.user_id == uuid.UUID(me.json()["user_id"]))
                .values(
                    last_seen_at=utc_now() - timedelta(minutes=6),
                    expires_at=utc_now() - timedelta(minutes=1),
                )
            )
            await db.commit()
        finally:
            await db.close()
        await _touches_written()
        principal_cache.clear()
        statements.clear()
        page = await asyncio.gather(*(client.get("/v1/me", headers=headers) for _ in range(5)))
        assert {r.status_code for r in page} == {200}

        def writes() -> int:
            return len(
                [s for s in statements if s.lstrip().upper().startswith("UPDATE AUTH_SESSI")]
            )

        assert writes() == 0, "no read of the page waits for the write"
        assert len([s for s in statements if "auth_sessions" in s]) == 1, "read once, for all"
        await _touches_written()
        assert writes() == 1


async def test_flag_change_seen_at_once_with_cache(settings, caches_on, statements):
    key = FlagKey.MARKET_DISPUTES_ENABLED
    db = await _system(settings)
    try:
        await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == str(key)))
        await db.commit()
        assert await FeatureFlagService(db).is_enabled(key) is False
        statements.clear()
        assert await FeatureFlagService(db).is_enabled(key) is False
        assert statements == []  # second service, same process: cached rows
        db.add(FeatureFlag(key=str(key), scope="GLOBAL", enabled=True, rollout_percentage=100))
        await db.commit()
        assert await FeatureFlagService(db).is_enabled(key) is True
    finally:
        await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == str(key)))
        await db.commit()
        await db.close()


async def test_one_round_trip_reads_every_flag(settings, caches_on, statements):
    """The database is ~180 ms away: /me asks for eleven flags and may not pay for each."""
    from app.core import perf

    db = await _system(settings)
    try:
        perf.bump()
        statements.clear()
        flags = FeatureFlagService(db)
        for key in FlagKey:
            await flags.is_enabled(key)
        assert len([s for s in statements if "feature_flags" in s]) == 1
    finally:
        await db.close()


async def test_unexpected_500_carries_cors(settings, monkeypatch):
    monkeypatch.setattr(settings, "cors_allow_origins", ["https://app.ecomsbd.com"])
    app = create_app(settings)

    @app.get("/boom-p2")
    async def boom() -> None:
        raise RuntimeError("boom")

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.get("/boom-p2", headers={"Origin": "https://app.ecomsbd.com"})
    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert response.headers["access-control-allow-origin"] == "https://app.ecomsbd.com"


def test_a_rollback_on_a_lost_connection_raises_nothing_and_drops_the_caches() -> None:
    """Q-4: a cancelled request's connection is invalidated before its rollback."""
    from app.core import perf

    perf.install_perf_hooks()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.connect() as conn:
            transaction = conn.begin()
            conn.execute(sa.text("SELECT 1"))
            conn.invalidate()
            before = perf.generation()
            transaction.rollback()
            assert perf.generation() == before + 1
            assert conn.execute(sa.text("SELECT 1")).scalar() == 1
    finally:
        engine.dispose()


async def test_a_page_reads_the_sign_in_again_once_not_once_per_part(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A write while the first part reads the sign-in makes that answer too old. The next
    part reads it again, and all the others use what that one found."""
    from app.core import perf

    soon = utc_now() + timedelta(hours=1)
    monkeypatch.setattr(principal_cache, "_columns", lambda _row: {"expires_at": soon})
    monkeypatch.setattr(principal_cache, "_rebuild", lambda _db, _model, values: values)
    who, subject, loads = uuid.uuid4(), uuid.uuid4(), 0

    async def load() -> Any:
        nonlocal loads
        loads += 1
        if loads == 1:
            perf.bump()
        await asyncio.sleep(0.01)
        return object(), object(), [], False

    def ask() -> Any:
        return principal_cache.resolve(
            None,  # type: ignore[arg-type]
            session_id=who,
            subject=subject,
            expires_at=soon,
            ttl=30,
            load=load,
        )

    principal_cache.clear()
    try:
        answers = await asyncio.gather(*(ask() for _ in range(6)))
    finally:
        principal_cache.clear()
    assert loads == 2
    assert [a.hit for a in answers].count(True) == 4
