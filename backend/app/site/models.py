"""``early_access_requests``: who asked for a feature that is opening in stages (WP-S4).

One row per user and feature. ``feature`` is a code from
:data:`EARLY_ACCESS_FEATURES`: a seller feature from the public site's status
map, or ``creator`` for a creator whose sign-up is not open yet (the creator
waitlist). Not tenant-owned: a creator on the waitlist has no workspace yet, so
the row belongs to the user; ``tenant_id`` records the shop a seller asked from.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TimestampMixin
from app.db.types import GUID

__all__ = ["CREATOR_WAITLIST", "EARLY_ACCESS_FEATURES", "EarlyAccessRequest"]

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
