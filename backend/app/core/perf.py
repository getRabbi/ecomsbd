"""Request timings and the read-cache generation (P1 speed work, 2026-12-15).

Three things live here because they all hang off the same SQLAlchemy events:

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
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from app.core.logging import get_logger

__all__ = [
    "CACHE_TABLES",
    "TimedPool",
    "Timings",
    "current_timings",
    "generation",
    "install_perf_hooks",
    "start_runtime_sampler",
    "use_timings",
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


# ------------------------------------------------------------------ hooks ---


def _before(
    conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
) -> None:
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


def _checkout(dbapi_connection: Any, record: Any, proxy: Any) -> None:
    idle_since = record.info.get("perf_idle_since")
    if idle_since is None or time.monotonic() - idle_since < PING_AFTER_IDLE_SECONDS:
        return
    try:
        dbapi_connection.ping()
    except Exception as exc:  # any failure: let the pool open a fresh connection
        raise sa.exc.DisconnectionError() from exc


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
