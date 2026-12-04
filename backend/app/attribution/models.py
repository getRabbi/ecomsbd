"""Order attribution rows (V5 spec §3.4, §6.4, migration ``a53001``).

* ``market_order_attributions``: which contract (one creator) an order counts
  for, decided once by a versioned rule. Never edited: a change is the row
  REVOKED (support or a dispute outcome, with a reason) plus a new row.
  ``active_order_id`` equals ``order_id`` while ACTIVE and is cleared on
  revoke, so a plain unique constraint keeps one ACTIVE attribution per order
  on every database (no partial index).
* ``market_attribution_claims``: a creator says "this order was mine"; the
  seller approves (only for an order with no attribution) or declines.

Both are ``PartyOwned`` (ADR 0007). The creator-safe snapshot carries what
§3.13 lets a creator see of the order: number, date, district, item names and
quantities, item revenue, parcel status — never the customer.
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
    "AttributionMethod",
    "AttributionStatus",
    "ClaimState",
    "MarketAttributionClaim",
    "MarketOrderAttribution",
]


class AttributionMethod(StrEnum):
    CODE = "CODE"
    LANDING = "LANDING"
    REF_LINK = "REF_LINK"
    SELLER_TAG = "SELLER_TAG"
    CLAIM = "CLAIM"


class AttributionStatus(StrEnum):
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"


class ClaimState(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DECLINED = "DECLINED"


class MarketOrderAttribution(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_order_attributions"
    __table_args__ = (
        sa.UniqueConstraint("active_order_id", name="uq_market_order_attributions_active_order"),
        sa.Index("ix_market_order_attributions_contract_created", "contract_id", "created_at"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    #: ``order_id`` while ACTIVE, ``None`` once REVOKED (one ACTIVE per order).
    active_order_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    contract_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_contracts.id", ondelete="RESTRICT"), nullable=False
    )
    listing_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False, index=True)
    method: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: Click id / code / ref token and where it was found.
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    rule_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=AttributionStatus.ACTIVE, index=True
    )
    revoked_reason: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    revoked_by: Mapped[str | None] = mapped_column(sa.String(60), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: Set when the first parcel is BOOKED: from then on only support/dispute.
    locked_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: The contract's terms at attribution time (§3.3): commission uses these.
    terms_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    terms_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    # --- creator-safe snapshot (§3.13) ------------------------------------
    order_number: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    order_created_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    district: Mapped[str | None] = mapped_column(sa.String(80), nullable=True)
    items_summary: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONColumn, nullable=False, default=list
    )
    item_revenue_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    last_consignment_status: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)


class MarketAttributionClaim(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_attribution_claims"
    __table_args__ = (
        sa.Index("ix_market_attribution_claims_seller_state", "seller_tenant_id", "state"),
    )

    contract_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("market_contracts.id", ondelete="RESTRICT"), nullable=False
    )
    #: What the creator typed: the seller's order number.
    order_number: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    note: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    state: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=ClaimState.PENDING, index=True
    )
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    decline_reason: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    attribution_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
