"""``market_retention_prune``: what the database forgets, and what it never does.

V5 §1.7 (bounded growth on the free database) and the operator's decision of
2026-12-06 (WP-M7.1 follow-up D1). Each period is a setting
(``MARKET_RETENTION_*_DAYS``); every step deletes in batches of at most
``MARKET_RETENTION_BATCH_ROWS`` (≤ 5,000) ids, each batch in its own short
system session, and the run stops between batches once
``MARKET_RETENTION_TIME_BUDGET_SECONDS`` (or the job memory budget) is spent.
``MARKET_RETENTION_DRY_RUN`` (on by default) counts what is due and logs it,
deleting nothing.

| Table | Deleted | Never deleted |
|---|---|---|
| ``outbox_events`` | ``DONE`` rows processed > 30 days ago | ``PENDING`` (incl. retrying), ``PROCESSING``, ``FAILED``, ``DEAD``; ``DONE`` rows of :data:`OUTBOX_KEEP_TOPICS` |
| ``market_link_clicks`` | clicks > 35 days old, once the attribution's evidence holds the click and the day's human clicks are in the daily counters | a click an attribution needs as evidence and does not hold yet |
| ``discovery_item_daily`` | days > 180 days old, after adding them into ``discovery_item_monthly`` in the same transaction | — (the totals stay: daily + monthly) |
| ``notifications`` | > 90 days old | smart alerts (``subject_key`` set): their lifecycle counts earlier rows |
| ``discovery_samples`` / ``discovery_interactions`` | > 45 / 180 days old | — |

Money and evidence are never pruned: :data:`PROTECTED_TABLES`.
"""

from __future__ import annotations

import time
import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import sqlalchemy as sa

from app.common.outbox import OutboxTopic
from app.core.clock import business_date, ensure_utc, utc_now
from app.core.config import Settings, get_settings
from app.core.logging import get_logger

__all__ = [
    "LINK_METHODS",
    "OUTBOX_KEEP_TOPICS",
    "PROTECTED_TABLES",
    "PRUNED_TABLES",
    "click_evidence",
    "counter_totals",
    "run_retention",
]

log = get_logger(__name__)

#: Tables this job deletes from (and nothing else).
PRUNED_TABLES = (
    "outbox_events",
    "market_link_clicks",
    "discovery_item_daily",
    "notifications",
    "discovery_samples",
    "discovery_interactions",
)

#: Money, its history and the evidence behind it: append-only, never pruned
#: (spec §1.2, operator decision D1).
PROTECTED_TABLES = frozenset(
    {
        "market_commissions",
        "market_commission_transitions",
        "market_commission_adjustments",
        "market_journal_entries",
        "market_journal_lines",
        "market_statements",
        "market_order_attributions",
        "market_attribution_claims",
        "market_disputes",
        "market_dispute_events",
        "market_reviews",
        "market_fee_invoices",
    }
)

#: ``DONE`` outbox rows a producer looks up again later than any retention:
#: ``integration.issue_opened`` is announced once per problem row, and a seller
#: may retry a problem months later (``app/integrations/service._announce_issue``
#: probes the row). The dedupe audit of every other producer is in the ledger.
OUTBOX_KEEP_TOPICS = frozenset({str(OutboxTopic.INTEGRATION_ISSUE_OPENED)})

#: Attribution methods whose evidence is a tracking-link click.
LINK_METHODS = ("LANDING", "REF_LINK")
#: What an attribution's ``evidence["click"]`` must hold before its click goes.
CLICK_FIELDS = ("id", "at", "ip_hash", "ua_family", "is_bot")
#: The longest attribution window (§3.4: 1–30 days).
MAX_WINDOW_DAYS = 30
#: Surfaces a server ``link_click`` event counts on (``rollup.fold``: the
#: event's surface, ``other`` for server events, and ``all``).
_CLICK_SURFACES = ("all", "other")


def click_evidence(click: Any) -> dict[str, Any] | None:
    """The click an attribution rests on, copied into its evidence (D1)."""
    if click is None:
        return None
    return {
        "id": str(click.id),
        "at": ensure_utc(click.clicked_at).isoformat(),
        "ip_hash": click.ip_hash,
        "ua_family": click.ua_family,
        "is_bot": bool(click.is_bot),
    }


@dataclass(slots=True)
class _Run:
    settings: Settings
    dry_run: bool
    batch: int
    deadline: float
    #: The run's own growth over ``baseline_rss_mb`` (the discovery jobs' rule).
    max_rss_mb: float
    report: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    stopped: str | None = None
    baseline_rss_mb: float | None = None

    def exhausted(self) -> bool:
        if self.stopped is not None:
            return True
        if time.monotonic() > self.deadline:
            self.stopped = "time"
        else:
            from app.discovery.budget import memory_over_budget

            _rss, why = memory_over_budget(self.baseline_rss_mb, self.max_rss_mb)
            if why is not None:
                self.stopped = "memory"
        return self.stopped is not None


