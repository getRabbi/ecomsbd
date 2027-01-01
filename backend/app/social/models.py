"""V6 social tables (spec §6.3). ``a61001``."""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = [
    "SOCIAL_TABLES",
    "ChannelStatus",
    "ConnectionEnvironment",
    "ConnectionStatus",
    "SocialChannel",
    "SocialConnection",
]


class ChannelStatus:
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    REMOVED = "REMOVED"


class SocialChannel(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """A creator's channel on a platform. Ownership is proven, never assumed
    (ADR 0010): a one-time code in the channel or a video description (YouTube
    public, level L1) or an OAuth connection (L2). Counts are what the platform
    reported at ``stats_read_at``; nothing here is creator-typed."""

    __tablename__ = "social_channels"
    __table_args__ = (
        sa.UniqueConstraint(
            "tenant_id", "platform", "channel_id", name="uq_social_channels_channel"
        ),
    )

    platform: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    channel_id: Mapped[str] = mapped_column(sa.String(64), nullable=False, index=True)
    url: Mapped[str] = mapped_column(sa.String(300), nullable=False)
    handle: Mapped[str | None] = mapped_column(sa.String(100), nullable=True)
    title: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(sa.String(1000), nullable=True)
    followers: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    video_count: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    view_count: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    stats_read_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: L0 until ownership is proven; then the adapter's level (L1 public API, L2 connected).
    verified_level: Mapped[str] = mapped_column(sa.String(2), nullable=False, default="L0")
    status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=ChannelStatus.PENDING, index=True
    )
    ownership_code: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    #: ``CHANNEL_DESCRIPTION`` | ``VIDEO_DESCRIPTION`` | ``OAUTH``.
    ownership_method: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    ownership_verified_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    connection_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: What the connected account's own profile says (``a86001``). ``None`` where the platform
    #: has no such field or the creator did not allow it.
    bio: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    is_verified: Mapped[bool | None] = mapped_column(sa.Boolean, nullable=True)
    following: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    likes_total: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)


class ConnectionEnvironment:
    """The app a connection was made through. Only TikTok has a Sandbox app."""

    PRODUCTION = "PRODUCTION"
    SANDBOX = "SANDBOX"


class ConnectionStatus:
    LIVE = "LIVE"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class SocialConnection(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """A creator's OAuth connection to one account (Facebook Page, Instagram
    professional account, TikTok user). Tokens are encrypted with
    ``SOCIAL_TOKEN_ENC_KEY`` and bound to this row; they never leave the API
    (invariant 7). Revoking clears them."""

    __tablename__ = "social_connections"
    __table_args__ = (
        sa.UniqueConstraint(
            "tenant_id", "platform", "external_account_id", name="uq_social_connections_account"
        ),
    )

    platform: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    external_account_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    account_name: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    token_enc: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    refresh_token_enc: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    scopes: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=ConnectionStatus.LIVE, index=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True, index=True)
    refresh_expires_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    last_refreshed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    connected_by: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: The person at Meta behind this account, as Meta names them to this app (``a94001``).
    provider_user_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True, index=True)
    last_error: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    #: :class:`ConnectionEnvironment`: whose keys refresh and revoke it (``a86001``).
    environment: Mapped[str] = mapped_column(
        sa.String(12),
        nullable=False,
        default=ConnectionEnvironment.PRODUCTION,
        server_default=ConnectionEnvironment.PRODUCTION,
    )
    #: The last time the account's numbers were read (``a86001``).
    last_synced_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


SOCIAL_TABLES = ("social_channels", "social_connections")
