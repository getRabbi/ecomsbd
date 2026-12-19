"""Commission rows (V5 spec §3.5-§3.7, §6.4, migration ``a53001``).

* ``market_commissions`` (party): one per attribution and parcel. Amounts come
  only from :func:`app.commissions.engine.compute` with the attribution's
  frozen terms; once EARNED they never change (invariant 4). ``version`` is
  the optimistic lock every transition checks.
* ``market_commission_transitions`` (party, append-only): every state change
  with its reason code, actor and a unique business key, so a replayed outbox
  event writes nothing.
* ``market_commission_adjustments`` (party): clawbacks after release and
  dispute outcomes, as a direction plus a non-negative amount.
* ``market_hold_segments`` (system): the hold H per (category, delivery zone).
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
    "ACTIVE_STATES",
    "AdjustmentDirection",
    "CommissionState",
    "MarketCommission",
    "MarketCommissionAdjustment",
    "MarketCommissionTransition",
    "MarketHoldSegment",
]


class CommissionState(StrEnum):
    TRACKED = "TRACKED"
    PENDING = "PENDING"
    EARNED = "EARNED"
    RELEASABLE = "RELEASABLE"
    RELEASED = "RELEASED"
    STATEMENTED = "STATEMENTED"
    SETTLED = "SETTLED"
    PAID_OUT = "PAID_OUT"
    VOID = "VOID"


#: Not yet earned: a cancel or a failed parcel makes these VOID.
OPEN_STATES = (CommissionState.TRACKED, CommissionState.PENDING)
#: Earned but not handed over: a return before release makes these VOID.
UNRELEASED_STATES = (CommissionState.EARNED, CommissionState.RELEASABLE)
#: Money already moved toward the creator: a return becomes a clawback row.
RELEASED_STATES = (
    CommissionState.RELEASED,
    CommissionState.STATEMENTED,
    CommissionState.SETTLED,
    CommissionState.PAID_OUT,
)
ACTIVE_STATES = (*OPEN_STATES, *UNRELEASED_STATES, *RELEASED_STATES)


class AdjustmentDirection(StrEnum):
    #: The creator owes it back (a clawback): taken from their next money.
    DEBIT_CREATOR = "DEBIT_CREATOR"
    #: The creator is owed more (a dispute decided in their favour).
    CREDIT_CREATOR = "CREDIT_CREATOR"


class MarketCommission(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_commissions"
    __table_args__ = (
        sa.Index("ix_market_commissions_state_hold", "state", "hold_until"),
        sa.Index("ix_market_commissions_contract_earned", "contract_id", "earned_at"),
        sa.CheckConstraint("version >= 1", name="version_positive"),
    )

    attribution_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        sa.ForeignKey("market_order_attributions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False, index=True)
    #: The parcel; ``None`` until the order is booked.
    consignment_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    state: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=CommissionState.TRACKED
    )
    base_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    rate_bps: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    commission_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    bonus_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    fee_bps: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    fee_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: What a promotion took off ``fee_paisa`` (already subtracted).
    fee_discount_paisa: Mapped[int] = mapped_column(
        Paisa, nullable=False, default=0, server_default="0"
    )
    promotion_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    tds_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    net_to_creator_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    seller_cost_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: The quote at attribution time for every unit delivered: an estimate.
    expected_quote: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    #: Plain steps of the earned figure ("keno?").
    explain: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, nullable=False, default=list)
    hold_until: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    hold_days: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    frozen: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    frozen_reason: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    integrity_hold: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    integrity_reason: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    #: Appendix A.7 score × 10,000 (orders the review queue; changes nothing).
    review_score_bp: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    terms_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
    #: Why it waits (``PARTIAL_ITEMS_UNKNOWN``) or why it is VOID.
    pending_reason: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    earned_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    releasable_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    settled_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: WP-M4.2: the DIRECT statement it was paid through.
    statement_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    #: WP-M4.2/M4.3: ``DIRECT`` or ``ESCROW``, fixed when it became RELEASABLE
    #: (switching mode affects only later releases, §3.9).
    settlement_mode: Mapped[str | None] = mapped_column(sa.String(8), nullable=True)
    #: WP-M4.3 ESCROW: the seller's wallet money reserved for it since PENDING.
    reserved_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)


class MarketCommissionTransition(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_commission_transitions"
    __table_args__ = (
        sa.UniqueConstraint("business_key", name="uq_market_commission_transitions_key"),
    )

    commission_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        sa.ForeignKey("market_commissions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    from_state: Mapped[str | None] = mapped_column(sa.String(12), nullable=True)
    to_state: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    reason_code: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    #: ``SYSTEM``, ``SUPPORT`` or a user id.
    actor: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    business_key: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    amounts: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)


class MarketCommissionAdjustment(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_commission_adjustments"
    __table_args__ = (
        sa.UniqueConstraint("business_key", name="uq_market_commission_adjustments_key"),
        sa.CheckConstraint("amount_paisa >= 0", name="amount_non_negative"),
    )

    commission_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        sa.ForeignKey("market_commissions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    #: ``CLAWBACK`` (a return after release) or ``DISPUTE``.
    kind: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    direction: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    amount_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    fee_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: OPEN until the money side (WP-M4) applies it in full.
    state: Mapped[str] = mapped_column(sa.String(12), nullable=False, default="OPEN")
    reason_code: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    business_key: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    #: WP-M4.2/M4.3: how much of the creator's part is already taken off (or
    #: added to) their money; APPLIED once it is all of it.
    applied_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    applied_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: The DIRECT statement that applied it last.
    statement_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: The dispute whose outcome wrote it (kind ``DISPUTE``).
    dispute_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


class MarketHoldSegment(Base, PrimaryKeyMixin, TimestampMixin):
    """System table: the hold in days for one (category, delivery zone)."""

    __tablename__ = "market_hold_segments"
    __table_args__ = (
        sa.UniqueConstraint("category", "zone", name="uq_market_hold_segments_segment"),
    )

    category: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    zone: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: ``DEFAULT`` (too little data) or ``KM`` (Kaplan-Meier, Appendix A.8).
    method: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    delivered: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    returns: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    hold_days: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
