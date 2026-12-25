"""Review rows (V5 spec §3.12, §6.7, migration ``a56001``; V6 §2.10.9, ``a66001``).

``market_reviews`` (party; replies, reports and staff decisions: ``a80001``): one side's review of one contract or one V6 hire, 1-5 stars,
tags from a fixed list and a short masked text. Double-blind: neither side
reads the other's review until both have written one, or until 14 days after
the first one (``reveal_due_at``); after that the window is closed. A review
is final: it is never edited or deleted by its author. The other side may answer
it once (``reply_*``) and report it once (``report_*``); only staff hide its text or
remove it (``moderation_*``, :mod:`app.reviews.moderation`). Which reviews count in a
number is decided in one place: :mod:`app.reviews.counted`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PartyOwned, PrimaryKeyMixin, TimestampMixin
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = ["REVIEW_TABLES", "MarketReview", "ModerationState", "ReportReason"]


class ModerationState(StrEnum):
    VISIBLE = "VISIBLE"
    #: Nobody reads the text; the stars and tags still count.
    TEXT_HIDDEN = "TEXT_HIDDEN"
    #: Counts nowhere; only the two sides still see that it was there.
    REMOVED = "REMOVED"


class ReportReason(StrEnum):
    ABUSE = "ABUSE"
    PRIVATE_INFO = "PRIVATE_INFO"
    FAKE = "FAKE"
    WRONG_DEAL = "WRONG_DEAL"


class MarketReview(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_reviews"
    __table_args__ = (
        sa.UniqueConstraint("contract_id", "author_side", name="uq_market_reviews_contract_side"),
        sa.UniqueConstraint("hire_id", "author_side", name="uq_market_reviews_hire_side"),
        sa.CheckConstraint("(contract_id IS NULL) <> (hire_id IS NULL)", name="one_subject"),
        sa.CheckConstraint("stars BETWEEN 1 AND 5", name="stars_range"),
        # Reports staff have not decided yet (the queue in the admin panel).
        sa.Index(
            "ix_market_reviews_open_reports",
            "reported_at",
            postgresql_where=sa.text("reported_at IS NOT NULL AND moderated_at IS NULL"),
            sqlite_where=sa.text("reported_at IS NOT NULL AND moderated_at IS NULL"),
        ),
    )

    #: What the review is about: a V5 contract or a V6 hire, exactly one of them.
    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("market_contracts.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    hire_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("hires.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    #: ``SELLER`` or ``CREATOR``: who wrote it. The review is about the other side.
    author_side: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    stars: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    #: Tag codes from ``app.reviews.trust.TAGS[author_side]`` (a hire: ``HIRE_TAGS``).
    tags: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    #: Contact details masked on write (§3.14); the original is not kept.
    text: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    text_masked: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    submitted_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    #: When this review is shown even if the other side never writes one.
    reveal_due_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, index=True)
    revealed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True, index=True)
    #: The reviewed side's one answer, contact details masked on write.
    reply_text: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    reply_masked: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=False, server_default=sa.false()
    )
    reply_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    reply_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: The reviewed side's one report (:class:`ReportReason`); the note is for staff only.
    report_reason: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    report_note: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    reported_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    moderation_state: Mapped[str] = mapped_column(
        sa.String(12),
        nullable=False,
        default=str(ModerationState.VISIBLE),
        server_default=str(ModerationState.VISIBLE),
    )
    moderated_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    moderated_by: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    moderation_note: Mapped[str | None] = mapped_column(sa.String(400), nullable=True)


REVIEW_TABLES: tuple[str, ...] = ("market_reviews",)
