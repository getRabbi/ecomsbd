"""STEP 4 (2026-12-11): the daily read-only check of the Cloudflare Workers
Free plan (docs/build/PROGRESS_SITE.md, "WP Static public site").

ecomsbd.com is static files on the ``ecomsbd-site`` Worker and app.ecomsbd.com
the Next app on ``ecomsbd-web``, both on the Workers Free plan: 100,000
requests a day for the account and 10 ms of CPU per request (a Worker that
stays above it answers error 1102). Once a day this reads Cloudflare's
analytics for the last seven full UTC days (GraphQL
``workersInvocationsAdaptive``, read-only) and raises an ops alert, the same
way as the database size guard (an ERROR log, which reaches Sentry, once a BDT
day per code), when (operator 2026-12-11):

* ``ERRORS_1102``, the primary signal: one Worker answered error 1102
  (``exceededResources``) on two or more of the seven days. The 1102 count per
  Worker per day is in every run's log line;
* ``REQUESTS``: the account's Workers served more than 70,000 requests
  yesterday.

CPU p50/p99 per Worker are logged as information only: at low traffic a few
isolate start-ups (100–150 ms each) hold p99 above 10 ms without any 1102.
Those alerts persisting are the paid-plan triggers. Off until
``CLOUDFLARE_ANALYTICS_TOKEN`` is set (a token with "Account Analytics: Read"
only). Such a token cannot list accounts, so the account is
``CLOUDFLARE_ANALYTICS_ACCOUNT_ID`` (else ``CLOUDFLARE_ACCOUNT_ID``, else the
token's only account).

``python -m app.site.workers_budget`` prints the seven days (any token).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import httpx

from app.common.cache import get_cache
from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger("app.site.workers_budget")

API = "https://api.cloudflare.com/client/v4"
DAYS = 7
REQUESTS_ALERT = 70_000
#: Days of the week on which one Worker answered any 1102.
ERROR_DAYS_ALERT = 2
ALERT_KEY = "ops:workers-budget:{code}:{day}"

ALERT_REQUESTS = "REQUESTS"
ALERT_1102 = "ERRORS_1102"

_QUERY = """query($a: String!, $s: Time!, $u: Time!) { viewer { accounts(filter: {accountTag: $a}) {
  all: workersInvocationsAdaptive(limit: 100, filter: {datetime_geq: $s, datetime_lt: $u}) {
    dimensions { scriptName }
    sum { requests }
    quantiles { cpuTimeP50 cpuTimeP99 }
  }
  limited: workersInvocationsAdaptive(limit: 100,
      filter: {datetime_geq: $s, datetime_lt: $u, status: "exceededResources"}) {
    dimensions { scriptName }
    sum { requests }
  }
} } }"""


@dataclass(frozen=True)
class WorkerDay:
    """One Worker on one UTC day."""

    requests: int
    cpu_p50_ms: float
    cpu_p99_ms: float
    exceeded: int = 0


@dataclass
class Day:
    day: date
    workers: dict[str, WorkerDay] = field(default_factory=dict)
    #: The query for this day failed (a gap in the data, not a zero).
    missing: bool = False

    @property
    def requests(self) -> int:
        return sum(w.requests for w in self.workers.values())

    @property
    def exceeded(self) -> int:
        return sum(w.exceeded for w in self.workers.values())


def exceeded_by_worker(days: list[Day]) -> dict[str, dict[str, int]]:
    """The 1102 count per Worker per day (``{worker: {day: count}}``), every
    Worker seen in the week and every day with data; a day without data is left
    out, never counted as zero."""
    names = sorted({name for d in days if not d.missing for name in d.workers})
    return {
        name: {
            d.day.isoformat(): (d.workers[name].exceeded if name in d.workers else 0)
            for d in days
            if not d.missing
        }
        for name in names
    }


def days_with_1102(days: list[Day]) -> dict[str, int]:
    """Per Worker: on how many of the days it answered any 1102 (only Workers
    with at least one such day)."""
    counts = {
        name: sum(1 for n in per_day.values() if n > 0)
        for name, per_day in exceeded_by_worker(days).items()
    }
    return {name: n for name, n in counts.items() if n}


def evaluate(days: list[Day]) -> list[str]:
    """The alerts the days (oldest first, yesterday last) call for."""
    alerts: list[str] = []
    if any(n >= ERROR_DAYS_ALERT for n in days_with_1102(days).values()):
        alerts.append(ALERT_1102)
    if days and not days[-1].missing and days[-1].requests > REQUESTS_ALERT:
        alerts.append(ALERT_REQUESTS)
    return alerts


def parse_day(day: date, data: dict[str, Any]) -> Day:
    """One day's GraphQL answer → per Worker requests, CPU and 1102 count."""
    account = ((data.get("viewer") or {}).get("accounts") or [{}])[0]
    exceeded = {
        row["dimensions"]["scriptName"]: int(row["sum"]["requests"])
        for row in account.get("limited") or []
    }
    out = Day(day=day)
    for row in account.get("all") or []:
        name = row["dimensions"]["scriptName"]
        out.workers[name] = WorkerDay(
            requests=int(row["sum"]["requests"]),
            cpu_p50_ms=float(row["quantiles"]["cpuTimeP50"]) / 1000,
            cpu_p99_ms=float(row["quantiles"]["cpuTimeP99"]) / 1000,
            exceeded=exceeded.get(name, 0),
        )
    return out


