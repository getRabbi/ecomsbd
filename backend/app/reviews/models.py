"""Review rows (V5 spec §3.12, §6.7, migration ``a56001``; V6 §2.10.9, ``a66001``).

``market_reviews`` (party): one side's review of one contract or one V6 hire, 1-5 stars,
tags from a fixed list and a short masked text. Double-blind: neither side
reads the other's review until both have written one, or until 14 days after
the first one (``reveal_due_at``); after that the window is closed. A review
is final: it is never edited or deleted by its author.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PartyOwned, PrimaryKeyMixin, TimestampMixin
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = ["REVIEW_TABLES", "MarketReview"]


class MarketReview(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_reviews"
    __table_args__ = (
        sa.UniqueConstraint("contract_id", "author_side", name="uq_market_reviews_contract_side"),
        sa.UniqueConstraint("hire_id", "author_side", name="uq_market_reviews_hire_side"),
        sa.CheckConstraint("(contract_id IS NULL) <> (hire_id IS NULL)", name="one_subject"),
        sa.CheckConstraint("stars BETWEEN 1 AND 5", name="stars_range"),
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


REVIEW_TABLES: tuple[str, ...] = ("market_reviews",)
