"""``promotion_ledger``: one append-only row for everything ecomsbd gives away.

A fee discount is written as RESERVE when a deal takes it, then CONSUME or RELEASE; HOLD and
CLEAR are the days a suspicious one waits. SMS and calls that are given are one GRANT. The
budgets, the return and the monthly report are sums over this table, never counters beside it.
"""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin
from app.db.types import GUID, JSONColumn, Paisa

__all__ = ["LedgerKind", "PromotionLedger", "PromotionType"]


class LedgerKind(StrEnum):
    RESERVE = "RESERVE"
    CONSUME = "CONSUME"
    RELEASE = "RELEASE"
    GRANT = "GRANT"
    HOLD = "HOLD"
    CLEAR = "CLEAR"


class PromotionType(StrEnum):
    #: SMS and calls for last month's settled creator deals. Not a campaign: no promotion row.
    AD_BONUS = "AD_BONUS"


class PromotionLedger(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "promotion_ledger"
    __table_args__ = (
        sa.UniqueConstraint("dedupe_key", name="uq_promotion_ledger_dedupe_key"),
        sa.Index("ix_promotion_ledger_promotion", "promotion_id", "kind"),
        sa.CheckConstraint(
            "amount_paisa >= 0 AND sms_segments >= 0 AND calls >= 0", name="amounts_non_negative"
        ),
    )

    kind: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    type: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    #: The campaign it came from; NULL for the ad bonus.
    promotion_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: What it costs ecomsbd: the discount, or the units given at the book's cost basis.
    amount_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    sms_segments: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    calls: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    pricing_version_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("pricing_versions.id", ondelete="RESTRICT"), nullable=False
    )
    #: One per event, so a job that runs twice writes once.
    dedupe_key: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    context: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)


def _refuse_change(_mapper: Any, _connection: Any, _target: Any) -> None:
    raise ValueError("promotion_ledger is append-only: add a new row")


sa.event.listen(PromotionLedger, "before_update", _refuse_change)
sa.event.listen(PromotionLedger, "before_delete", _refuse_change)