async def _prune_ids(run: _Run, name: str, model: Any, conditions: Iterable[Any], why: str) -> None:
    """Delete (or count, in a dry run) every row matching ``conditions``."""
    from app.db.session import system_session

    where = list(conditions)
    last: Any = None
    while not run.exhausted():
        async with system_session(why) as db:
            stmt = sa.select(model.id).where(*where).order_by(model.id).limit(run.batch)
            if last is not None:
                stmt = stmt.where(model.id > last)
            ids = list((await db.scalars(stmt)).all())
            if not ids:
                return
            last = ids[-1]
            if not run.dry_run:
                await db.execute(sa.delete(model).where(model.id.in_(ids)))
        run.report[name] += len(ids)
        if len(ids) < run.batch:
            return


# ------------------------------------------------------------------ outbox ---


async def _outbox(run: _Run, now: datetime) -> None:
    from app.common.outbox import OutboxEvent, OutboxStatus

    await _prune_ids(
        run,
        "outbox",
        OutboxEvent,
        [
            OutboxEvent.status == str(OutboxStatus.DONE),
            OutboxEvent.processed_at.is_not(None),
            OutboxEvent.processed_at
            < now - timedelta(days=run.settings.market_retention_outbox_days),
            OutboxEvent.topic.not_in(sorted(OUTBOX_KEEP_TOPICS)),
        ],
        "retention: outbox",
    )


# ------------------------------------------------------------------ clicks ---


def _parse(value: Any) -> datetime | None:
    try:
        return ensure_utc(datetime.fromisoformat(str(value)))
    except (TypeError, ValueError):
        return None


async def _clicks_to_keep(db: Any, rows: list[Any]) -> set[uuid.UUID]:
    """Clicks an attribution still needs: its evidence does not hold the click
    (made before D1, or incomplete). Everything else may go."""
    from app.attribution.models import MarketOrderAttribution

    contracts = {row.contract_id for row in rows}
    attributions = (
        await db.execute(
            sa.select(MarketOrderAttribution.contract_id, MarketOrderAttribution.evidence).where(
                MarketOrderAttribution.contract_id.in_(contracts),
                MarketOrderAttribution.method.in_(LINK_METHODS),
            )
        )
    ).all()
    keep: set[uuid.UUID] = set()
    for contract_id, evidence in attributions:
        evidence = evidence or {}
        click = evidence.get("click", "absent")
        if isinstance(click, dict):
            if all(click.get(name) is not None for name in CLICK_FIELDS):
                continue  # the evidence holds it: the row may go
            keep.update(r.id for r in rows if str(r.id) == str(click.get("id")))
            continue
        if click is None:
            continue  # looked when attributing: no click on record
        # Made before D1 (no "click" key): any click of that link in the
        # window before the order could be the one; keep those.
        at = _parse(evidence.get("clicked_at"))
        code = evidence.get("link_code")
        if at is None:
            keep.update(r.id for r in rows if r.contract_id == contract_id)
            continue
        earliest = at - timedelta(days=MAX_WINDOW_DAYS)
        keep.update(
            r.id
            for r in rows
            if r.contract_id == contract_id
            and (code is None or r.code == code)
            and earliest <= ensure_utc(r.clicked_at) <= at
        )
    return keep


async def _top_up_counters(db: Any, run: _Run, rows: list[Any], oldest_daily: date) -> None:
    """Make sure each day's human clicks are in the daily counters before the
    rows go: a counter below the row count (a lost event) is raised to it."""
    from app.discovery.models import DiscoveryItemDaily

    wanted: dict[tuple[date, str, uuid.UUID, str], int] = defaultdict(int)
    for row in rows:
        if row.is_bot:
            continue
        day = business_date(at=ensure_utc(row.clicked_at))
        if day < oldest_daily:
            # Already rolled into the monthly totals: those came from these
            # daily counters, so the day's clicks are counted there.
            run.report["click_days_already_monthly"] += 1
            continue
        for surface in _CLICK_SURFACES:
            wanted[(day, "LISTING", row.listing_id, surface)] += 1
        wanted[(day, "CREATOR", row.creator_tenant_id, "all")] += 1
    if not wanted:
        return
    days = {key[0] for key in wanted}
    ids = {key[2] for key in wanted}
    existing = {
        (r.day, r.entity_type, r.entity_id, r.surface): r
        for r in (
            await db.scalars(
                sa.select(DiscoveryItemDaily).where(
                    DiscoveryItemDaily.day.in_(days), DiscoveryItemDaily.entity_id.in_(ids)
                )
            )
        ).all()
    }
    for key, count in wanted.items():
        row = existing.get(key)
        have = int(row.clicks) if row is not None else 0
        if have >= count:
            continue
        run.report["click_counter_top_ups"] += count - have
        if run.dry_run:
            continue
        if row is None:
            day, entity_type, entity_id, surface = key
            db.add(
                DiscoveryItemDaily(
                    day=day,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    surface=surface,
                    clicks=count,
                )
            )
        else:
            row.clicks = count
    await db.flush()


