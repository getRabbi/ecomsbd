"""V6 channel-profile tables (spec §6.3). ``a61001``."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = [
    "PROFILE_TABLES",
    "MediaKit",
    "PortfolioItem",
    "RateCard",
    "RateCardPackage",
    "SellerShortlist",
    "SellerShortlistItem",
]


class PortfolioItem(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """One video or post: synced from a verified channel or added by link.
    Numbers are what an API said at ``stats_read_at`` (``source_level`` L1/L2);
    a link without an API has none (never creator-typed)."""

    __tablename__ = "portfolio_items"
    __table_args__ = (
        sa.UniqueConstraint(
            "tenant_id", "platform", "content_id", name="uq_portfolio_items_content"
        ),
    )

    channel_row_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    platform: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    content_id: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    kind: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    url: Mapped[str] = mapped_column(sa.String(300), nullable=False)
    title: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    views: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    likes: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    comments: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    source_level: Mapped[str] = mapped_column(sa.String(2), nullable=False, default="L0")
    stats_read_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: The first API reading taken 7–14 days after publishing (H5 view models,
    #: spec §4.1 "views at day 7"); kept once set.
    views_d7: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    views_d7_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: ``SYNC`` (from a verified channel) | ``MANUAL`` (a pasted link).
    source: Mapped[str] = mapped_column(sa.String(8), nullable=False, default="SYNC")
    available: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=True)
    hidden: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    featured: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    #: Work done through an ecomsbd hire (H3 sets both).
    sponsored: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    hire_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


class RateCard(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """One per creator: whether the packages are public, and a short note."""

    __tablename__ = "rate_cards"
    __table_args__ = (sa.UniqueConstraint("tenant_id", name="uq_rate_cards_tenant_id"),)

    published: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    note_en: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    note_bn: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)


class RateCardPackage(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """Format × platform → terms (``HireTerms`` JSON), delivery days, revisions, extras."""

    __tablename__ = "rate_card_packages"

    rate_card_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("rate_cards.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    format: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    platform: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    title: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    terms: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    delivery_days: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    revisions: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=2)
    #: ``{"rush_days": 3, "rush_paisa": 50000}``; licences are in the terms (UGC).
    extras: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    active: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=True)


class MediaKit(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """The creator's choices for the About tab and the shareable media kit.
    Nothing here is public until the creator publishes it (invariant 7)."""

    __tablename__ = "media_kits"
    __table_args__ = (sa.UniqueConstraint("tenant_id", name="uq_media_kits_tenant_id"),)

    published: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    headline_en: Mapped[str | None] = mapped_column(sa.String(160), nullable=True)
    headline_bn: Mapped[str | None] = mapped_column(sa.String(160), nullable=True)
    brands: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    show_brands: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    style_tags: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)


class SellerShortlist(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """A seller's own named list of creators ("Eid campaign"). Creators never see it."""

    __tablename__ = "seller_shortlists"

    name: Mapped[str] = mapped_column(sa.String(80), nullable=False)


class SellerShortlistItem(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "seller_shortlist_items"
    __table_args__ = (
        sa.UniqueConstraint(
            "shortlist_id", "creator_tenant_id", name="uq_seller_shortlist_items_creator"
        ),
    )

    shortlist_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("seller_shortlists.id", ondelete="CASCADE"), nullable=False, index=True
    )
    creator_tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    note: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)


PROFILE_TABLES = (
    "portfolio_items",
    "rate_cards",
    "rate_card_packages",
    "media_kits",
    "seller_shortlists",
    "seller_shortlist_items",
)
