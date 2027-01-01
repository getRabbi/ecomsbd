"""Market money rows (V5 spec §3.9, §6.5, migration ``a54001``).

* ``market_accounts`` (tenant): one account per (owner, kind); the platform's
  accounts belong to the PLATFORM tenant (ADR 0006).
* ``market_journal_entries`` (system, append-only): one balanced posting with a
  unique business key and a digest of its lines (a replay with the same lines
  is a no-op; the same key with other lines is refused).
* ``market_journal_lines`` (tenant = the account's owner, append-only): one
  debit or credit of a non-negative amount.
* ``market_statements`` (party): a DIRECT weekly statement per seller and
  creator.
* ``market_fee_invoices`` (seller): the monthly platform fee in DIRECT mode.
* ``market_rail_operations`` (wallet owner): ESCROW deposits, payouts, refunds.
* ``market_recon_runs`` (system): the daily rail statement vs ledger check.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PartyOwned, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, JSONColumn, Paisa, TZDateTime

__all__ = [
    "AccountKind",
    "Direction",
    "EntryKind",
    "FeeInvoiceState",
    "MarketAccount",
    "MarketFeeInvoice",
    "MarketJournalEntry",
    "MarketJournalLine",
    "MarketRailOperation",
    "MarketReconRun",
    "MarketStatement",
    "RailOperationKind",
    "RailOperationStatus",
    "SettlementMode",
    "StatementState",
]


class SettlementMode(StrEnum):
    DIRECT = "DIRECT"
    ESCROW = "ESCROW"


class AccountKind(StrEnum):
    # ESCROW (money held at the rail partner)
    SELLER_WALLET = "SELLER_WALLET"
    SELLER_RESERVE = "SELLER_RESERVE"
    #: A creator's payout in flight (requested, not yet confirmed by the rail).
    CREATOR_PENDING = "CREATOR_PENDING"
    CREATOR_AVAILABLE = "CREATOR_AVAILABLE"
    #: What a creator owes back (a clawback larger than their available money).
    CREATOR_RECEIVABLE = "CREATOR_RECEIVABLE"
    # DIRECT memo accounts (ecomsbd holds no money)
    SELLER_PAYABLE = "SELLER_PAYABLE"
    CREATOR_DUE = "CREATOR_DUE"
    # platform
    PLATFORM_FEES = "PLATFORM_FEES"
    PLATFORM_CLEARING = "PLATFORM_CLEARING"
    TDS_PAYABLE = "TDS_PAYABLE"


class Direction(StrEnum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


class EntryKind(StrEnum):
    DEPOSIT = "DEPOSIT"
    RESERVE = "RESERVE"
    UNRESERVE = "UNRESERVE"
    RELEASE = "RELEASE"
    CLAWBACK = "CLAWBACK"
    CREDIT = "CREDIT"
    PAYOUT_REQUEST = "PAYOUT_REQUEST"
    PAYOUT_PAID = "PAYOUT_PAID"
    PAYOUT_FAILED = "PAYOUT_FAILED"
    REFUND = "REFUND"
    REFUND_FAILED = "REFUND_FAILED"
    STATEMENT = "STATEMENT"
    STATEMENT_SETTLED = "STATEMENT_SETTLED"
    FEE_INVOICE = "FEE_INVOICE"
    FEE_PAID = "FEE_PAID"
    # V6 hires (spec §2.7). FUND and REFUND move money between the seller's wallet
    # and reserve; the settlement kinds are posted from H3.4 on.
    HIRE_FUND = "HIRE_FUND"
    HIRE_RELEASE = "HIRE_RELEASE"
    HIRE_HOLDBACK = "HIRE_HOLDBACK"
    HIRE_REFUND = "HIRE_REFUND"
    HIRE_KILL_FEE = "HIRE_KILL_FEE"
    #: Fees P4: a promotion discount cleared after a review.
    PROMO_CREDIT = "PROMO_CREDIT"


class StatementState(StrEnum):
    OPEN = "OPEN"
    PAID_MARKED = "PAID_MARKED"
    SETTLED = "SETTLED"
    OVERDUE = "OVERDUE"
    DISPUTED = "DISPUTED"


#: The seller still has to act (pay) on these.
UNPAID_STATEMENT_STATES = (StatementState.OPEN, StatementState.OVERDUE)


class FeeInvoiceState(StrEnum):
    OPEN = "OPEN"
    #: A TrxID is waiting for the operator's check.
    SUBMITTED = "SUBMITTED"
    PAID = "PAID"


class RailOperationKind(StrEnum):
    DEPOSIT = "DEPOSIT"
    PAYOUT = "PAYOUT"
    REFUND = "REFUND"


class RailOperationStatus(StrEnum):
    REQUESTED = "REQUESTED"
    PROCESSING = "PROCESSING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


def _refuse_change(_mapper: Any, _connection: Any, target: Any) -> None:
    raise ValueError(f"{type(target).__tablename__} is append-only: post a new entry")


class MarketAccount(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_accounts"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "kind"),)

    kind: Mapped[str] = mapped_column(sa.String(24), nullable=False)


class MarketJournalEntry(Base, PrimaryKeyMixin, TimestampMixin):
    """System table: written only by :mod:`app.market_ledger.service`."""

    __tablename__ = "market_journal_entries"
    __table_args__ = (
        sa.UniqueConstraint("business_key"),
        sa.Index("ix_market_journal_entries_ref", "ref_type", "ref_id"),
    )

    business_key: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    kind: Mapped[str] = mapped_column(sa.String(32), nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    memo: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    #: ``SYSTEM``, ``SUPPORT`` or a user id.
    created_by: Mapped[str] = mapped_column(sa.String(60), nullable=False)
    #: SHA-256 of the canonical lines: the same key must carry the same lines.
    lines_digest: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    ref_type: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    ref_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


class MarketJournalLine(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """One side of an entry; ``tenant_id`` is the account's owner."""

    __tablename__ = "market_journal_lines"
    __table_args__ = (
        sa.CheckConstraint("amount_paisa >= 0", name="amount_non_negative"),
        sa.CheckConstraint("direction IN ('DEBIT', 'CREDIT')", name="direction_known"),
    )

    entry_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        sa.ForeignKey("market_journal_entries.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        sa.ForeignKey("market_accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    direction: Mapped[str] = mapped_column(sa.String(6), nullable=False)
    amount_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)