async def _hire_clicks(run: _Run, cutoff: datetime) -> None:
    """V6: clicks on a hire's own link. The link's counters keep the totals (CPC
    settles on them) and no deal counter is built from these, so the rows just go."""
    from app.db.session import system_session
    from app.market.deal_models import MarketLinkClick, MarketTrackingLink

    old = (
        sa.select(MarketLinkClick.id)
        .join(MarketTrackingLink, MarketTrackingLink.id == MarketLinkClick.link_id)
        .where(MarketTrackingLink.contract_id.is_(None), MarketLinkClick.clicked_at < cutoff)
    )
    while not run.exhausted():
        async with system_session("retention: hire clicks") as db:
            if run.dry_run:
                count = await db.scalar(sa.select(sa.func.count()).select_from(old.subquery()))
                run.report["clicks"] += int(count or 0)
                return
            ids = [*(await db.scalars(old.limit(run.batch))).all()]
            if ids:
                await db.execute(sa.delete(MarketLinkClick).where(MarketLinkClick.id.in_(ids)))
        run.report["clicks"] += len(ids)
        if len(ids) < run.batch:
            return


async def _clicks(run: _Run, now: datetime) -> None:
    from app.db.session import system_session
    from app.market.deal_models import MarketContract, MarketLinkClick, MarketTrackingLink

    cutoff = now - timedelta(days=run.settings.market_retention_click_days)
    await _hire_clicks(run, cutoff)
    oldest_daily = business_date(at=now) - timedelta(
        days=run.settings.market_retention_counter_days
    )
    last: Any = None
    while not run.exhausted():
        async with system_session("retention: clicks") as db:
            stmt = (
                sa.select(
                    MarketLinkClick.id,
                    MarketLinkClick.clicked_at,
                    MarketLinkClick.is_bot,
                    MarketLinkClick.creator_tenant_id,
                    MarketTrackingLink.contract_id,
                    MarketTrackingLink.code,
                    MarketContract.listing_id,
                )
                .join(MarketTrackingLink, MarketTrackingLink.id == MarketLinkClick.link_id)
                .join(MarketContract, MarketContract.id == MarketTrackingLink.contract_id)
                .where(MarketLinkClick.clicked_at < cutoff)
                .order_by(MarketLinkClick.id)
                .limit(run.batch)
            )
            if last is not None:
                stmt = stmt.where(MarketLinkClick.id > last)
            rows = list((await db.execute(stmt)).all())
            if not rows:
                return
            last = rows[-1].id
            keep = await _clicks_to_keep(db, rows)
            going = [row for row in rows if row.id not in keep]
            await _top_up_counters(db, run, going, oldest_daily)
            if going and not run.dry_run:
                await db.execute(
                    sa.delete(MarketLinkClick).where(
                        MarketLinkClick.id.in_([row.id for row in going])
                    )
                )
        run.report["clicks"] += len(going)
        run.report["clicks_kept"] += len(keep)
        if len(rows) < run.batch:
            return


# ---------------------------------------------------------------- counters ---


async def _counters(run: _Run, now: datetime) -> None:
    """Add daily counters past the retention into monthly rows, then delete
    them, in one transaction per batch: totals never change (D1)."""
    from app.db.session import system_session
    from app.discovery.models import COUNTER_COLUMNS, DiscoveryItemDaily, DiscoveryItemMonthly

    cutoff = business_date(at=now) - timedelta(days=run.settings.market_retention_counter_days)
    last: Any = None
    while not run.exhausted():
        async with system_session("retention: counters to monthly") as db:
            stmt = (
                sa.select(DiscoveryItemDaily)
                .where(DiscoveryItemDaily.day < cutoff)
                .order_by(DiscoveryItemDaily.id)
                .limit(run.batch)
            )
            if last is not None:
                stmt = stmt.where(DiscoveryItemDaily.id > last)
            rows = list((await db.scalars(stmt)).all())
            if not rows:
                return
            last = rows[-1].id
            sums: dict[tuple[date, str, uuid.UUID, str], dict[str, int]] = defaultdict(
                lambda: dict.fromkeys(COUNTER_COLUMNS, 0)
            )
            for row in rows:
                bucket = sums[(row.day.replace(day=1), row.entity_type, row.entity_id, row.surface)]
                for name in COUNTER_COLUMNS:
                    bucket[name] += int(getattr(row, name) or 0)
            run.report["counter_months"] += len(sums)
            if not run.dry_run:
                months = {key[0] for key in sums}
                ids = {key[2] for key in sums}
                existing = {
                    (m.month, m.entity_type, m.entity_id, m.surface): m
                    for m in (
                        await db.scalars(
                            sa.select(DiscoveryItemMonthly).where(
                                DiscoveryItemMonthly.month.in_(months),
                                DiscoveryItemMonthly.entity_id.in_(ids),
                            )
                        )
                    ).all()
                }
                for key, values in sums.items():
                    monthly = existing.get(key)
                    if monthly is None:
                        month, entity_type, entity_id, surface = key
                        db.add(
                            DiscoveryItemMonthly(
                                month=month,
                                entity_type=entity_type,
                                entity_id=entity_id,
                                surface=surface,
                                **values,
                            )
                        )
                    else:
                        for name, value in values.items():
                            setattr(monthly, name, int(getattr(monthly, name) or 0) + value)
                await db.flush()
                await db.execute(
                    sa.delete(DiscoveryItemDaily).where(
                        DiscoveryItemDaily.id.in_([row.id for row in rows])
                    )
                )
        run.report["counters"] += len(rows)
        if len(rows) < run.batch:
            return


