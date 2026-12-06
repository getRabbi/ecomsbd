"""Free-tier budgets as running checks (V5 spec §1.7, locked decision M10).

* :class:`JobBudget`: every discovery job reads in chunks of ≤ 5,000 rows and
  stops between chunks once it passes ``DISCOVERY_JOB_MAX_RSS_MB`` or 15
  minutes, so a job never takes the 512 MB worker down with it.
* ``market_db_size_guard`` (hourly): ``pg_database_size`` against the soft and
  hard limits. SOFT (≥ 350 MB) alerts; CUT (≥ 400 MB) halves sampling; HARD
  (≥ 450 MB) stops sample writes. The state lives in Redis with a TTL; a
  missing state means OK.
"""

from __future__ import annotations

import ctypes
import os
import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import sqlalchemy as sa

from app.common.cache import get_cache
from app.core.config import Settings, get_settings
from app.core.logging import get_logger

__all__ = [
    "CHUNK_ROWS",
    "DbSizeState",
    "JobBudget",
    "current_db_state",
    "market_db_size_guard",
    "peak_rss_mb",
    "rss_mb",
    "sample_rate",
]

log = get_logger(__name__)

CHUNK_ROWS = 5000
MAX_JOB_SECONDS = 15 * 60
DB_STATE_KEY = "disc:db:state"
DB_STATE_TTL = 3 * 3600
#: Between the soft and hard limits: sampling is cut here (§1.7 "400 MB").
CUT_LIMIT_MB = 400


class DbSizeState(StrEnum):
    OK = "OK"
    SOFT = "SOFT"
    CUT = "CUT"
    HARD = "HARD"


def _windows_memory() -> tuple[float, float] | None:  # pragma: no cover - developer laptops
    """``(working set, peak working set)`` in MB from psapi, or ``None``."""
    try:
        from ctypes import wintypes

        class _Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        # Typed signatures: untyped, the -1 pseudo-handle is passed as a 32-bit
        # int and the call fails (it returned 0 bytes until WP-M7.1).
        current = ctypes.windll.kernel32.GetCurrentProcess
        current.restype = wintypes.HANDLE
        query = ctypes.windll.psapi.GetProcessMemoryInfo
        query.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        query.restype = wintypes.BOOL
        counters = _Counters()
        counters.cb = ctypes.sizeof(_Counters)
        if not query(current(), ctypes.byref(counters), counters.cb):
            return None
        mb = 1024.0 * 1024.0
        return counters.WorkingSetSize / mb, counters.PeakWorkingSetSize / mb
    except (AttributeError, OSError):
        return None


def rss_mb() -> float | None:
    """This process's resident memory in MB (Linux /proc, Windows psapi), or ``None``."""
    try:
        with open("/proc/self/status", encoding="ascii") as status:
            for line in status:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    if os.name == "nt":
        memory = _windows_memory()
        return memory[0] if memory else None
    return None


def peak_rss_mb() -> float | None:
    """The most resident memory this process has used, in MB, or ``None``."""
    try:
        with open("/proc/self/status", encoding="ascii") as status:
            for line in status:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    if os.name == "nt":
        memory = _windows_memory()
        return memory[1] if memory else None
    return None


@dataclass(slots=True)
class JobBudget:
    """Stop between chunks when memory or time runs out; report what was done."""

    name: str
    max_rss_mb: float
    max_seconds: float = MAX_JOB_SECONDS
    started: float = field(default_factory=time.monotonic)
    stopped_reason: str | None = None
    peak_rss_mb: float = 0.0

    @classmethod
    def for_job(cls, name: str, settings: Settings | None = None) -> JobBudget:
        settings = settings or get_settings()
        return cls(name=name, max_rss_mb=float(settings.discovery_job_max_rss_mb))

    def exhausted(self) -> bool:
        """Call between chunks. ``True`` (and logged once) when the job must stop."""
        if self.stopped_reason is not None:
            return True
        rss = rss_mb()
        if rss is not None:
            self.peak_rss_mb = max(self.peak_rss_mb, rss)
            if rss > self.max_rss_mb:
                self.stopped_reason = f"rss {rss:.0f} MB > {self.max_rss_mb:.0f} MB"
        if time.monotonic() - self.started > self.max_seconds:
            self.stopped_reason = f"time > {self.max_seconds:.0f} s"
        if self.stopped_reason is not None:
            log.warning(
                "discovery job stopped by its budget",
                extra={"job": self.name, "reason": self.stopped_reason},
            )
            return True
        return False

    def report(self) -> dict[str, Any]:
        return {
            "seconds": round(time.monotonic() - self.started, 2),
            "peak_rss_mb": round(self.peak_rss_mb, 1),
            "stopped": self.stopped_reason,
        }


def classify(size_mb: float, settings: Settings) -> DbSizeState:
    if size_mb >= settings.discovery_db_hard_limit_mb:
        return DbSizeState.HARD
    if size_mb >= max(CUT_LIMIT_MB, settings.discovery_db_soft_limit_mb):
        return DbSizeState.CUT
    if size_mb >= settings.discovery_db_soft_limit_mb:
        return DbSizeState.SOFT
    return DbSizeState.OK


async def current_db_state() -> DbSizeState:
    try:
        raw = await get_cache().get(DB_STATE_KEY)
    except Exception:
        return DbSizeState.OK
    try:
        return DbSizeState(raw) if raw else DbSizeState.OK
    except ValueError:
        return DbSizeState.OK


def sample_rate(settings: Settings, state: DbSizeState) -> float:
    """Negative keep rate ``w``: halved at CUT, 0 (no sample rows at all) at HARD."""
    if state is DbSizeState.HARD:
        return 0.0
    if state is DbSizeState.CUT:
        return settings.discovery_neg_sample_rate / 2
    return settings.discovery_neg_sample_rate


async def database_size_mb(db: Any) -> float | None:
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        size = await db.scalar(sa.text("SELECT pg_database_size(current_database())"))
        return int(size or 0) / (1024.0 * 1024.0)
    if dialect == "sqlite":
        pages = await db.scalar(sa.text("PRAGMA page_count"))
        page_size = await db.scalar(sa.text("PRAGMA page_size"))
        return int(pages or 0) * int(page_size or 0) / (1024.0 * 1024.0)
    return None


async def market_db_size_guard(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 (hourly): measure the database, set the state, alert above soft."""
    from app.db.session import system_session

    settings = get_settings()
    async with system_session("discovery: database size guard") as db:
        size = await database_size_mb(db)
    if size is None:
        return {"state": "UNKNOWN"}
    state = classify(size, settings)
    try:
        await get_cache().set(DB_STATE_KEY, str(state), ttl_seconds=DB_STATE_TTL)
    except Exception:
        log.error("discovery size guard could not store its state", exc_info=True)
    if state is not DbSizeState.OK:
        # ERROR reaches Sentry: the operator's signal to prune or upgrade.
        log.error(
            "database above the discovery size limit",
            extra={"size_mb": round(size, 1), "state": str(state)},
        )
    return {"state": str(state), "size_mb": round(size, 1)}
