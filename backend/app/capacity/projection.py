"""Database growth and Worker requests for 1k / 5k / 10k daily active creators.

``python -m app.capacity.projection [--measure DSN] [--current-mb N]
[--measured-on DATE] [--baseline-mb-per-day N] [--dac 50,83,300,1000] [--json]``

V5 spec §1.7: market + discovery growth ≤ 2 MB/day at 1,000 daily active
creators (DAC) on the 500 MB Supabase database, and the web Worker on the
Cloudflare free plan (100,000 requests a day). The spec gives the impressions
(60 a day, A.14) and the sampling rule; every other rate is an assumption in
:class:`Activity` / :class:`WebTraffic`, named so the operator can replace it
with what the pilot measures (``--set clicks=35``).

Rows per day come from the code that writes them (each entry in
:func:`table_writes` names it); bytes per row from :mod:`app.capacity.sizes`.
Tables pruned by ``market_retention_prune`` stop growing after their retention
(the WP-M7.1 follow-up D1 periods, :data:`D1_RETENTION`); the rest grow for
ever. ``--current-mb`` is today's measured size and ``--baseline-mb-per-day``
the growth of everything else (the sellers' own use, measured between two
readings); the limits table shows each scale with D1 retention and without any
(``MARKET_RETENTION_DRY_RUN`` left on: nothing is deleted).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, fields, replace
from typing import Any

from app.capacity.sizes import RowSize, estimate_all, measure

__all__ = [
    "BUDGET_MB_PER_DAY",
    "SCALES",
    "WORKERS_FREE_REQUESTS",
    "Activity",
    "TableWrite",
    "WebTraffic",
    "project_db",
    "project_workers",
    "table_writes",
]

SCALES = (1_000, 5_000, 10_000)
#: WP-M7.1 follow-up: the pilot (50), the old budget's limit (83), and two steps up.
LIMIT_SCALES = (50, 83, 300, 1_000)
#: §1.7: market + discovery growth at 1,000 daily active creators.
BUDGET_MB_PER_DAY = 2.0
BUDGET_DAC = 1_000
DB_LIMIT_MB = 500
GUARD_LIMITS_MB = {"SOFT": 350, "CUT": 400, "HARD": 450}
#: Cloudflare Workers free plan: requests a day across the account's Workers.
WORKERS_FREE_REQUESTS = 100_000
MB = 1024 * 1024

MARKET = "market"  # V5 tables (and the outbox rows V5 topics add)
SHOP = "shop"  # the sellers' own order tables, fed by creator-driven orders


@dataclass(frozen=True, slots=True)
class Activity:
    """One daily active creator's day. Spec values first, then assumptions."""

    impressions: float = 60.0  # spec A.14
    neg_rate: float = 0.05  # DISCOVERY_NEG_SAMPLE_RATE (§4.3)
    sample_retention_days: int = 45  # DISCOVERY_SAMPLE_RETENTION_DAYS
    open_rate: float = 0.01  # opens per impression (WP-M5.1 60k-day test: 600 / 60,000)
    take_rate: float = 1 / 30  # takes per open (same test: 20 / 600)
    saves: float = 0.3
    hides: float = 0.1
    shares: float = 0.5  # share_click + copy_link + copy_caption
    follows: float = 0.05
    applies: float = 0.01  # APPROVAL-mode requests
    messages: float = 2.0  # deal-chat messages, both sides
    clicks: float = 20.0  # /go clicks from the creator's posts
    click_to_order: float = 0.02  # landing-form orders per click
    other_orders: float = 0.1  # promo code, seller tag, approved claim
    delivered_rate: float = 0.70  # the advisor's default (§3.8)
    live_listings_per_creator: float = 0.5
    new_listings_per_creator: float = 0.02
    surfaces_per_listing: float = 3.0  # for_you / trending / new / search / similar …
    notifications: float = 2.0  # in-app rows (push cap 3)
    statements_per_week: float = 1.0  # DIRECT statements per active pair

    @property
    def opens(self) -> float:
        return self.impressions * self.open_rate

    @property
    def takes(self) -> float:
        return self.opens * self.take_rate

    @property
    def landing_orders(self) -> float:
        return self.clicks * self.click_to_order

    @property
    def orders(self) -> float:
        return self.landing_orders + self.other_orders

    @property
    def delivered(self) -> float:
        return self.orders * self.delivered_rate

    @property
    def samples(self) -> float:
        """Every positive, negatives at ``neg_rate`` (``app/discovery/rollup.fold``)."""
        opens, takes = self.opens, self.takes
        return opens + takes + self.neg_rate * ((self.impressions - opens) + (opens - takes))