for _model in (MarketJournalEntry, MarketJournalLine):
    sa.event.listen(_model, "before_update", _refuse_change)
    sa.event.listen(_model, "before_delete", _refuse_change)


class MarketStatement(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    """DIRECT: what one seller owes one creator for one week (§3.9)."""

    __tablename__ = "market_statements"
    __table_args__ = (
        sa.UniqueConstraint(
            "seller_tenant_id",
            "creator_tenant_id",
            "period_end",
            name="uq_market_statements_pair_period",
        ),
        sa.Index("ix_market_statements_state_due", "state", "due_at"),
        sa.CheckConstraint("amount_paisa >= 0", name="amount_non_negative"),
    )

    period_start: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    period_end: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    commission_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    #: Σ net to the creator of the statement's commissions.
    gross_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: Dispute credits in the creator's favour added to this statement.
    credit_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: Clawbacks and dispute debits taken off this statement.
    clawback_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: What the seller pays: gross + credits − clawbacks (never below 0).
    amount_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    tds_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: The platform fee on these commissions (billed monthly; seller only).
    fee_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: What promotions took off the fee (``fee_paisa`` is after it).
    fee_discount_paisa: Mapped[int] = mapped_column(
        Paisa, nullable=False, default=0, server_default="0"
    )
    fee_credit_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    state: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=StatementState.OPEN, index=True
    )
    trx_ref: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    marked_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    marked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: Object-storage key of the seller's screenshot of the payment (a92001), optional.
    proof_key: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: A user id, ``SYSTEM`` (auto-confirm) or ``SUPPORT``.
    confirmed_by: Mapped[str | None] = mapped_column(sa.String(60), nullable=True)
    #: ``RECEIVED``, ``AUTO_CONFIRMED``, ``NOTHING_DUE`` or ``DISPUTE_REJECTED``.
    settled_reason: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    due_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    overdue_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)


