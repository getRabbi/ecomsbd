"""Request timings and the read-cache generation (P1 speed work, 2026-12-15).

Five things live here because they all hang off the same SQLAlchemy events:

*   **Timings.** Each HTTP request gets a :class:`Timings` in a ``ContextVar``;
    the engine hooks add every statement's time and count, the pool adds the
    time spent waiting for a connection, and authentication adds its own time.
    ``RequestContextMiddleware`` writes them on the access log line and in a
    ``Server-Timing`` header, so the browser and the log show the same split.
*   **The generation.** The process keeps short read caches (the signed-in
    principal, feature-flag rows). Any write to a table those caches read
    bumps one process-wide counter, at the statement and again at commit or
    rollback, and every cache entry remembers the generation it was read at.
    A write in this process is therefore seen at once; a write elsewhere (the
    worker, another pod, a manual SQL change) is seen within the cache's TTL.
*   **Lazy transactions.** BEGIN is sent with the first statement that needs
    it, see :func:`_begin` (Q-9).
*   **Warm connections.** The open ones are used every few seconds, so the first
    visitor after a quiet spell does not wait for them, see :func:`warm_pool`.
*   **The runtime sampler.** Once a minute: process CPU share, the worst
    event-loop lag and the container's CPU throttling, so a slow minute can be
    told apart as "waiting for the database" or "waiting for the CPU".
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql.asyncpg import AsyncAdapt_asyncpg_connection
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from app.core.logging import get_logger

__all__ = [
    "CACHE_TABLES",
    "TimedPool",
    "Timings",
    "current_timings",
    "generation",
    "install_perf_hooks",
    "is_plain_read",
    "start_pool_keeper",
    "start_runtime_sampler",
    "use_timings",
    "warm_pool",
]

log = get_logger("app.perf")

#: Tables read by the process caches (``app.auth.principal_cache``,
#: ``app.common.feature_flags``). A write to any of them bumps the generation.
CACHE_TABLES = frozenset(
    {"users", "auth_sessions", "auth_identities", "tenant_users", "tenants", "feature_flags"}
)
#: Execution option for a write that must not bump the generation (the
#: throttled ``last_seen_at`` touch, which no cache reads).
QUIET = "perf_quiet"

_WRITE = re.compile(r'^\s*(?:UPDATE|INSERT\s+INTO|DELETE\s+FROM)\s+"?(\w+)"?', re.IGNORECASE)


@dataclass(slots=True)
class Timings:
    started: float = field(default_factory=time.perf_counter)
    db_ms: float = 0.0
    db_n: int = 0
    pool_ms: float = 0.0
    auth_ms: float = 0.0
    #: "hit" / "miss" / "" (no principal looked up).
    auth_cache: str = ""

    def fields(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "db_ms": round(self.db_ms, 1),
            "db_n": self.db_n,
            "pool_ms": round(self.pool_ms, 1),
            "auth_ms": round(self.auth_ms, 1),
        }
        if self.auth_cache:
            out["auth_cache"] = self.auth_cache
        return out

    def server_timing(self, total_ms: float) -> str:
        parts = [
            f"app;dur={total_ms:.1f}",
            f'db;dur={self.db_ms:.1f};desc="{self.db_n} queries"',
            f"pool;dur={self.pool_ms:.1f}",
            f"auth;dur={self.auth_ms:.1f}",
        ]
        if self.auth_cache:
            parts.append(f'cache;desc="{self.auth_cache}"')
        return ", ".join(parts)


_timings: ContextVar[Timings | None] = ContextVar("ecomsbd_timings", default=None)


def current_timings() -> Timings | None:
    return _timings.get()


@contextlib.contextmanager
def use_timings(timings: Timings):  # type: ignore[no-untyped-def]
    token = _timings.set(timings)
    try:
        yield timings
    finally:
        _timings.reset(token)


# ------------------------------------------------------------- generation ---

_generation = 0


def generation() -> int:
    return _generation


def bump() -> None:
    global _generation
    _generation += 1


# ------------------------------------------------------- transactions (Q-9) ---

#: Anything that needs a real transaction: a write, a row lock, a session effect.
_NEEDS_TRANSACTION = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|MERGE|INTO|SHARE|LOCK|set_config|nextval|setval|pg_notify"
    r"|pg_(?:try_)?advisory\w*)\b",
    re.IGNORECASE,
)
_SELECT = re.compile(r"\s*(?:SELECT|WITH)\b", re.IGNORECASE)


@lru_cache(maxsize=1024)
def is_plain_read(statement: str) -> bool:
    """A SELECT that locks nothing and changes nothing. When in doubt: False."""
    return bool(_SELECT.match(statement)) and not _NEEDS_TRANSACTION.search(statement)


def _set_autocommit(dbapi_connection: Any, value: bool) -> None:
    # asyncpg's adapter only: there this is a flag on our side, never a round trip.
    if isinstance(dbapi_connection, AsyncAdapt_asyncpg_connection):
        dbapi_connection.autocommit = value


def _begin(conn: Any) -> None:
    """Start every transaction lazily: BEGIN goes out with the first statement that needs it.

    The API is ~180 ms from its database, so BEGIN and COMMIT around one SELECT made a
    small read cost three round trips. Under READ COMMITTED (the only level used here)
    each SELECT has its own snapshot anyway: reads before the first write are the same
    inside and outside a transaction. From the first write or lock on, everything runs
    in one transaction and commits or rolls back together, as before.
    """
    _set_autocommit(conn.connection.dbapi_connection, True)


# ------------------------------------------------------------------ hooks ---


def _before(
    conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
) -> None:
    if not is_plain_read(statement):
        _set_autocommit(conn.connection.dbapi_connection, False)
    conn.info["perf_t0"] = time.perf_counter()


def _after(
    conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
) -> None:
    timings = _timings.get()
    if timings is not None:
        started = conn.info.pop("perf_t0", None)
        if started is not None:
            timings.db_ms += (time.perf_counter() - started) * 1000
        timings.db_n += 1
    match = _WRITE.match(statement)
    if match is None or match.group(1).lower() not in CACHE_TABLES:
        return
    options = getattr(context, "execution_options", None) or {}
    if options.get(QUIET):
        return
    conn.info["perf_dirty"] = True
    bump()


def _end(conn: Any) -> None:
    # A request cancelled mid-query (the person left the page) rolls back on a
    # connection that is already gone. Reading ``info`` there raises and hides
    # the rollback; what it wrote is unknown, so the caches are dropped.
    if conn.invalidated or conn.info.pop("perf_dirty", False):
        bump()


_installed = False


def install_perf_hooks() -> None:
    """Idempotent: listens on every Engine (sync side of the async engines too)."""
    global _installed
    if _installed:
        return
    sa.event.listen(Engine, "begin", _begin)
    sa.event.listen(Engine, "before_cursor_execute", _before)
    sa.event.listen(Engine, "after_cursor_execute", _after)
    sa.event.listen(Engine, "commit", _end)
    sa.event.listen(Engine, "rollback", _end)
    _installed = True


#: A pooled connection idle longer than this is pinged before use (P1).
PING_AFTER_IDLE_SECONDS = 30.0


class TimedPool(AsyncAdaptedQueuePool):
    """The default async pool, plus the time a request waited for a connection.

    Also replaces ``pool_pre_ping`` (a round trip on *every* checkout, ~170 ms
    from the API to its database) with a ping only for a connection that sat
    idle more than ``PING_AFTER_IDLE_SECONDS``: a dead one is replaced exactly
    as pre-ping would, and the calls of one page load, which reuse connections
    within milliseconds, skip it. Installed by ``app.db.session``.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Per instance (pool events cannot listen on a Pool subclass); ``recreate``
        # carries the dispatch over, hence the ``contains`` guard.
        for name, fn in (("checkin", _checkin), ("checkout", _checkout)):
            if not sa.event.contains(self, name, fn):
                sa.event.listen(self, name, fn)

    def _do_get(self):  # type: ignore[no-untyped-def]
        started = time.perf_counter()
        try:
            return super()._do_get()
        finally:
            timings = _timings.get()
            if timings is not None:
                timings.pool_ms += (time.perf_counter() - started) * 1000


