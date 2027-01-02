"""Test fixtures.

The suite runs against SQLite by default so it needs no database server, and
against PostgreSQL when ``TEST_DATABASE_URL`` points at one. The schema is
created by **running the real Alembic migrations**, not ``metadata.create_all``:
a migration that does not apply is a broken deploy, and a suite that never runs
one would not notice.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import os
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

BACKEND_ROOT = Path(__file__).resolve().parents[1]

# The test client's own request lines ("HTTP Request: GET http://testserver/...?phone=...")
# are not application logs; production lines go through the redacting JsonFormatter.
for _client_logger in ("httpx", "httpcore"):
    logging.getLogger(_client_logger).setLevel(logging.WARNING)


def _test_database_url(tmp_path: Path) -> str:
    configured = os.environ.get("TEST_DATABASE_URL")
    if configured:
        return configured
    return f"sqlite+aiosqlite:///{tmp_path / 'ecomsbd_test.db'}"


def shard_files(files: list[str], spec: str) -> set[str]:
    """The test files of shard ``k`` of ``n`` (``spec`` = "k/n", 1-based).

    Whole files, never single tests: the suite shares one database per session
    and some files rely on their own earlier tests, so a file stays together
    and keeps its order. Files go round-robin over the sorted list.
    """
    k, n = (int(part) for part in spec.split("/"))
    if not 1 <= k <= n:
        raise ValueError(f"TEST_SHARD={spec!r}: want k/n with 1 <= k <= n")
    return {name for index, name in enumerate(sorted(set(files))) if index % n == k - 1}


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """CI runs the suite in 4 parallel jobs per database: ``TEST_SHARD=k/n``."""
    spec = os.environ.get("TEST_SHARD")
    if not spec:
        return
    keep = shard_files([item.nodeid.split("::")[0] for item in items], spec)
    selected = [item for item in items if item.nodeid.split("::")[0] in keep]
    deselected = [item for item in items if item.nodeid.split("::")[0] not in keep]
    if deselected:
        config.hook.pytest_deselected(items=deselected)
    items[:] = selected


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def event_loop() -> Iterator[asyncio.AbstractEventLoop]:
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def settings(tmp_path_factory: pytest.TempPathFactory):
    """Session-wide settings pointing at a throwaway database."""
    tmp_path = tmp_path_factory.mktemp("ecomsbd")
    os.environ.update(
        {
            "APP_ENV": "test",
            "DATABASE_URL": _test_database_url(tmp_path),
            "LOG_JSON": "false",
            "LOG_LEVEL": "WARNING",
            # Existing paid-mode tests explicitly exercise the retained architecture.
            "FREE_LAUNCH_MODE": "false",
            "BILLING_ENABLED": "true",
            # Production defers SMS sign-in (no gateway chosen), so
            # PHONE_OTP_LOGIN_ENABLED defaults to false and every OTP endpoint
            # answers FEATURE_DISABLED. The suite signs in over OTP, so without
            # this the shared sign-in fixture 403s and several hundred tests
            # fail for a reason that has nothing to do with what they assert.
            # Turned on here only; the production default is untouched.
            "PHONE_OTP_LOGIN_ENABLED": "true",
            "OTP_PROVIDER": "dev_console",
            "ALLOW_DEV_OTP": "true",
            "OTP_EXPOSE_DEBUG_CODE": "true",
            # Cooldown off: several tests request codes back to back, and the
            # cooldown itself is covered by a dedicated test that re-enables it.
            "OTP_RESEND_COOLDOWN_SECONDS": "0",
        }
    )
    os.environ.pop("REDIS_URL", None)

    from app.core.config import get_settings, reset_settings_cache

    reset_settings_cache()
    return get_settings()


@pytest.fixture(scope="session", autouse=True)
def migrated_database(settings) -> Iterator[None]:
    """Apply every migration once per session."""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def _job_memory_is_not_the_test_process(monkeypatch: pytest.MonkeyPatch) -> None:
    """Discovery jobs stop once *their* process grows ``DISCOVERY_JOB_MAX_RSS_MB``
    over its size at the job's start, or passes ``PROCESS_CEILING_MB``. Under
    pytest that process is the whole suite (550 MB+ in CI), so a job test would
    stop before its first chunk. A test of the budget itself sets ``rss_mb``
    explicitly (WP-M7.1 made the Windows reading real)."""
    from app.discovery import budget

    monkeypatch.setattr(budget, "rss_mb", lambda: None)


@pytest_asyncio.fixture(autouse=True)
async def _clean_state(settings) -> AsyncIterator[None]:
    """Reset shared process state between tests."""
    from app.api.deps import reset_singletons
    from app.common.cache import InMemoryBackend, set_cache_backend
    from app.core.context import RequestContext, set_context

    set_cache_backend(InMemoryBackend())
    reset_singletons()
    set_context(RequestContext(trace_id="test"))
    yield
    set_cache_backend(None)


@pytest_asyncio.fixture
async def nightly_state_rollback(settings) -> AsyncIterator[None]:
    """Undo, after the test, what a whole-database nightly job derived.

    ``discovery_stats_nightly`` and ``creator_levels`` sweep every creator in
    the database, and the suite shares one database: run inside a test they
    write ``discovery_entity_stats`` rows (delivered orders, exposure) and
    levels onto every other test's creators. Later files that rank creators
    then see creators from unrelated tests with sales and levels that the
    fresh creator they made cannot match (V5 M7: ``test_discovery_api``'s
    invite-top failed after the market files). The test still asserts on what
    the job wrote; at teardown the stats table and every creator's level go
    back to the snapshot taken before it, and creators made during the test go
    back to level 1. History, outbox and notification rows stay: they are
    append-only and no ranking reads them.
    """
    import sqlalchemy as sa

    from app.creators.models import CreatorProfile
    from app.db.session import system_session
    from app.discovery.models import DiscoveryEntityStats

    stats_columns = (
        DiscoveryEntityStats.id,
        DiscoveryEntityStats.entity_type,
        DiscoveryEntityStats.entity_id,
        DiscoveryEntityStats.params,
        DiscoveryEntityStats.windows,
        DiscoveryEntityStats.created_at,
        DiscoveryEntityStats.updated_at,
    )
    level_columns = (
        CreatorProfile.tenant_id,
        CreatorProfile.level,
        CreatorProfile.level_changed_at,
        CreatorProfile.updated_at,
    )

    async def read() -> tuple[dict, dict]:
        async with system_session("test fixture: nightly state snapshot") as session:
            stats = {
                row[0]: tuple(row)
                for row in (await session.execute(sa.select(*stats_columns))).all()
            }
            levels = {
                row[0]: tuple(row)
                for row in (await session.execute(sa.select(*level_columns))).all()
            }
        return stats, levels

    stats_before, levels_before = await read()
    yield
    stats_now, levels_now = await read()
    async with system_session("test fixture: nightly state rollback") as session:
        added = [key for key in stats_now if key not in stats_before]
        for start in range(0, len(added), 500):
            await session.execute(
                sa.delete(DiscoveryEntityStats).where(
                    DiscoveryEntityStats.id.in_(added[start : start + 500])
                )
            )
        for key, row in stats_before.items():
            _id, entity_type, entity_id, params, windows, created_at, updated_at = row
            if key not in stats_now:
                await session.execute(
                    sa.insert(DiscoveryEntityStats).values(
                        id=key,
                        entity_type=entity_type,
                        entity_id=entity_id,
                        params=params,
                        windows=windows,
                        created_at=created_at,
                        updated_at=updated_at,
                    )
                )
            elif stats_now[key][3:5] != (params, windows):
                await session.execute(
                    sa.update(DiscoveryEntityStats)
                    .where(DiscoveryEntityStats.id == key)
                    .values(params=params, windows=windows, updated_at=updated_at)
                )
        for tenant_id, row in levels_now.items():
            _tenant, level, changed_at, updated_at = levels_before.get(
                tenant_id, (tenant_id, 1, None, row[3])
            )
            if row[1:3] != (level, changed_at):
                await session.execute(
                    sa.update(CreatorProfile)
                    .where(CreatorProfile.tenant_id == tenant_id)
                    .values(level=level, level_changed_at=changed_at, updated_at=updated_at)
                )


@pytest_asyncio.fixture
async def db(settings) -> AsyncIterator[AsyncSession]:
    """A tenant-scoped session, rolled back after the test."""
    from app.db.session import get_sessionmaker
    from app.db.tenancy import install_tenancy_guards

    install_tenancy_guards()
    import app.models  # noqa: F401

    factory = get_sessionmaker(settings)
    async with factory() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def system_db(settings) -> AsyncIterator[AsyncSession]:
    """An explicitly unscoped session for arranging cross-tenant fixtures."""
    from app.db.session import get_sessionmaker
    from app.db.tenancy import install_tenancy_guards, mark_session_system

    install_tenancy_guards()
    import app.models  # noqa: F401

    factory = get_sessionmaker(settings)
    async with factory() as session:
        mark_session_system(session.sync_session, "test fixture")
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def client(settings) -> AsyncIterator[AsyncClient]:
    """An HTTP client bound to the real application, including middleware."""
    from app.main import create_app

    app = create_app(settings)
    # Exercising lifespan keeps startup wiring (mappers, tenancy guards) inside
    # the test's coverage rather than assuming it works.
    async with (
        AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as http_client,
        app.router.lifespan_context(app),
    ):
        yield http_client


#: Starts anywhere, then counts: no two tests of one run can get the same number.
_PHONES = itertools.count(uuid.uuid4().int % 100_000_000)


@pytest.fixture
def unique_phone() -> str:
    """A distinct valid Bangladeshi mobile number per call."""
    return f"017{next(_PHONES) % 100_000_000:08d}"


@pytest.fixture
def other_phones(unique_phone: str) -> tuple[str, str]:
    """Two more people in the same test. Another operator's prefix over the same eight
    digits, so they can never be ``unique_phone`` or each other. (A new prefix over its last
    six digits could be: ``01713`` + the last six of ``01713…`` is the same number.)"""
    first, second = f"018{unique_phone[3:]}", f"019{unique_phone[3:]}"
    assert len({unique_phone, first, second}) == 3
    return first, second


# --------------------------------------------------------------------------- #
# Courier providers
# --------------------------------------------------------------------------- #


@pytest_asyncio.fixture
async def courier_flags_on(settings) -> AsyncIterator[None]:
    """Turn every courier's kill switch on, globally, for one test.

    The flags default to off, and connecting or booking with a courier whose
    flag is off is refused. A test about how a courier behaves once a shop may
    use it opts in with ``pytest.mark.usefixtures("courier_flags_on")``.

    The rows are committed, because routes read them from their own session,
    and removed afterwards: the test database lives for the whole session, and
    a leftover global row would turn couriers on for every later test.
    """
    import sqlalchemy as sa

    from app.common.feature_flags import COURIER_PROVIDER_FLAGS, FeatureFlag
    from app.db.session import get_sessionmaker
    from app.db.tenancy import install_tenancy_guards, mark_session_system

    install_tenancy_guards()
    import app.models  # noqa: F401

    keys = [str(flag) for flag in COURIER_PROVIDER_FLAGS.values()]
    factory = get_sessionmaker(settings)

    async def _remove() -> None:
        async with factory() as session:
            mark_session_system(session.sync_session, "test fixture")
            await session.execute(
                sa.delete(FeatureFlag).where(
                    FeatureFlag.key.in_(keys), FeatureFlag.tenant_id.is_(None)
                )
            )
            await session.commit()

    await _remove()
    async with factory() as session:
        mark_session_system(session.sync_session, "test fixture")
        for key in keys:
            session.add(FeatureFlag(key=key, enabled=True, rollout_percentage=100))
        await session.commit()
    try:
        yield
    finally:
        await _remove()


async def _global_flag_on(settings, key: str) -> AsyncIterator[None]:
    """Commit a global flag row for one test and remove it afterwards."""
    import sqlalchemy as sa

    from app.common.feature_flags import FeatureFlag
    from app.db.session import get_sessionmaker
    from app.db.tenancy import install_tenancy_guards, mark_session_system

    install_tenancy_guards()
    import app.models  # noqa: F401

    factory = get_sessionmaker(settings)

    async def _remove() -> None:
        async with factory() as session:
            mark_session_system(session.sync_session, "test fixture")
            await session.execute(
                sa.delete(FeatureFlag).where(
                    FeatureFlag.key == key, FeatureFlag.tenant_id.is_(None)
                )
            )
            await session.commit()

    await _remove()
    async with factory() as session:
        mark_session_system(session.sync_session, "test fixture")
        session.add(FeatureFlag(key=key, enabled=True, rollout_percentage=100))
        await session.commit()
    try:
        yield
    finally:
        await _remove()


@pytest_asyncio.fixture
async def delivery_rules_on(settings) -> AsyncIterator[None]:
    """V4 WP0.4 ``delivery_rules_enabled`` on, globally, for one test."""
    from app.common.feature_flags import FlagKey

    async for _ in _global_flag_on(settings, str(FlagKey.DELIVERY_RULES_ENABLED)):
        yield


@pytest_asyncio.fixture
async def order_documents_on(settings) -> AsyncIterator[None]:
    """V4 WP0.5 ``order_documents_enabled`` on, globally, for one test."""
    from app.common.feature_flags import FlagKey

    async for _ in _global_flag_on(settings, str(FlagKey.ORDER_DOCUMENTS_ENABLED)):
        yield


@pytest_asyncio.fixture
async def product_events_on(settings) -> AsyncIterator[None]:
    """Turn the V4 funnel-event flag on, globally, for one test.

    Committed and removed afterwards for the same reason as ``courier_flags_on``:
    routes read flags from their own session.
    """
    import sqlalchemy as sa

    from app.common.feature_flags import FeatureFlag, FlagKey
    from app.db.session import get_sessionmaker
    from app.db.tenancy import install_tenancy_guards, mark_session_system

    install_tenancy_guards()
    import app.models  # noqa: F401

    key = str(FlagKey.PRODUCT_EVENTS_ENABLED)
    factory = get_sessionmaker(settings)

    async def _remove() -> None:
        async with factory() as session:
            mark_session_system(session.sync_session, "test fixture")
            await session.execute(
                sa.delete(FeatureFlag).where(
                    FeatureFlag.key == key, FeatureFlag.tenant_id.is_(None)
                )
            )
            await session.commit()

    await _remove()
    async with factory() as session:
        mark_session_system(session.sync_session, "test fixture")
        session.add(FeatureFlag(key=key, enabled=True, rollout_percentage=100))
        await session.commit()
    try:
        yield
    finally:
        await _remove()


@pytest_asyncio.fixture(autouse=True)
async def _no_live_courier() -> AsyncIterator[None]:
    """Refuse a real courier HTTP call from anywhere in the suite.

    Installed for *every* test, not only the courier ones. Brief section 43: CI
    must never depend on Steadfast being up — and the way that rule usually
    breaks is a test that does not think it touches a provider reaching one
    through three layers of service wiring. A registry whose factory raises
    turns that into an immediate, obvious failure rather than a flaky build and
    a real parcel.
    """
    from app.couriers.metrics import reset_metrics
    from app.couriers.registry import CourierAdapterRegistry, set_courier_registry

    def _refuse():  # type: ignore[no-untyped-def]
        raise AssertionError(
            "A test tried to build a live courier adapter. Use the "
            "`steadfast_transport` fixture, or install a registry explicitly."
        )

    set_courier_registry(CourierAdapterRegistry({"steadfast": _refuse}))
    reset_metrics()
    yield
    set_courier_registry(None)


@pytest.fixture
def steadfast_transport():  # type: ignore[no-untyped-def]
    """A scripted Steadfast transport, installed into the adapter registry.

    Returns the transport so a test can enqueue responses and then assert what
    was actually sent — which is how "a create is sent exactly once" and "a bulk
    timeout resends nothing" are proved.
    """
    from app.couriers.registry import CourierAdapterRegistry, set_courier_registry
    from app.couriers.steadfast.adapter import SteadfastAdapter
    from app.couriers.steadfast.client import SteadfastClient, SteadfastConfig
    from app.couriers.steadfast.transport import FakeSteadfastTransport

    transport = FakeSteadfastTransport()

    async def _no_sleep(_seconds: float) -> None:
        return None

    def _factory():  # type: ignore[no-untyped-def]
        return SteadfastAdapter(
            SteadfastClient(
                transport,
                config=SteadfastConfig(bulk_chunk_size=3, max_read_retries=0),
                sleep=_no_sleep,
            )
        )

    set_courier_registry(CourierAdapterRegistry({"steadfast": _factory}))
    return transport