#: WP-M7.1 follow-up D1 (operator decision 2026-12-06), the settings' defaults.
D1_RETENTION: dict[str, int] = {
    "outbox_events": 30,
    "market_link_clicks": 35,
    "discovery_item_daily": 180,
    "notifications": 90,
}
#: The prunes before D1 (WP-M2.3 / M5.1): clicks 90 days; samples and
#: interactions as now; outbox, notifications and counters for ever.
BEFORE_D1: dict[str, int | None] = {
    "outbox_events": None,
    "market_link_clicks": 90,
    "discovery_item_daily": None,
    "notifications": None,
}


@dataclass(frozen=True, slots=True)
class TableWrite:
    table: str
    rows: float  # per daily active creator per day
    retention_days: int | None  # None: kept for ever
    group: str
    source: str


def table_writes(a: Activity) -> list[TableWrite]:
    """Rows each table gains per daily active creator per day."""
    d = a.delivered_rate
    transitions = a.orders * (d * 6 + (1 - d) * 3)  # TRACKED…SETTLED, or …VOID
    statements = a.statements_per_week / 7
    entries = statements * 2  # DIRECT: issue + settle (market_ledger/statements.py)
    outcome_events = a.orders * 3  # order.created, shipped, delivered/returned fan-out
    daily_counters = a.live_listings_per_creator * (a.surfaces_per_listing + 1) + 1
    return [
        TableWrite(
            "discovery_samples",
            a.samples,
            a.sample_retention_days,
            MARKET,
            "discovery/rollup.fold: positives + w × negatives",
        ),
        TableWrite(
            "discovery_item_daily",
            daily_counters,
            D1_RETENTION["discovery_item_daily"],
            MARKET,
            "discovery/rollup: (day, listing, surface) + all + creator row; D1: 180 days",
        ),
        TableWrite(
            "discovery_item_monthly",
            daily_counters / 30,
            None,
            MARKET,
            "market/retention: daily counters past 180 days, one row per month",
        ),
        TableWrite(
            "discovery_interactions",
            a.saves + a.hides + a.shares + a.follows + a.applies + a.takes,
            180,
            MARKET,
            "discovery endpoints + rollup shares; 180-day prune",
        ),
        TableWrite(
            "discovery_embeddings",
            a.new_listings_per_creator,
            None,
            MARKET,
            "discovery/jobs.discovery_embed: one per listing (updated in place)",
        ),
        TableWrite(
            "market_link_clicks",
            a.clicks,
            D1_RETENTION["market_link_clicks"],
            MARKET,
            "market/links.resolve_go; D1: 35-day prune",
        ),
        TableWrite(
            "market_today_cards",
            0.1,
            3,
            MARKET,
            "market/today: posted cards, a guess; deleted two days after their 24 hours",
        ),
        TableWrite(
            "creator_intro_videos",
            0.01,
            None,
            MARKET,
            "creator_profiles/intro: one row per creator, updated in place; a guess",
        ),
        TableWrite(
            "creator_intro_reports",
            0.001,
            None,
            MARKET,
            "creator_profiles/intro: deleted with the video they are about; a guess",
        ),
        TableWrite("market_contracts", a.takes, None, MARKET, "market/contracts: one per take"),
        TableWrite(
            "market_tracking_links", a.takes, None, MARKET, "market/links: one per contract"
        ),
        TableWrite("market_promo_codes", a.takes, None, MARKET, "market/links: one per contract"),
        TableWrite("market_threads", a.takes, None, MARKET, "market/threads: at most one per pair"),
        TableWrite(
            "market_applications", a.applies, None, MARKET, "market/contracts: APPROVAL mode"
        ),
        TableWrite("market_messages", a.messages, None, MARKET, "market/threads.send"),
        TableWrite("market_listings", a.new_listings_per_creator, None, MARKET, "market/listings"),
        TableWrite(
            "market_public_listings",
            a.new_listings_per_creator,
            None,
            MARKET,
            "market/projections (one per live listing)",
        ),
        TableWrite("market_order_attributions", a.orders, None, MARKET, "attribution/service"),
        TableWrite(
            "market_commissions", a.orders, None, MARKET, "commissions/service: one per attribution"
        ),
        TableWrite(
            "market_commission_transitions",
            transitions,
            None,
            MARKET,
            "commissions/service._event: one per state change",
        ),
        TableWrite(
            "market_statements", statements, None, MARKET, "market_ledger/statements (weekly)"
        ),
        TableWrite("market_journal_entries", entries, None, MARKET, "market_ledger/statements"),
        TableWrite("market_journal_lines", entries * 3, None, MARKET, "market_ledger/service.post"),
        TableWrite(
            "notifications",
            a.notifications,
            D1_RETENTION["notifications"],
            MARKET,
            "market/notify + discovery/notify; D1: 90 days",
        ),
        TableWrite(
            "outbox_events",
            a.messages
            + transitions
            + outcome_events
            + a.takes * 2
            + a.new_listings_per_creator * 3,
            D1_RETENTION["outbox_events"],
            MARKET,
            "common/outbox.enqueue: V5 topics; D1: DONE rows 30 days",
        ),
        TableWrite("orders", a.orders, None, SHOP, "intake → chat_orders → orders"),
        TableWrite("order_items", a.orders * 1.2, None, SHOP, "orders"),
        TableWrite("customers", a.orders * 0.8, None, SHOP, "new customers"),
        TableWrite("consignments", a.orders * 0.95, None, SHOP, "booking"),
        TableWrite(
            "chat_messages", a.landing_orders, None, SHOP, "intake.capture (MARKET_LANDING)"
        ),
        TableWrite("chat_order_drafts", a.landing_orders, None, SHOP, "chat_orders worker"),
    ]