async def counter_totals(
    db: Any, entity_type: str, entity_ids: Iterable[uuid.UUID], *, surface: str = "all"
) -> dict[uuid.UUID, dict[str, int]]:
    """Lifetime totals per entity: the daily rows plus the monthly rows."""
    from app.discovery.models import COUNTER_COLUMNS, DiscoveryItemDaily, DiscoveryItemMonthly

    ids = list(entity_ids)
    totals: dict[uuid.UUID, dict[str, int]] = {i: dict.fromkeys(COUNTER_COLUMNS, 0) for i in ids}
    for model in (DiscoveryItemDaily, DiscoveryItemMonthly):
        rows = (
            await db.execute(
                sa.select(
                    model.entity_id,
                    *[sa.func.coalesce(sa.func.sum(getattr(model, c)), 0) for c in COUNTER_COLUMNS],
                )
                .where(
                    model.entity_type == entity_type,
                    model.surface == surface,
                    model.entity_id.in_(ids),
                )
                .group_by(model.entity_id)
            )
        ).all()
        for row in rows:
            for name, value in zip(COUNTER_COLUMNS, row[1:], strict=True):
                totals[row[0]][name] += int(value or 0)
    return totals


# ------------------------------------------------------------ the job run ---


async def run_retention(*, dry_run: bool | None = None) -> dict[str, int]:
    """One pass over every retained table. Returns rows deleted per table (in a
    dry run: rows that would be deleted), plus what was kept and topped up."""
    from app.discovery.budget import rss_mb
    from app.discovery.models import DiscoveryInteraction, DiscoverySample
    from app.notifications.models import Notification

    settings = get_settings()
    run = _Run(
        settings=settings,
        dry_run=settings.market_retention_dry_run if dry_run is None else dry_run,
        batch=min(5000, settings.market_retention_batch_rows),
        deadline=time.monotonic() + settings.market_retention_time_budget_seconds,
        max_rss_mb=float(settings.discovery_job_max_rss_mb),
        baseline_rss_mb=rss_mb(),
    )
    now = utc_now()
    # Clicks before counters: a click's day is topped up in the daily counters
    # before the counters of that day may be rolled into a month.
    await _clicks(run, now)
    await _counters(run, now)
    await _outbox(run, now)
    await _prune_ids(
        run,
        "notifications",
        Notification,
        [
            Notification.created_at
            < now - timedelta(days=settings.market_retention_notification_days),
            Notification.subject_key == "",
        ],
        "retention: notifications",
    )
    await _prune_ids(
        run,
        "samples",
        DiscoverySample,
        [
            DiscoverySample.served_at
            < now - timedelta(days=settings.discovery_sample_retention_days)
        ],
        "retention: discovery samples",
    )
    await _prune_ids(
        run,
        "interactions",
        DiscoveryInteraction,
        [
            DiscoveryInteraction.occurred_at
            < now - timedelta(days=settings.market_retention_interaction_days)
        ],
        "retention: discovery interactions",
    )
    report = {
        name: int(run.report.get(name, 0))
        for name in (
            "clicks",
            "clicks_kept",
            "click_counter_top_ups",
            "click_days_already_monthly",
            "counters",
            "counter_months",
            "outbox",
            "notifications",
            "samples",
            "interactions",
        )
    }
    report["dry_run"] = int(run.dry_run)
    report["stopped_early"] = int(run.stopped is not None)
    log.info(
        "market retention prune",
        extra={**report, "stopped": run.stopped, "mode": "DRY_RUN" if run.dry_run else "DELETE"},
    )
    return report