async def _account(client: httpx.AsyncClient, token: str) -> str:
    settings = get_settings()
    configured = settings.cloudflare_analytics_account_id or settings.cloudflare_account_id
    if configured:
        return configured
    response = await client.get(f"{API}/accounts", headers={"Authorization": f"Bearer {token}"})
    response.raise_for_status()
    accounts = response.json().get("result") or []
    if len(accounts) != 1:
        raise ValueError(
            f"the token sees {len(accounts)} accounts: set CLOUDFLARE_ANALYTICS_ACCOUNT_ID"
        )
    return str(accounts[0]["id"])


async def fetch_days(
    token: str, *, today: date, client: httpx.AsyncClient | None = None
) -> list[Day]:
    """The last ``DAYS`` full UTC days before ``today``, oldest first. A day
    whose query fails is kept as ``missing``."""
    own = client is None
    http = client or httpx.AsyncClient(timeout=30)
    try:
        account = await _account(http, token)
        days: list[Day] = []
        for back in range(DAYS, 0, -1):
            day = today - timedelta(days=back)
            start = datetime.combine(day, time(), tzinfo=UTC)
            variables = {
                "a": account,
                "s": start.isoformat().replace("+00:00", "Z"),
                "u": (start + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            }
            try:
                response = await http.post(
                    f"{API}/graphql",
                    json={"query": _QUERY, "variables": variables},
                    headers={"Authorization": f"Bearer {token}"},
                )
                response.raise_for_status()
                body = response.json()
                if body.get("errors") or not body.get("data"):
                    raise ValueError(str(body.get("errors"))[:200])
                days.append(parse_day(day, body["data"]))
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                log.warning(
                    "workers budget: no data for a day",
                    extra={"day": day.isoformat(), "error": str(exc)[:200]},
                )
                days.append(Day(day=day, missing=True))
        return days
    finally:
        if own:
            await http.aclose()


def summary(days: list[Day]) -> dict[str, Any]:
    """For the log line: the week's 1102 count per Worker per day (the primary
    signal), then yesterday per Worker (requests, and CPU as information)."""
    last = days[-1] if days else None
    return {
        "day": last.day.isoformat() if last else None,
        "exceeded_by_worker": exceeded_by_worker(days),
        "days_with_1102": days_with_1102(days),
        "requests": last.requests if last and not last.missing else None,
        "workers": {
            name: {
                "requests": w.requests,
                "exceeded": w.exceeded,
                "cpu_p50_ms": round(w.cpu_p50_ms, 2),
                "cpu_p99_ms": round(w.cpu_p99_ms, 2),
            }
            for name, w in (last.workers.items() if last and not last.missing else [])
        },
        "days_missing": sum(1 for d in days if d.missing),
    }


async def _ops_alert(code: str, today: date, **facts: Any) -> bool:
    """At most once a BDT day per code (every run when Redis is down: better
    twice than never)."""
    try:
        first = await get_cache().set_if_absent(
            ALERT_KEY.format(code=code, day=today.isoformat()), "1", ttl_seconds=26 * 3600
        )
    except Exception:
        first = True
    if first:
        # ERROR reaches Sentry: the operator's signal (docs: "Paid-plan triggers").
        log.error("ops alert: cloudflare workers budget", extra={"alert": code, **facts})
    return first


async def workers_budget_check(
    ctx: dict[str, Any] | None = None, *, client: httpx.AsyncClient | None = None
) -> dict[str, Any]:
    """The daily job (worker cron). Returns what it saw and raised."""
    from app.core.clock import business_date

    token = get_settings().cloudflare_analytics_token
    if token is None:
        return {"state": "NOT_CONFIGURED"}
    days = await fetch_days(token.get_secret_value(), today=datetime.now(UTC).date(), client=client)
    facts = summary(days)
    log.info("workers budget", extra=facts)
    alerts = evaluate(days)
    raised = [code for code in alerts if await _ops_alert(code, business_date(), **facts)]
    return {**facts, "alerts": alerts, "raised": raised}


def _print(days: list[Day]) -> None:
    for d in days:
        if d.missing:
            print(f"{d.day}  (no data)")
            continue
        parts = [
            f"{name} {w.requests} req p50 {w.cpu_p50_ms:.2f} p99 {w.cpu_p99_ms:.2f} ms 1102 {w.exceeded}"
            for name, w in sorted(d.workers.items())
        ]
        print(f"{d.day}  total {d.requests}  " + " | ".join(parts))
    print("days with 1102 per Worker:", days_with_1102(days) or "none")
    print("alerts:", evaluate(days) or "none")


if __name__ == "__main__":
    settings = get_settings()
    if settings.cloudflare_analytics_token is None:
        raise SystemExit("CLOUDFLARE_ANALYTICS_TOKEN is not set")
    _print(
        asyncio.run(
            fetch_days(
                settings.cloudflare_analytics_token.get_secret_value(),
                today=datetime.now(UTC).date(),
            )
        )
    )