@dataclass(slots=True)
class TableProjection:
    table: str
    group: str
    bytes_per_row: int
    measured: bool
    rows_per_day: float
    mb_per_day: float
    retention_days: int | None
    mb_after: dict[int, float] = field(default_factory=dict)


HORIZONS = (30, 90, 180, 365)


def _size_after(mb_per_day: float, retention: int | None, days: int) -> float:
    return mb_per_day * (days if retention is None else min(days, retention))


def project_db(
    dac: int,
    activity: Activity,
    sizes: dict[str, RowSize],
    retention: dict[str, int | None] | None = None,
    *,
    nothing_deleted: bool = False,
) -> dict[str, Any]:
    """``retention`` overrides periods (``None`` = kept for ever);
    ``nothing_deleted`` is a dry run: every table grows, no monthly rollup."""
    tables: list[TableProjection] = []
    writes = table_writes(activity)
    overrides = dict(retention or {})
    if nothing_deleted:
        overrides = {w.table: None for w in writes}
    daily_kept = overrides.get("discovery_item_daily", D1_RETENTION["discovery_item_daily"])
    for write in writes:
        if write.table in overrides:
            write = replace(write, retention_days=overrides[write.table])
        if write.table == "discovery_item_monthly" and daily_kept is None:
            write = replace(write, rows=0.0)  # no rollup: the daily rows stay
        size = sizes[write.table]
        rows = write.rows * dac
        mb_day = rows * size.total / MB
        tables.append(
            TableProjection(
                table=write.table,
                group=write.group,
                bytes_per_row=size.total,
                measured=size.measured,
                rows_per_day=round(rows, 1),
                mb_per_day=round(mb_day, 3),
                retention_days=write.retention_days,
                mb_after={
                    h: round(_size_after(mb_day, write.retention_days, h), 1) for h in HORIZONS
                },
            )
        )
    groups: dict[str, dict[str, Any]] = {}
    for group in (MARKET, SHOP):
        members = [t for t in tables if t.group == group]
        first = sum(t.mb_per_day for t in members)
        long_run = sum(t.mb_per_day for t in members if t.retention_days is None)
        groups[group] = {
            "mb_per_day": round(first, 2),
            "mb_per_day_after_retention": round(long_run, 2),
            "mb_after": {h: round(sum(t.mb_after[h] for t in members), 1) for h in HORIZONS},
        }
    return {"dac": dac, "groups": groups, "tables": [asdict(t) for t in tables]}


