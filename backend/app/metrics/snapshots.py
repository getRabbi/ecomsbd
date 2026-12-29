"""The snapshot scheduler (V6 WP-H3.3, spec §1.2 invariant 4, §1.4, §2.4, §2.6, §6.5).

Every published post on a platform whose API serves is read on its schedule
(``schedule.py``): one batched call per platform (per creator where the platform
needs the creator's connection), inside the adapter's quota bucket. Every reading is
a new ``metric_snapshots`` row, available or not. A LIVE post the API stops
returning has ``HIRE_LIVE_FIX_HOURS`` to come back; then it counts as removed and a
hire still measuring goes to a dispute (§2.6: FLAT 0, CPM on the views until removal).
The live check one hour after publishing goes through :meth:`SnapshotService.read`
too, so it is the first snapshot.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.logging import get_logger
from app.hires.models import DeliverableState, Hire, HireDeliverable, HireState, LiveCheck
from app.market.deal_models import Party
from app.metrics.models import MetricSnapshot, ReadingPurpose
from app.metrics.schedule import schedule_for
from app.social.models import ConnectionStatus, SocialConnection
from app.social.port import (
    ContentRef,
    PlatformUnavailableError,
    QuotaExhaustedError,
    SocialError,
    SocialPlatform,
    StatsReading,
    get_manifest,
)
from app.social.registry import platform_for

__all__ = [
    "TRANSIENT",
    "SnapshotService",
    "adapter_for",
    "content_ref",
    "level_of",
    "reading_ok",
]

log = get_logger(__name__)

D = DeliverableState
S = HireState
#: Adapter failures that pass (retry later) rather than mean "no API here".
TRANSIENT = ("NETWORK", "RATE_LIMITED", "HTTP_")
_BATCH = 2_000
#: Hire states whose post is still read (until the recheck).
_READ_STATES = (S.MEASURING, S.SETTLED, S.DISPUTED)

Item = tuple[HireDeliverable, Hire]


def content_ref(raw: dict[str, object]) -> ContentRef:
    return ContentRef(
        platform=str(raw["platform"]),
        content_id=str(raw["content_id"]),
        kind=str(raw["kind"]),
        url=str(raw["url"]),
        channel_id=raw.get("channel_id"),  # type: ignore[arg-type]
    )


def reading_ok(reading: StatsReading | None, ref: ContentRef) -> bool:
    """Up, public and still on the channel it was published on."""
    if reading is None or not reading.available:
        return False
    if reading.privacy not in (None, "public"):
        return False
    return (
        reading.channel_id is None or ref.channel_id is None or reading.channel_id == ref.channel_id
    )


async def adapter_for(
    db: AsyncSession, settings: Settings, platform: str | None, creator_tenant_id: uuid.UUID
) -> tuple[SocialPlatform | None, str | None]:
    """The platform's adapter for this creator, or ``None`` and why it does not serve.
    A transient failure (network, rate limit, HTTP) raises: try again later."""
    from app.hires.formats import API_PLATFORMS

    if platform not in API_PLATFORMS:
        return None, "NO_API"
    connection = None
    # TikTok opens every account of the creator by itself (:mod:`app.social.tiktok`).
    if get_manifest(platform).needs_connection and platform != "tiktok":
        from app.social.connections import ConnectionService

        live = await db.scalar(
            sa.select(SocialConnection)
            .where(
                SocialConnection.tenant_id == creator_tenant_id,
                SocialConnection.platform == platform,
                SocialConnection.status == ConnectionStatus.LIVE,
            )
            .limit(1)
        )
        connection = ConnectionService(db, settings).connection(live) if live else None
    try:
        adapter = await platform_for(
            platform, db, settings, connection=connection, tenant_id=creator_tenant_id
        )
        return adapter, None
    except PlatformUnavailableError as exc:
        if (exc.reason or "HTTP_").startswith(TRANSIENT):
            raise
        return None, exc.reason


def level_of(adapter: SocialPlatform) -> str:
    """How far this adapter's numbers may be trusted: the platform's own level, except
    through TikTok's Sandbox app (``T2``: shown, never paid on)."""
    return str(getattr(adapter, "level", None) or adapter.manifest.level)


