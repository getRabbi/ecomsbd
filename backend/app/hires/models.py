"""Hire rows (V6 spec §2.5, §6.3, migration ``a62001``): all ``PartyOwned``.

* ``hires``: one paid job between one seller and one creator (H1). ``terms`` are
  frozen when it is made; ``state`` moves only through
  :meth:`app.hires.service.HireService.move`.
* ``hire_events`` (append-only): every step with who did it.
* ``hire_milestones``: DIRECT-Unprotected money (§2.7): one side says it paid, the
  other says it arrived. ecomsbd holds nothing.
* ``hire_orders``: orders that came through a hire's own code or link and earn no V5
  commission, so results show for every pricing model (§2.10.2). Never a customer.
* ``hire_deliverables`` (``a63001``): the drafts, the approval and the live link with
  its live check (§2.5, §2.10.6, WP-H3.1).
* ``hire_settlements`` (``a63001``): what ``settle()`` and the recheck decided (WP-H3.4).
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
    "BEFORE_DRAFT",
    "HIRE_TABLES",
    "STARTED",
    "TRANSITIONS",
    "WORKING",
    "DeliverableState",
    "Hire",
    "HireDeliverable",
    "HireEvent",
    "HireMilestone",
    "HireOrder",
    "HireSettlement",
    "HireSource",
    "HireState",
    "LiveCheck",
    "MilestoneKind",
    "MilestoneState",
    "Protection",
]


class HireSource(StrEnum):
    BID = "BID"
    APPLICATION = "APPLICATION"
    RATE_CARD = "RATE_CARD"
    CUSTOM = "CUSTOM"
    SWARM = "SWARM"


class Protection(StrEnum):
    #: The seller's money is reserved before the work starts.
    ESCROW = "ESCROW"
    #: Paid directly between the two; ecomsbd cannot recover it (§2.7).
    DIRECT_UNPROTECTED = "DIRECT_UNPROTECTED"
    #: CPA only: nothing to fund, V5 pays the commission on delivered orders.
    COMMISSION_ONLY = "COMMISSION_ONLY"


class HireState(StrEnum):
    OFFERED = "OFFERED"
    ACCEPTED = "ACCEPTED"
    FUNDED = "FUNDED"
    CONFIRMED = "CONFIRMED"
    IN_PROGRESS = "IN_PROGRESS"
    DRAFT_SUBMITTED = "DRAFT_SUBMITTED"
    REVISION_REQUESTED = "REVISION_REQUESTED"
    DRAFT_APPROVED = "DRAFT_APPROVED"
    PUBLISHED = "PUBLISHED"
    MEASURING = "MEASURING"
    SETTLED = "SETTLED"
    DECLINED = "DECLINED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    DISPUTED = "DISPUTED"
    RESOLVED = "RESOLVED"


S = HireState

#: The creator still has work to do: what ``max_active_hires`` counts (§2.10.3).
WORKING = (
    S.ACCEPTED,
    S.FUNDED,
    S.CONFIRMED,
    S.IN_PROGRESS,
    S.DRAFT_SUBMITTED,
    S.REVISION_REQUESTED,
    S.DRAFT_APPROVED,
)
#: Money was secured (or none was needed) and the hire has not been undone.
STARTED = (
    S.FUNDED,
    S.CONFIRMED,
    S.IN_PROGRESS,
    S.DRAFT_SUBMITTED,
    S.REVISION_REQUESTED,
    S.DRAFT_APPROVED,
    S.PUBLISHED,
    S.MEASURING,
    S.SETTLED,
    S.DISPUTED,
    S.RESOLVED,
)
#: Either side may still cancel with a full refund (§2.6).
BEFORE_DRAFT = (S.ACCEPTED, S.FUNDED, S.CONFIRMED, S.IN_PROGRESS)

_WORK_EXITS = {S.CANCELLED, S.DISPUTED}
#: Every allowed step (§2.5). Anything else is a bug, not a user error.
TRANSITIONS: dict[HireState, frozenset[HireState]] = {
    S.OFFERED: frozenset({S.ACCEPTED, S.DECLINED, S.EXPIRED, S.CANCELLED}),
    S.ACCEPTED: frozenset({S.FUNDED, S.CONFIRMED, S.EXPIRED, S.CANCELLED}),
    S.FUNDED: frozenset({S.IN_PROGRESS, S.DRAFT_SUBMITTED, *_WORK_EXITS}),
    S.CONFIRMED: frozenset({S.IN_PROGRESS, S.DRAFT_SUBMITTED, *_WORK_EXITS}),
    S.IN_PROGRESS: frozenset({S.DRAFT_SUBMITTED, *_WORK_EXITS}),
    S.DRAFT_SUBMITTED: frozenset({S.REVISION_REQUESTED, S.DRAFT_APPROVED, *_WORK_EXITS}),
    S.REVISION_REQUESTED: frozenset({S.DRAFT_SUBMITTED, *_WORK_EXITS}),
    # UGC_ASSET ends at approval; everything else is published and measured.
    S.DRAFT_APPROVED: frozenset({S.PUBLISHED, S.SETTLED, *_WORK_EXITS}),
    S.PUBLISHED: frozenset({S.MEASURING, S.SETTLED, S.DISPUTED}),
    S.MEASURING: frozenset({S.SETTLED, S.DISPUTED}),
    S.SETTLED: frozenset({S.DISPUTED}),
    S.DISPUTED: frozenset({S.RESOLVED, *STARTED}),
    S.RESOLVED: frozenset(),
    S.DECLINED: frozenset(),
    S.EXPIRED: frozenset(),
    S.CANCELLED: frozenset(),
}


class Hire(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "hires"
    __table_args__ = (
        sa.UniqueConstraint("bid_id", name="uq_hires_bid"),
        sa.Index("ix_hires_creator_state", "creator_tenant_id", "state"),
        sa.CheckConstraint(
            "funding_paisa >= 0 AND seller_fee_paisa >= 0", name="amounts_not_negative"
        ),
        sa.CheckConstraint(
            "reserved_paisa >= 0 AND refunded_paisa >= 0", name="escrow_not_negative"
        ),
    )

    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("hire_campaigns.id", ondelete="SET NULL"), nullable=True, index=True
    )
    bid_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    source: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    state: Mapped[str] = mapped_column(
        sa.String(20), nullable=False, default=HireState.OFFERED, index=True
    )
    title: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    format: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    platform: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    #: What the creator is asked to make, as they read it; never the seller's budget.
    brief: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    #: ``HireTerms`` JSON, frozen: settlement reads only this.
    terms: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    pricing_model: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    licence: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    #: The price or the cap; 0 for CPA only.
    funding_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    #: The Pricing Book version the rates below come from.
    pricing_version_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    seller_fee_bps: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    #: The shop's plan when the hire was made.
    seller_plan_code: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    seller_fee_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    #: What a promotion took off the seller fee (already subtracted above).
    fee_discount_paisa: Mapped[int] = mapped_column(
        Paisa, nullable=False, default=0, server_default="0"
    )
    promotion_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    #: The fee rate the promotion leaves, for a settlement at a lower price.
    promo_to_bps: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    creator_fee_bps: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    protection: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    #: Both sides said yes to an unprotected hire (§2.7).
    seller_unprotected_ok_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    creator_unprotected_ok_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: DIRECT: what the seller pays before the work starts (at most half).
    advance_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: ESCROW: what is in the seller's reserve for this hire right now.
    reserved_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    refunded_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    product_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    listing_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    revisions_allowed: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=2)
    #: OFFERED: the creator answers by then. ACCEPTED: the seller pays by ``fund_by``.
    respond_by: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    fund_by: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    draft_due_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    publish_from: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    publish_by: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: ``SELLER`` | ``CREATOR`` | ``SYSTEM`` and why, for a side exit.
    ended_by: Mapped[str | None] = mapped_column(sa.String(12), nullable=True)
    end_reason: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)
    draft_reminded_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: The V5 contract of the CPA part; ``contract_owned`` when this hire opened it.
    v5_contract_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    contract_owned: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    #: H4 result card: ``REQUESTED`` (creator) → ``ALLOWED`` | ``REFUSED`` (seller).
    result_card: Mapped[str | None] = mapped_column(sa.String(10), nullable=True)
    result_card_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    link_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    promo_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    thread_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    offered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)


class HireEvent(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    """Append-only: the hire's timeline."""

    __tablename__ = "hire_events"
    __table_args__ = (sa.Index("ix_hire_events_hire_created", "hire_id", "created_at"),)

    hire_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=False
    )
    event: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    actor: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    from_state: Mapped[str | None] = mapped_column(sa.String(20), nullable=True)
    to_state: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)


