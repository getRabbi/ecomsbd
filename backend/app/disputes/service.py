"""Disputes between a seller and a creator (V5 spec §3.11, WP-M4.4).

Lifecycle ``OPEN → RESPONDED → IN_MEDIATION → RESOLVED{UPHELD|REJECTED|PARTIAL}``
or ``WITHDRAWN``:

* opening freezes what it is about: the linked commission (ATTRIBUTION,
  COMMISSION_AMOUNT), every non-terminal commission of the contract
  (CONTENT_BREACH, FRAUD) or the statement (NON_PAYMENT → DISPUTED, no
  auto-confirm). A frozen commission is never released or statemented;
* the other side has 72 h to respond, else the hourly SLA job sends it to
  mediation; a RESPONDED dispute waits 72 h more for the opener (withdraw or
  escalate) before mediation too;
* evidence: text and up to 5 images per dispute (object storage);
* outcomes are applied only as new transitions, attribution revoke /
  re-attribute and adjustment rows with balanced ledger entries (never an
  edit); a commission stays frozen while another open dispute names it;
* a workspace opens at most 3 disputes in 30 days; support may open one on its
  behalf beyond that (the "support override"). "I was not paid" is never refused
  for that limit: silence would settle the payment.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import (
    AdjustmentDirection,
    CommissionState,
    MarketCommission,
)
from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import (
    AppError,
    ConflictError,
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.logging import get_logger
from app.disputes.models import (
    HIRE_DISPUTE_KINDS,
    OPEN_DISPUTE_STATES,
    DisputeEventKind,
    DisputeKind,
    DisputeOutcome,
    DisputeState,
    MarketDispute,
    MarketDisputeEvent,
)
from app.market.deal_models import MarketContract, Party

__all__ = [
    "DISPUTES_PER_WINDOW",
    "MAX_EVIDENCE_IMAGES",
    "RESPOND_HOURS",
    "DisputeService",
    "market_disputes_sla",
]

log = get_logger(__name__)

RESPOND_HOURS = 72
DISPUTES_PER_WINDOW = 3
WINDOW_DAYS = 30
MAX_EVIDENCE_IMAGES = 5
MAX_EVIDENCE_BYTES = 5_000_000
_TERMINAL = (CommissionState.VOID, CommissionState.SETTLED, CommissionState.PAID_OUT)
_SUPPORT = "SUPPORT"


def _text(raw: str | None, limit: int, *, field: str, required: bool = True) -> str | None:
    text = " ".join((raw or "").split())[:limit] or None
    if required and (text is None or len(text) < 3):
        raise ValidationError(
            "Say what happened",
            details={"field": field, "reason": "required"},
            message_bn="কী হয়েছে লিখুন",
        )
    return text


class DisputeService:
    def __init__(self, db: AsyncSession, settings: Settings, *, actor: str = "SYSTEM") -> None:
        self._db = db
        self._settings = settings
        self._actor = actor

    def _sponsorships(self) -> Any:
        from app.market.sponsorships import SponsorshipService

        return SponsorshipService(self._db, self._settings, actor=self._actor)

    def _commissions(self) -> Any:
        from app.commissions.service import CommissionService

        return CommissionService(self._db, self._settings, actor=self._actor)

    # -------------------------------------------------------------- reading ---

    async def get(self, dispute_id: uuid.UUID) -> MarketDispute:
        row = await self._db.get(MarketDispute, dispute_id)
        if row is None:
            raise NotFoundError("Dispute not found")
        return row

    async def _locked(self, dispute_id: uuid.UUID) -> MarketDispute:
        row = await self._db.scalar(
            sa.select(MarketDispute).where(MarketDispute.id == dispute_id).with_for_update()
        )
        if row is None:
            raise NotFoundError("Dispute not found")
        return row

    async def events(self, dispute_id: uuid.UUID) -> list[MarketDisputeEvent]:
        return list(
            (
                await self._db.scalars(
                    sa.select(MarketDisputeEvent)
                    .where(MarketDisputeEvent.dispute_id == dispute_id)
                    .order_by(MarketDisputeEvent.created_at)
                )
            ).all()
        )

    @staticmethod
    def side_of(dispute: MarketDispute, tenant_id: uuid.UUID) -> Party:
        if tenant_id == dispute.seller_tenant_id:
            return Party.SELLER
        if tenant_id == dispute.creator_tenant_id:
            return Party.CREATOR
        raise NotFoundError("Dispute not found")

    # -------------------------------------------------------------- opening ---

    async def _target(
        self,
        kind: DisputeKind,
        *,
        commission_id: uuid.UUID | None,
        statement_id: uuid.UUID | None,
        contract_id: uuid.UUID | None,
    ) -> dict[str, Any]:
        """Resolve what the dispute is about and its two parties."""
        from app.market_ledger.models import MarketStatement

        if (
            kind in (DisputeKind.ATTRIBUTION, DisputeKind.COMMISSION_AMOUNT)
            and commission_id is None
        ):
            raise ValidationError(
                "Pick the commission",
                details={"field": "commission_id", "reason": "required"},
                message_bn="কমিশনটি বেছে নিন",
            )
        if kind == DisputeKind.NON_PAYMENT and statement_id is None:
            raise ValidationError(
                "Pick the statement",
                details={"field": "statement_id", "reason": "required"},
                message_bn="স্টেটমেন্টটি বেছে নিন",
            )
        if commission_id is not None:
            commission = await self._db.get(MarketCommission, commission_id)
            if commission is None:
                raise NotFoundError("Commission not found")
            return {
                "seller": commission.seller_tenant_id,
                "creator": commission.creator_tenant_id,
                "commission_id": commission.id,
                "attribution_id": commission.attribution_id,
                "contract_id": commission.contract_id,
                "order_id": commission.order_id,
            }
        if statement_id is not None:
            statement = await self._db.get(MarketStatement, statement_id)
            if statement is None:
                raise NotFoundError("Statement not found")
            return {
                "seller": statement.seller_tenant_id,
                "creator": statement.creator_tenant_id,
                "statement_id": statement.id,
            }
        if contract_id is None:
            raise ValidationError(
                "Pick the deal",
                details={"field": "contract_id", "reason": "required"},
                message_bn="ডিলটি বেছে নিন",
            )
        contract = await self._db.get(MarketContract, contract_id)
        if contract is None:
            raise NotFoundError("Contract not found")
        return {
            "seller": contract.seller_tenant_id,
            "creator": contract.creator_tenant_id,
            "contract_id": contract.id,
        }

    async def _require_allowance(self, tenant_id: uuid.UUID, side: Party) -> None:
        since = utc_now() - timedelta(days=WINDOW_DAYS)
        column = (
            MarketDispute.seller_tenant_id
            if side is Party.SELLER
            else MarketDispute.creator_tenant_id
        )
        count = int(
            await self._db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketDispute)
                .where(
                    column == tenant_id,
                    MarketDispute.opened_by_side == str(side),
                    MarketDispute.support_opened.is_(False),
                    MarketDispute.created_at >= since,
                )
            )
            or 0
        )
        if count >= DISPUTES_PER_WINDOW:
            raise AppError(
                code=ErrorCode.MARKET_DISPUTE_LIMIT,
                details={"limit": DISPUTES_PER_WINDOW, "window_days": WINDOW_DAYS},
            )

    async def open(
        self,
        tenant_id: uuid.UUID | None,
        *,
        kind: str,
        summary: str,
        user_id: uuid.UUID | None = None,
        commission_id: uuid.UUID | None = None,
        statement_id: uuid.UUID | None = None,
        contract_id: uuid.UUID | None = None,
        on_behalf_of: Party | None = None,
    ) -> MarketDispute:
        """Open a dispute as one party (``tenant_id``) or, by support, on behalf of one."""
        try:
            dispute_kind = DisputeKind(str(kind).upper())
        except ValueError:
            raise ValidationError(
                "Pick what the dispute is about",
                details={"field": "kind", "reason": "unknown"},
                message_bn="অভিযোগের ধরন বেছে নিন",
            ) from None
        if dispute_kind in HIRE_DISPUTE_KINDS:
            raise ValidationError(
                "Open it from the hire",
                details={"field": "kind", "reason": "hire_kind"},
                message_bn="হায়ারের পাতা থেকে অভিযোগ করুন",
            )
        text = _text(summary, 1000, field="summary")
        target = await self._target(
            dispute_kind,
            commission_id=commission_id,
            statement_id=statement_id,
            contract_id=contract_id,
        )
        support = on_behalf_of is not None
        side: Party
        if on_behalf_of is not None:
            side = on_behalf_of
        elif tenant_id == target["seller"]:
            side = Party.SELLER
        elif tenant_id == target["creator"]:
            side = Party.CREATOR
        else:
            raise NotFoundError("Not found")
        if dispute_kind == DisputeKind.NON_PAYMENT and side is not Party.CREATOR:
            raise ForbiddenError("Only the creator says a statement was not paid")
        if not support and dispute_kind != DisputeKind.NON_PAYMENT:
            await self._require_allowance(tenant_id or target[side.value.lower()], side)
        open_one = await self._db.scalar(
            sa.select(MarketDispute.id).where(
                MarketDispute.state.in_(OPEN_DISPUTE_STATES),
                MarketDispute.kind == str(dispute_kind),
                sa.or_(
                    sa.and_(
                        MarketDispute.commission_id.is_not(None),
                        MarketDispute.commission_id == target.get("commission_id"),
                    ),
                    sa.and_(
                        MarketDispute.statement_id.is_not(None),
                        MarketDispute.statement_id == target.get("statement_id"),
                    ),
                    sa.and_(
                        MarketDispute.commission_id.is_(None),
                        MarketDispute.statement_id.is_(None),
                        MarketDispute.contract_id == target.get("contract_id"),
                    ),
                ),
            )
        )
        if open_one is not None:
            raise ConflictError(
                "A dispute about this is already open",
                details={"reason": "dispute_open", "dispute_id": str(open_one)},
                message_bn="এ নিয়ে একটি অভিযোগ আগে থেকেই খোলা আছে",
            )
        now = utc_now()
        dispute = MarketDispute(
            seller_tenant_id=target["seller"],
            creator_tenant_id=target["creator"],
            kind=str(dispute_kind),
            state=DisputeState.OPEN,
            opened_by_side=str(side),
            opened_by_user_id=user_id,
            support_opened=support,
            commission_id=target.get("commission_id"),
            statement_id=target.get("statement_id"),
            attribution_id=target.get("attribution_id"),
            contract_id=target.get("contract_id"),
            order_id=target.get("order_id"),
            summary=text or "",
            respond_by=now + timedelta(hours=RESPOND_HOURS),
            adjustment_paisa=0,
            version=1,
        )
        self._db.add(dispute)
        await self._db.flush()
        await self._event(
            dispute, DisputeEventKind.OPENED, _SUPPORT if support else str(side), user_id, text
        )
        await self._freeze(dispute)
        await self._sponsorships().on_dispute_opened(dispute)
        await self._changed(dispute, "OPENED", _SUPPORT if support else str(side))
        return dispute

    async def _linked_commissions(self, dispute: MarketDispute) -> list[MarketCommission]:
        if dispute.commission_id is not None:
            stmt = sa.select(MarketCommission).where(MarketCommission.id == dispute.commission_id)
        elif dispute.contract_id is not None and dispute.statement_id is None:
            stmt = sa.select(MarketCommission).where(
                MarketCommission.contract_id == dispute.contract_id,
                MarketCommission.state.not_in(_TERMINAL),
            )
        else:
            return []
        return list((await self._db.scalars(stmt.with_for_update())).all())

    async def _freeze(self, dispute: MarketDispute) -> None:
        for commission in await self._linked_commissions(dispute):
            if commission.state in _TERMINAL:
                continue
            commission.frozen = True
            commission.frozen_reason = "DISPUTE"
        if dispute.statement_id is not None:
            from app.market_ledger.statements import StatementService

            await StatementService(self._db, self._settings).mark_disputed(dispute.statement_id)
        await self._db.flush()

    async def _unfreeze(self, dispute: MarketDispute) -> None:
        for commission in await self._linked_commissions(dispute):
            if commission.frozen_reason != "DISPUTE":
                continue
            other = await self._db.scalar(
                sa.select(MarketDispute.id).where(
                    MarketDispute.id != dispute.id,
                    MarketDispute.state.in_(OPEN_DISPUTE_STATES),
                    sa.or_(
                        MarketDispute.commission_id == commission.id,
                        sa.and_(
                            MarketDispute.commission_id.is_(None),
                            MarketDispute.statement_id.is_(None),
                            MarketDispute.contract_id == commission.contract_id,
                        ),
                    ),
                )
            )
            if other is None:
                commission.frozen = False
                commission.frozen_reason = None
        await self._db.flush()

    # ---------------------------------------------------------- the parties ---

    async def respond(
        self, dispute_id: uuid.UUID, tenant_id: uuid.UUID, user_id: uuid.UUID | None, body: str
    ) -> MarketDispute:
        dispute = await self._locked(dispute_id)
        side = self.side_of(dispute, tenant_id)
        text = _text(body, 2000, field="body")
        if dispute.state not in OPEN_DISPUTE_STATES:
            raise ConflictError(
                "This dispute is closed",
                details={"reason": "closed"},
                message_bn="এই অভিযোগ বন্ধ হয়ে গেছে",
            )
        responder = str(side) != dispute.opened_by_side
        await self._event(dispute, DisputeEventKind.RESPONSE, str(side), user_id, text)
        if responder and dispute.state == DisputeState.OPEN:
            dispute.state = DisputeState.RESPONDED
            dispute.responded_at = utc_now()
            dispute.version += 1
            await self._db.flush()
            await self._changed(dispute, "RESPONDED", str(side))
        else:
            await self._changed(dispute, "MESSAGE", str(side))
        return dispute

    async def add_evidence(
        self,
        dispute_id: uuid.UUID,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID | None,
        content: bytes,
        note: str | None = None,
    ) -> MarketDisputeEvent:
        from app.market.listings import image_type

        dispute = await self._locked(dispute_id)
        side = self.side_of(dispute, tenant_id)
        if dispute.state not in OPEN_DISPUTE_STATES:
            raise ConflictError(
                "This dispute is closed",
                details={"reason": "closed"},
                message_bn="এই অভিযোগ বন্ধ হয়ে গেছে",
            )
        used = sum(len(e.attachments or []) for e in await self.events(dispute.id))
        if used >= MAX_EVIDENCE_IMAGES:
            raise ValidationError(
                "Up to 5 images per dispute",
                details={"field": "image", "reason": "count"},
                message_bn="একটি অভিযোগে সর্বোচ্চ ৫টি ছবি",
            )
        if len(content) > MAX_EVIDENCE_BYTES:
            raise ValidationError(
                "The image is larger than 5 MB",
                details={"field": "image", "reason": "size"},
                message_bn="ছবিটি ৫ MB-এর বেশি",
            )
        kind = image_type(content)
        if kind is None:
            raise ValidationError(
                "Use a JPEG, PNG or WebP image",
                details={"field": "image", "reason": "type"},
                message_bn="JPEG, PNG বা WebP ছবি দিন",
            )
        if not self._settings.r2_configured:
            raise AppError(
                "Images cannot be stored right now", code=ErrorCode.AUDIO_STORAGE_NOT_CONFIGURED
            )
        from app.common.object_storage import ObjectStorage

        content_type, extension = kind
        key = f"market/disputes/{dispute.id}/{uuid.uuid4().hex}.{extension}"
        await ObjectStorage(self._settings).put(key, content, content_type)
        event = await self._event(
            dispute,
            DisputeEventKind.EVIDENCE,
            str(side),
            user_id,
            _text(note, 2000, field="note", required=False),
            attachments=[key],
        )
        await self._changed(dispute, "EVIDENCE", str(side))
        return event

    async def withdraw(
        self, dispute_id: uuid.UUID, tenant_id: uuid.UUID, user_id: uuid.UUID | None
    ) -> MarketDispute:
        dispute = await self._locked(dispute_id)
        side = self.side_of(dispute, tenant_id)
        if dispute.state == DisputeState.WITHDRAWN:
            return dispute
        if str(side) != dispute.opened_by_side:
            raise ForbiddenError("Only the side that opened a dispute can withdraw it")
        if dispute.state not in OPEN_DISPUTE_STATES:
            raise ConflictError(
                "This dispute is closed",
                details={"reason": "closed"},
                message_bn="এই অভিযোগ বন্ধ হয়ে গেছে",
            )
        dispute.state = DisputeState.WITHDRAWN
        dispute.resolved_at = utc_now()
        dispute.version += 1
        await self._event(dispute, DisputeEventKind.WITHDRAWN, str(side), user_id, None)
        await self._unfreeze(dispute)
        await self._sponsorships().on_dispute_withdrawn(dispute)
        if dispute.statement_id is not None:
            from app.market_ledger.statements import StatementService

            await StatementService(self._db, self._settings).after_dispute(
                dispute.statement_id, paid=None
            )
        await self._changed(dispute, "WITHDRAWN", str(side))
        return dispute

    async def escalate(
        self, dispute_id: uuid.UUID, tenant_id: uuid.UUID | None, *, by: str = "SYSTEM"
    ) -> MarketDispute:
        dispute = await self._locked(dispute_id)
        if tenant_id is not None:
            by = str(self.side_of(dispute, tenant_id))
        if dispute.state == DisputeState.IN_MEDIATION:
            return dispute
        if dispute.state not in (DisputeState.OPEN, DisputeState.RESPONDED):
            raise ConflictError(
                "This dispute is closed",
                details={"reason": "closed"},
                message_bn="এই অভিযোগ বন্ধ হয়ে গেছে",
            )
        dispute.state = DisputeState.IN_MEDIATION
        dispute.escalated_at = utc_now()
        dispute.version += 1
        await self._event(dispute, DisputeEventKind.ESCALATED, by, None, None)
        await self._changed(dispute, "ESCALATED", by)
        return dispute

    async def escalate_due(self, now: datetime | None = None) -> int:
        """Hourly SLA: no answer in 72 h (or no next step 72 h after it) → mediation."""
        now = now or utc_now()
        limit = timedelta(hours=RESPOND_HOURS)
        ids = (
            await self._db.scalars(
                sa.select(MarketDispute.id)
                .where(
                    sa.or_(
                        sa.and_(
                            MarketDispute.state == DisputeState.OPEN, MarketDispute.respond_by < now
                        ),
                        sa.and_(
                            MarketDispute.state == DisputeState.RESPONDED,
                            MarketDispute.responded_at < now - limit,
                        ),
                    )
                )
                .limit(500)
            )
        ).all()
        for dispute_id in ids:
            await self.escalate(dispute_id, None, by="SYSTEM")
        return len(ids)

    # --------------------------------------------------------------- support ---

    async def resolve(
        self,
        dispute_id: uuid.UUID,
        *,
        outcome: str,
        note: str,
        admin_label: str,
        adjustment_direction: str | None = None,
        adjustment_paisa: int = 0,
        reattribute_contract_id: uuid.UUID | None = None,
        void_commission: bool = False,
        end_contract: bool = False,
    ) -> MarketDispute:
        """Mediation's decision, applied as new rows only (§3.11)."""
        try:
            decided = DisputeOutcome(str(outcome).upper())
        except ValueError:
            raise ValidationError(
                "Outcome is UPHELD, REJECTED or PARTIAL", details={"field": "outcome"}
            ) from None
        dispute = await self._locked(dispute_id)
        if dispute.state in (DisputeState.RESOLVED, DisputeState.WITHDRAWN):
            if dispute.outcome == decided:
                return dispute
            raise ConflictError("This dispute is closed", details={"reason": "closed"})
        if dispute.hire_id is not None:
            # A hire's money is decided by the hire's resolution (WP-H3.5).
            raise ValidationError(
                "Resolve it from the hire", details={"field": "dispute_id", "reason": "hire"}
            )
        text = _text(note, 1000, field="note")
        kind = DisputeKind(dispute.kind)
        upheld = decided in (DisputeOutcome.UPHELD, DisputeOutcome.PARTIAL)
        direction: AdjustmentDirection | None = None
        if adjustment_paisa:
            if adjustment_paisa < 0:
                raise ValidationError(
                    "The adjustment is a positive amount", details={"field": "adjustment_paisa"}
                )
            try:
                direction = AdjustmentDirection(str(adjustment_direction or "").upper())
            except ValueError:
                raise ValidationError(
                    "Say who the adjustment favours", details={"field": "adjustment_direction"}
                ) from None
            if dispute.commission_id is None and not await self._sponsorships().has_disputed(
                dispute.id
            ):
                raise ValidationError(
                    "An adjustment needs a commission", details={"field": "adjustment_paisa"}
                )
        dispute.state = DisputeState.RESOLVED
        dispute.outcome = str(decided)
        dispute.resolved_at = utc_now()
        dispute.resolved_by = admin_label[:120]
        dispute.resolution_note = text
        dispute.adjustment_direction = str(direction) if direction else None
        dispute.adjustment_paisa = adjustment_paisa if direction else 0
        dispute.reattribute_contract_id = reattribute_contract_id
        dispute.version += 1
        await self._db.flush()
        await self._unfreeze(dispute)
        mover = self._commissions()
        reason = f"DISPUTE_{decided}"
        if upheld and kind == DisputeKind.ATTRIBUTION and dispute.attribution_id is not None:
            from app.attribution.service import AttributionService

            await AttributionService(self._db, self._settings).revoke(
                dispute.attribution_id,
                reason="DISPUTE_UPHELD",
                actor="DISPUTE",
                reattribute_to=reattribute_contract_id,
            )
        elif upheld and void_commission:
            for commission in await self._linked_commissions(dispute):
                await mover.void_by_support(commission.id, "DISPUTE_UPHELD")
        if direction is not None and dispute.commission_id is not None:
            adjusted = await self._db.get(MarketCommission, dispute.commission_id)
            if adjusted is not None:
                await mover.adjust(
                    adjusted,
                    direction=direction,
                    amount_paisa=adjustment_paisa,
                    reason=reason,
                    dispute_id=dispute.id,
                )
        if dispute.statement_id is not None:
            from app.market_ledger.statements import StatementService

            # Only a rejected "I was not paid" says that the money arrived.
            paid = False if upheld else (True if kind == DisputeKind.NON_PAYMENT else None)
            await StatementService(self._db, self._settings, actor=_SUPPORT).after_dispute(
                dispute.statement_id, paid=paid
            )
        # WP-M6.4: the sponsored fee a deal dispute held.
        await self._sponsorships().after_dispute(
            dispute,
            outcome=str(decided),
            adjustment_direction=str(direction) if direction else None,
            adjustment_paisa=adjustment_paisa if direction else 0,
        )
        if upheld and end_contract and dispute.contract_id is not None:
            from app.market.contracts import ContractService

            await ContractService(self._db, self._settings).end(
                dispute.contract_id, side=Party.SYSTEM, reason="DISPUTE_UPHELD"
            )
        # §3.6: every dispute outcome is a transition on what it was about.
        for commission in await self._commissions_about(dispute):
            state = CommissionState(commission.state)
            await mover.move(commission, state, state, reason, key=f"dispute:{dispute.id}")
        await self._event(dispute, DisputeEventKind.RESOLVED, _SUPPORT, None, text)
        await self._changed(dispute, "RESOLVED", _SUPPORT)
        return dispute

    async def _commissions_about(self, dispute: MarketDispute) -> list[MarketCommission]:
        if dispute.commission_id is not None:
            row = await self._db.get(MarketCommission, dispute.commission_id)
            return [row] if row is not None else []
        return []

    # --------------------------------------------------------------- helpers ---

    async def _event(
        self,
        dispute: MarketDispute,
        kind: DisputeEventKind,
        side: str,
        user_id: uuid.UUID | None,
        body: str | None,
        *,
        attachments: list[str] | None = None,
    ) -> MarketDisputeEvent:
        row = MarketDisputeEvent(
            seller_tenant_id=dispute.seller_tenant_id,
            creator_tenant_id=dispute.creator_tenant_id,
            dispute_id=dispute.id,
            kind=str(kind),
            actor_side=side[:8],
            actor_user_id=user_id,
            body=body,
            attachments=attachments or [],
        )
        self._db.add(row)
        await self._db.flush()
        return row

    async def _changed(self, dispute: MarketDispute, event: str, actor: str) -> None:
        await enqueue(
            self._db,
            OutboxTopic.MARKET_DISPUTE_CHANGED,
            {"dispute_id": str(dispute.id), "event": event, "actor": actor},
            tenant_id=dispute.seller_tenant_id,
        )


async def market_disputes_sla(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Hourly: disputes past their response window go to mediation."""
    from app.core.config import get_settings
    from app.db.session import system_session

    async with system_session("market: dispute SLA") as db:
        escalated = await DisputeService(db, get_settings()).escalate_due()
    log.info("market disputes escalated", extra={"escalated": escalated})
    return {"escalated": escalated}
