"""Dispute rows (V5 spec §3.11, §6.5, migration ``a54001``).

* ``market_disputes`` (party): one dispute between a seller and a creator,
  linked to a commission, a statement, an attribution, a contract or (V6) a hire.
* ``market_dispute_events`` (party, append-only): what each side (or support)
  said, with up to five evidence images per dispute.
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
    "HIRE_DISPUTE_KINDS",
    "OPEN_DISPUTE_STATES",
    "DisputeEventKind",
    "DisputeKind",
    "DisputeOutcome",
    "DisputeState",
    "MarketDispute",
    "MarketDisputeEvent",
]


class DisputeKind(StrEnum):
    ATTRIBUTION = "ATTRIBUTION"
    COMMISSION_AMOUNT = "COMMISSION_AMOUNT"
    NON_PAYMENT = "NON_PAYMENT"
    CONTENT_BREACH = "CONTENT_BREACH"
    FRAUD = "FRAUD"
    #: V6 (spec §6.1): about a hire's post (opened from the hire, never a commission).
    DELIVERABLE_QUALITY = "DELIVERABLE_QUALITY"
    NOT_PUBLISHED = "NOT_PUBLISHED"
    REMOVED_EARLY = "REMOVED_EARLY"
    METRICS = "METRICS"


#: Disputes about a hire: opened from the hire and resolved with its money (WP-H3.5).
HIRE_DISPUTE_KINDS = frozenset(
    {
        DisputeKind.DELIVERABLE_QUALITY,
        DisputeKind.NOT_PUBLISHED,
        DisputeKind.REMOVED_EARLY,
        DisputeKind.METRICS,
    }
)


class DisputeState(StrEnum):
    OPEN = "OPEN"
    RESPONDED = "RESPONDED"
    IN_MEDIATION = "IN_MEDIATION"
    RESOLVED = "RESOLVED"
    WITHDRAWN = "WITHDRAWN"


#: Still running: linked commissions and statements stay frozen.
OPEN_DISPUTE_STATES = (DisputeState.OPEN, DisputeState.RESPONDED, DisputeState.IN_MEDIATION)


class DisputeOutcome(StrEnum):
    UPHELD = "UPHELD"
    REJECTED = "REJECTED"
    PARTIAL = "PARTIAL"


class DisputeEventKind(StrEnum):
    OPENED = "OPENED"
    RESPONSE = "RESPONSE"
    EVIDENCE = "EVIDENCE"
    ESCALATED = "ESCALATED"
    NOTE = "NOTE"
    RESOLVED = "RESOLVED"
    WITHDRAWN = "WITHDRAWN"


class MarketDispute(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_disputes"
    __table_args__ = (sa.Index("ix_market_disputes_state_respond_by", "state", "respond_by"),)

    kind: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    state: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=DisputeState.OPEN, index=True
    )
    outcome: Mapped[str | None] = mapped_column(sa.String(10), nullable=True)
    #: ``SELLER`` or ``CREATOR``: the side that opened it (also when support
    #: opened it on that side's behalf).
    opened_by_side: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    opened_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: Opened by support (the "support override" of the 3-per-30-days limit).
    support_opened: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    commission_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    statement_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    attribution_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    summary: Mapped[str] = mapped_column(sa.String(1000), nullable=False)
    #: The other side answers by then, or it goes to mediation (72 h).
    respond_by: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    responded_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    escalated_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(sa.String(1000), nullable=True)
    #: ``CREDIT_CREATOR`` / ``DEBIT_CREATOR`` with ``adjustment_paisa`` (outcome).
    adjustment_direction: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    adjustment_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    reattribute_contract_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: V6 WP-H3.5: the hire it is about, and the hire's state before the dispute.
    hire_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    hire_from_state: Mapped[str | None] = mapped_column(sa.String(20), nullable=True)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)


class MarketDisputeEvent(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "market_dispute_events"

    dispute_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        sa.ForeignKey("market_disputes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: ``SELLER``, ``CREATOR``, ``SUPPORT`` or ``SYSTEM``.
    actor_side: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    body: Mapped[str | None] = mapped_column(sa.String(2000), nullable=True)
    #: Object storage keys (``market/disputes/...``), images only.
    attachments: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)


def _refuse_change(_mapper: Any, _connection: Any, target: Any) -> None:
    raise ValueError("market_dispute_events is append-only: add a new event")


sa.event.listen(MarketDisputeEvent, "before_update", _refuse_change)
sa.event.listen(MarketDisputeEvent, "before_delete", _refuse_change)
