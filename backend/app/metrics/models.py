"""Metric readings and their flags (V6 WP-H3.3, spec §1.2 invariant 4, §2.4, §6.3,
migration ``a63001``). Both ``PartyOwned``: every reading belongs to one hire's
deliverable, so the seller and the creator read it and nobody else does.

* ``metric_snapshots`` (append-only): what a platform API said about the post at
  ``read_at``, with the verification level, the purpose of the reading and the hash
  of the raw item. Settlement reads these rows, never a live API call. Only the
  nightly retention job deletes rows (§1.4); nothing updates one.
* ``metric_flags``: view-integrity reviews (reason codes, deterministic rules).
  A flag changes no amount; ``VIEW_SPIKE`` extends the holdback (bounded) until
  support decides.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PartyOwned, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = [
    "METRIC_TABLES",
    "FlagCode",
    "FlagState",
    "MetricFlag",
    "MetricSnapshot",
    "ReadingPurpose",
    "VideoReading",
]


class ReadingPurpose(StrEnum):
    #: One hour after publishing (spec §2.4 live check).
    LIVE_CHECK = "LIVE_CHECK"
    #: +1 d, +3 d, +7 d and daily inside the settle window.
    SCHEDULE = "SCHEDULE"
    #: The settle day (H4).
    SETTLE = "SETTLE"
    #: The +30-day recheck (H4).
    RECHECK = "RECHECK"
    #: The post could not be seen: read again before the fix window ends.
    MISSING = "MISSING"


class FlagCode(StrEnum):
    VIEW_SPIKE = "VIEW_SPIKE"
    ENGAGEMENT_ANOMALY = "ENGAGEMENT_ANOMALY"
    REGION_MISMATCH = "REGION_MISMATCH"
    RECHECK_DROP = "RECHECK_DROP"


class FlagState(StrEnum):
    OPEN = "OPEN"
    #: Support found nothing wrong: the holdback extension ends.
    CLEARED = "CLEARED"
    #: Support agreed: the case goes on as a dispute or an adjustment.
    UPHELD = "UPHELD"


class MetricSnapshot(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "metric_snapshots"
    __table_args__ = (
        sa.Index("ix_metric_snapshots_deliverable_read", "deliverable_id", "read_at"),
    )

    hire_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=False, index=True
    )
    deliverable_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hire_deliverables.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    content_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: ``L1`` public API, ``L2`` creator-connected API (``L0`` is never written here).
    source_level: Mapped[str] = mapped_column(sa.String(2), nullable=False)
    purpose: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    #: ``False``: the platform did not return the post (removed, private, wrong id).
    available: Mapped[bool] = mapped_column(sa.Boolean, nullable=False)
    views: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    likes: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    comments: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    shares: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    raw_hash: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    read_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)


def _refuse_change(_mapper: Any, _connection: Any, target: Any) -> None:
    raise ValueError("metric_snapshots is append-only: add a new reading")


sa.event.listen(MetricSnapshot, "before_update", _refuse_change)


class VideoReading(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """One tracked reading of a creator's TikTok video (``a86001``): the growth chart.

    Not :class:`MetricSnapshot`: no settlement, holdback or integrity rule reads this
    table, so reading a video more often can never change what is paid. A count TikTok
    did not give is ``None``, never 0. ``tenant_id`` is the creator."""

    __tablename__ = "video_readings"
    __table_args__ = (sa.UniqueConstraint("item_id", "read_at", name="uq_video_readings_item"),)

    item_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("portfolio_items.id", ondelete="CASCADE"), nullable=False
    )
    views: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    likes: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    comments: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    shares: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    read_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)


class MetricFlag(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "metric_flags"
    __table_args__ = (
        sa.UniqueConstraint("deliverable_id", "code", name="uq_metric_flags_code"),
        sa.Index("ix_metric_flags_state", "state"),
    )

    hire_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=False, index=True
    )
    deliverable_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hire_deliverables.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    state: Mapped[str] = mapped_column(sa.String(10), nullable=False, default=FlagState.OPEN)
    #: The numbers the rule saw (explainable, V5 §3.10); never a customer.
    details: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    raised_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    note: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)


METRIC_TABLES = ("metric_snapshots", "metric_flags", "video_readings")
