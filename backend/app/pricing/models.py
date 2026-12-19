"""``pricing_versions``: append-only versions of the Pricing Book.

A version is edited only while it is a DRAFT. Publishing gives it its number and its
``effective_from``; after that its ``body`` never changes. What is in force at a moment
follows from ``effective_from`` alone (``app.pricing.service.pick``): ``state`` is for
people and for the database's one-draft / one-scheduled / one-active rule.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TimestampMixin
from app.db.types import JSONColumn, TZDateTime

__all__ = ["PricingState", "PricingVersion"]


class PricingState(StrEnum):
    DRAFT = "DRAFT"
    SCHEDULED = "SCHEDULED"
    ACTIVE = "ACTIVE"
    #: Replaced by a later version, or (``effective_from`` empty) withdrawn before it began.
    RETIRED = "RETIRED"


class PricingVersion(Base, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "pricing_versions"
    __table_args__ = (
        sa.UniqueConstraint("number", name="uq_pricing_versions_number"),
        sa.Index(
            "uq_pricing_versions_one_per_state",
            "state",
            unique=True,
            postgresql_where=sa.text("state <> 'RETIRED'"),
            sqlite_where=sa.text("state <> 'RETIRED'"),
        ),
    )

    #: Given at publish; ``None`` while a draft.
    number: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    state: Mapped[str] = mapped_column(sa.String(12), nullable=False, default=PricingState.DRAFT)
    effective_from: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: ``app.pricing.schema.PriceBody``.
    body: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    reason: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    created_by: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    published_by: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


def _keep_published_bodies(_mapper: Any, _connection: Any, target: PricingVersion) -> None:
    attrs = sa.inspect(target).attrs
    before = attrs.state.history.deleted or [target.state]
    if attrs.body.history.has_changes() and before[0] != PricingState.DRAFT:
        raise ValueError("a published pricing version never changes: publish a new one")


sa.event.listen(PricingVersion, "before_update", _keep_published_bodies)
