"""V6 metrics jobs (spec §6.5, WP-H3.3): snapshots every 30 minutes, integrity hourly,
retention nightly. Each runs in the system session, in bounded batches, whatever the
flags say (a switched-off feature must not strand a hire's readings)."""

from __future__ import annotations

from typing import Any

from app.core.logging import get_logger

__all__ = ["metrics_integrity", "metrics_retention", "metrics_snapshot"]

log = get_logger(__name__)


async def metrics_snapshot(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    from app.core.config import get_settings
    from app.db.session import system_session
    from app.metrics.snapshots import SnapshotService

    async with system_session("metrics: snapshots due") as db:
        counts = await SnapshotService(db, get_settings()).run_due()
    log.info("metrics snapshot", extra=counts)
    return counts


async def metrics_integrity(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    from app.core.config import get_settings
    from app.db.session import system_session
    from app.metrics.flags import FlagService

    async with system_session("metrics: integrity rules") as db:
        counts = await FlagService(db, get_settings()).run_due()
    log.info("metrics integrity", extra=counts)
    return counts


async def metrics_retention(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    from app.core.config import get_settings
    from app.db.session import system_session
    from app.metrics.retention import run_retention
    from app.metrics.tracking import thin_readings

    async with system_session("metrics: retention") as db:
        counts = await run_retention(db, get_settings())
        counts["video_readings_deleted"] = await thin_readings(db)
    log.info("metrics retention", extra=counts)
    return counts
