"""Q-9: BEGIN goes out with the first statement that needs it, and not before.

The PostgreSQL half runs where ``TEST_DATABASE_URL`` points at one (CI does).
"""

from __future__ import annotations

import os

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine

from app.core import perf
from app.core.perf import TimedPool, install_perf_hooks, is_plain_read, warm_pool

PG = os.environ.get("TEST_DATABASE_URL", "")
needs_postgres = pytest.mark.skipif(not PG.startswith("postgresql"), reason="needs PostgreSQL")


@pytest.mark.parametrize(
    ("statement", "plain"),
    [
        ("SELECT orders.id, orders.updated_at FROM orders WHERE orders.id = $1", True),
        ("\n  WITH a AS (SELECT 1) SELECT * FROM a", True),
        ("SELECT orders.id FROM orders FOR UPDATE SKIP LOCKED", False),
        ("SELECT orders.id FROM orders FOR NO KEY UPDATE", False),
        ("SELECT orders.id FROM orders FOR SHARE", False),
        ("SELECT orders.id FROM orders FOR KEY SHARE", False),
        ("WITH x AS (DELETE FROM a RETURNING id) SELECT * FROM x", False),
        ("SELECT pg_advisory_xact_lock($1)", False),
        ("SELECT pg_try_advisory_xact_lock($1)", False),
        ("SELECT set_config('a.b', $1, true)", False),
        ("SELECT nextval('s')", False),
        ("INSERT INTO a (id) VALUES ($1)", False),
        ("UPDATE a SET b = 1", False),
        ("DELETE FROM a", False),
        ("SAVEPOINT sa_savepoint_1", False),
        ("SET LOCAL statement_timeout = 5", False),
        ("CREATE TABLE a (id int)", False),
        ("/* note */ SELECT 1", False),  # in doubt: the old way
    ],
)
def test_only_a_select_that_changes_and_locks_nothing_is_a_plain_read(
    statement: str, plain: bool
) -> None:
    assert is_plain_read(statement) is plain


async def _open(conn: AsyncConnection) -> bool:
    raw = await conn.get_raw_connection()
    assert raw.driver_connection is not None
    return bool(raw.driver_connection.is_in_transaction())


@pytest.fixture
async def engine():  # type: ignore[no-untyped-def]
    install_perf_hooks()
    engine = create_async_engine(PG, poolclass=TimedPool, pool_size=2, max_overflow=0)
    async with engine.begin() as conn:
        await conn.execute(sa.text("DROP TABLE IF EXISTS q9_probe"))
        await conn.execute(sa.text("CREATE TABLE q9_probe (id int PRIMARY KEY)"))
    yield engine
    async with engine.begin() as conn:
        await conn.execute(sa.text("DROP TABLE q9_probe"))
    await engine.dispose()


async def _rows(engine) -> list[int]:  # type: ignore[no-untyped-def]
    async with engine.connect() as conn:
        return list((await conn.scalars(sa.text("SELECT id FROM q9_probe ORDER BY id"))).all())


@needs_postgres
async def test_reads_open_no_transaction_and_the_first_write_or_lock_does(engine) -> None:  # type: ignore[no-untyped-def]
    for statement in (
        "INSERT INTO q9_probe (id) VALUES (1)",
        "SELECT id FROM q9_probe FOR UPDATE",
    ):
        async with engine.connect() as conn:
            await conn.execute(sa.text("SELECT 1"))
            assert not await _open(conn)
            await conn.execute(sa.text(statement))
            assert await _open(conn)
            await conn.execute(sa.text("SELECT 1"))
            assert await _open(conn), "a read after the write stays in its transaction"
            await conn.commit()
            # The same connection, the next transaction: lazy again.
            await conn.execute(sa.text("SELECT 1"))
            assert not await _open(conn)
    assert await _rows(engine) == [1]


@needs_postgres
async def test_everything_from_the_first_write_on_rolls_back_together(engine) -> None:  # type: ignore[no-untyped-def]
    async with AsyncSession(engine) as db:
        await db.execute(sa.text("SELECT 1"))
        await db.execute(sa.text("INSERT INTO q9_probe (id) VALUES (1)"))
        await db.execute(sa.text("INSERT INTO q9_probe (id) VALUES (2)"))
        assert await _rows(engine) == []  # nobody else sees it before the commit
        await db.rollback()
    assert await _rows(engine) == []

    with pytest.raises(sa.exc.IntegrityError):
        async with engine.begin() as conn:
            await conn.execute(sa.text("INSERT INTO q9_probe (id) VALUES (3)"))
            await conn.execute(sa.text("INSERT INTO q9_probe (id) VALUES (3)"))
    assert await _rows(engine) == []


@needs_postgres
async def test_a_savepoint_after_reads_undoes_only_its_own_part(engine) -> None:  # type: ignore[no-untyped-def]
    async with AsyncSession(engine) as db:
        await db.execute(sa.text("SELECT 1"))
        with pytest.raises(sa.exc.IntegrityError):
            async with db.begin_nested():
                await db.execute(sa.text("INSERT INTO q9_probe (id) VALUES (1), (1)"))
        await db.execute(sa.text("INSERT INTO q9_probe (id) VALUES (2)"))
        await db.commit()
    assert await _rows(engine) == [2]


async def _hold(engine, count: int) -> list[int]:  # type: ignore[no-untyped-def]
    """``count`` connections open at once; each one's own number at the server."""
    held = [await engine.connect() for _ in range(count)]
    pids = [int(await c.scalar(sa.text("SELECT pg_backend_pid()"))) for c in held]
    for conn in held:
        await conn.close()
    return sorted(pids)


@needs_postgres
async def test_idle_connections_are_kept_ready_and_a_dead_one_is_replaced(  # type: ignore[no-untyped-def]
    engine, monkeypatch
) -> None:
    before = await _hold(engine, 2)
    pings: list[int] = []
    monkeypatch.setattr(perf, "PING_AFTER_IDLE_SECONDS", -1.0)
    monkeypatch.setattr(perf.AsyncAdapt_asyncpg_connection, "ping", lambda self: pings.append(1))
    assert await warm_pool(engine) == 0
    assert len(pings) == 2, "both were used, not the last one twice"
    monkeypatch.undo()
    assert await _hold(engine, 2) == before

    async with engine.connect() as conn:  # the network, or the server, closes the other one
        mine = int(await conn.scalar(sa.text("SELECT pg_backend_pid()")))
        other = next(pid for pid in before if pid != mine)
        await conn.execute(sa.text("SELECT pg_terminate_backend(:pid)"), {"pid": other})
    assert await warm_pool(engine) == 1
    await warm_pool(engine)
    after = await _hold(engine, 2)
    assert other not in after and len(set(after)) == 2


@needs_postgres
async def test_warming_opens_no_connection_of_its_own(engine) -> None:  # type: ignore[no-untyped-def]
    await engine.dispose()
    assert await warm_pool(engine) == 0
    assert engine.pool.checkedin() == 0
