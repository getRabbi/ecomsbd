"""STEP 4: the daily read-only Cloudflare Workers Free plan check
(app.site.workers_budget). Cloudflare is answered by an httpx.MockTransport."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import date
from typing import Any

import httpx
import pytest

from app.core.config import reset_settings_cache
from app.site import workers_budget as wb
from app.site.workers_budget import (
    Day,
    WorkerDay,
    evaluate,
    fetch_days,
    parse_day,
    workers_budget_check,
)


def _day(
    n: int, *, requests: int = 2_000, p99: float = 4.0, exceeded: int = 0, missing: bool = False
) -> Day:
    workers = {
        "ecomsbd-web": WorkerDay(
            requests=requests, cpu_p50_ms=2.0, cpu_p99_ms=p99, exceeded=exceeded
        ),
        "ecomsbd-site": WorkerDay(requests=10, cpu_p50_ms=1.0, cpu_p99_ms=1.5),
    }
    return Day(day=date(2026, 12, n), workers={} if missing else workers, missing=missing)


def test_a_quiet_week_raises_nothing() -> None:
    assert evaluate([_day(n) for n in range(1, 8)]) == []


def test_requests_count_yesterday_across_the_account() -> None:
    week = [_day(n) for n in range(1, 7)] + [_day(7, requests=69_990)]
    assert evaluate(week) == []  # 69,990 + the site's 10 = 70,000: not above
    week[-1] = _day(7, requests=69_991)
    assert evaluate(week) == [wb.ALERT_REQUESTS]
    # A busy day earlier in the week is not yesterday.
    assert evaluate([_day(1, requests=90_000)] + [_day(n) for n in range(2, 8)]) == []


def test_1102_on_two_days_of_the_week() -> None:
    one = [_day(1, exceeded=46)] + [_day(n) for n in range(2, 8)]
    assert evaluate(one) == []
    two = [_day(1, exceeded=46), _day(2), _day(3, exceeded=1)] + [_day(n) for n in range(4, 8)]
    assert evaluate(two) == [wb.ALERT_1102]


def test_app_p99_above_10_ms_three_days_in_a_row() -> None:
    week = [_day(n) for n in range(1, 5)] + [_day(5, p99=333), _day(6, p99=12), _day(7, p99=10.5)]
    assert evaluate(week) == [wb.ALERT_APP_P99]
    week[-1] = _day(7, p99=10.0)  # not above
    assert evaluate(week) == []
    week[-1] = _day(7, missing=True)  # a gap is not a third day
    assert evaluate(week) == []


def _answer(rows: list[tuple[str, int, int, int]], limited: dict[str, int]) -> dict[str, Any]:
    return {
        "viewer": {
            "accounts": [
                {
                    "all": [
                        {
                            "dimensions": {"scriptName": name},
                            "sum": {"requests": req},
                            "quantiles": {"cpuTimeP50": p50, "cpuTimeP99": p99},
                        }
                        for name, req, p50, p99 in rows
                    ],
                    "limited": [
                        {"dimensions": {"scriptName": name}, "sum": {"requests": n}}
                        for name, n in limited.items()
                    ],
                }
            ]
        }
    }


def test_a_days_answer_per_worker() -> None:
    day = parse_day(
        date(2026, 12, 10), _answer([("ecomsbd-web", 3428, 4320, 332590)], {"ecomsbd-web": 46})
    )
    web = day.workers["ecomsbd-web"]
    assert (web.requests, web.cpu_p50_ms, web.cpu_p99_ms, web.exceeded) == (3428, 4.32, 332.59, 46)
    assert day.requests == 3428 and day.exceeded == 46


def _cloudflare(calls: list[dict[str, Any]], *, fail_day: str | None = None) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer t0ken"
        if request.url.path.endswith("/accounts"):
            return httpx.Response(200, json={"result": [{"id": "acc1"}]})
        body = json.loads(request.content)
        calls.append(body["variables"])
        if fail_day and body["variables"]["s"].startswith(fail_day):
            return httpx.Response(200, json={"data": None, "errors": [{"message": "too old"}]})
        return httpx.Response(
            200,
            json={
                "data": _answer(
                    [("ecomsbd-web", 1000, 3000, 80000), ("ecomsbd-site", 5, 900, 1400)], {}
                )
            },
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_seven_full_utc_days_one_query_each_and_a_failed_day_is_a_gap() -> None:
    calls: list[dict[str, Any]] = []
    async with _cloudflare(calls, fail_day="2026-12-05") as client:
        days = await fetch_days("t0ken", today=date(2026, 12, 11), client=client)
    assert [d.day.isoformat() for d in days] == [f"2026-12-{n:02d}" for n in range(4, 11)]
    assert calls[0] == {"a": "acc1", "s": "2026-12-04T00:00:00Z", "u": "2026-12-05T00:00:00Z"}
    assert calls[-1]["u"] == "2026-12-11T00:00:00Z"
    assert [d.missing for d in days] == [False, True, False, False, False, False, False]
    assert days[-1].workers["ecomsbd-web"].cpu_p99_ms == 80.0


@pytest.fixture
def token(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("CLOUDFLARE_ANALYTICS_TOKEN", "t0ken")
    reset_settings_cache()
    yield
    monkeypatch.delenv("CLOUDFLARE_ANALYTICS_TOKEN", raising=False)
    reset_settings_cache()


async def test_off_without_a_token() -> None:
    assert await workers_budget_check() == {"state": "NOT_CONFIGURED"}


async def test_the_daily_job_raises_each_ops_alert_once_a_day(
    token: None, caplog: pytest.LogCaptureFixture
) -> None:
    calls: list[dict[str, Any]] = []
    caplog.set_level(logging.INFO, logger="app.site.workers_budget")
    async with _cloudflare(calls) as client:
        first = await workers_budget_check(client=client)
        again = await workers_budget_check(client=client)
    # p99 80 ms on the app Worker every day: the CPU alert, nothing else.
    assert first["alerts"] == [wb.ALERT_APP_P99] and first["raised"] == [wb.ALERT_APP_P99]
    assert again["alerts"] == [wb.ALERT_APP_P99] and again["raised"] == []
    assert first["workers"]["ecomsbd-web"] == {
        "requests": 1000,
        "cpu_p50_ms": 3.0,
        "cpu_p99_ms": 80.0,
        "exceeded": 0,
    }
    assert first["requests"] == 1005 and first["days_missing"] == 0
    alerts = [r for r in caplog.records if r.getMessage() == "ops alert: cloudflare workers budget"]
    assert len(alerts) == 1 and alerts[0].levelno == logging.ERROR
    assert "t0ken" not in caplog.text
