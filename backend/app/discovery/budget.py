"""Free-tier budgets as running checks (V5 spec §1.7, locked decision M10).

* :class:`JobBudget`: every discovery job reads in chunks of ≤ 5,000 rows and
  stops between chunks once its own memory growth passes
  ``DISCOVERY_JOB_MAX_RSS_MB`` or 15 minutes, so a job never takes the 512 MB
  worker down with it. The growth is measured from the process's resident
  memory when the job starts (the idle worker's baseline), not the whole
  process: the V5 worker idles at ~155 MB right after start-up and creeps up
  over days (the V4 worker's container went from ~162 to ~210 MB in five
  days), so a whole-process 200 MB cap would stop every job at its first
  chunk (release run 2, 2026-12-07). The process as a whole is still capped
  at :data:`PROCESS_CEILING_MB`.
* ``market_db_size_guard`` (hourly): ``pg_database_size`` against the soft and
  hard limits. SOFT (≥ 350 MB) alerts; CUT (≥ 400 MB) halves sampling; HARD
  (≥ 450 MB) stops sample writes. The state lives in Redis with a TTL; a
  missing state means OK.
* WP-M7.1 follow-up D2: the guard also keeps one size reading per BDT day
  (Redis, 40-day TTL) and fits the growth over the last 14 days; an ops alert
  goes out (once a day each) when the database passes SOFT, or when that
  growth reaches HARD in fewer than ``DISCOVERY_DB_ALERT_HORIZON_DAYS`` (90).
  No paid database: the upgrade is ``docs/runbooks/SUPABASE_PRO_UPGRADE.md``.
"""

from __future__ import annotations

import ctypes
import json
import sys
import time
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any

import sqlalchemy as sa

from app.common.cache import get_cache
from app.core.config import Settings, get_settings
from app.core.logging import get_logger

__all__ = [
    "CHUNK_ROWS",
    "PROCESS_CEILING_MB",
    "DbSizeState",
    "JobBudget",
    "current_db_state",
    "growth_mb_per_day",
    "market_db_size_guard",
    "memory_over_budget",
    "peak_rss_mb",
    "rss_mb",
    "sample_rate",
]

log = get_logger(__name__)

CHUNK_ROWS = 5000
MAX_JOB_SECONDS = 15 * 60
#: The whole worker process, whatever each job's growth: the 512 MB worker
#: (Northflank nf-compute-20) less a margin for the container's own memory.
#: Two jobs running at once (each within its growth budget) stop here.
PROCESS_CEILING_MB = 440.0
DB_STATE_KEY = "disc:db:state"
DB_STATE_TTL = 3 * 3600
#: Between the soft and hard limits: sampling is cut here (§1.7 "400 MB").
CUT_LIMIT_MB = 400
#: D2: one reading per BDT day, the last 30 kept; the trend uses 14 days.
DB_SIZES_KEY = "disc:db:sizes"
DB_SIZES_TTL = 40 * 86_400
DB_SIZES_KEEP = 30
TREND_DAYS = 14
#: A trend needs readings on this many days, this many days apart.
TREND_MIN_POINTS = 3
DB_ALERT_KEY = "disc:db:alert:{code}:{day}"
#: The ops alerts (an ERROR log, which reaches Sentry: the operator's pager).
ALERT_SOFT = "DB_SIZE_ABOVE_SOFT"
ALERT_PROJECTION = "DB_SIZE_HARD_LIMIT_NEAR"


class DbSizeState(StrEnum):
    OK = "OK"
    SOFT = "SOFT"
    CUT = "CUT"
    HARD = "HARD"


def _windows_memory() -> tuple[float, float] | None:  # pragma: no cover - developer laptops
    """``(working set, peak working set)`` in MB from psapi, or ``None``."""
    # sys.platform (not os.name) so mypy on Linux skips the Windows-only ctypes.windll.
    if sys.platform != "win32":
        return None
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
    if sys.platform == "win32":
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
    if sys.platform == "win32":
        memory = _windows_memory()
        return memory[1] if memory else None
    return None


