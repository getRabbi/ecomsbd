"""Disputes about a hire's post (V6 WP-H3.5, spec §2.4, §2.6, §6.1).

A hire dispute is a V5 ``market_disputes`` row with ``hire_id`` and one of the V6
kinds (``DELIVERABLE_QUALITY``, ``NOT_PUBLISHED``, ``REMOVED_EARLY``, ``METRICS``),
so both sides answer, add evidence and see it escalate exactly like a V5 dispute.

* Opened **automatically** when a rule sends a hire to DISPUTED (live check not fixed,
  post removed early, holdback held for a removal), on the seller's behalf.
* Opened by a **party** from the hire: the seller when the post is not as agreed
  (``DELIVERABLE_QUALITY``), either side about the readings (``METRICS``).

While DISPUTED the hire's money is frozen: nothing settles or rechecks. Support
resolves it with the hire's own money: ``release_paisa`` to the creator out of what
is still held (fees as on a release), the rest back to the seller, or the hire goes
back to where it was (``resume``). The suggestion follows §2.6: removed early →
``settle()`` with the removal (FLAT 0, CPM on the views until removal); not
published → 0.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ErrorCode, NotFoundError, ValidationError
from app.disputes.models import (
    HIRE_DISPUTE_KINDS,
    OPEN_DISPUTE_STATES,
    DisputeEventKind,
    DisputeKind,
    DisputeOutcome,
    DisputeState,
    MarketDispute,
)
from app.disputes.service import RESPOND_HOURS, DisputeService
from app.hires.models import (
    DeliverableState,
    Hire,
    HireDeliverable,
    HireSettlement,
    HireState,
    Protection,
)
from app.hires.service import HireService
from app.hires.settlement import (
    AWAITING_READING,
    Clicks,
    Recheck,
    fee_paisa,
    settle,
)
from app.hires.terms import parse_terms
from app.market.deal_models import Party
from app.market.masking import mask_contacts

__all__ = ["SYSTEM_KINDS", "HireDisputes"]

S = HireState
#: The rule that sent a hire to DISPUTED → the dispute it opens.
SYSTEM_KINDS: dict[str, DisputeKind] = {
    "LIVE_CHECK_DISPUTED": DisputeKind.NOT_PUBLISHED,
    "CONTENT_REMOVED": DisputeKind.REMOVED_EARLY,
    "HOLDBACK_HELD": DisputeKind.REMOVED_EARLY,
}
_SYSTEM_SUMMARY = {
    DisputeKind.NOT_PUBLISHED: "The post could not be seen after the fix window.",
    DisputeKind.REMOVED_EARLY: "The post was removed before the hire's money was decided.",
}
#: What a party may open, by side, and from which hire states.
_PARTY_KINDS: dict[Party, dict[DisputeKind, tuple[HireState, ...]]] = {
    Party.SELLER: {
        DisputeKind.DELIVERABLE_QUALITY: (S.PUBLISHED, S.MEASURING, S.SETTLED),
        DisputeKind.METRICS: (S.MEASURING, S.SETTLED),
    },
    Party.CREATOR: {DisputeKind.METRICS: (S.MEASURING, S.SETTLED)},
}
_RESUMABLE = (S.PUBLISHED, S.MEASURING, S.SETTLED)


class HireDisputes:
    def __init__(self, db: AsyncSession, settings: Settings, hires: HireService | None = None):
        self.db = db
        self.settings = settings
        self.hires = hires or HireService(db, settings)
        self.v5 = DisputeService(db, settings)

    async def for_hire(self, hire_id: uuid.UUID) -> MarketDispute | None:
        return await self.db.scalar(
            sa.select(MarketDispute)
            .where(MarketDispute.hire_id == hire_id)
            .order_by(MarketDispute.created_at.desc())
            .limit(1)
        )

    async def _create(
        self,
        hire: Hire,
        kind: DisputeKind,
        side: Party,
        summary: str,
        *,
        from_state: str | None,
        user_id: uuid.UUID | None,
        system: bool,
    ) -> MarketDispute:
        dispute = MarketDispute(
            seller_tenant_id=hire.seller_tenant_id,
            creator_tenant_id=hire.creator_tenant_id,
            kind=str(kind),
            state=DisputeState.OPEN,
            opened_by_side=str(side),
            opened_by_user_id=user_id,
            support_opened=system,
            contract_id=hire.v5_contract_id,
            hire_id=hire.id,
            hire_from_state=from_state,
            summary=summary,
            respond_by=utc_now() + timedelta(hours=RESPOND_HOURS),
            adjustment_paisa=0,
            version=1,
        )
        self.db.add(dispute)
        await self.db.flush()
        actor = "SYSTEM" if system else str(side)
        await self.v5._event(dispute, DisputeEventKind.OPENED, actor, user_id, summary)
        await self.v5._changed(dispute, "OPENED", actor)
        return dispute

    async def on_system_dispute(self, hire: Hire, event: str, before: str | None) -> None:
        """A rule sent the hire to DISPUTED: open its dispute on the seller's behalf."""
        kind = SYSTEM_KINDS.get(event)
        if kind is None or await self._open_one(hire.id) is not None:
            return
        await self._create(
            hire,
            kind,
            Party.SELLER,
            _SYSTEM_SUMMARY[kind],
            from_state=before,
            user_id=None,
            system=True,
        )

    async def _open_one(self, hire_id: uuid.UUID) -> MarketDispute | None:
        return await self.db.scalar(
            sa.select(MarketDispute).where(
                MarketDispute.hire_id == hire_id, MarketDispute.state.in_(OPEN_DISPUTE_STATES)
            )
        )

    async def open(
        self,
        hire: Hire,
        *,
        side: Party,
        kind: str,
        summary: str,
        user_id: uuid.UUID | None,
    ) -> MarketDispute:
        """A party opens one from the hire; the hire's money freezes."""
        try:
            wanted = DisputeKind(str(kind).upper())
        except ValueError:
            wanted = None
        allowed = _PARTY_KINDS.get(side, {})
        if wanted is None or wanted not in allowed:
            raise ValidationError(
                "Pick what the dispute is about",
                details={"field": "kind", "reason": "unknown", "allowed": sorted(allowed)},
                message_bn="অভিযোগের ধরন বেছে নিন",
            )
        if hire.state not in allowed[wanted]:
            raise ConflictError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": hire.state})
        if await self._open_one(hire.id) is not None:
            raise ConflictError(
                "A dispute about this hire is already open",
                details={"reason": "dispute_open"},
                message_bn="এই হায়ার নিয়ে একটি অভিযোগ আগে থেকেই খোলা আছে",
            )
        text = mask_contacts(" ".join(summary.split())).text[:1000]
        if len(text) < 10:
            raise ValidationError(
                "Say what went wrong", details={"field": "summary", "reason": "short"}
            )
        tenant = hire.seller_tenant_id if side is Party.SELLER else hire.creator_tenant_id
        await self.v5._require_allowance(tenant, side)
        before = hire.state
        await self.hires.move(hire, S.DISPUTED, "DISPUTE_OPENED", side, kind=str(wanted))
        return await self._create(
            hire, wanted, side, text, from_state=before, user_id=user_id, system=False
        )

    # ------------------------------------------------------------- suggestion ---

    async def suggestion(self, hire: Hire, dispute: MarketDispute) -> dict[str, Any]:
        """§2.6's default outcome, from ``settle()`` (support may decide otherwise)."""
        from app.hires.money import HireMoney

        money = HireMoney(self.db, self.settings, self.hires)
        settled = await self.db.scalar(
            sa.select(HireSettlement).where(HireSettlement.hire_id == hire.id)
        )
        row = await self.db.scalar(
            sa.select(HireDeliverable).where(HireDeliverable.hire_id == hire.id)
        )
        if settled is not None:
            return {"release_paisa": 0, "basis": "HOLDBACK_TO_SELLER"}
        if dispute.kind == DisputeKind.NOT_PUBLISHED or row is None or row.published_at is None:
            return {"release_paisa": 0, "basis": "NOT_PUBLISHED"}
        context = money._context(hire, row, ugc=False)
        if dispute.kind == DisputeKind.REMOVED_EARLY and row.removed_at is not None:
            from dataclasses import replace

            context = replace(context, removed_at=row.removed_at)
        result = settle(
            parse_terms(hire.terms), await money._snapshots(row), Clicks(), [], context=context
        )
        if result.state == AWAITING_READING:
            return {"release_paisa": 0, "basis": AWAITING_READING}
        return {
            "release_paisa": result.gross_paisa,
            "basis": "REMOVED_EARLY" if result.removed_early else "SETTLE",
            "explain": result.explain,
        }

    # ---------------------------------------------------------------- resolve ---

    async def resolve(
        self,
        dispute_id: uuid.UUID,
        *,
        outcome: str,
        note: str,
        admin_label: str,
        release_paisa: int | None,
        resume: bool,
    ) -> MarketDispute:
        """Support's decision with the hire's money (new ledger entries only)."""
        from app.hires.money import HireMoney

        try:
            decided = DisputeOutcome(str(outcome).upper())
        except ValueError:
            raise ValidationError(
                "Outcome is UPHELD, REJECTED or PARTIAL", details={"field": "outcome"}
            ) from None
        dispute = await self.db.scalar(
            sa.select(MarketDispute).where(MarketDispute.id == dispute_id).with_for_update()
        )
        if dispute is None or dispute.hire_id is None or dispute.kind not in HIRE_DISPUTE_KINDS:
            raise NotFoundError()
        if dispute.state not in OPEN_DISPUTE_STATES:
            raise ConflictError("This dispute is closed", details={"reason": "closed"})
        hire = await self.hires.get(dispute.hire_id, lock=True)
        if hire.state != S.DISPUTED:
            raise ConflictError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": hire.state})
        text = mask_contacts(" ".join(note.split())).text[:1000]
        money = HireMoney(self.db, self.settings, self.hires)
        released = 0
        if resume:
            back = HireState(dispute.hire_from_state or S.MEASURING)
            if back not in _RESUMABLE:
                raise ConflictError(
                    "This hire cannot go back to where it was",
                    details={"reason": "not_resumable", "state": back},
                )
            row = await self.db.scalar(
                sa.select(HireDeliverable).where(HireDeliverable.hire_id == hire.id)
            )
            if row is not None and row.state in (DeliverableState.FAILED,):
                row.state = DeliverableState.LIVE
            await self.hires.move(hire, back, "DISPUTE_RESOLVED", Party.SYSTEM, resumed=True)
        else:
            released = await self._pay(hire, money, release_paisa or 0)
            await self.hires.move(
                hire, S.RESOLVED, "DISPUTE_RESOLVED", Party.SYSTEM, release=released
            )
            await money._close_contract(hire)
        dispute.state = DisputeState.RESOLVED
        dispute.outcome = str(decided)
        dispute.resolved_at = utc_now()
        dispute.resolved_by = admin_label[:120]
        dispute.resolution_note = text
        dispute.adjustment_direction = "CREDIT_CREATOR" if released else None
        dispute.adjustment_paisa = released
        dispute.version += 1
        await self.db.flush()
        await self.v5._event(dispute, DisputeEventKind.RESOLVED, "SUPPORT", None, text)
        await self.v5._changed(dispute, "RESOLVED", "SUPPORT")
        return dispute

    async def _pay(self, hire: Hire, money: Any, release: int) -> int:
        """``release`` to the creator out of what is still held; the rest goes back."""
        if release < 0:
            raise ValidationError("The amount is never negative", details={"field": "release"})
        settled = await self.db.scalar(
            sa.select(HireSettlement).where(HireSettlement.hire_id == hire.id)
        )
        from app.hires.money import hire_fee

        work = await self.db.scalar(
            sa.select(HireDeliverable).where(HireDeliverable.hire_id == hire.id)
        )
        if release and money.held_for(hire, work) == "SANDBOX":
            raise ValidationError(
                "A TikTok Sandbox hire is a test: its money only goes back to the shop",
                details={"field": "release", "reason": "SANDBOX"},
            )
        now = utc_now()
        if settled is not None:
            # The holdback is what is left: released (or not) like a recheck.
            held = settled.holdback_paisa
            if release > held:
                raise ValidationError(
                    "More than the held part", details={"field": "release", "max_paisa": held}
                )
            refund = held - release
            fee_after = hire_fee(hire, settled.gross_paisa - refund)[0]
            outcome = Recheck(
                state="DISPUTE",
                released_paisa=release,
                refund_seller_paisa=refund,
                fee_creator_paisa=(
                    fee_paisa(release, hire.creator_fee_bps)
                    if hire.protection == Protection.ESCROW
                    else 0
                ),
                fee_seller_refund_paisa=max(0, settled.fee_seller_paisa - fee_after),
            )
            settled.recheck = outcome.as_dict()
            settled.recheck_state = "DISPUTE"
            settled.rechecked_at = now
            await money._holdback(hire, settled, outcome)
            return release
        fee_seller, discount = hire_fee(hire, release)
        if hire.protection == Protection.ESCROW and release + fee_seller > hire.reserved_paisa:
            raise ValidationError(
                "More than the hire's reserve",
                details={"field": "release", "max_paisa": hire.reserved_paisa},
            )
        record = HireSettlement(
            seller_tenant_id=hire.seller_tenant_id,
            creator_tenant_id=hire.creator_tenant_id,
            hire_id=hire.id,
            kind="DISPUTE",
            protection=hire.protection,
            settled_at=now,
            quote={"state": "DISPUTE", "explain": [{"step": "dispute", "release_paisa": release}]},
            gross_paisa=release,
            fee_seller_paisa=fee_seller,
            fee_discount_paisa=discount,
            fee_creator_paisa=(
                fee_paisa(release, hire.creator_fee_bps)
                if hire.protection == Protection.ESCROW
                else 0
            ),
            tds_paisa=money._tds(release) if hire.protection == Protection.ESCROW else 0,
            holdback_paisa=0,
            payable_now_paisa=release,
            refund_seller_paisa=max(0, hire.funding_paisa - release),
            fee_seller_refund_paisa=0,
            cpa_paisa=0,
            kill_fee_paisa=0,
            direct_fee_paisa=0,
            recheck_state="NOTHING_HELD",
            released_holdback_paisa=0,
            holdback_refund_paisa=0,
        )
        self.db.add(record)
        from app.market_ledger.models import EntryKind

        await money._pay(hire, record, None, "hire-dispute", EntryKind.HIRE_RELEASE)
        await money.promotion_settled(hire, release)
        return release
