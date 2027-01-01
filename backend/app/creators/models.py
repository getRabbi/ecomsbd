"""Creator workspace rows (V5 spec §6.2, migration ``a51001``).

A creator workspace is a ``tenants`` row with ``kind=CREATOR`` (ADR 0006); its
profile and channels are that tenant's own data (``TenantOwned``). The handle
is unique across every creator, stored lower-case, and a changed handle leaves
a 90-day redirect behind (``market_handle_redirects``, a system table).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = [
    "ChannelPlatform",
    "CreatorChannel",
    "CreatorLevelHistory",
    "CreatorProfile",
    "MarketFollow",
    "MarketHandleRedirect",
    "MarketReferral",
    "ReferralState",
]


class ChannelPlatform(StrEnum):
    FACEBOOK_PAGE = "FACEBOOK_PAGE"
    FACEBOOK_PROFILE = "FACEBOOK_PROFILE"
    INSTAGRAM = "INSTAGRAM"
    TIKTOK = "TIKTOK"
    YOUTUBE = "YOUTUBE"
    WHATSAPP_CHANNEL = "WHATSAPP_CHANNEL"


class CreatorProfile(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """One per creator workspace."""

    __tablename__ = "creator_profiles"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", name="uq_creator_profiles_tenant_id"),
        sa.UniqueConstraint("handle", name="uq_creator_profiles_handle"),
    )

    #: Lower-case ``^[a-z0-9_.]{3,24}$``; unset until onboarding's first step.
    handle: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    handle_changed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    display_name: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    bio_en: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    bio_bn: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    avatar_key: Mapped[str | None] = mapped_column(sa.String(400), nullable=True)
    #: Taxonomy category slugs (app/market/taxonomy.yaml), at least three.
    niches: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    #: District names as ``app.orders.parser.districts.DISTRICTS`` spells them.
    audience_districts: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    languages: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    #: §3.12 level 1-4, recomputed nightly from WP-M6.1.
    level: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
    level_changed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    storefront_enabled: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=True)
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    terms_accepted_version: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: DIRECT payouts: bKash / Nagad / bank details, vault-encrypted. Asked at
    #: the first earning (M4); never shown to anyone but the creator.
    receive_method_enc: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    #: WP-M4.5: ``BKASH`` / ``NAGAD`` / ``BANK`` and a masked label, so screens
    #: never decrypt the method just to show it.
    receive_method_kind: Mapped[str | None] = mapped_column(sa.String(8), nullable=True)
    receive_method_masked: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    #: The last time another method replaced one; ``None`` for the very first.
    receive_method_changed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: WP-M6.1: shown on the monthly leaderboard (off until the creator opts in).
    leaderboard_opt_in: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    #: V6 (§2.10.3): paid hires the creator takes at once, and whether they take any.
    max_active_hires: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=3)
    #: ``OPEN`` | ``BUSY`` (until ``available_from``) | ``CLOSED``.
    availability_status: Mapped[str] = mapped_column(sa.String(8), nullable=False, default="OPEN")
    available_from: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: When the creator last went from BUSY or CLOSED to OPEN (a82001: the Today card).
    open_since: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: V6 (§2.10.4): the creator attested to be 18 or older. A time, never a birth date.
    adult_attested_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class CreatorChannel(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """A social channel the creator promotes on. Follower counts are declared
    by the creator and verified only by support (never scraped)."""

    __tablename__ = "creator_channels"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "platform", "url", name="uq_creator_channels_url"),
        sa.CheckConstraint("followers_declared >= 0", name="followers_declared_non_negative"),
    )

    platform: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    url: Mapped[str] = mapped_column(sa.String(300), nullable=False)
    followers_declared: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    followers_verified: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    verified_by: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)


class MarketHandleRedirect(Base, PrimaryKeyMixin, TimestampMixin):
    """System table: an old handle that still resolves for 90 days."""

    __tablename__ = "market_handle_redirects"
    __table_args__ = (sa.UniqueConstraint("old_handle", name="uq_market_handle_redirects_old"),)

    old_handle: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)


class MarketFollow(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """A creator follows a seller (the "Following" feed, M5)."""

    __tablename__ = "market_follows"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "followee_tenant_id", name="uq_market_follows_pair"),
    )

    followee_tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )


class CreatorLevelHistory(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """WP-M6.1: one row per level change (up or down), with the numbers the
    nightly rule read. Append-only."""

    __tablename__ = "creator_level_history"

    from_level: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    to_level: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    delivered: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    #: Wilson lower bound of the delivered rate × 10,000 (no float columns).
    lower_bound_bp: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    upheld_disputes: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    changed_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)


class ReferralState(StrEnum):
    #: Signed up through the referrer's link; not yet qualified.
    PENDING = "PENDING"
    #: The referred creator reached the qualifying outcome (M6.3).
    QUALIFIED = "QUALIFIED"
    #: The reward was granted.
    REWARDED = "REWARDED"
    VOID = "VOID"


class MarketReferral(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """A creator who brought another creator (``tenant_id`` = the referrer).
    The reward is a visibility ``BOOST`` at launch; money only in ESCROW (§6.7).
    The rules that move it are WP-M6.3's."""

    __tablename__ = "market_referrals"
    __table_args__ = (
        sa.UniqueConstraint("referred_tenant_id", name="uq_market_referrals_referred"),
    )

    referred_tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    state: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=ReferralState.PENDING, index=True
    )
    reward_kind: Mapped[str] = mapped_column(sa.String(8), nullable=False, default="BOOST")
    qualified_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    rewarded_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    reward_until: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    void_reason: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)


def profile_snapshot(profile: CreatorProfile) -> dict[str, Any]:
    """The profile as its owner sees it (never the receive method)."""
    return {
        "handle": profile.handle,
        "display_name": profile.display_name,
        "bio_en": profile.bio_en,
        "bio_bn": profile.bio_bn,
        "avatar_key": profile.avatar_key,
        "niches": list(profile.niches or []),
        "audience_districts": list(profile.audience_districts or []),
        "languages": list(profile.languages or []),
        "level": profile.level,
        "storefront_enabled": profile.storefront_enabled,
        "leaderboard_opt_in": profile.leaderboard_opt_in,
        "terms_accepted_version": profile.terms_accepted_version,
        "onboarding_completed_at": profile.onboarding_completed_at,
    }
