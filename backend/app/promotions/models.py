"""Promotions: the campaigns, their codes, who used them, and the ledger of what they cost.

``promotion_ledger`` has one append-only row for everything ecomsbd gives away. A fee
discount is written as RESERVE when a deal takes it, then CONSUME or RELEASE; HOLD and CLEAR
are the days a suspicious one waits. SMS and calls that are given are one GRANT.
``promotions.used_paisa`` repeats what the ledger adds up to (RESERVE + HOLD + GRANT -
RELEASE), because one conditional ``UPDATE`` on it is what keeps two deals from taking the
last of a budget.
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

__all__ = [
    "OPEN_STATES",
    "CouponCode",
    "LedgerKind",
    "Promotion",
    "PromotionClaim",
    "PromotionLedger",
    "PromotionPhone",
    "PromotionRedemption",
    "PromotionStatus",
    "PromotionType",
    "RedemptionState",
]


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
    #: A shop's first deals at a lower fee.
    WELCOME_DEAL = "WELCOME_DEAL"
    #: A lower fee for a while: the days after signup, or the promotion's own dates.
    FEE_HOLIDAY = "FEE_HOLIDAY"
    #: A code the seller types.
    COUPON = "COUPON"
    #: One deal at a lower fee for both shops, once the new one has settled a deal.
    REFERRAL = "REFERRAL"
    #: Plans: a paid plan free for a few days, once per person (phone proved, D3).
    #: Not a deal discount: it starts a TRIAL subscription (app.billing.plans).
    PLAN_TRIAL = "PLAN_TRIAL"
    #: SMS or calls an admin gave a shop. Not a campaign: no promotion row.
    ADMIN_GRANT = "ADMIN_GRANT"


class PromotionStatus(StrEnum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    ENDED = "ENDED"
    #: The budget or the number of uses ran out. An admin may raise it and resume.
    EXHAUSTED = "EXHAUSTED"


class RedemptionState(StrEnum):
    RESERVED = "RESERVED"
    CONSUMED = "CONSUMED"
    RELEASED = "RELEASED"
    #: Waits for an admin. The deal pays the normal fee; clearing it gives the money back.
    HELD = "HELD"
    #: Would have had the offer, but is in the comparison group. Costs nothing.
    HOLDOUT = "HOLDOUT"


#: A use that counts against the limits of a shop, a person and a promotion.
OPEN_STATES = (RedemptionState.RESERVED, RedemptionState.CONSUMED, RedemptionState.HELD)


class Promotion(Base, PrimaryKeyMixin, TimestampMixin):
    """One campaign. ``app.promotions.schema`` has the shape and the rules of the JSON."""

    __tablename__ = "promotions"
    __table_args__ = (
        sa.Index("ix_promotions_status_type", "status", "type"),
        sa.CheckConstraint("used_paisa >= 0 AND used_paisa <= budget_paisa", name="budget"),
        sa.CheckConstraint(
            "redemption_count >= 0 AND redemption_count <= max_redemptions", name="redemptions"
        ),
    )

    type: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    status: Mapped[str] = mapped_column(
        sa.String(12), nullable=False, default=PromotionStatus.DRAFT
    )
    name_en: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    name_bn: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    #: One line for the seller.
    rule_en: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    rule_bn: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    audience: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    benefit: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    conditions: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    valid_from: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    valid_to: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    max_redemptions: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    per_shop_limit: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    budget_paisa: Mapped[int] = mapped_column(Paisa, nullable=False)
    used_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    redemption_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    advertised: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    holdout_bps: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    channel: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    created_by: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class CouponCode(Base, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "coupon_codes"
    __table_args__ = (
        sa.UniqueConstraint("code_normalised", name="uq_coupon_codes_code_normalised"),
        sa.Index("ix_coupon_codes_promotion_id", "promotion_id"),
    )

    promotion_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("promotions.id", ondelete="RESTRICT"), nullable=False
    )
    #: As the admin wrote it; compared by ``code_normalised`` (``codes.normalise``).
    code: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    code_normalised: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: Good for one shop only; a shared code is good for many, once each.
    single_use: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    used_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    channel: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)


class PromotionClaim(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """What a shop holds for a later deal or pack: a code it typed, a referral reward."""

    __tablename__ = "promotion_claims"
    __table_args__ = (
        sa.UniqueConstraint("claim_key", name="uq_promotion_claims_claim_key"),
        sa.Index("ix_promotion_claims_promotion_id", "promotion_id"),
    )

    promotion_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("promotions.id", ondelete="RESTRICT"), nullable=False
    )
    coupon_code_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("coupon_codes.id", ondelete="RESTRICT"), nullable=True
    )
    #: ``code:<code>:<shop>`` or ``referral:<referral>:<shop>``: never the same one twice.
    claim_key: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    #: Set while a deal uses it; cleared when that deal is called off.
    used_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class PromotionRedemption(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """One use: which deal got which rule, and what it has cost so far."""

    __tablename__ = "promotion_redemptions"
    __table_args__ = (
        sa.Index(
            "uq_promotion_redemptions_deal",
            "deal_type",
            "deal_id",
            unique=True,
            postgresql_where=sa.text("state <> 'HOLDOUT'"),
            sqlite_where=sa.text("state <> 'HOLDOUT'"),
        ),
        sa.Index("ix_promotion_redemptions_promotion_state", "promotion_id", "state"),
        sa.Index("ix_promotion_redemptions_person", "promotion_id", "person_key"),
        sa.Index("ix_promotion_redemptions_creator", "creator_tenant_id", "created_at"),
        sa.CheckConstraint(
            "consumed_paisa >= 0 AND reserved_paisa >= consumed_paisa", name="amounts"
        ),
    )

    promotion_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("promotions.id", ondelete="RESTRICT"), nullable=False
    )
    claim_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("promotion_claims.id", ondelete="RESTRICT"), nullable=True
    )
    coupon_code_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("coupon_codes.id", ondelete="RESTRICT"), nullable=True
    )
    person_key: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: COMMISSION (a contract), SPONSOR, HIRE, PACK (a payment) or CREDIT (SMS and calls).
    deal_type: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    deal_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    creator_tenant_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    state: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    #: The rule the deal keeps, whatever the promotion says later.
    to_bps: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    #: What the budget has set aside for this use, including what is already consumed.
    reserved_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    consumed_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    #: Cleared after review: paid back on the next fee invoice, or into the wallet.
    credited_paisa: Mapped[int] = mapped_column(Paisa, nullable=False, default=0)
    credited_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    credited_to: Mapped[str | None] = mapped_column(sa.String(8), nullable=True)
    #: It was held once, so the deal itself carries the full fee.
    by_credit: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    #: The creator's price the deal settled at; known once it settled.
    settled_amount_paisa: Mapped[int | None] = mapped_column(Paisa, nullable=True)
    #: A commission contract: orders delivered after this pay the normal fee.
    window_ends_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: Nothing more can be consumed; the rest went back to the budget.
    closed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    #: Why it was held.
    flags: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)
    decided_by: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(sa.String(300), nullable=True)


class PromotionPhone(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    """A phone a shop's owner proved to own by a texted code (decision D3).

    The number itself is never stored: a keyed hash, which says whether two shops belong
    to one person, and the last two digits to show."""

    __tablename__ = "promotion_phones"
    __table_args__ = (sa.Index("ix_promotion_phones_person_key", "person_key"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    person_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    last2: Mapped[str] = mapped_column(sa.String(2), nullable=False)
    code_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    code_expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    attempts: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    verified_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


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
    promotion_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, sa.ForeignKey("promotions.id", ondelete="RESTRICT"), nullable=True
    )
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
