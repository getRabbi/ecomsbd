"""Job memory budget (V5 release run 2, 2026-12-07).

A discovery or retention job is capped on its own growth over the worker's
resident memory when the job starts, not on the whole process: the production
worker idles at ~155 MB right after start-up and creeps towards 200 MB over
days, so the old whole-process rule would stop every job at its first chunk.
The whole process still stops jobs at ``PROCESS_CEILING_MB``.

The autouse ``_job_memory_is_not_the_test_process`` fixture stubs ``rss_mb``;
each test here replaces it with its own readings.
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from app.discovery import budget
from app.discovery.budget import PROCESS_CEILING_MB, JobBudget


def _readings(monkeypatch: pytest.MonkeyPatch, *values: float | None) -> None:
    """``rss_mb`` returns these, in order; a reading past the end fails the test."""
    it: Iterator[float | None] = iter(values)
    monkeypatch.setattr(budget, "rss_mb", lambda: next(it))


def test_an_idle_worker_near_the_cap_does_not_stop_a_job(monkeypatch: pytest.MonkeyPatch) -> None:
    # 195 MB idle, then 230 and 380: the old rule (> 200 MB of the process)
    # stopped at the first chunk; the job itself grew 35, then 185 MB. The
    # report reads once more (300 MB at the end).
    _readings(monkeypatch, 195.0, 230.0, 380.0, 300.0)
    job = JobBudget(name="discovery_rollup", max_rss_mb=200)
    assert job.baseline_rss_mb == 195.0
    assert not job.exhausted()
    assert not job.exhausted()
    assert job.report() | {"seconds": 0} == {
        "seconds": 0,
        "baseline_rss_mb": 195.0,
        "peak_rss_mb": 380.0,
        "peak_growth_mb": 185.0,
        "stopped": None,
    }


def test_a_job_that_grows_past_its_budget_stops_and_stays_stopped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _readings(monkeypatch, 150.0, 351.0, 340.0)
    job = JobBudget(name="discovery_train", max_rss_mb=200)
    assert job.exhausted()
    # Stopped for good: no further reading (a third one would fail the test).
    assert job.exhausted()
    assert job.stopped_reason == "rss grew 201 MB > 200 MB (from 150 MB)"
    assert job.report()["peak_growth_mb"] == 201.0


def test_the_whole_process_is_still_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    # Two jobs at once, each inside its own growth budget, still stop at the
    # ceiling (the 512 MB worker less a margin).
    _readings(monkeypatch, 300.0, PROCESS_CEILING_MB + 1)
    job = JobBudget(name="discovery_neighbors_nightly", max_rss_mb=200)
    assert job.exhausted()
    assert job.stopped_reason == (
        f"rss {PROCESS_CEILING_MB + 1:.0f} MB > process ceiling {PROCESS_CEILING_MB:.0f} MB"
    )


def test_without_a_reading_memory_never_stops_a_job(monkeypatch: pytest.MonkeyPatch) -> None:
    _readings(monkeypatch, None, None, None)
    job = JobBudget(name="discovery_embed", max_rss_mb=200)
    assert job.baseline_rss_mb is None
    assert not job.exhausted()
    report = job.report()
    assert report["baseline_rss_mb"] is None
    assert report["peak_rss_mb"] == 0.0
    assert report["stopped"] is None


def test_a_job_with_nothing_to_read_still_reports_the_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No chunk, so no exhausted() call: the report's own reading is the number.
    _readings(monkeypatch, 158.0, 161.5)
    report = JobBudget(name="discovery_rollup", max_rss_mb=200).report()
    assert report["baseline_rss_mb"] == 158.0
    assert report["peak_rss_mb"] == 161.5
    assert report["peak_growth_mb"] == 3.5


def test_the_time_budget_still_stops_a_job(monkeypatch: pytest.MonkeyPatch) -> None:
    _readings(monkeypatch, 150.0, 151.0)
    job = JobBudget(
        name="discovery_stats_nightly",
        max_rss_mb=200,
        max_seconds=5,
        started=time.monotonic() - 10,
    )
    assert job.exhausted()
    assert job.stopped_reason == "time > 5 s"


def test_for_job_takes_the_setting_as_the_growth_cap_and_reads_the_baseline_now(
    monkeypatch: pytest.MonkeyPatch, settings: object
) -> None:
    from app.core.config import get_settings

    _readings(monkeypatch, 172.5)
    job = JobBudget.for_job("discovery_rollup", get_settings())
    assert job.max_rss_mb == float(get_settings().discovery_job_max_rss_mb)
    assert job.baseline_rss_mb == 172.5


def test_retention_uses_the_same_growth_rule(
    monkeypatch: pytest.MonkeyPatch, settings: object
) -> None:
    from app.core.config import get_settings
    from app.market.retention import _Run

    _readings(monkeypatch, 230.0, 396.0)
    run = _Run(
        settings=get_settings(),
        dry_run=True,
        batch=10,
        deadline=time.monotonic() + 60,
        max_rss_mb=200,
        baseline_rss_mb=195.0,
    )
    assert not run.exhausted()  # grew 35 MB (the old rule: 230 > 200 -> "memory")
    assert run.exhausted()  # grew 201 MB
    assert run.stopped == "memory"