def days_to_limits(
    current_mb: float,
    groups: dict[str, dict[str, Any]],
    tables: list[dict[str, Any]],
    baseline_mb_per_day: float = 0.0,
) -> dict[str, int | None]:
    """Days until each guard limit, both groups together, retention included,
    plus the baseline growth of everything else."""
    result: dict[str, int | None] = {}
    for name, limit in {**GUARD_LIMITS_MB, "READ_ONLY": DB_LIMIT_MB}.items():
        found: int | None = None
        for day in range(1, 3651):
            total = (
                current_mb
                + baseline_mb_per_day * day
                + sum(_size_after(t["mb_per_day"], t["retention_days"], day) for t in tables)
            )
            if total >= limit:
                found = day
                break
        result[name] = found
    return result


#: The D1 retention, one part at a time (approved 2026-12-06, in the code since
#: the WP-M7.1 follow-up; on with ``MARKET_RETENTION_DRY_RUN=false``).
LEVERS: dict[str, tuple[str, int]] = {
    "outbox_done_30d": ("outbox_events", 30),
    "notifications_90d": ("notifications", 90),
    "item_daily_180d": ("discovery_item_daily", 180),
    "clicks_35d": ("market_link_clicks", 35),
}


def levers(
    dac: int, activity: Activity, sizes: dict[str, RowSize], current_mb: float
) -> list[dict[str, Any]]:
    """Market growth before D1 and with each part of it, and the most daily
    active creators a year of growth (market + shop) keeps under HARD."""
    options: list[tuple[str, dict[str, int | None]]] = [("before_d1", dict(BEFORE_D1))]
    options += [(name, {**BEFORE_D1, table: days}) for name, (table, days) in LEVERS.items()]
    options.append(("all_levers", dict(D1_RETENTION)))
    headroom = GUARD_LIMITS_MB["HARD"] - current_mb
    result = []
    for name, retention in options:
        p = project_db(dac, activity, sizes, retention)
        market, shop = p["groups"][MARKET], p["groups"][SHOP]
        year_per_dac = (market["mb_after"][365] + shop["mb_after"][365]) / dac
        result.append(
            {
                "lever": name,
                "market_mb_per_day_after_retention": market["mb_per_day_after_retention"],
                "market_mb_after_365d": market["mb_after"][365],
                "max_dac_for_a_year": max(0, math.floor(headroom / year_per_dac)),
            }
        )
    return result


def limits_table(
    dacs: Sequence[int],
    activity: Activity,
    sizes: dict[str, RowSize],
    current_mb: float,
    baseline_mb_per_day: float,
) -> list[dict[str, Any]]:
    """Per scale, with D1 retention and with nothing deleted: growth a day now
    and once retention has caught up (both including the baseline), and the
    days from ``current_mb`` to SOFT (350 MB) and HARD (450 MB)."""
    rows = []
    for dac in dacs:
        for mode in ("without", "with"):
            p = project_db(dac, activity, sizes, nothing_deleted=mode == "without")
            first = sum(t["mb_per_day"] for t in p["tables"]) + baseline_mb_per_day
            steady = (
                sum(t["mb_per_day"] for t in p["tables"] if t["retention_days"] is None)
                + baseline_mb_per_day
            )
            limits = days_to_limits(current_mb, p["groups"], p["tables"], baseline_mb_per_day)
            rows.append(
                {
                    "dac": dac,
                    "retention": mode,
                    "mb_per_day": round(first, 2),
                    "mb_per_day_steady": round(steady, 2),
                    "days_to_soft": limits["SOFT"],
                    "days_to_hard": limits["HARD"],
                }
            )
    return rows


def max_dac_within_budget(activity: Activity, sizes: dict[str, RowSize]) -> int:
    per_dac = project_db(BUDGET_DAC, activity, sizes)["groups"][MARKET]["mb_per_day"] / BUDGET_DAC
    return math.floor(BUDGET_MB_PER_DAY / per_dac) if per_dac > 0 else 0


@dataclass(frozen=True, slots=True)
class WebTraffic:
    """Requests that run the web Worker (static assets under ``/_next/static`` and
    ``/brand`` are served without it and do not count)."""

    studio_sessions: float = 2.0  # creator opens app.ecomsbd.com (document request)
    studio_navigations: float = 6.0  # client navigations per session (one RSC request each)
    landing_share: float = 0.5  # share of /go clicks whose destination is the order form
    public_views: float = 5.0  # /deals, /deals/{slug}, /u/{handle} views from shares and search
    prefetches_per_public_view: float = 0.0  # 0 since WP-M7.1 (prefetch={false}); was ~12
    sellers_baseline: float = 0.0  # today's seller dashboard requests (Cloudflare analytics)
    crawler_requests: float = 2_000.0  # sitemap pages × bots, flat a day