def _checkin(dbapi_connection: Any, record: Any) -> None:
    record.info["perf_idle_since"] = time.monotonic()
    # The ping of an idle connection is then one round trip, not BEGIN, ping, ROLLBACK.
    _set_autocommit(dbapi_connection, True)


def _checkout(dbapi_connection: Any, record: Any, proxy: Any) -> None:
    idle_since = record.info.get("perf_idle_since")
    if idle_since is None or time.monotonic() - idle_since < PING_AFTER_IDLE_SECONDS:
        return
    try:
        dbapi_connection.ping()
    except Exception as exc:  # any failure: let the pool open a fresh connection
        raise sa.exc.DisconnectionError() from exc


#: Well under :data:`PING_AFTER_IDLE_SECONDS`, so a request never finds one to ping.
KEEP_WARM_SECONDS = 20.0
#: A connection the network dropped silently answers nothing; give up on it here.
WARM_TIMEOUT_SECONDS = 10.0


async def warm_pool(engine: AsyncEngine) -> int:
    """Use every open, idle connection once; how many did not answer.

    A connection left alone for 30 s costs the next request a ping (~0.4 s from the API),
    and one the network closed meanwhile a new connection (~1.3 s) without its prepared
    statements. Here nobody waits for either. It opens no connection that was not open
    already: the database allows only a few, and a release runs two APIs at once.
    """

    async def use() -> None:
        async with asyncio.timeout(WARM_TIMEOUT_SECONDS), engine.connect() as conn:
            await conn.execute(sa.text("SELECT 1"))

    pool = engine.pool
    idle = pool.checkedin() if isinstance(pool, TimedPool) else 0
    # Together, not in turn: the pool hands out the last used one first.
    done = await asyncio.gather(*(use() for _ in range(idle)), return_exceptions=True)
    failed = sum(1 for result in done if isinstance(result, Exception))
    if failed:
        log.warning("idle database connections were replaced", extra={"count": failed})
    return failed


