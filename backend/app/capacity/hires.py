"""V6 quota and growth projection (spec §1.4, Appendix A.5, H6 "quota/load tests").

``PYTHONPATH=backend python -m app.capacity.hires --live 1000 --channels 2000``

* **YouTube units a day.** Snapshots: every post is read on the schedule of
  :mod:`app.metrics.schedule` (``readings_per_post``) over its life (publish to recheck);
  ``metrics_snapshot`` runs 48 times a day and reads each run's due posts 50 ids a unit,
  one call per reading purpose at least. Portfolio: ``portfolio_sync`` spends three units
  a channel (counts, recent items, their stats) and leaves ``PORTFOLIO_RESERVE_UNITS`` of
  the 2,000-unit share for the day's channel adds, so it refreshes 500 channels a night,
  the oldest reading first; more channels are refreshed every few nights instead.
* **Database growth** of the V6 tables per day, with the estimator of
  :mod:`app.capacity.sizes`, and what ``metrics_retention`` keeps.

Projections from stated assumptions (:class:`HireActivity`, ``--set name=value``), not
measurements: the pilot replaces them with real numbers.
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Sequence
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime
from typing import Any

from app.metrics.schedule import schedule_for
from app.social.quota import PORTFOLIO_RESERVE_UNITS, PURPOSE_BUDGETS

__all__ = ["PORTFOLIO_UNITS_PER_CHANNEL", "HireActivity", "project", "readings_per_post", "render"]

PORTFOLIO_UNITS_PER_CHANNEL = 3
SNAPSHOT_RUNS_PER_DAY = 48
#: Reading purposes a run may meet at once (live check, schedule, settle, recheck).
PURPOSES_PER_RUN = 4
BATCH = 50


@dataclass(frozen=True)
class HireActivity:
    """Per day unless said otherwise."""

    #: Posts read by the API at any moment (published, not past their recheck).
    live: int = 1000
    #: Proven channels whose portfolio the nightly job refreshes.
    channels: int = 2000
    #: Days from publishing to the settle day (FLAT/CPM default 7).
    settle_days: int = 7
    recheck_days: int = 30
    campaigns: float = 20
    bids_per_campaign: float = 12
    hire_events_per_hire: float = 14
    portfolio_new_per_channel: float = 0.3


def readings_per_post(settle_days: int = 7, recheck_days: int = 30) -> int:
    published = datetime(2026, 1, 1, tzinfo=UTC)
    terms = {"model": "FLAT", "price_paisa": 100_000, "settle_days": settle_days}
    return len(schedule_for(terms, published, recheck_days=recheck_days).times)


def youtube(a: HireActivity) -> dict[str, Any]:
    life = a.settle_days + a.recheck_days
    readings = readings_per_post(a.settle_days, a.recheck_days)
    per_day = a.live * readings / life
    # Each run: its due posts in calls of 50, at least one call per purpose present.
    per_run = per_day / SNAPSHOT_RUNS_PER_DAY
    snapshot_units = SNAPSHOT_RUNS_PER_DAY * min(
        PURPOSES_PER_RUN + math.ceil(per_run / BATCH), max(1, math.ceil(per_run))
    )
    share = PURPOSE_BUDGETS["portfolio"] - PORTFOLIO_RESERVE_UNITS
    nightly = share // PORTFOLIO_UNITS_PER_CHANNEL
    return {
        "readings_per_post": readings,
        "post_life_days": life,
        "readings_per_day": round(per_day),
        "snapshot_units_per_day": snapshot_units,
        "snapshot_budget": PURPOSE_BUDGETS["snapshots"],
        # A.5: one call reads 50 posts, so a day's 3,000 units read up to 150,000.
        "max_live_posts": PURPOSE_BUDGETS["snapshots"] * BATCH * life // readings,
        "portfolio_units_per_night": min(share, a.channels * PORTFOLIO_UNITS_PER_CHANNEL),
        "channels_per_night": min(a.channels, nightly),
        "portfolio_every_nights": max(1, math.ceil(a.channels / nightly)),
    }


def database(a: HireActivity) -> dict[str, Any]:
    import app.models  # noqa: F401 - registers every table
    from app.capacity.sizes import estimate_all
    from app.db.base import Base

    hires = a.campaigns * a.bids_per_campaign / 4  # a quarter of bids hired
    yt = youtube(a)
    rows = {
        "metric_snapshots": yt["readings_per_day"],
        "hire_events": hires * a.hire_events_per_hire,
        "hire_campaign_bids": a.campaigns * a.bids_per_campaign,
        "hires": hires,
        "hire_deliverables": hires,
        "hire_draft_notes": hires * 2,
        "hire_settlements": hires,
        "hire_campaigns": a.campaigns,
        "portfolio_items": a.channels * a.portfolio_new_per_channel,
    }
    sizes = estimate_all(Base.metadata, list(rows))
    tables = {
        name: {
            "rows_per_day": round(count, 1),
            "bytes_per_row": sizes[name].total,
            "mb_per_day": round(count * sizes[name].total / 1_048_576, 3),
        }
        for name, count in rows.items()
    }
    total = sum(t["mb_per_day"] for t in tables.values())
    # metrics_retention: dense 30 days, then the settle and recheck readings only.
    dense = 30 * tables["metric_snapshots"]["mb_per_day"]
    return {"tables": tables, "mb_per_day": round(total, 3), "snapshots_dense_mb": round(dense, 1)}


def project(a: HireActivity) -> dict[str, Any]:
    return {"activity": a.__dict__, "youtube": youtube(a), "database": database(a)}


def render(report: dict[str, Any]) -> str:
    y, d = report["youtube"], report["database"]
    lines = [
        f"YouTube snapshots: {y['readings_per_day']:,} readings/day "
        f"({y['readings_per_post']} a post over {y['post_life_days']} days) = "
        f"{y['snapshot_units_per_day']:,} units of {y['snapshot_budget']:,}; "
        f"the share reads up to {y['max_live_posts']:,} live posts",
        f"YouTube portfolio: {y['portfolio_units_per_night']:,} units a night, "
        f"{y['channels_per_night']:,} channels a night, each refreshed every "
        f"{y['portfolio_every_nights']} night(s)",
        "",
        "| table | rows/day | bytes/row | MB/day |",
        "|---|---|---|---|",
    ]
    for name, t in d["tables"].items():
        lines.append(
            f"| {name} | {t['rows_per_day']:,} | {t['bytes_per_row']} | {t['mb_per_day']} |"
        )
    lines.append(
        f"\nV6 total {d['mb_per_day']} MB/day; readings kept dense for 30 days "
        f"about {d['snapshots_dense_mb']} MB"
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="V6 quota and database projection")
    parser.add_argument("--live", type=int, default=HireActivity.live)
    parser.add_argument("--channels", type=int, default=HireActivity.channels)
    parser.add_argument("--set", action="append", default=[], help="name=value")
    args = parser.parse_args(argv)
    activity = replace(HireActivity(), live=args.live, channels=args.channels)
    known = {f.name: f.type for f in fields(HireActivity)}
    for assignment in args.set:
        name, _, value = assignment.partition("=")
        if name not in known:
            parser.error(f"unknown --set {name}")
        number = float(value)
        typed: Any = int(number) if known[name] in (int, "int") else number
        activity = replace(activity, **{name: typed})
    print(render(project(activity)))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
