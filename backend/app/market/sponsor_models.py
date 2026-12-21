"""Sponsored deals (V5 spec §3.2 ``SPONSORED``, WP-M6.4, migration ``a56002``).

A seller pays a creator a flat fee for a post, on top of the listing's
commission or private commission terms. ESCROW only: the seller's own offer
reserves the fee and the platform fee from the wallet (so a creator never
accepts unfunded money), and the reserve is released to the creator when the
seller approves the post (or does not answer in time). Every other ending
returns the reserve to the seller's wallet.

``market_sponsorships`` is ``PartyOwned`` (ADR 0007): both sides read it, a
third workspace gets 404, the party columns never change.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PartyOwned, PrimaryKeyMixin, TimestampMixin
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

__all__ = [
    "OPEN_SPONSORSHIP_STATES",
    "MarketSponsorship",
    "SponsorshipEnd",
    "SponsorshipState",
]


class SponsorshipState(StrEnum):
    #: The seller's offer, funded, waiting for the creator.
    OFFERED = "OFFERED"
    #: Accepted: the contract exists, the creator owes the post.
    FUNDED = "FUNDED"
    #: The creator sent the post; the seller approves or asks for changes.
    POST_SUBMITTED = "POST_SUBMITTED"
    #: A CONTENT_BREACH or FRAUD dispute on the contract holds the money.
    DISPUTED = "DISPUTED"
    #: The fee (all of it, or a mediated share) went to the creator.
    RELEASED = "RELEASED"
    #: Accepted, then ended without a post: the seller got the money back.
    REFUNDED = "REFUNDED"
    #: The offer ended before acceptance (declined, withdrawn, superseded, expired).
    CLOSED = "CLOSED"


class SponsorshipEnd(StrEnum):
    DECLINED = "DECLINED"
    WITHDRAWN = "WITHDRAWN"
    SUPERSEDED = "SUPERSEDED"
    EXPIRED = "EXPIRED"
    #: No post by the due date.
    POST_MISSED = "POST_MISSED"
    #: The creator gave the sponsorship up before posting.
    CREATOR_CANCELLED = "CREATOR_CANCELLED"
    APPROVED = "APPROVED"
    #: The seller did not answer the post in time.
    AUTO_APPROVED = "AUTO_APPROVED"
    DISPUTE = "DISPUTE"


#: Money is reserved for the sponsorship in these states.
OPEN_SPONSORSHIP_STATES = (
    SponsorshipState.OFFERED,
    SponsorshipState.FUNDED,
    SponsorshipState.POST_SUBMITTED,
    SponsorshipState.DISPUTED,
)


class MarketSponsorship(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_sponsorships"
    __table_args__ = (
        sa.UniqueConstraint("message_id", name="uq_market_sponsorships_message"),
        sa.CheckConstraint("fee_paisa > 0", name="fee_positive"),
        sa.CheckConstraint(
            "reserved_paisa >= 0 AND released_paisa >= 0 AND refunded_paisa >= 0",
            name="amounts_not_negative",
        ),
    )

    listing_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_listings.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_threads.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    #: The chat message (kind ``SPONSORED``) that carries the offer.
    message_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    state: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=SponsorshipState.OFFERED, index=True
    )
    end_reason: Mapped[str | None] = mapped_column(sa.String(20), nullable=True)
    #: The creator's gross fee (before TDS).
    fee_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    #: The platform fee on top, charged to the seller (the Pricing Book's at the offer).
    platform_fee_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    fee_bps: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    pricing_version_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: The shop's plan when the offer was made; its rate is ``fee_bps``.
    seller_plan_code: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    #: What a promotion took off the platform fee (already subtracted above).
    fee_discount_paisa: Mapped[int] = mapped_column(
        Paisa, nullable=False, default=0, server_default="0"
    )
    promotion_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    tds_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    reserved_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: The creator's gross share paid out of the reserve (all of the fee, or a
    #: mediated part of it).
    released_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    refunded_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: Private commission ``TermsV1`` for the contract; ``None`` = the listing's.
    terms: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    #: What the post must show; masked like chat before a contract.
    brief: Mapped[str] = mapped_column(sa.String(500), nullable=False)
    brief_masked: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    post_due_days: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    offered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    offer_expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    post_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: The post under review (a ``market_contract_posts`` row; its URL is kept
    #: here too, so the decision stays readable if the post row goes).
    post_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    post_url: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    post_platform: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    review_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    change_requests: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    change_note: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    #: The state a dispute froze (back to it when the dispute is withdrawn).
    disputed_from: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    dispute_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
