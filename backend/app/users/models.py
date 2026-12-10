"""User model.

A user is identified by a Bangladeshi mobile number and may belong to more than
one shop, so this table is *not* tenant-owned; membership lives in
``tenant_users``.

Phone storage follows master spec section 133:

*   ``phone_enc`` — AES-GCM ciphertext, for display;
*   ``phone_search_hmac`` — keyed HMAC of the canonical E.164 form, unique, the
    only thing exact lookups match on;
*   ``phone_last4`` — for support and masked display.

The canonical number is never stored in clear text and never logged. A plain
unsalted hash would not help: the Bangladeshi mobile keyspace is roughly a
billion numbers, which is trivially enumerable offline.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, PrimaryKeyMixin, SoftDeleteMixin, TimestampMixin
from app.db.types import GUID, TZDateTime

if TYPE_CHECKING:
    from app.tenants.models import TenantUser

__all__ = ["User", "UserStatus"]


class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    #: Blocked by platform operations (abuse). Sessions are revoked with it.
    SUSPENDED = "SUSPENDED"
    PENDING_DELETION = "PENDING_DELETION"


class User(Base, PrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """A person who signs in with a phone number."""

    __tablename__ = "users"
    __table_args__ = (sa.UniqueConstraint("phone_search_hmac", name="uq_users_phone_search_hmac"),)

    # Nullable since the email/password, Google and Apple sign-ins landed: a
    # seller who signed up with an email has no phone number, and demanding a
    # placeholder would put fake numbers in the column that customer lookup
    # matches on. The unique constraint still holds for the rows that do have
    # one — SQL treats NULLs as distinct, which is exactly the wanted
    # behaviour here.
    #: Keyed HMAC of the canonical ``+8801XXXXXXXXX`` form. Exact lookups only.
    phone_search_hmac: Mapped[str | None] = mapped_column(sa.String(64), nullable=True, index=True)
    #: AES-GCM envelope of the canonical number.
    phone_enc: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    phone_last4: Mapped[str | None] = mapped_column(sa.String(4), nullable=True)

    display_name: Mapped[str | None] = mapped_column(sa.String(160), nullable=True)
    status: Mapped[str] = mapped_column(
        sa.String(24), nullable=False, default=UserStatus.ACTIVE, index=True
    )
    #: Language for server-generated copy. Bangla-first (master spec section 52).
    locale: Mapped[str] = mapped_column(sa.String(8), nullable=False, default="bn")

    last_login_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)

    #: WP-S4: the role chosen on ``/signup?as=`` (``SELLER`` or ``CREATOR``),
    #: kept server-side so it survives the email or OTP round trip.
    signup_intent: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    #: WP-S4: the workspace this user last chose. A new session opens it when
    #: the user's workspaces are of different kinds (a shop and a Studio).
    last_tenant_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)

    memberships: Mapped[list[TenantUser]] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def is_active(self) -> bool:
        return self.status == UserStatus.ACTIVE and self.deleted_at is None

    @property
    def masked_phone(self) -> str | None:
        """``*******78`` — the last four are all this row can reveal on its own."""
        if not self.phone_last4:
            return None
        return f"*******{self.phone_last4[-2:]}"
