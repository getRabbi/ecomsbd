"""``online_payments``: one attempt to pay on EPS's hosted page.

The row is written before EPS is asked anything, so a payment that EPS knows about is always
known here too. What was bought is copied into it at the start and never read again from the
Pricing Book: a price change cannot alter what somebody has already agreed to pay.

Money and delivery are two facts. ``paid_at`` says EPS confirmed the money; ``submission_id``
says the purchase was delivered, through the same review path as a TrxID payment.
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

__all__ = ["EPS_METHOD", "OnlinePayment", "OnlinePaymentState"]

#: ``BillingPaymentSubmission.method`` of a payment made here. Not a ``ManualPaymentMethod``:
#: nobody can type a TrxID for it.
EPS_METHOD = "EPS"


class OnlinePaymentState(StrEnum):
    #: Written here. Whether EPS has it is not known yet.
    CREATED = "CREATED"
    #: EPS gave a page to pay on.
    PENDING = "PENDING"
    #: Money confirmed and the purchase delivered.
    PAID = "PAID"
    #: Nothing arrived in time. Still looked at for a week.
    EXPIRED = "EXPIRED"
    #: A person decides: ``reason`` says why.
    REVIEW = "REVIEW"
    #: The operator returned the money in EPS and recorded it here. Never delivered again.
    REFUNDED = "REFUNDED"


class OnlinePayment(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "online_payments"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "request_key", name="uq_online_payments_request_key"),
        sa.UniqueConstraint("merchant_txn_id", name="uq_online_payments_merchant_txn"),
        sa.UniqueConstraint("customer_order_id", name="uq_online_payments_customer_order"),
        sa.UniqueConstraint("eps_txn_id", name="uq_online_payments_eps_txn"),
        sa.UniqueConstraint("submission_id", name="uq_online_payments_submission"),
        sa.Index("ix_online_payments_next_check", "next_check_at"),
        sa.Index("ix_online_payments_tenant_created", "tenant_id", "created_at"),
        sa.Index("ix_online_payments_state_created", "state", "created_at"),
        sa.Index("ix_online_payments_order", "order_id"),
        sa.CheckConstraint("amount_paisa > 0", name="amount_positive"),
        sa.CheckConstraint("months >= 1 AND months <= 12", name="months_in_range"),
    )

    initiated_by: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)

    # ------------------------------------------------ what was bought (never changes) ---
    purpose: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: The purchase itself. Every further try to pay for the same thing carries the same one,
    #: so two tries that both get paid are seen. For a fee invoice it is the invoice's id.
    order_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    plan_code: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    months: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
    pack: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    market_fee_invoice_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: Names, price, discount, invoice month and Pricing Book version as they were agreed.
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    amount_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    currency: Mapped[str] = mapped_column(sa.String(3), nullable=False, default="BDT")
    #: ``LIVE`` or ``SANDBOX``: a row is only ever checked where it was started.
    environment: Mapped[str] = mapped_column(sa.String(10), nullable=False)
    #: The wording of the terms the buyer ticked.
    consent_version: Mapped[str] = mapped_column(sa.String(32), nullable=False)

    # -------------------------------------------------------------- safe repeats ---
    request_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: Digest of who asked for what: the same key with another purchase is refused.
    intent_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)

    # ------------------------------------------------------------- names at EPS ---
    merchant_txn_id: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    customer_order_id: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    initialization_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    eps_txn_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    financial_entity: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    #: EPS's page, encrypted, for the buyer's own second click. Gone after 20 minutes.
    checkout_enc: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    checkout_expires_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)

    # ------------------------------------------------------------------- course ---
    state: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=OnlinePaymentState.CREATED
    )
    #: Why it waits for a person, or ended without money. Our own codes.
    reason: Mapped[str | None] = mapped_column(sa.String(60), nullable=True)
    #: EPS's last status word, or our code for a call that failed.
    last_result: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    checks: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    last_checked_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: Null: no job looks at it any more.
    next_check_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: Who is asking EPS right now. A lease that ran out is anybody's again.
    lease_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: The first proof, sanitised: status word, amount, their number, when. Kept as it was.
    evidence: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    submission_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("billing_payment_submissions.id", ondelete="RESTRICT"), nullable=True
    )

    # ------------------------------------------------------------------- refund ---
    #: Asked for in EPS's dashboard; not yet confirmed by EPS.
    refund_requested_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    refunded_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    refund_reference: Mapped[str | None] = mapped_column(sa.String(80), nullable=True)
    refund_note: Mapped[str | None] = mapped_column(sa.String(400), nullable=True)
    refunded_by: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    #: What the refund took back: units taken and used, or whether the plan was ended.
    refund_result: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    #: A REVIEW that needs nothing more (no money at EPS after all): off the staff's queue.
    closed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