def _refuse_change(_mapper: Any, _connection: Any, target: Any) -> None:
    raise ValueError(f"{type(target).__tablename__} is append-only: add a new event")


sa.event.listen(HireEvent, "before_update", _refuse_change)


class MilestoneKind(StrEnum):
    #: The seller pays up to half before the work starts.
    ADVANCE = "ADVANCE"
    #: The seller pays the rest after settlement (H3.4).
    FINAL = "FINAL"
    #: The creator returns an advance when the hire is cancelled before a draft.
    RETURN = "RETURN"


class MilestoneState(StrEnum):
    DUE = "DUE"
    #: The payer says it was sent.
    MARKED = "MARKED"
    #: The payee says it arrived.
    CONFIRMED = "CONFIRMED"
    VOID = "VOID"


class HireMilestone(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "hire_milestones"
    __table_args__ = (
        sa.UniqueConstraint("hire_id", "kind", name="uq_hire_milestones_kind"),
        sa.CheckConstraint("amount_paisa > 0", name="amount_positive"),
    )

    hire_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    amount_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    state: Mapped[str] = mapped_column(sa.String(10), nullable=False, default=MilestoneState.DUE)
    due_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    trx_ref: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    marked_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: The payee said it had not arrived (the payer marks it again).
    refused_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class HireOrder(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "hire_orders"
    __table_args__ = (sa.UniqueConstraint("order_id", name="uq_hire_orders_order"),)

    hire_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    #: ``CODE`` | ``LINK``.
    method: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    order_number: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    order_created_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    item_revenue_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)


class DeliverableState(StrEnum):
    #: Nothing handed in yet.
    DRAFTING = "DRAFTING"
    #: A draft waits for the seller (``review_due_at``, then auto-approved).
    IN_REVIEW = "IN_REVIEW"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    #: Approved: the creator publishes (or, for UGC, hands over the files).
    APPROVED = "APPROVED"
    #: UGC only: the final files are handed over; nothing is published (§2.5).
    FILES_DELIVERED = "FILES_DELIVERED"
    #: The live link is in; the live check is pending.
    PUBLISHED = "PUBLISHED"
    #: The live check passed (API reading, or the seller's confirmation).
    LIVE = "LIVE"
    #: The live check failed: the creator fixes it by ``fix_by``, else a dispute.
    FIX_NEEDED = "FIX_NEEDED"
    #: Not fixed in time: the hire went to a dispute.
    FAILED = "FAILED"
    #: Rejected after the last revision round: the kill fee was paid (§2.6).
    REJECTED = "REJECTED"


class LiveCheck(StrEnum):
    #: The platform's API reads the link (L1/L2).
    API = "API"
    #: No API for this platform: the seller confirms within 72 h, else it is auto-confirmed
    #: (§2.10.6); never CPM.
    SELLER = "SELLER"


class HireDeliverable(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    """What the creator hands in for a hire: drafts, then the live link (§2.5, H6).

    Links, never video files: a draft is an unlisted/private link or up to three images;
    UGC hands over a file link. Every draft, request and approval is also a
    ``hire_events`` row, so the timeline keeps each round.
    """

    __tablename__ = "hire_deliverables"
    __table_args__ = (
        sa.UniqueConstraint("hire_id", name="uq_hire_deliverables_hire"),
        sa.Index("ix_hire_deliverables_state", "state"),
        sa.CheckConstraint("revision_count >= 0", name="revisions_not_negative"),
    )

    hire_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=False
    )
    format: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    platform: Mapped[str | None] = mapped_column(sa.String(24), nullable=True)
    state: Mapped[str] = mapped_column(
        sa.String(20), nullable=False, default=DeliverableState.DRAFTING
    )
    draft_url: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    #: Object-storage keys of draft images (≤ 3, ≤ 20 MB each).
    draft_images: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    draft_note: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    draft_submitted_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: The seller answers by then, else the draft is approved (H7).
    review_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    revision_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    revision_note: Mapped[str | None] = mapped_column(sa.String(1000), nullable=True)
    #: ``[{"start_s", "end_s", "label"}]``: where a segment or an overlay sits.
    timestamps: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONColumn, nullable=False, default=list
    )
    approved_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: ``SELLER`` | ``SYSTEM`` (auto-approved).
    approved_by: Mapped[str | None] = mapped_column(sa.String(12), nullable=True)
    #: Publish (or hand over UGC files) by then; the seller may cancel 3 days after it.
    publish_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    publish_reminded_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    files_url: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    files_delivered_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    published_url: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    #: ``ContentRef`` of the live link (API platforms), for snapshots.
    content_ref: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    #: The creator's proven channel the live link belongs to (ownership match).
    channel_row_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    published_late: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    disclosure_confirmed: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    #: A FLAT part is paid only if the content stays up until then (``min_live_days``).
    keep_live_until: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    live_check: Mapped[str | None] = mapped_column(sa.String(8), nullable=True)
    live_check_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    live_checked_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    fix_by: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: Seller confirmation: the live check without an API, and formats whose proof
    #: includes ``SELLER_CONFIRM`` (segments, overlays); auto after ``HIRE_REVIEW_HOURS``.
    seller_confirm_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    seller_confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    seller_confirmed_by: Mapped[str | None] = mapped_column(sa.String(12), nullable=True)
    #: Object-storage keys of up to three screenshots (no-API live check).
    evidence: Mapped[list[str]] = mapped_column(JSONColumn, nullable=False, default=list)
    #: Images stored for this hire so far (a cap keeps storage inside the free tier).
    upload_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    #: The snapshot scheduler (H3.3): the next API reading, and the last one taken.
    next_reading_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True, index=True)
    last_read_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: A LIVE post the API stopped returning: when it was first missing, and when it
    #: was taken as removed (not back within ``HIRE_LIVE_FIX_HOURS``, §2.6).
    missing_since: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    removed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: ``VIEW_SPIKE`` under review: the holdback is extended (bounded) until cleared.
    integrity_hold: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    integrity_checked_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)


