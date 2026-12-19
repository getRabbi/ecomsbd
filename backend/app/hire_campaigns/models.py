"""V6 campaign tables (spec §6.3). ``a62001``."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PartyOwned, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

__all__ = [
    "ACTIVE_STATES",
    "HIRE_CAMPAIGN_TABLES",
    "OPEN_BIDS",
    "SWARM_TABLES",
    "BidKind",
    "BidState",
    "CounterState",
    "HireCampaign",
    "HireCampaignBid",
    "HireCampaignCounter",
    "HireCampaignInvite",
    "HireCampaignItem",
    "HireCampaignState",
    "SlotState",
    "SwarmSlot",
    "Visibility",
]


class HireCampaignState(StrEnum):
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
    HireCampaignState.PENDING_REVIEW,
    HireCampaignState.OPEN,
    HireCampaignState.REVIEWING,
    HireCampaignState.RUNNING,
)


class Visibility(StrEnum):
    PUBLIC = "PUBLIC"
    INVITE_ONLY = "INVITE_ONLY"


class HireCampaign(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """The seller's brief that produces hires (H1). ``brief`` holds the validated
    ``hire_campaigns.brief.Brief``; the columns are what lists filter and jobs read."""

    __tablename__ = "hire_campaigns"
    __table_args__ = (
        sa.CheckConstraint("budget_paisa > 0", name="budget_positive"),
        sa.CheckConstraint(
            "per_creator_max_paisa > 0 AND per_creator_max_paisa <= budget_paisa",
            name="per_creator_within_budget",
        ),
        sa.CheckConstraint(
            "slots_filled >= 0 AND swarm_pool_paisa >= 0 AND swarm_funded_paisa >= 0",
            name="swarm_money_not_negative",
        ),
    )

    title: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    category: Mapped[str] = mapped_column(sa.String(60), nullable=False, index=True)
    objective: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    state: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=HireCampaignState.DRAFT, index=True
    )
    visibility: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=Visibility.PUBLIC
    )
    #: ``FIXED`` (creators apply at the brief's price) | ``BIDDING`` | ``SWARM``
    #: (H4, H12: one fixed price for ``slots`` creators who join and are hired at once).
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
    # ------------------------------------------------ swarm (H4, §2.10.7) ---
    slots: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    slots_filled: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    #: The seller fee rate frozen when the slots were funded (every slot pays the same).
    swarm_fee_bps: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    pricing_version_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: ``slots × (price + fee)`` moved into the reserve when the campaign opened.
    swarm_funded_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: What of that is in no hire yet (unfilled or released slots).
    swarm_pool_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: The unfilled part returned to the wallet when the intake ended.
    swarm_refunded_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)


class HireCampaignItem(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """One thing the brief asks for: a format on some platforms, for a product."""

    __tablename__ = "hire_campaign_items"

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hire_campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    product_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    listing_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    format: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    platforms: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)


class BidKind(StrEnum):
    #: A fixed-price brief: the creator applies at the brief's terms.
    APPLICATION = "APPLICATION"
    BID = "BID"


class BidState(StrEnum):
    SUBMITTED = "SUBMITTED"
    SHORTLISTED = "SHORTLISTED"
    #: The seller offered other terms; the creator's turn.
    COUNTERED = "COUNTERED"
    ACCEPTED = "ACCEPTED"
    DECLINED = "DECLINED"
    WITHDRAWN = "WITHDRAWN"
    EXPIRED = "EXPIRED"


OPEN_BIDS = (BidState.SUBMITTED, BidState.SHORTLISTED, BidState.COUNTERED)


class HireCampaignBid(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    """A creator's application or sealed bid for one item (H2). Party-owned: the
    seller and this creator read it, no other creator ever does."""

    __tablename__ = "hire_campaign_bids"
    __table_args__ = (
        sa.UniqueConstraint(
            "item_id", "creator_tenant_id", name="uq_hire_campaign_bids_item_creator"
        ),
        sa.CheckConstraint("funding_paisa >= 0", name="funding_not_negative"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hire_campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    kind: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    format: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    platform: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    terms: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    pricing_model: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: What the seller would fund (price or cap): for sorting, never an amount paid.
    funding_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    delivery_date: Mapped[date] = mapped_column(sa.Date, nullable=False)
    revisions: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=2)
    pitch: Mapped[str] = mapped_column(sa.String(1000), nullable=False)
    samples: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    state: Mapped[str] = mapped_column(sa.String(12), nullable=False, index=True)
    edit_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    #: The creator accepted the seller's counter: these terms are agreed.
    agreed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    decline_reason: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    hire_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)


class CounterState(StrEnum):
    OPEN = "OPEN"
    ACCEPTED = "ACCEPTED"
    DECLINED = "DECLINED"
    #: Replaced by a newer counter, a withdrawal or a decline.
    SUPERSEDED = "SUPERSEDED"
    #: Nobody answered in ``HIRE_ACCEPT_HOURS``.
    EXPIRED = "EXPIRED"


class HireCampaignCounter(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    """The seller's other terms for one bid. At most one is OPEN."""

    __tablename__ = "hire_campaign_counters"

    bid_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hire_campaign_bids.id", ondelete="CASCADE"), nullable=False, index=True
    )
    terms: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    message: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    state: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    offered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    answered_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class HireCampaignInvite(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    """The seller asked this creator to apply; opens an INVITE_ONLY brief to them."""

    __tablename__ = "hire_campaign_invites"
    __table_args__ = (
        sa.UniqueConstraint(
            "campaign_id", "creator_tenant_id", name="uq_hire_campaign_invites_creator"
        ),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hire_campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    note: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)


class SlotState(StrEnum):
    #: The creator joined and holds a funded hire.
    FILLED = "FILLED"
    #: The hire was cancelled while the intake was open: the slot is free again.
    RELEASED = "RELEASED"


class SwarmSlot(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    """One creator's place in a swarm campaign (§6.3 ``swarm_slots``, H12): joined at
    the brief's fixed price, auto-accepted, paid from the money funded at publish."""

    __tablename__ = "swarm_slots"
    __table_args__ = (
        sa.UniqueConstraint("campaign_id", "creator_tenant_id", name="uq_swarm_slots_creator"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hire_campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    platform: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    hire_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False, index=True)
    state: Mapped[str] = mapped_column(sa.String(10), nullable=False, default=SlotState.FILLED)
    joined_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


SWARM_TABLES = ("swarm_slots",)

HIRE_CAMPAIGN_TABLES = (
    "hire_campaigns",
    "hire_campaign_items",
    "hire_campaign_bids",
    "hire_campaign_counters",
    "hire_campaign_invites",
)
