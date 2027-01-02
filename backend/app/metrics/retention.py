"""Snapshot thinning (V6 spec §1.4, §6.5 ``metrics_retention``, WP-H3.3).

Per post: every reading of the last 30 days stays; older ones keep the last reading
of each week until the settle day + 90 days; after that only what settlement used
stays: the settle-day and recheck readings and, around each of those two days, the
last reading before and the first after it. Deleting old readings is the one change
these append-only rows allow. Bounded per run; running it twice removes nothing more.

Public YouTube readings go altogether after 29 days (YouTube's developer policies, III.E.4:
30 days; one night of margin), but only once nothing can still be paid on them: the hire is
over, or settled with its recheck decided. Until then they are thinned like the others and
counted as ``youtube_held``. What was paid, and the views it was paid on, stay in
``hire_settlements``. ``youtube_snapshot_expiry_dry_run`` (the default) only counts.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.logging import get_logger
from app.hires.models import Hire, HireDeliverable, HireSettlement, HireState
from app.metrics.models import MetricSnapshot, ReadingPurpose
from app.metrics.schedule import schedule_for

__all__ = [
    "DENSE_DAYS",
    "KEEP_AFTER_SETTLE_DAYS",
    "YOUTUBE_DAYS",
    "expire_youtube",
    "keep_ids",
    "run_retention",
]

log = get_logger(__name__)

DENSE_DAYS = 30
YOUTUBE_DAYS = 29
KEEP_AFTER_SETTLE_DAYS = 90
_DELIVERABLES = 500
#: Rows per delete, and deletes per run: what is left goes the next night.
_EXPIRY_ROWS, _EXPIRY_BATCHES = 500, 100
_OVER = (HireState.RESOLVED, HireState.CANCELLED, HireState.DECLINED, HireState.EXPIRED)
_PROTECTED = (ReadingPurpose.SETTLE, ReadingPurpose.RECHECK)


def keep_ids(
    readings: list[tuple[uuid.UUID, datetime, str]],
    *,
    settle_at: datetime,
    recheck_at: datetime,
    now: datetime,
) -> set[uuid.UUID]:
    """The readings of one post that stay (``(id, read_at, purpose)``). Pure."""
    ordered = sorted(readings, key=lambda r: (r[1], str(r[0])))
    keep = {rid for rid, _, purpose in ordered if purpose in _PROTECTED}
    for day in (settle_at, recheck_at):
        before = [r for r in ordered if r[1] <= day]
        after = [r for r in ordered if r[1] > day]
        if before:
            keep.add(before[-1][0])
        if after:
            keep.add(after[0][0])
    if now > settle_at + timedelta(days=KEEP_AFTER_SETTLE_DAYS):
        return keep
    dense_from = now - timedelta(days=DENSE_DAYS)
    weeks: dict[tuple[int, int], uuid.UUID] = {}
    for rid, at, _ in ordered:
        if at >= dense_from:
            keep.add(rid)
        else:
            year, week, _ = at.isocalendar()
            weeks[(year, week)] = rid  # the last of the week wins
    return keep | set(weeks.values())


async def expire_youtube(db: AsyncSession, now: datetime, *, dry_run: bool) -> dict[str, int]:
    """Public YouTube readings past their days: ``youtube_due`` may go (and went, unless
    ``dry_run``), ``youtube_held`` wait for a settlement, a recheck or a dispute."""
    old = (
        MetricSnapshot.platform == "youtube",
        MetricSnapshot.source_level == "L1",
        MetricSnapshot.read_at <= now - timedelta(days=YOUTUBE_DAYS),
    )
    decided = sa.or_(
        Hire.state.in_(_OVER),
        sa.and_(
            Hire.state == HireState.SETTLED,
            sa.exists().where(
                HireSettlement.hire_id == Hire.id,
                HireSettlement.recheck_state.is_not(None),
                HireSettlement.recheck_state != "HELD_FOR_DISPUTE",
            ),
        ),
    )
    count = sa.select(sa.func.count(MetricSnapshot.id)).join(
        Hire, Hire.id == MetricSnapshot.hire_id
    )
    held = int(await db.scalar(count.where(*old, ~decided)) or 0)
    if held:
        log.warning("youtube readings wait for a hire's money", extra={"readings": held})
    if dry_run:
        return {
            "youtube_due": int(await db.scalar(count.where(*old, decided)) or 0),
            "youtube_held": held,
        }
    due = (
        sa.select(MetricSnapshot.id)
        .join(Hire, Hire.id == MetricSnapshot.hire_id)
        .where(*old, decided)
        .limit(_EXPIRY_ROWS)
    )
    gone = 0
    for _ in range(_EXPIRY_BATCHES):
        ids = list(await db.scalars(due))
        if not ids:
            break
        await db.execute(sa.delete(MetricSnapshot).where(MetricSnapshot.id.in_(ids)))
        gone += len(ids)
    return {"youtube_due": gone, "youtube_held": held}


async def run_retention(
    db: AsyncSession, settings: Settings, now: datetime | None = None
) -> dict[str, int]:
    """``metrics_retention`` (system session, nightly)."""
    now = now or utc_now()
    cutoff = now - timedelta(days=DENSE_DAYS)
    counts = {"posts": 0, "deleted": 0}
    dry_run = settings.youtube_snapshot_expiry_dry_run
    youtube = await expire_youtube(db, now, dry_run=dry_run)
    counts |= youtube
    if not dry_run:
        counts["deleted"] += youtube["youtube_due"]
    # Only posts with a reading older than the dense window can lose anything.
    candidates = (
        await db.execute(
            sa.select(HireDeliverable, Hire)
            .join(Hire, Hire.id == HireDeliverable.hire_id)
            .where(
                HireDeliverable.published_at.is_not(None),
                sa.exists().where(
                    MetricSnapshot.deliverable_id == HireDeliverable.id,
                    MetricSnapshot.read_at < cutoff,
                ),
            )
            .order_by(HireDeliverable.published_at)
            .limit(_DELIVERABLES)
        )
    ).tuples()
    for row, hire in candidates.all():
        if row.published_at is None:  # pragma: no cover - selected above
            continue
        plan = schedule_for(hire.terms, row.published_at, recheck_days=settings.hire_recheck_days)
        readings = [
            (rid, at, purpose)
            for rid, at, purpose in (
                await db.execute(
                    sa.select(MetricSnapshot.id, MetricSnapshot.read_at, MetricSnapshot.purpose)
                    .where(MetricSnapshot.deliverable_id == row.id)
                    .limit(5_000)
                )
            )
            .tuples()
            .all()
        ]
        keep = keep_ids(readings, settle_at=plan.settle_at, recheck_at=plan.recheck_at, now=now)
        gone = [rid for rid, _, _ in readings if rid not in keep]
        counts["posts"] += 1
        if gone:
            await db.execute(sa.delete(MetricSnapshot).where(MetricSnapshot.id.in_(gone)))
            counts["deleted"] += len(gone)
    await db.flush()
    return counts
