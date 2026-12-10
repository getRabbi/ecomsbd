"""``early_access_requests``: who asked for a feature that is opening in stages (WP-S4).

One row per user and feature. ``feature`` is a code from
:data:`EARLY_ACCESS_FEATURES`: a seller feature from the public site's status
map, or ``creator`` for a creator whose sign-up is not open yet (the creator
waitlist). Not tenant-owned: a creator on the waitlist has no workspace yet, so
the row belongs to the user; ``tenant_id`` records the shop a seller asked from.

Pilot prep: support decides creator waitlist rows in the admin console
(``status`` PENDING → APPROVED | DECLINED, who and when). An APPROVED ``creator``
row lets that user create a creator workspace at once, next to the
``MARKET_CREATOR_SIGNUP_ALLOWLIST`` fallback. ``channel_links`` are the links a
creator gave when joining the waitlist.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TimestampMixin
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = [
    "CREATOR_WAITLIST",
    "EARLY_ACCESS_FEATURES",
    "MAX_CHANNEL_LINKS",
    "EarlyAccessRequest",
    "EarlyAccessStatus",
]

#: The creator waitlist's feature code.
CREATOR_WAITLIST = "creator"

#: Seller features the site marks EARLY_ACCESS, plus the creator waitlist.
EARLY_ACCESS_FEATURES: frozenset[str] = frozenset(
    {
        "commission",
        "campaign",
        "direct",
        "swarm",
        "flat",
        "cpm",
        "cpc",
        "delivered",
        # Built, and waiting on the hire switch: the site shows it as early access.
        "views_youtube",
        CREATOR_WAITLIST,
    }
)

#: Links a creator may give when joining the waitlist.
MAX_CHANNEL_LINKS = 5


class EarlyAccessStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DECLINED = "DECLINED"


class EarlyAccessRequest(Base, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "early_access_requests"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "feature", name="uq_early_access_requests_user_feature"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True
    )
    feature: Mapped[str] = mapped_column(sa.String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        sa.String(16),
        nullable=False,
        default=EarlyAccessStatus.PENDING,
        server_default=EarlyAccessStatus.PENDING.value,
        index=True,
    )
    channel_links: Mapped[list[Any]] = mapped_column(JSONColumn, nullable=False, default=list)
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: The admin's label (``platform_admins.label`` or ``bootstrap:<n>``).
    decided_by: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