def memory_over_budget(
    baseline_mb: float | None, max_growth_mb: float
) -> tuple[float | None, str | None]:
    """``(resident MB now, why the job must stop or None)``.

    A job may grow ``max_growth_mb`` over ``baseline_mb`` (its process's
    resident memory when it started: the idle worker plus whatever else is
    running); the process as a whole stops at :data:`PROCESS_CEILING_MB`.
    Without a reading (no /proc, no psapi) memory never stops a job."""
    rss = rss_mb()
    if rss is None:
        return None, None
    if baseline_mb is not None and rss - baseline_mb > max_growth_mb:
        return rss, (
            f"rss grew {rss - baseline_mb:.0f} MB > {max_growth_mb:.0f} MB "
            f"(from {baseline_mb:.0f} MB)"
        )
    if rss > PROCESS_CEILING_MB:
        return rss, f"rss {rss:.0f} MB > process ceiling {PROCESS_CEILING_MB:.0f} MB"
    return rss, None


@dataclass(slots=True)
class JobBudget:
    """Stop between chunks when the job's memory growth or time runs out;
    report what was done."""

    name: str
    #: The job's own growth over ``baseline_rss_mb`` (``DISCOVERY_JOB_MAX_RSS_MB``).
    max_rss_mb: float
    max_seconds: float = MAX_JOB_SECONDS
    started: float = field(default_factory=time.monotonic)
    #: The process's resident memory when the job started (looked up at call
    #: time, so a test can patch ``rss_mb``).
    baseline_rss_mb: float | None = field(default_factory=lambda: rss_mb())
    stopped_reason: str | None = None
    peak_rss_mb: float = 0.0
    peak_growth_mb: float = 0.0

    @classmethod
    def for_job(cls, name: str, settings: Settings | None = None) -> JobBudget:
        settings = settings or get_settings()
        return cls(name=name, max_rss_mb=float(settings.discovery_job_max_rss_mb))

    def exhausted(self) -> bool:
        """Call between chunks. ``True`` (and logged once) when the job must stop."""
        if self.stopped_reason is not None:
            return True
        rss, why = memory_over_budget(self.baseline_rss_mb, self.max_rss_mb)
        self._observe(rss)
        if why is not None:
            self.stopped_reason = why
        if time.monotonic() - self.started > self.max_seconds:
            self.stopped_reason = f"time > {self.max_seconds:.0f} s"
        if self.stopped_reason is not None:
            log.warning(
                "discovery job stopped by its budget",
                extra={"job": self.name, "reason": self.stopped_reason},
            )
            return True
        return False

    def _observe(self, rss: float | None) -> None:
        if rss is None:
            return
        self.peak_rss_mb = max(self.peak_rss_mb, rss)
        if self.baseline_rss_mb is not None:
            self.peak_growth_mb = max(self.peak_growth_mb, rss - self.baseline_rss_mb)

    def report(self) -> dict[str, Any]:
        # One more reading at the end: a job with nothing to read never reached
        # a chunk check, and its log line should still show the worker's memory.
        self._observe(rss_mb())
        baseline = self.baseline_rss_mb
        return {
            "seconds": round(time.monotonic() - self.started, 2),
            "baseline_rss_mb": round(baseline, 1) if baseline is not None else None,
            "peak_rss_mb": round(self.peak_rss_mb, 1),
            "peak_growth_mb": round(self.peak_growth_mb, 1),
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


def growth_mb_per_day(readings: dict[str, float], *, today: date) -> float | None:
    """Least-squares growth over the last ``TREND_DAYS`` days of readings, or
    ``None`` with fewer than ``TREND_MIN_POINTS`` days of them."""
    points: list[tuple[float, float]] = []
    for day, mb in readings.items():
        try:
            age = (today - date.fromisoformat(day)).days
        except ValueError:
            continue
        if 0 <= age <= TREND_DAYS:
            points.append((-float(age), float(mb)))
    if len(points) < TREND_MIN_POINTS:
        return None
    n = len(points)
    mean_x = sum(x for x, _ in points) / n
    mean_y = sum(y for _, y in points) / n
    spread = sum((x - mean_x) ** 2 for x, _ in points)
    if spread == 0:
        return None
    return sum((x - mean_x) * (y - mean_y) for x, y in points) / spread


def days_to_limit(size_mb: float, limit_mb: float, growth: float | None) -> float | None:
    """Days until ``limit_mb`` at ``growth`` MB/day; ``None`` when not growing."""
    if size_mb >= limit_mb:
        return 0.0
    if growth is None or growth <= 0:
        return None
    return (limit_mb - size_mb) / growth


async def _record_reading(size_mb: float, today: date) -> dict[str, float]:
    """Keep today's reading (the latest of the day) with the last 30 days'."""
    cache = get_cache()
    readings: dict[str, float] = {}
    try:
        raw = await cache.get(DB_SIZES_KEY)
        if raw:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                readings = {str(k): float(v) for k, v in loaded.items()}
    except Exception:
        log.warning("discovery size guard could not read its history", exc_info=True)
    readings[today.isoformat()] = round(size_mb, 2)
    readings = dict(sorted(readings.items())[-DB_SIZES_KEEP:])
    try:
        await cache.set(DB_SIZES_KEY, json.dumps(readings), ttl_seconds=DB_SIZES_TTL)
    except Exception:
        log.warning("discovery size guard could not store its history", exc_info=True)
    return readings


async def _ops_alert(code: str, today: date, **facts: Any) -> bool:
    """An ops alert, at most once a BDT day per code (every hour when Redis is
    down: better twice than never)."""
    try:
        first = await get_cache().set_if_absent(
            DB_ALERT_KEY.format(code=code, day=today.isoformat()), "1", ttl_seconds=26 * 3600
        )
    except Exception:
        first = True
    if first:
        # ERROR reaches Sentry: the operator's signal to prune or upgrade.
        log.error("ops alert: database size", extra={"alert": code, **facts})
    return first


async def market_db_size_guard(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 (hourly): measure the database, set the state, alert above soft
    and when the measured growth reaches HARD within the horizon (D2)."""
    from app.core.clock import business_date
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
    today = business_date()
    readings = await _record_reading(size, today)
    growth = growth_mb_per_day(readings, today=today)
    to_hard = days_to_limit(size, settings.discovery_db_hard_limit_mb, growth)
    facts = {
        "size_mb": round(size, 1),
        "state": str(state),
        "growth_mb_per_day": round(growth, 3) if growth is not None else None,
        "days_to_hard": round(to_hard, 1) if to_hard is not None else None,
    }
    alerts: list[str] = []
    if state is not DbSizeState.OK and await _ops_alert(ALERT_SOFT, today, **facts):
        alerts.append(ALERT_SOFT)
    if (
        to_hard is not None
        and to_hard < settings.discovery_db_alert_horizon_days
        and await _ops_alert(ALERT_PROJECTION, today, **facts)
    ):
        alerts.append(ALERT_PROJECTION)
    return {**facts, "alerts": alerts}


async def size_trend() -> dict[str, Any]:
    """The stored readings' growth, for the admin budgets view."""
    from app.core.clock import business_date

    try:
        raw = await get_cache().get(DB_SIZES_KEY)
        readings = {str(k): float(v) for k, v in json.loads(raw).items()} if raw else {}
    except Exception:
        readings = {}
    growth = growth_mb_per_day(readings, today=business_date())
    return {
        "readings_days": len(readings),
        "growth_mb_per_day": round(growth, 3) if growth is not None else None,
    }
