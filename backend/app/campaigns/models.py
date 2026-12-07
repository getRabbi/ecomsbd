"""V6 campaign tables (spec §6.3). ``a62001``."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

__all__ = [
    "ACTIVE_STATES",
    "CAMPAIGN_TABLES",
    "Campaign",
    "CampaignItem",
    "CampaignState",
    "Visibility",
]


class CampaignState(StrEnum):
    DRAFT = "DRAFT"
    #: Held by moderation (§2.10.5); support opens or rejects it.
    PENDING_REVIEW = "PENDING_REVIEW"
    REJECTED = "REJECTED"
    #: Accepting applications or bids until ``apply_until``.
    OPEN = "OPEN"
    REVIEWING = "REVIEWING"
    #: At least one hire is active.
    RUNNING = "RUNNING"
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"


#: What counts against the ``hire_active_campaigns`` entitlement.
ACTIVE_STATES = (
    CampaignState.PENDING_REVIEW,
    CampaignState.OPEN,
    CampaignState.REVIEWING,
    CampaignState.RUNNING,
)


class Visibility(StrEnum):
    PUBLIC = "PUBLIC"
    INVITE_ONLY = "INVITE_ONLY"


class Campaign(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """The seller's brief that produces hires (H1). ``brief`` holds the validated
    ``campaigns.brief.Brief``; the columns are what lists filter and jobs read."""

    __tablename__ = "campaigns"
    __table_args__ = (
        sa.CheckConstraint("budget_paisa > 0", name="budget_positive"),
        sa.CheckConstraint(
            "per_creator_max_paisa > 0 AND per_creator_max_paisa <= budget_paisa",
            name="per_creator_within_budget",
        ),
    )

    title: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    category: Mapped[str] = mapped_column(sa.String(60), nullable=False, index=True)
    objective: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    state: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=CampaignState.DRAFT, index=True
    )
    visibility: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=Visibility.PUBLIC
    )
    #: ``FIXED`` (creators apply at the brief's price) | ``BIDDING``.
    pricing_mode: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    brief: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    budget_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    per_creator_max_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    settle_days: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=7)
    apply_until: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, index=True)
    template_key: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    moderation_reason: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True, index=True)
    closed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)


class CampaignItem(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """One thing the brief asks for: a format on some platforms, for a product."""

    __tablename__ = "campaign_items"

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    product_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    listing_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    format: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    platforms: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)


CAMPAIGN_TABLES = ("campaigns", "campaign_items")
