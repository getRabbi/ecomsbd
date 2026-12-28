"""Today cards (migration ``a82001``): one photo and one line a verified shop or creator
shows for 24 hours, and the reports about it. The rules are in :mod:`app.market.today`."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, TZDateTime

__all__ = ["HoldReason", "MarketTodayCard", "MarketTodayReport", "TodayKind", "TodayState"]


class TodayKind(StrEnum):
    FREE_TODAY = "FREE_TODAY"
    NEW_WORK = "NEW_WORK"
    OFFER = "OFFER"
    NEW_PRODUCT = "NEW_PRODUCT"
    NEED_CREATORS = "NEED_CREATORS"
    BACK_IN_STOCK = "BACK_IN_STOCK"


class TodayState(StrEnum):
    #: Shown until ``expires_at``; no job moves it on after that.
    LIVE = "LIVE"
    #: Only its own workspace and staff see it, until staff decide.
    HELD = "HELD"
    REMOVED = "REMOVED"
    #: Its workspace took it down early.
    ENDED = "ENDED"


class HoldReason(StrEnum):
    #: A contact detail, a prohibited word or a typed sales claim: never shown yet.
    WORDS = "WORDS"
    REPORTS = "REPORTS"


class MarketTodayCard(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_today_cards"
    __table_args__ = (sa.Index("ix_market_today_cards_state_expires", "state", "expires_at"),)

    user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: ``SELLER`` or ``CREATOR``: who posted it. The other side sees it.
    side: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    kind: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: Contact details are masked on write; the original is not kept.
    line: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    text: Mapped[str | None] = mapped_column(sa.String(140), nullable=True)
    image_key: Mapped[str] = mapped_column(sa.String(400), nullable=False)
    #: What it is about, and where its price comes from: at most one of the two.
    package_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("rate_card_packages.id", ondelete="SET NULL"), nullable=True
    )
    listing_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("market_listings.id", ondelete="SET NULL"), nullable=True
    )
    state: Mapped[str] = mapped_column(sa.String(8), nullable=False, default=TodayState.LIVE)
    hold_reason: Mapped[str | None] = mapped_column(sa.String(8), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    #: Ended by its workspace or removed by staff before its time.
    ended_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    report_count: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(sa.String(400), nullable=True)


class MarketTodayReport(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """``tenant_id`` is who reported; the card's workspace never learns it."""

    __tablename__ = "market_today_reports"
    __table_args__ = (
        sa.UniqueConstraint("card_id", "tenant_id", name="uq_market_today_reports_card_tenant"),
    )

    card_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_today_cards.id", ondelete="CASCADE"), nullable=False
    )
    #: ``app.reviews.models.ReportReason`` without ``WRONG_DEAL``.
    reason: Mapped[str] = mapped_column(sa.String(16), nullable=False)