async def _keep_warm(engine: AsyncEngine) -> None:
    while True:
        await asyncio.sleep(KEEP_WARM_SECONDS)
        await warm_pool(engine)


def start_pool_keeper(engine: AsyncEngine) -> asyncio.Task[None]:
    return asyncio.get_running_loop().create_task(_keep_warm(engine), name="perf-pool-keeper")


# --------------------------------------------------------------- sampler ---

_CPU_STAT = Path("/sys/fs/cgroup/cpu.stat")


def _throttle() -> tuple[int, int] | None:
    """(nr_throttled, throttled_usec) from cgroup v2, or None off Linux."""
    try:
        values = dict(line.split() for line in _CPU_STAT.read_text().splitlines())
        return int(values.get("nr_throttled", 0)), int(values.get("throttled_usec", 0))
    except (OSError, ValueError):
        return None


async def _sample(period: float = 1.0, report_every: float = 60.0) -> None:
    loop = asyncio.get_running_loop()
    window_start, cpu_start, throttle_start = loop.time(), time.process_time(), _throttle()
    worst = 0.0
    while True:
        before = loop.time()
        await asyncio.sleep(period)
        worst = max(worst, (loop.time() - before - period) * 1000)
        now = loop.time()
        if now - window_start < report_every:
            continue
        cpu, throttle = time.process_time(), _throttle()
        extra: dict[str, Any] = {
            "cpu_share": round((cpu - cpu_start) / (now - window_start), 3),
            "loop_lag_max_ms": round(worst, 1),
        }
        if throttle is not None and throttle_start is not None:
            extra["throttled_periods"] = throttle[0] - throttle_start[0]
            extra["throttled_ms"] = round((throttle[1] - throttle_start[1]) / 1000, 1)
        log.info("runtime sample", extra=extra)
        window_start, cpu_start, throttle_start, worst = now, cpu, throttle, 0.0


def start_runtime_sampler() -> asyncio.Task[None]:
    return asyncio.get_running_loop().create_task(_sample(), name="perf-runtime-sampler")