class MarketFeeInvoice(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """DIRECT: one month's platform fee for one seller (§3.9)."""

    __tablename__ = "market_fee_invoices"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "month"),
        sa.CheckConstraint("amount_paisa >= 0", name="amount_non_negative"),
    )

    #: ``YYYY-MM`` (BDT calendar month).
    month: Mapped[str] = mapped_column(sa.String(7), nullable=False)
    fees_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    credits_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: What promotions took off this month's fees (``fees_paisa`` is after it).
    discount_paisa: Mapped[int] = mapped_column(
        Paisa, nullable=False, default=0, server_default="0"
    )
    #: The part of ``credits_paisa`` that is discounts cleared after a review.
    promo_credit_paisa: Mapped[int] = mapped_column(
        Paisa, nullable=False, default=0, server_default="0"
    )
    amount_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    state: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=FeeInvoiceState.OPEN, index=True
    )
    issued_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    due_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    payment_submission_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


class MarketRailOperation(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """ESCROW: one deposit, payout or refund at the rail (``tenant_id`` = wallet owner)."""

    __tablename__ = "market_rail_operations"
    __table_args__ = (
        sa.UniqueConstraint("idempotency_key"),
        sa.Index("ix_market_rail_operations_rail_ref", "rail", "provider_ref"),
        # One TrxID, one withdrawal: a person types it.
        sa.Index(
            "uq_market_rail_operations_manual_ref",
            "provider_ref",
            unique=True,
            postgresql_where=sa.text("rail = 'manual'"),
            sqlite_where=sa.text("rail = 'manual'"),
        ),
        sa.CheckConstraint("amount_paisa > 0", name="amount_positive"),
    )

    kind: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    rail: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=RailOperationStatus.REQUESTED, index=True
    )
    #: What moves in the owner's balance. A payout sends ``amount_paisa - fee_paisa``.
    amount_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    #: Payouts only: the withdrawal fee of the moment of the request, kept for ever.
    fee_bps: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0, server_default="0")
    fee_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0, server_default="0")
    provider_ref: Mapped[str | None] = mapped_column(sa.String(80), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    #: Where the seller completes a deposit at the rail (if it has a page).
    redirect_url: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(sa.String(80), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: Payouts only: where the money goes, as it was at the request (vault-encrypted, see
    #: ``app.creators.receive``) and its masked label. A later change never moves it.
    destination_enc: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    destination_masked: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    #: Why staff sent it back, in words for the creator.
    note: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)


class PayoutDeskKind(StrEnum):
    #: Staff stopped new withdrawals, and let them in again.
    PAUSED = "PAUSED"
    RESUMED = "RESUMED"
    #: What the operator's own account holds, typed in by a person.
    BALANCE = "BALANCE"


class MarketPayoutDeskEntry(Base, PrimaryKeyMixin, TimestampMixin):
    """System table, append-only: what staff set on the withdrawals desk. The newest entry of
    a kind is what counts (:mod:`app.market_ledger.payout_desk`)."""

    __tablename__ = "market_payout_desk"

    kind: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    amount_paisa: Mapped[int | None] = mapped_column(Paisa, nullable=True)
    note: Mapped[str | None] = mapped_column(sa.String(400), nullable=True)
    created_by: Mapped[str] = mapped_column(sa.String(120), nullable=False)


sa.event.listen(MarketPayoutDeskEntry, "before_update", _refuse_change)
sa.event.listen(MarketPayoutDeskEntry, "before_delete", _refuse_change)


class MarketReconRun(Base, PrimaryKeyMixin, TimestampMixin):
    """System table: one day's rail statement compared with the ledger."""

    __tablename__ = "market_recon_runs"
    __table_args__ = (sa.UniqueConstraint("rail", "day"),)

    rail: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    #: ``YYYY-MM-DD`` (BDT).
    day: Mapped[str] = mapped_column(sa.String(10), nullable=False)
    #: ``OK`` or ``MISMATCH``.
    status: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    rail_total_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    ledger_total_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    mismatches: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONColumn, nullable=False, default=list
    )
    ran_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
