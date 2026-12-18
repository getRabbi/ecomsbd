"""Credit packs: SMS segments or calls a shop has on top of the monthly benefit.

``sms_credit_packs`` mirrors ``voice_credit_packs`` (:mod:`app.voice.models`). Both hold
what was bought and what ecomsbd gave (the monthly ad bonus, promotion grants); ``source``
says which, and decides the order they are spent in (:mod:`app.credits.packs`).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, TZDateTime

__all__ = ["PACK_TTL_DAYS", "PackSource", "SmsCreditPack"]

#: A bought pack's life from its grant. A bonus ends with its month instead.
PACK_TTL_DAYS = 90


class PackSource(StrEnum):
    """Where a credit pack came from."""

    ADMIN_GRANT = "ADMIN_GRANT"
    #: Granted against one approved bKash / Nagad payment (WP2.5).
    PAYMENT_SUBMISSION = "PAYMENT_SUBMISSION"
    #: Bought in the Android app; the grant key names the purchase token's row.
    PLAY = "PLAY"
    #: Earned by last month's settled creator deals.
    AD_BONUS = "AD_BONUS"
    #: Given by a promotion (a coupon or a gift).
    PROMO = "PROMO"


class SmsCreditPack(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """SMS segments, spent by one conditional ``UPDATE`` (``remaining >= n``)."""

    __tablename__ = "sms_credit_packs"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "grant_key", name="uq_sms_credit_packs_grant_key"),
        sa.UniqueConstraint("payment_submission_id", name="uq_sms_credit_packs_payment"),
        sa.Index("ix_sms_credit_packs_tenant_expires", "tenant_id", "expires_at"),
        sa.CheckConstraint("units > 0", name="units_positive"),
        sa.CheckConstraint("remaining >= 0 AND remaining <= units", name="remaining_in_range"),
    )

    units: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    remaining: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    source: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    #: A repeated grant with the same key returns the first pack.
    grant_key: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    payment_submission_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        sa.ForeignKey("billing_payment_submissions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    granted_by: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    reason: Mapped[str] = mapped_column(sa.String(400), nullable=False)