def project_workers(dac: int, activity: Activity, web: WebTraffic) -> dict[str, Any]:
    clicks = activity.clicks * dac
    parts = {
        "go_redirects": clicks,
        "landing_pages": clicks * web.landing_share,
        "public_pages": web.public_views * dac * (1 + web.prefetches_per_public_view),
        "studio": web.studio_sessions * (1 + web.studio_navigations) * dac,
        "crawlers": web.crawler_requests,
        "sellers_baseline": web.sellers_baseline,
    }
    total = sum(parts.values())
    return {
        "dac": dac,
        "requests": {k: round(v) for k, v in parts.items()},
        "total": round(total),
        "share_of_free_plan": round(total / WORKERS_FREE_REQUESTS, 2),
        "fits_free_plan": total <= WORKERS_FREE_REQUESTS,
        "max_dac_on_free_plan": _max_dac(activity, web),
    }


def _max_dac(activity: Activity, web: WebTraffic) -> int:
    fixed = web.crawler_requests + web.sellers_baseline
    per_dac = (
        activity.clicks * (1 + web.landing_share)
        + web.public_views * (1 + web.prefetches_per_public_view)
        + web.studio_sessions * (1 + web.studio_navigations)
    )
    return max(0, math.floor((WORKERS_FREE_REQUESTS - fixed) / per_dac))


def _override(obj: Any, assignments: Sequence[str]) -> Any:
    names = {f.name: f for f in fields(obj)}
    changes: dict[str, Any] = {}
    for assignment in assignments:
        key, _, value = assignment.partition("=")
        if key in names:
            changes[key] = type(getattr(obj, key))(float(value))
    return replace(obj, **changes)


def run(
    *,
    activity: Activity | None = None,
    web: WebTraffic | None = None,
    sizes: dict[str, RowSize] | None = None,
    current_mb: float = 0.0,
    scales: Sequence[int] = SCALES,
    limit_scales: Sequence[int] = LIMIT_SCALES,
    baseline_mb_per_day: float = 0.0,
    measured_on: str | None = None,
) -> dict[str, Any]:
    import app.models  # noqa: F401 - registers every table
    from app.db.base import Base

    activity = activity or Activity()
    web = web or WebTraffic()
    names = [w.table for w in table_writes(activity)]
    estimated = estimate_all(Base.metadata, names)
    merged = {**estimated, **(sizes or {})}
    db = [project_db(dac, activity, merged) for dac in scales]
    budget = next((p for p in db if p["dac"] == BUDGET_DAC), None)
    if budget is None:
        budget = project_db(BUDGET_DAC, activity, merged)
    market = budget["groups"][MARKET]
    return {
        "activity": asdict(activity),
        "web": asdict(web),
        "db": db,
        "budget": {
            "limit_mb_per_day": BUDGET_MB_PER_DAY,
            "market_mb_per_day": market["mb_per_day"],
            "market_mb_per_day_after_retention": market["mb_per_day_after_retention"],
            "within": market["mb_per_day"] <= BUDGET_MB_PER_DAY,
            "max_dac_within": max_dac_within_budget(activity, merged),
        },
        "levers": levers(BUDGET_DAC, activity, merged, current_mb),
        "days_to_limits": {
            p["dac"]: days_to_limits(current_mb, p["groups"], p["tables"], baseline_mb_per_day)
            for p in db
        },
        "current_mb": current_mb,
        "measured_on": measured_on,
        "baseline_mb_per_day": baseline_mb_per_day,
        "limits": limits_table(limit_scales, activity, merged, current_mb, baseline_mb_per_day),
        "workers": [project_workers(dac, activity, web) for dac in scales],
    }