class SnapshotService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def read(
        self, items: list[Item], purpose: ReadingPurpose, now: datetime | None = None
    ) -> dict[uuid.UUID, tuple[StatsReading | None, ContentRef]]:
        """Read ``items`` in batches and store one snapshot each. Deliverables whose
        platform does not answer are left out (they are read on a later run)."""
        now = now or utc_now()
        groups: dict[tuple[str, uuid.UUID | None], list[Item]] = defaultdict(list)
        for row, hire in items:
            if row.content_ref is None or row.platform is None:
                continue
            owner = hire.creator_tenant_id if get_manifest(row.platform).needs_connection else None
            groups[(row.platform, owner)].append((row, hire))
        out: dict[uuid.UUID, tuple[StatsReading | None, ContentRef]] = {}
        for (platform, _), group in groups.items():
            try:
                adapter, _why = await adapter_for(
                    self.db, self.settings, platform, group[0][1].creator_tenant_id
                )
                if adapter is None:
                    continue
                refs = [content_ref(row.content_ref or {}) for row, _ in group]
                readings = await adapter.read_stats(refs, purpose="snapshots")
            except QuotaExhaustedError:
                log.warning("snapshots: quota exhausted", extra={"platform": platform})
                break
            except SocialError as exc:
                log.warning("snapshots: platform skipped", extra={"code": exc.code})
                continue
            found = {r.ref.content_id: r for r in readings}
            level = level_of(adapter)
            for (row, hire), ref in zip(group, refs, strict=True):
                reading = found.get(ref.content_id)
                if reading is None and platform == "tiktok":
                    continue  # its account did not answer: that is not "removed"
                self._store(row, hire, ref, reading, level, purpose, now)
                out[row.id] = (reading, ref)
        await self.db.flush()
        return out

    def _store(
        self,
        row: HireDeliverable,
        hire: Hire,
        ref: ContentRef,
        reading: StatsReading | None,
        level: str,
        purpose: ReadingPurpose,
        now: datetime,
    ) -> None:
        ok = reading_ok(reading, ref)
        self.db.add(
            MetricSnapshot(
                seller_tenant_id=hire.seller_tenant_id,
                creator_tenant_id=hire.creator_tenant_id,
                hire_id=hire.id,
                deliverable_id=row.id,
                platform=ref.platform,
                content_id=ref.content_id[:64],
                source_level=level,
                purpose=purpose,
                available=ok,
                views=reading.views if ok and reading else None,
                likes=reading.likes if ok and reading else None,
                comments=reading.comments if ok and reading else None,
                shares=reading.shares if ok and reading else None,
                raw_hash=(reading.raw_hash if reading else None),
                read_at=now,
            )
        )
        row.last_read_at = now

    def plan_next(self, row: HireDeliverable, hire: Hire, now: datetime) -> None:
        """The next slot on the post's schedule (``None`` after the recheck)."""
        if row.published_at is None:
            row.next_reading_at = None
            return
        plan = schedule_for(
            hire.terms, row.published_at, recheck_days=self.settings.hire_recheck_days
        )
        row.next_reading_at = plan.next_after(now)
        if row.missing_since is not None:
            back_by = row.missing_since + timedelta(hours=self.settings.hire_live_fix_hours)
            if row.next_reading_at is None or back_by < row.next_reading_at:
                row.next_reading_at = back_by

    async def _due(self, now: datetime) -> list[Item]:
        rows = await self.db.execute(
            sa.select(HireDeliverable, Hire)
            .join(Hire, Hire.id == HireDeliverable.hire_id)
            .where(
                HireDeliverable.state == D.LIVE,
                HireDeliverable.live_check == LiveCheck.API,
                HireDeliverable.next_reading_at <= now,
                Hire.state.in_(_READ_STATES),
            )
            .order_by(HireDeliverable.next_reading_at)
            .limit(_BATCH)
            .with_for_update(skip_locked=True)
        )
        return [(d, h) for d, h in rows.tuples().all()]

    async def run_due(self, now: datetime | None = None) -> dict[str, int]:
        """``metrics_snapshot`` (system session, every 30 minutes)."""
        from app.hires.service import HireService

        now = now or utc_now()
        counts = {"read": 0, "missing": 0, "back": 0, "removed": 0, "waiting": 0}
        due = await self._due(now)
        by_slot: dict[ReadingPurpose, list[Item]] = defaultdict(list)
        for row, hire in due:
            by_slot[self._purpose(row, hire)].append((row, hire))
        hires = HireService(self.db, self.settings)
        for purpose, items in by_slot.items():
            found = await self.read(items, purpose, now)
            counts["waiting"] += len(items) - len(found)
            for row, hire in items:
                if row.id not in found:
                    continue
                counts["read"] += 1
                reading, ref = found[row.id]
                if reading_ok(reading, ref):
                    if row.missing_since is not None:
                        row.missing_since = None
                        await hires._note(hire, "CONTENT_BACK", Party.SYSTEM)
                        counts["back"] += 1
                elif row.missing_since is None:
                    row.missing_since = now
                    await hires._note(hire, "CONTENT_MISSING", Party.SYSTEM)
                    counts["missing"] += 1
                elif row.removed_at is None and now >= row.missing_since + timedelta(
                    hours=self.settings.hire_live_fix_hours
                ):
                    row.removed_at = row.missing_since
                    counts["removed"] += 1
                    if hire.state == S.MEASURING:
                        await hires.move(
                            hire,
                            S.DISPUTED,
                            "CONTENT_REMOVED",
                            Party.SYSTEM,
                            reason="REMOVED_EARLY",
                        )
                    else:
                        await hires._note(hire, "CONTENT_REMOVED", Party.SYSTEM)
                self.plan_next(row, hire, now)
        await self.db.flush()
        return counts

    def _purpose(self, row: HireDeliverable, hire: Hire) -> ReadingPurpose:
        if row.missing_since is not None:
            return ReadingPurpose.MISSING
        if row.published_at is None or row.next_reading_at is None:
            return ReadingPurpose.SCHEDULE
        plan = schedule_for(
            hire.terms, row.published_at, recheck_days=self.settings.hire_recheck_days
        )
        return plan.purpose(row.next_reading_at)
