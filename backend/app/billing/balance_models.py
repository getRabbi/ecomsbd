"""A shop's balance with ecomsbd: money paid ahead, from which its plan may be renewed.

``shop_balances`` holds what is there now and whether the shop asked for its plan to be renewed
from it. ``shop_balance_entries`` is the book behind it: every movement once, never changed. The
two are written together under the shop's lock (``app.billing.balance``).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, Paisa, TZDateTime

__all__ = ["BalanceEntry", "BalanceEntryKind", "ShopBalance"]


class BalanceEntryKind(StrEnum):
    #: Money the shop added, by EPS or a TrxID.
    TOP_UP = "TOP_UP"
    #: Its plan was renewed.
    RENEWAL = "RENEWAL"
    #: Staff sent money back to the shop and wrote it down.
    PAID_BACK = "PAID_BACK"
    #: Staff took back what had been added by mistake.
    CORRECTION = "CORRECTION"
    #: EPS returned a top-up.
    TOP_UP_REFUNDED = "TOP_UP_REFUNDED"


class ShopBalance(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "shop_balances"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", name="uq_shop_balances_tenant"),
        sa.CheckConstraint("balance_paisa >= 0", name="never_negative"),
    )

    balance_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)

    # -------------------------------------------- "renew my plan from it" (off by default) ---
    auto_renew: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    #: What the owner said yes to. Another plan or a higher price needs a new yes.
    auto_plan_code: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    auto_months: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    auto_price_paisa: Mapped[int | None] = mapped_column(Paisa, nullable=True)
    auto_set_by: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    auto_set_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: The wording that was agreed to.
    auto_consent: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)


class BalanceEntry(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "shop_balance_entries"
    __table_args__ = (
        # One movement per cause: the same payment, period or reference never counts twice.
        sa.UniqueConstraint("entry_key", name="uq_shop_balance_entries_key"),
        sa.Index("ix_shop_balance_entries_tenant_created", "tenant_id", "created_at"),
        sa.CheckConstraint("amount_paisa <> 0", name="amount_not_zero"),
        sa.CheckConstraint("balance_after_paisa >= 0", name="after_never_negative"),
    )

    kind: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    #: Added is above zero, taken is below.
    amount_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    balance_after_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    entry_key: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    payment_submission_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: Staff's words; never shown to the shop.
    note: Mapped[str | None] = mapped_column(sa.String(400), nullable=True)
    made_by: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
