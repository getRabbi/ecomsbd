"""Deal rows between one seller and one creator (V5 spec §6.3, migration ``a52001``).

Every table here is ``PartyOwned`` (ADR 0007): the seller and the creator both
read it, a third workspace gets 404, and the two party columns never change.

* ``market_contracts``: a creator promoting one listing, with the terms frozen
  at the start (``terms_snapshot``). At most one ACTIVE/PAUSED contract per
  (listing, creator), enforced in the service under a row lock on the listing.
  A reduction of the listing's terms waits in ``pending_terms_*`` until the
  creator accepts it or the notice period passes (§3.3).
* ``market_applications`` / ``market_invites``: the APPROVAL and INVITE starts.
* ``market_threads`` / ``market_messages``: deal chat, masked before a contract
  (§3.14), offers that create or update a contract. V6: a hire or a campaign's
  creator has a thread without a listing (``hire_id`` / ``campaign_id``).
* ``market_tracking_links`` / ``market_promo_codes``: what the creator shares, for
  a contract, a V6 hire (``hire_id``) or both.
* ``market_link_clicks``: one row per ``/go`` click (hashed address, bot flags),
  kept 90 days.
* ``market_contract_posts``: proof of promotion; ``market_sample_requests``:
  free samples that become zero-value ``SEEDING`` orders.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PartyOwned, PrimaryKeyMixin, TimestampMixin
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = [
    "DEAL_TABLES",
    "ApplicationState",
    "ContractSource",
    "ContractStatus",
    "InviteState",
    "MarketApplication",
    "MarketContract",
    "MarketContractPost",
    "MarketInvite",
    "MarketLinkClick",
    "MarketMessage",
    "MarketPromoCode",
    "MarketSampleRequest",
    "MarketThread",
    "MarketTrackingLink",
    "MessageKind",
    "OfferState",
    "Party",
    "SampleState",
    "TermsOrigin",
]


class Party(StrEnum):
    SELLER = "SELLER"
    CREATOR = "CREATOR"
    SYSTEM = "SYSTEM"


class ContractSource(StrEnum):
    OPEN_TAKE = "OPEN_TAKE"
    APPLICATION = "APPLICATION"
    INVITE = "INVITE"
    CUSTOM_OFFER = "CUSTOM_OFFER"
    #: A sponsored offer was accepted (WP-M6.4).
    SPONSORED = "SPONSORED"
    #: The CPA part of a V6 hire.
    HIRE = "HIRE"


class ContractStatus(StrEnum):
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    ENDED = "ENDED"


class TermsOrigin(StrEnum):
    #: The listing's public terms; later listing versions reach the contract.
    LISTING = "LISTING"
    #: Private terms (an invite's or an accepted offer's); listing changes do not.
    PRIVATE = "PRIVATE"


class ApplicationState(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DECLINED = "DECLINED"
    WITHDRAWN = "WITHDRAWN"
    EXPIRED = "EXPIRED"


class InviteState(StrEnum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    DECLINED = "DECLINED"
    WITHDRAWN = "WITHDRAWN"
    EXPIRED = "EXPIRED"


class MessageKind(StrEnum):
    TEXT = "TEXT"
    OFFER = "OFFER"
    SYSTEM = "SYSTEM"
    ATTACHMENT = "ATTACHMENT"
    #: A sponsored offer (WP-M6.4); its state lives on ``market_sponsorships``.
    SPONSORED = "SPONSORED"


class OfferState(StrEnum):
    OPEN = "OPEN"
    ACCEPTED = "ACCEPTED"
    DECLINED = "DECLINED"
    #: The other side answered with a counter-offer.
    COUNTERED = "COUNTERED"
    #: A newer offer in the same thread replaced it.
    SUPERSEDED = "SUPERSEDED"
    #: WP-M6.4: the seller took a sponsored offer back, or nobody answered it.
    WITHDRAWN = "WITHDRAWN"
    EXPIRED = "EXPIRED"


class SampleState(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DECLINED = "DECLINED"
    WITHDRAWN = "WITHDRAWN"


class MarketContract(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_contracts"
    __table_args__ = (
        sa.Index(
            "ix_market_contracts_listing_creator", "listing_id", "creator_tenant_id", "status"
        ),
        sa.CheckConstraint("version >= 1", name="version_positive"),
    )

    listing_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_listings.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    #: The listing terms version the snapshot came from (0 for private terms
    #: that never were a listing version).
    terms_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    terms_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    terms_origin: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=TermsOrigin.LISTING
    )
    #: The Pricing Book version and rates the deal was made under, for its life
    #: (``app.fees.rates.contract_fee_bps``; empty only on rows of the build before).
    pricing_version_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    seller_fee_bps: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    #: The shop's plan when the contract was made (its rate is ``seller_fee_bps``).
    seller_plan_code: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    creator_fee_bps: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    pending_terms_version: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    pending_terms_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    #: A reduction reaches the contract at this moment unless accepted earlier.
    pending_effective_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    source: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=ContractStatus.ACTIVE, index=True
    )
    started_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    paused_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    paused_by: Mapped[str | None] = mapped_column(sa.String(12), nullable=True)
    pause_reason: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    ended_by: Mapped[str | None] = mapped_column(sa.String(12), nullable=True)
    end_reason: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    #: Bumped on every terms change of the contract (offers, accepted reductions).
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)


class MarketApplication(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_applications"
    __table_args__ = (sa.Index("ix_market_applications_listing_state", "listing_id", "state"),)

    listing_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_listings.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    note: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    state: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=ApplicationState.PENDING, index=True
    )
    #: ``AUTO`` (the listing's auto-approve rule matched) or ``MANUAL``.
    rule: Mapped[str | None] = mapped_column(sa.String(12), nullable=True)
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    decline_reason: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


class MarketInvite(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_invites"

    listing_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_listings.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    #: Optional private ``TermsV1``; ``None`` = the listing's terms.
    terms: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    note: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    state: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=InviteState.PENDING, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


class MarketThread(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_threads"
    __table_args__ = (
        sa.UniqueConstraint("listing_id", "creator_tenant_id", name="uq_market_threads_pair"),
        sa.UniqueConstraint("campaign_id", "creator_tenant_id", name="uq_market_threads_campaign"),
    )

    #: ``None`` for a V6 thread about a hire campaign or a direct hire.
    listing_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("market_listings.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    contract_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: V6: the hire campaign the two talk about (bids, invites, its hires).
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: V6: the newest hire between the two in this thread.
    hire_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    seller_unread: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    creator_unread: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)


class MarketMessage(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_messages"
    __table_args__ = (sa.Index("ix_market_messages_thread_created", "thread_id", "created_at"),)

    thread_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_threads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sender_tenant_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    sender_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    kind: Mapped[str] = mapped_column(sa.String(12), nullable=False, default=MessageKind.TEXT)
    #: Stored masked before a contract (§3.14): the original is never kept.
    body: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    body_masked: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    offer_terms: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    offer_state: Mapped[str | None] = mapped_column(sa.String(12), nullable=True)
    #: The offer this one counters.
    offer_reply_to: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    attachments: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)


class MarketTrackingLink(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_tracking_links"
    __table_args__ = (sa.UniqueConstraint("code", name="uq_market_tracking_links_code"),)

    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("market_contracts.id", ondelete="CASCADE"), nullable=True, index=True
    )
    #: V6: the hire this link belongs to (no contract unless it has a CPA part).
    hire_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    #: 7 characters of Crockford base32, random, upper-case.
    code: Mapped[str] = mapped_column(sa.String(7), nullable=False)
    channel_tag: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    disabled_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: Every click and the human ones, counted when recorded (WP-M7.1
    #: follow-up D1): the click rows go after ``MARKET_RETENTION_CLICK_DAYS``,
    #: these totals stay.
    clicks_total: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )
    clicks_human: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0, server_default="0"
    )


class MarketPromoCode(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_promo_codes"
    __table_args__ = (
        sa.UniqueConstraint("seller_tenant_id", "code", name="uq_market_promo_codes_seller_code"),
    )

    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("market_contracts.id", ondelete="CASCADE"), nullable=True, index=True
    )
    #: V6: the hire this code belongs to.
    hire_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    code: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    #: The creator may change the default code once.
    edited_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    disabled_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class MarketLinkClick(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_link_clicks"
    __table_args__ = (
        sa.Index("ix_market_link_clicks_link_clicked", "link_id", "clicked_at"),
        sa.Index("ix_market_link_clicks_link_ip", "link_id", "ip_hash", "clicked_at"),
    )

    link_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_tracking_links.id", ondelete="CASCADE"), nullable=False
    )
    clicked_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, index=True)
    #: HMAC of the address with a salt that rotates daily; never the address.
    ip_hash: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    ua_family: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    is_bot: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    #: ``PREVIEW`` (link-preview crawler), ``BOT`` (known bot UA) or ``CLICK_FLOOD``.
    bot_reason: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    referrer_host: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    vid_hash: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)


class MarketContractPost(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_contract_posts"

    contract_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(sa.String(300), nullable=False)
    platform: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    posted_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)


class MarketSampleRequest(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_sample_requests"
    __table_args__ = (sa.Index("ix_market_sample_requests_listing_state", "listing_id", "state"),)

    listing_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_listings.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    contract_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    state: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=SampleState.PENDING, index=True
    )
    #: The zero-value SEEDING order made on approval.
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    #: Name, phone and address the creator shared with consent, vault-encrypted;
    #: cleared once the request is decided (the order holds them from then on).
    shipping_enc: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    district: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    consent_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    note: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    decline_reason: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)


DEAL_TABLES: tuple[str, ...] = (
    "market_contracts",
    "market_applications",
    "market_invites",
    "market_threads",
    "market_messages",
    "market_tracking_links",
    "market_promo_codes",
    "market_link_clicks",
    "market_contract_posts",
    "market_sample_requests",
)
