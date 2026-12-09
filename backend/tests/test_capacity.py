"""V5 WP-M7.1: load and budget tools (``app/capacity``).

* Row sizes: every width hint names a real column; the estimate is in the
  range PostgreSQL gives such rows.
* Projection: every table it writes exists; the sample arithmetic matches the
  WP-M5.1 60k-impression test; budget, levers and Worker numbers add up; the
  public network does not prefetch (its multiplier is 0).
* Load runner: production hosts refused; writes need ``--allow-writes``; a short
  staged run through the real application measures the public reads.
* Bench: remote databases refused; every V5 cron in the worker is benched;
  the budget verdict.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

import app.models  # noqa: F401 - registers every table
from app.capacity import bench, projection
from app.capacity.load import (
    LoadConfig,
    ProductionRefusedError,
    Stage,
    check_target,
    parse_stages,
    percentile,
    refuse_production,
    run_load,
)
from app.capacity.sizes import WIDTH_HINTS, estimate
from app.db.base import Base
from tests.test_market_deals import _live
from tests.test_market_supply import (  # noqa: F401  (fixture)
    _project,
    _seller,
    market_flags,
)

WORKER_MAIN = Path(__file__).resolve().parents[1] / "app" / "worker" / "main.py"


# ------------------------------------------------------------------ sizes ---


def test_every_width_hint_names_a_real_column() -> None:
    for table, column in WIDTH_HINTS:
        assert table in Base.metadata.tables, table
        assert column in Base.metadata.tables[table].c, f"{table}.{column}"


def test_row_estimates_are_in_postgres_range() -> None:
    sample = estimate(Base.metadata.tables["discovery_samples"])
    # 13 columns, a ~180-byte feature list, three indexes.
    assert 300 <= sample.total <= 700
    click = estimate(Base.metadata.tables["market_link_clicks"])
    assert 300 <= click.total <= 800
    counters = estimate(Base.metadata.tables["discovery_item_daily"])
    assert counters.churn > 1  # updated by every rollup


# ------------------------------------------------------------- projection ---


def test_projection_tables_exist_and_samples_match_the_rollup_rule() -> None:
    activity = projection.Activity()
    for write in projection.table_writes(activity):
        assert write.table in Base.metadata.tables, write.table
    # WP-M5.1: a 60,000-impression day with 600 opens and 20 takes keeps every
    # positive (620) and ~5% of the negatives (~3,000).
    day = projection.Activity(impressions=60_000, open_rate=0.01, take_rate=1 / 30)
    assert 3_550 <= day.samples <= 3_700


def test_projection_budget_levers_and_workers_add_up() -> None:
    report = projection.run(current_mb=150)
    one_k = report["db"][0]
    assert one_k["dac"] == 1_000
    market = one_k["groups"][projection.MARKET]
    assert report["budget"]["market_mb_per_day"] == market["mb_per_day"]
    assert report["budget"]["within"] is (market["mb_per_day"] <= projection.BUDGET_MB_PER_DAY)
    # Linear in creators: the budget's own figure is consistent.
    most = report["budget"]["max_dac_within"]
    per_dac = market["mb_per_day"] / 1_000
    assert most * per_dac <= projection.BUDGET_MB_PER_DAY < (most + 2) * per_dac
    # Retention never adds growth; D1 as a whole saves the most.
    levers = {lever["lever"]: lever for lever in report["levers"]}
    before = levers["before_d1"]["market_mb_after_365d"]
    for lever in report["levers"]:
        assert lever["market_mb_after_365d"] <= before
    assert levers["all_levers"]["max_dac_for_a_year"] >= levers["before_d1"]["max_dac_for_a_year"]
    # Retained tables stop at their retention (D1: clicks 35 days).
    clicks = next(t for t in one_k["tables"] if t["table"] == "market_link_clicks")
    assert clicks["retention_days"] == 35
    assert clicks["mb_after"][365] == clicks["mb_after"][90]
    # Counters past 180 days become monthly rows (about 1/30 of the daily rows).
    daily = next(t for t in one_k["tables"] if t["table"] == "discovery_item_daily")
    monthly = next(t for t in one_k["tables"] if t["table"] == "discovery_item_monthly")
    assert daily["retention_days"] == 180 and monthly["retention_days"] is None
    assert 0 < monthly["rows_per_day"] < daily["rows_per_day"] / 20
    workers = report["workers"][0]
    assert workers["total"] == sum(workers["requests"].values())
    assert workers["fits_free_plan"] is (workers["total"] <= projection.WORKERS_FREE_REQUESTS)
    # The public network does not prefetch (WP-M7.1 prefetch={false}); with
    # prefetching the same creators would cost many more requests.
    assert projection.WebTraffic().prefetches_per_public_view == 0
    prefetching = projection.project_workers(
        1_000, projection.Activity(), projection.WebTraffic(prefetches_per_public_view=12)
    )
    assert prefetching["total"] > workers["total"]
    assert "Database growth" in projection.render(report)


def test_projection_overrides_from_the_command_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert projection.main(["--set", "clicks=5", "--json"]) == 0
    out = capsys.readouterr().out
    assert '"clicks": 5.0' in out


def _sizes() -> dict[str, Any]:
    from app.capacity.sizes import estimate_all

    names = [w.table for w in projection.table_writes(projection.Activity())]
    return estimate_all(Base.metadata, names)


def test_projection_limits_with_and_without_retention(capsys: pytest.CaptureFixture[str]) -> None:
    """WP-M7.1 follow-up: the measured size and baseline are inputs; each scale
    with D1 retention reaches the limits no sooner than with nothing deleted."""
    args = ["--current-mb", "28", "--measured-on", "2026-12-06", "--baseline-mb-per-day", "0.33"]
    assert projection.main([*args, "--dac", "50,1000", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["current_mb"] == 28 and report["measured_on"] == "2026-12-06"
    rows = {(r["dac"], r["retention"]): r for r in report["limits"]}
    assert set(rows) == {(50, "without"), (50, "with"), (1000, "without"), (1000, "with")}
    for dac in (50, 1000):
        without, with_ = rows[(dac, "without")], rows[(dac, "with")]
        assert with_["mb_per_day_steady"] <= without["mb_per_day_steady"]
        assert (with_["days_to_hard"] or 10**6) >= (without["days_to_hard"] or 10**6)
        assert with_["days_to_soft"] is None or with_["days_to_soft"] <= (
            with_["days_to_hard"] or 10**6
        )
    # More creators fill the database sooner.
    assert (rows[(1000, "with")]["days_to_hard"] or 10**6) < (
        rows[(50, "with")]["days_to_hard"] or 10**6
    )
    # No creators: only the baseline grows (422 MB / 0.33 MB a day).
    empty = projection.limits_table([0], projection.Activity(), _sizes(), 28.0, 0.33)
    assert {r["days_to_hard"] for r in empty} == {math.ceil((450 - 28) / 0.33)}
    assert projection.main([*args]) == 0
    assert "days to 450 MB" in capsys.readouterr().out


# ------------------------------------------------------------------- load ---


@pytest.mark.parametrize(
    "url",
    ["https://api.ecomsbd.com", "https://ecomsbd.com/go/x", "https://APP.ecomsbd.com."],
)
def test_load_refuses_production(url: str) -> None:
    with pytest.raises(ProductionRefusedError):
        refuse_production(url)
    with pytest.raises(ProductionRefusedError):
        LoadConfig(api="http://localhost:8000", web=url, scenarios=("public_pages",)).validate()


def test_load_config_rules() -> None:
    refuse_production("https://ecomsbd-api--staging.code.run", "http://127.0.0.1:8000")
    assert parse_stages("2:30, 5:60") == [Stage(2, 30.0), Stage(5, 60.0)]
    with pytest.raises(ValueError):
        parse_stages("0:10")
    go = LoadConfig(api="http://localhost", scenarios=("go",), listing_slug="x", link_code="c")
    with pytest.raises(ValueError, match="allow-writes"):
        go.validate()
    with pytest.raises(ValueError, match="TOKENS"):
        LoadConfig(api="http://localhost", scenarios=("feed",)).validate()
    assert percentile([5, 1, 3, 2, 4], 50) == 3
    assert percentile([float(i) for i in range(1, 101)], 95) == 95
    assert check_target("go", {"p95_ms": 120.0, "error_rate": 0.0}) == "PASS"
    assert check_target("feed_hit", {"p95_ms": 120.0, "error_rate": 0.0}) == "FAIL"
    assert check_target("go", {"p95_ms": 10.0, "error_rate": 0.2}) == "FAIL (errors)"


@pytest.mark.usefixtures("market_flags")
async def test_staged_load_through_the_application(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pydantic import SecretStr

    from app.core.config import get_settings

    key = "l" * 40
    monkeypatch.setattr(get_settings(), "market_link_hmac_key", SecretStr(key))
    shop = await _seller(client)
    listing = await _live(client, shop)
    await _project(listing["id"])
    with pytest.raises(ValueError, match="HMAC"):
        LoadConfig(
            api="http://testserver", scenarios=("landing",), listing_slug=listing["slug"]
        ).validate()
    config = LoadConfig(
        api="http://testserver",
        stages=[Stage(2, 0.4), Stage(4, 0.4)],
        scenarios=("public_api", "landing"),
        listing_slug=listing["slug"],
        hmac_key=key,
    )
    report = await run_load(config, transport=client._transport)
    assert [s["concurrency"] for s in report["stages"]] == [2, 4]
    last = report["stages"][-1]["scenarios"]
    assert last["public_api"]["requests"] > 0
    assert last["public_api"]["statuses"].keys() <= {"200", "429"}
    # Honeypot landing posts: answered, nothing kept; the per-address hourly
    # limit (5) shows up as 429s from one address, counted not hidden.
    landing = last["landing"]
    assert set(landing["statuses"]) <= {"201", "404", "429"}
    assert landing["error_rate"] == 0
    assert report["verdict"]["public_api"] in {"PASS", "FAIL"}


# ------------------------------------------------------------------ bench ---


def test_bench_refuses_remote_databases() -> None:
    bench.refuse_remote("sqlite+aiosqlite:///bench.db", "local")
    bench.refuse_remote("postgresql+asyncpg://u:p@localhost:5432/x", "test")
    with pytest.raises(RuntimeError):
        bench.refuse_remote("postgresql+asyncpg://u:p@db.supabase.co:5432/postgres", "local")
    with pytest.raises(RuntimeError):
        bench.refuse_remote("sqlite+aiosqlite:///bench.db", "staging")


def test_bench_covers_every_v5_cron() -> None:
    source = WORKER_MAIN.read_text(encoding="utf-8")
    crons = set(re.findall(r"cron\(\s*([a-z_]+)", source))
    prefixes = ("market_", "discovery_", "commissions_")
    v5 = {name for name in crons if name.startswith(prefixes)}
    # V6 jobs are benched too (WP-H6.5, ``test_hire_capacity``); every job is a real cron.
    assert v5 == {name for name in bench.JOBS if name.startswith(prefixes)}
    assert set(bench.JOBS) <= crons
    assert set(bench.NIGHTLY) <= set(bench.JOBS)


def test_bench_verdict() -> None:
    def row(job: str, seconds: float, peak: float, error: str | None = None) -> dict[str, Any]:
        return {"job": job, "seconds": seconds, "peak_mb": peak, "rows_changed": {}, "error": error}

    good = [row("discovery_stats_nightly", 30, 150), row("market_digest", 5, 140)]
    assert bench.check_budgets(good, 200)["pass"] is True
    heavy = [*good, row("discovery_neighbors_nightly", 40, 260)]
    verdict = bench.check_budgets(heavy, 200)
    assert verdict["over_memory"] == ["discovery_neighbors_nightly"]
    assert verdict["pass"] is False
    slow = [row(name, 3_000, 150) for name in bench.NIGHTLY]
    assert bench.check_budgets(slow, 200)["nightly_within_window"] is False
    assert bench.check_budgets([row("x", 1, 1, "boom")], 200)["failed"] == ["x"]