class HireDraftNote(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    """A note on a draft, at a moment of the video or on all of it (a92001). Both sides
    write and read them; a draft handed in again starts a new ``round``."""

    __tablename__ = "hire_draft_notes"
    __table_args__ = (sa.Index("ix_hire_draft_notes_deliverable", "deliverable_id", "created_at"),)

    deliverable_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hire_deliverables.id", ondelete="CASCADE"), nullable=False
    )
    round: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    at_seconds: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    body: Mapped[str] = mapped_column(sa.String(500), nullable=False)
    #: ``SELLER`` | ``CREATOR``.
    author_side: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


class HireSettlement(Base, PartyOwned, PrimaryKeyMixin, TimestampMixin):
    """What ``settle()`` decided for a hire and what the recheck did with the holdback
    (spec §2.3, §2.7, H4; WP-H3.4). Written once per step, never edited: the amounts
    are ``settle()``'s, the money moved through the market ledger under the hire's keys.
    """

    __tablename__ = "hire_settlements"
    __table_args__ = (
        sa.UniqueConstraint("hire_id", name="uq_hire_settlements_hire"),
        sa.Index("ix_hire_settlements_recheck", "recheck_state", "recheck_due_at"),
        sa.CheckConstraint(
            "gross_paisa >= 0 AND holdback_paisa >= 0 AND kill_fee_paisa >= 0",
            name="amounts_not_negative",
        ),
    )

    hire_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("hires.id", ondelete="CASCADE"), nullable=False
    )
    #: ``SETTLED`` (settle day or UGC hand-over) | ``KILL_FEE`` (rejected after the last round).
    kind: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    protection: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    settled_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    #: ``Settlement.as_dict()``: every step with its numbers (``explain``).
    quote: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    gross_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    fee_seller_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: What a promotion took off ``fee_seller_paisa`` (already subtracted).
    fee_discount_paisa: Mapped[int] = mapped_column(
        Paisa, nullable=False, default=0, server_default="0"
    )
    fee_creator_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    tds_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    holdback_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    payable_now_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    refund_seller_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    fee_seller_refund_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    cpa_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    kill_fee_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: DIRECT: the seller fee goes on the monthly V5 fee invoice.
    direct_fee_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    views_settle: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    clicks_verified: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    recheck_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: RELEASED | REDUCED | REFUNDED | HELD_FOR_DISPUTE | NOTHING_HELD (``None`` = waiting).
    recheck_state: Mapped[str | None] = mapped_column(sa.String(20), nullable=True)
    recheck: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    released_holdback_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    holdback_refund_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    rechecked_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


HIRE_TABLES = (
    "hires",
    "hire_events",
    "hire_milestones",
    "hire_orders",
    "hire_deliverables",
    "hire_settlements",
)