def render(report: dict[str, Any]) -> str:
    lines = ["## Database growth (MB/day; first 45 days, then after retention)", ""]
    lines.append(
        "| DAC | market + discovery | after retention | shop orders | market @ 90 d | all @ 365 d |"
    )
    lines.append("|---|---|---|---|---|---|")
    for p in report["db"]:
        m, s = p["groups"][MARKET], p["groups"][SHOP]
        lines.append(
            f"| {p['dac']:,} | {m['mb_per_day']} | {m['mb_per_day_after_retention']} | "
            f"{s['mb_per_day']} | {m['mb_after'][90]} | {m['mb_after'][365] + s['mb_after'][365]:.1f} |"
        )
    b = report["budget"]
    lines += [
        "",
        f"Budget (spec 1.7) at 1,000 DAC: {b['market_mb_per_day']} MB/day "
        f"(limit {b['limit_mb_per_day']}) -> {'PASS' if b['within'] else 'FAIL'}",
        "",
    ]
    lines.append(f"Most daily active creators within the budget: {b['max_dac_within']:,}")
    lines += ["", "D1 retention at 1,000 DAC, part by part (vs before D1):", ""]
    lines.append(
        "| lever | market MB/day after retention | market MB after 365 d | "
        "most DAC for a year under HARD |"
    )
    lines.append("|---|---|---|---|")
    for lever in report["levers"]:
        lines.append(
            f"| {lever['lever']} | {lever['market_mb_per_day_after_retention']} | "
            f"{lever['market_mb_after_365d']} | {lever['max_dac_for_a_year']:,} |"
        )
    lines.append("")
    first = report["db"][0]
    lines.append(f"Top tables at {first['dac']:,} DAC (MB/day, bytes/row):")
    for t in sorted(first["tables"], key=lambda t: -t["mb_per_day"])[:8]:
        tag = "measured" if t["measured"] else "estimated"
        keep = f"{t['retention_days']} d" if t["retention_days"] else "for ever"
        lines.append(
            f"- {t['table']}: {t['mb_per_day']} ({t['rows_per_day']:,.0f} rows x "
            f"{t['bytes_per_row']} B {tag}, kept {keep})"
        )
    lines += ["", f"Days from {report['current_mb']} MB to the guard limits:"]
    for dac, limits in report["days_to_limits"].items():
        lines.append(
            f"- {int(dac):,} DAC: "
            + ", ".join(f"{k} {v if v else '>10 y'}" for k, v in limits.items())
        )
    lines += [
        "",
        f"## Days to the size limits from {report['current_mb']} MB"
        + (f" (measured {report['measured_on']})" if report.get("measured_on") else "")
        + f", baseline growth {report['baseline_mb_per_day']} MB/day",
        "",
        "| DAC | retention | MB/day now | MB/day steady | days to 350 MB | days to 450 MB |",
        "|---|---|---|---|---|---|",
    ]
    for row in report["limits"]:
        lines.append(
            f"| {row['dac']:,} | {row['retention']} | {row['mb_per_day']} | "
            f"{row['mb_per_day_steady']} | {row['days_to_soft'] or '>3,650'} | "
            f"{row['days_to_hard'] or '>3,650'} |"
        )
    lines += ["", "## Worker requests a day (free plan 100,000)", ""]
    lines.append("| DAC | /go | order form | public pages | Studio | total | share |")
    lines.append("|---|---|---|---|---|---|---|")
    for w in report["workers"]:
        r = w["requests"]
        lines.append(
            f"| {w['dac']:,} | {r['go_redirects']:,} | {r['landing_pages']:,} | "
            f"{r['public_pages']:,} | {r['studio']:,} | {w['total']:,} | {w['share_of_free_plan']:.0%} |"
        )
    lines.append("")
    lines.append(
        f"Most daily active creators on the free plan: {report['workers'][0]['max_dac_on_free_plan']:,}"
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--measure", metavar="DSN", help="PostgreSQL DSN to measure bytes per row")
    parser.add_argument("--current-mb", type=float, default=0.0, help="database size today (MB)")
    parser.add_argument("--measured-on", help="when --current-mb was measured (label)")
    parser.add_argument(
        "--baseline-mb-per-day",
        type=float,
        default=0.0,
        help="growth of everything else a day (the sellers' own use), measured",
    )
    parser.add_argument(
        "--dac",
        default=",".join(str(d) for d in LIMIT_SCALES),
        help="daily active creators for the limits table, comma-separated",
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="override an Activity or WebTraffic rate",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    activity = _override(Activity(), args.set)
    web = _override(WebTraffic(), args.set)
    sizes = None
    if args.measure:
        sizes = asyncio.run(measure(args.measure, [w.table for w in table_writes(activity)]))
    report = run(
        activity=activity,
        web=web,
        sizes=sizes,
        current_mb=args.current_mb,
        limit_scales=[int(d) for d in str(args.dac).split(",") if d.strip()],
        baseline_mb_per_day=args.baseline_mb_per_day,
        measured_on=args.measured_on,
    )
    sys.stdout.write((json.dumps(report, indent=2) if args.json else render(report)) + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
