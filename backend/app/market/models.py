"""Marketplace supply rows (V5 spec §6.2, migration ``a51001``).

* ``market_listings`` / ``market_listing_terms`` / ``seller_market_settings``:
  the seller's own data (``TenantOwned``). Terms versions are append-only.
* ``market_public_*``: system tables the public network reads (locked decision
  M3). Written only by the projection handlers under ``system_session``, with
  whitelisted columns: nothing private (cost, margin, customer, phone, payout,
  account) can reach a public page because no such column exists here.
"""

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
    "PUBLIC_PROJECTION_MODELS",
    "Destination",
    "ListingStatus",
    "MarketListing",
    "MarketListingTerms",
    "MarketPublicCreator",
    "MarketPublicListing",
    "MarketPublicSeller",
    "ModerationState",
    "SellerMarketSettings",
]


class ListingStatus(StrEnum):
    DRAFT = "DRAFT"
    PENDING_REVIEW = "PENDING_REVIEW"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    ENDED = "ENDED"
    REJECTED = "REJECTED"


class DealMode(StrEnum):
    OPEN = "OPEN"
    APPROVAL = "APPROVAL"


class Destination(StrEnum):
    FORM = "FORM"
    MESSENGER = "MESSENGER"
    WHATSAPP = "WHATSAPP"
    #: Listings L5: the seller's own website or Facebook post (``destination_url``).
    WEBSITE = "WEBSITE"


class ModerationState(StrEnum):
    #: Never submitted.
    NONE = "NONE"
    #: Rules (and the classifier, when on) found nothing.
    PASSED = "PASSED"
    #: Waiting for a person (a keyword, a prohibited category, the classifier).
    FLAGGED = "FLAGGED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    #: Staff took a live deal down: only a person can let it back in.
    TAKEN_DOWN = "TAKEN_DOWN"


class MarketListing(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """A seller's deal for creators, made from one of the shop's products."""

    __tablename__ = "market_listings"
    __table_args__ = (
        sa.UniqueConstraint("slug", name="uq_market_listings_slug"),
        sa.CheckConstraint("display_price_paisa >= 0", name="display_price_non_negative"),
        sa.Index("ix_market_listings_tenant_status", "tenant_id", "status"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    variant_ids: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    slug: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    title_en: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    title_bn: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    description_en: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    description_bn: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    category: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    display_price_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    #: Object-storage keys, at most six.
    images: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    #: a81001: one optional MP4 (object-storage key) and its length; the first photo is its poster.
    video_key: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    video_seconds: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    deal_mode: Mapped[str] = mapped_column(sa.String(16), nullable=False, default=DealMode.OPEN)
    current_terms_version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        sa.String(20), nullable=False, default=ListingStatus.DRAFT, index=True
    )
    pause_reason: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    max_creators: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    auto_approve: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    destination: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=Destination.FORM
    )
    #: Listings (a71001): the https page buyers order on when ``destination`` is WEBSITE.
    destination_url: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    #: Listings (a71001): ``{points[], do, dont, hashtags}`` for creators.
    brief: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    moderation_state: Mapped[str] = mapped_column(
        sa.String(20), nullable=False, default=ModerationState.NONE
    )
    moderation_reason: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class MarketListingTerms(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """One version of a listing's terms (``TermsV1`` JSON). Never changed."""

    __tablename__ = "market_listing_terms"
    __table_args__ = (
        sa.UniqueConstraint("listing_id", "version", name="uq_market_listing_terms_version"),
    )

    listing_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_listings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    terms: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    #: IMPROVEMENT / REDUCTION / NEUTRAL against the previous version (§3.3).
    change: Mapped[str] = mapped_column(sa.String(16), nullable=False, default="NEUTRAL")
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


def _refuse_change(_mapper: Any, _connection: Any, target: MarketListingTerms) -> None:
    raise ValueError("market_listing_terms is append-only: write a new version")


sa.event.listen(MarketListingTerms, "before_update", _refuse_change)
sa.event.listen(MarketListingTerms, "before_delete", _refuse_change)


class SellerMarketSettings(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """A shop's marketplace settings and its acceptance of the seller terms."""

    __tablename__ = "seller_market_settings"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", name="uq_seller_market_settings_tenant_id"),
        sa.UniqueConstraint("public_slug", name="uq_seller_market_settings_public_slug"),
    )

    default_terms: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    default_destination: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=Destination.FORM
    )
    default_max_creators: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    public_page_enabled: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    public_slug: Mapped[str | None] = mapped_column(sa.String(60), nullable=True)
    #: The name shown on deals; the shop name when unset.
    public_name: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    messenger_page_ref: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    whatsapp_number_enc: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    #: WP-M4.2: a pilot seller's settlement mode (``ESCROW``); ``None`` follows
    #: ``MARKET_SETTLEMENT_MODE``.
    settlement_mode: Mapped[str | None] = mapped_column(sa.String(8), nullable=True)
    max_auto_invites_daily: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=20)
    terms_accepted_version: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: Network-first P5 (a70001): the shop profile creators see.
    logo_key: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    cover_key: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    about_en: Mapped[str | None] = mapped_column(sa.String(1000), nullable=True)
    about_bn: Mapped[str | None] = mapped_column(sa.String(1000), nullable=True)
    shop_category: Mapped[str | None] = mapped_column(sa.String(60), nullable=True)
    facebook_page: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    website: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    city: Mapped[str | None] = mapped_column(sa.String(80), nullable=True)
    #: Q-1 (a72001): who approves applications on a NEW listing (``OPEN`` or
    #: ``APPROVAL``); ``None`` keeps the OPEN default. Existing listings keep theirs.
    default_deal_mode: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    #: Q-1 (a72001): "Paying creators", the seller's note on every creator statement.
    payout_note: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)


