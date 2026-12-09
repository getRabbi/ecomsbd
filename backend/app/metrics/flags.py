"""View-integrity flags and their review (V6 WP-H3.3, spec §2.4, §6.5 ``metrics_integrity``).

Hourly, every post with new readings is checked against the creator's own baseline
(their proven channel's API-read videos on that platform). A rule that fires opens a
``metric_flags`` row (one per code and post) for support. ``VIEW_SPIKE`` also sets
the deliverable's ``integrity_hold``: settlement then holds back 50 % instead of 20 %
until support clears it (bounded; spec §2.4). No flag changes an amount by itself.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError
from app.creator_profiles.models import PortfolioItem
from app.hires.models import DeliverableState, Hire, HireDeliverable, HireState
from app.market.deal_models import Party
from app.metrics import integrity
from app.metrics.models import FlagCode, FlagState, MetricFlag, MetricSnapshot

__all__ = ["FlagService"]

_BATCH = 500
_CHECKED_STATES = (HireState.MEASURING, HireState.SETTLED)


class FlagService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def _readings(self, deliverable_id: uuid.UUID) -> list[integrity.Reading]:
        rows = await self.db.scalars(
            sa.select(MetricSnapshot)
            .where(
                MetricSnapshot.deliverable_id == deliverable_id,
                MetricSnapshot.available.is_(True),
                MetricSnapshot.views.is_not(None),
            )
            .order_by(MetricSnapshot.read_at)
            .limit(1_000)
        )
        return [
            integrity.Reading(r.read_at, int(r.views or 0), int(r.likes or 0), int(r.comments or 0))
            for r in rows.all()
        ]

    async def _baseline(self, row: HireDeliverable, now: datetime) -> integrity.Baseline:
        content_id = str((row.content_ref or {}).get("content_id") or "")
        videos = await self.db.scalars(
            sa.select(PortfolioItem)
            .where(
                PortfolioItem.tenant_id == row.creator_tenant_id,
                PortfolioItem.platform == row.platform,
                PortfolioItem.source_level.in_(("L1", "L2")),
                PortfolioItem.available.is_(True),
                PortfolioItem.content_id != content_id,
            )
            .order_by(PortfolioItem.published_at.desc())
            .limit(20)
        )
        return integrity.baseline(
            [
                {
                    "views": v.views,
                    "likes": v.likes,
                    "comments": v.comments,
                    "published_at": v.published_at,
                }
                for v in videos.all()
            ],
            now,
        )

    async def _raise(
        self,
        row: HireDeliverable,
        hire: Hire,
        code: FlagCode,
        details: dict[str, Any],
        now: datetime,
    ) -> bool:
        found = await self.db.scalar(
            sa.select(MetricFlag).where(
                MetricFlag.deliverable_id == row.id, MetricFlag.code == code
            )
        )
        if found is not None:
            return False
        self.db.add(
            MetricFlag(
                seller_tenant_id=hire.seller_tenant_id,
                creator_tenant_id=hire.creator_tenant_id,
                hire_id=hire.id,
                deliverable_id=row.id,
                code=code,
                state=FlagState.OPEN,
                details=details,
                raised_at=now,
            )
        )
        return True

    async def run_due(self, now: datetime | None = None) -> dict[str, int]:
        """``metrics_integrity`` (system session, hourly): posts with new readings."""
        from app.hires.service import HireService

        now = now or utc_now()
        counts = {"checked": 0, "flags": 0, "holds": 0}
        rows = await self.db.execute(
            sa.select(HireDeliverable, Hire)
            .join(Hire, Hire.id == HireDeliverable.hire_id)
            .where(
                HireDeliverable.state == DeliverableState.LIVE,
                HireDeliverable.last_read_at.is_not(None),
                sa.or_(
                    HireDeliverable.integrity_checked_at.is_(None),
                    HireDeliverable.integrity_checked_at < HireDeliverable.last_read_at,
                ),
                Hire.state.in_(_CHECKED_STATES),
            )
            .order_by(HireDeliverable.last_read_at)
            .limit(_BATCH)
            .with_for_update(skip_locked=True)
        )
        hires = HireService(self.db, self.settings)
        for row, hire in rows.tuples().all():
            counts["checked"] += 1
            row.integrity_checked_at = now
            readings = await self._readings(row.id)
            if not readings or row.published_at is None:
                continue
            base = await self._baseline(row, now)
            spike = integrity.view_spike(row.published_at, readings, base)
            if spike and await self._raise(row, hire, FlagCode.VIEW_SPIKE, spike, now):
                counts["flags"] += 1
                if not row.integrity_hold:
                    row.integrity_hold = True
                    counts["holds"] += 1
                    await hires._note(hire, "UNDER_REVIEW", Party.SYSTEM, code=FlagCode.VIEW_SPIKE)
            anomaly = integrity.engagement_anomaly(readings, base)
            if anomaly and await self._raise(row, hire, FlagCode.ENGAGEMENT_ANOMALY, anomaly, now):
                counts["flags"] += 1
            # REGION_MISMATCH needs an audience breakdown; no adapter reports one yet.
        await self.db.flush()
        return counts

    # ---------------------------------------------------------------- review ---

    async def open_flags(self, state: str = FlagState.OPEN) -> list[MetricFlag]:
        rows = await self.db.scalars(
            sa.select(MetricFlag)
            .where(MetricFlag.state == state)
            .order_by(MetricFlag.raised_at)
            .limit(200)
        )
        return [*rows.all()]

    async def decide(
        self, flag_id: uuid.UUID, *, upheld: bool, note: str | None, actor: str
    ) -> MetricFlag:
        """Support's answer. Clearing the last spike ends the holdback extension."""
        flag = await self.db.get(MetricFlag, flag_id)
        if flag is None:
            raise NotFoundError()
        if flag.state != FlagState.OPEN:
            raise ConflictError(details={"reason": "decided", "state": flag.state})
        flag.state = FlagState.UPHELD if upheld else FlagState.CLEARED
        flag.decided_at = utc_now()
        flag.decided_by = actor[:64]
        flag.note = (note or "")[:500] or None
        if flag.code == FlagCode.VIEW_SPIKE and not upheld:
            row = await self.db.get(HireDeliverable, flag.deliverable_id)
            if row is not None:
                row.integrity_hold = False
        await self.db.flush()
        return flag