# ------------------------------------------------------------ projections ---


class MarketPublicListing(Base, TimestampMixin):
    """What ecomsbd.com shows of an ACTIVE listing. ``id`` is the listing's."""

    __tablename__ = "market_public_listings"
    __table_args__ = (sa.UniqueConstraint("slug", name="uq_market_public_listings_slug"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True)
    slug: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    seller_slug: Mapped[str | None] = mapped_column(sa.String(60), nullable=True, index=True)
    seller_name: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    title_en: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    title_bn: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    description_en: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    description_bn: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    category: Mapped[str] = mapped_column(sa.String(60), nullable=False, index=True)
    tags: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    display_price_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    #: ``{basis, rate_bps, fixed_paisa_per_unit, per_delivered_paisa}``.
    commission_display: Mapped[dict[str, Any]] = mapped_column(
        JSONColumn, nullable=False, default=dict
    )
    #: Per-delivered-order commission at the display price, for sorting.
    per_delivered_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    images: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    video_key: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    video_seconds: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    badges: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    #: "5+" style band, ``None`` below k = 5.
    creators_earning_band: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    deal_mode: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: Lower-case titles, tags and category names (EN, BN, Banglish) for ``q``.
    search_text: Mapped[str] = mapped_column(sa.Text, nullable=False, default="")
    published_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True, index=True)
    #: Q-1 (a72001): when this listing's shop first published any deal ("New shops", L10).
    shop_first_published_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class MarketPublicCreator(Base, TimestampMixin):
    """A creator storefront. ``id`` is the profile's."""

    __tablename__ = "market_public_creators"
    __table_args__ = (sa.UniqueConstraint("handle", name="uq_market_public_creators_handle"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True)
    handle: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    display_name: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    bio_en: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    bio_bn: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    avatar_key: Mapped[str | None] = mapped_column(sa.String(400), nullable=True)
    niches: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    #: ``[{platform, url}]``: links only, never a follower count until verified.
    links: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, nullable=False, default=list)
    level: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
    delivered_band: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    #: The Bayesian rating (sorting, filters, badges) and the plain mean people read;
    #: both only from 5 reviews.
    rating: Mapped[str | None] = mapped_column(sa.String(8), nullable=True)
    rating_avg: Mapped[str | None] = mapped_column(sa.String(8), nullable=True)
    #: ``[{slug, code}]``: the creator's live deals and their link codes (M2).
    storefront_items: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONColumn, nullable=False, default=list
    )
    #: V6 (§3.1), written by ``creator_profiles.public``: per-platform numbers with
    #: their source label, portfolio cards, the published rate card and about block.
    channel_stats: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONColumn, nullable=False, default=list
    )
    videos: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, nullable=False, default=list)
    rate_card: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    rate_from_paisa: Mapped[int | None] = mapped_column(Paisa, nullable=True)
    availability: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    about: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    #: V6 H4: earned badges, written nightly by ``creator_profiles.growth``.
    badges: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    #: V6 H6: finished hires, on time and hire reviews, each only from k = 5.
    hire_record: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    #: Seller app, final (a93001): the share of orders that arrive and of jobs on time, for
    #: signed-in shops (``creator_profiles.proof``). Never on a public page.
    proof: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    #: The intro video on YouTube, only while it is LIVE (``creator_profiles.intro``).
    intro_youtube_id: Mapped[str | None] = mapped_column(sa.String(11), nullable=True)
    #: Not written any more: from the time of uploads.
    intro_video_key: Mapped[str | None] = mapped_column(sa.String(400), nullable=True)
    intro_video_seconds: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)


class MarketPublicSeller(Base, TimestampMixin):
    """A seller's opt-in public page. ``id`` is the settings row's."""

    __tablename__ = "market_public_sellers"
    __table_args__ = (sa.UniqueConstraint("slug", name="uq_market_public_sellers_slug"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True)
    slug: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    name: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    badges: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    delivered_band: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)


PUBLIC_PROJECTION_MODELS: tuple[type[Base], ...] = (
    MarketPublicListing,
    MarketPublicCreator,
    MarketPublicSeller,
)
