"""Settling hires (V6 WP-H3.4, spec §2.3, §2.6, §2.7, §2.10.7, H4, H5, Appendix A.1).

The amounts come only from the pure :func:`app.hires.settlement.settle` and
:func:`~app.hires.settlement.recheck` (invariant 5), on stored API snapshots
(invariant 4), ``/go`` clicks without bots and the deliverable's ``removed_at`` and
``integrity_hold``. This module moves the money they decide:

* **ESCROW** (the seller's reserve, V5 market ledger): on the settle day
  ``HIRE_RELEASE`` pays the creator ``payable_now`` (less the creator fee and TDS) into
  ``CREATOR_AVAILABLE`` (withdrawn through the V5 rail), the seller fee and the creator
  fee to ``PLATFORM_FEES`` and the unused cap with its fee back to the wallet; the
  holdback stays reserved. At the recheck ``HIRE_HOLDBACK`` releases, reduces or
  refunds it (and gives back the seller fee on a refunded part). A draft rejected
  after the last revision pays the kill fee (``HIRE_KILL_FEE``) and refunds the rest.
* **DIRECT-Unprotected**: nothing is held, so nothing is held back: the seller owes
  the gross less the confirmed advance as a FINAL milestone (or the creator returns
  the difference); the seller fee goes on the monthly V5 fee invoice.
* **Commission only**: nothing to move here; the hire's V5 contract pays.

Every entry is balanced and has a business key per hire, so a second run posts nothing.

A hire whose money may not move by itself (:meth:`HireMoney.held_for`) waits, and never in
silence: its timeline says so once per step, both sides are told, and staff get an alert.
Support then decides through a dispute (:mod:`app.hires.disputes`).
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import MarketCommission
from app.common.outbox import OutboxTopic, enqueue
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ErrorCode, NotFoundError
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.fees.quote import DealType
from app.hires import tracking
from app.hires.formats import CPM_MODELS, get_formats
from app.hires.models import (
    DeliverableState,
    Hire,
    HireDeliverable,
    HireEvent,
    HireMilestone,
    HireSettlement,
    HireState,
    MilestoneKind,
    MilestoneState,
    Protection,
)
from app.hires.service import HireService
from app.hires.settlement import (
    AWAITING_READING,
    Clicks,
    Recheck,
    SettleContext,
    Settlement,
    Snapshot,
    fee_paisa,
    recheck,
    recheck_due,
    seller_fee,
    settle,
    settle_due,
    share_paisa,
)
from app.hires.terms import (
    FlatPlusCpmTerms,
    FlatTerms,
    HybridTerms,
    parse_terms,
    pricing_models,
)
from app.market.deal_models import MarketLinkClick, Party
from app.market.masking import mask_contacts
from app.market_ledger.book import Line, release_lines, unreserve_lines
from app.market_ledger.models import AccountKind, Direction, EntryKind
from app.market_ledger.service import LedgerService
from app.metrics.models import FlagCode, FlagState, MetricFlag, MetricSnapshot
from app.promotions.engine import Promotions
from app.social.port import get_manifest

__all__ = ["HireMoney", "hire_fee", "kill_fee_base", "settlement_view"]

log = get_logger(__name__)

S = HireState
D = DeliverableState
A = AccountKind
_REF = "hire"
_BATCH = 200


def kill_fee_base(terms_raw: dict[str, Any]) -> int:
    """The FLAT part a kill fee is a share of (§2.6); 0 for CPM, CPC and CPA."""
    terms = parse_terms(terms_raw)
    base = terms.base if isinstance(terms, HybridTerms) else terms
    if isinstance(base, FlatTerms):
        return base.price_paisa
    if isinstance(base, FlatPlusCpmTerms):
        return base.base_paisa
    return 0


def hire_fee(hire: Hire, amount_paisa: int) -> tuple[int, int]:
    """``(the seller's fee, the promotion's discount)`` on ``amount_paisa`` of price."""
    return seller_fee(amount_paisa, hire.seller_fee_bps, hire.promo_to_bps, hire.fee_discount_paisa)


def _state_error(state: str, **details: Any) -> ConflictError:
    return ConflictError(code=ErrorCode.HIRE_INVALID_STATE, details={"state": state, **details})


def settlement_view(row: HireSettlement | None, *, seller: bool) -> dict[str, Any] | None:
    """Each side sees its own fee; the creator sees what reaches them."""
    if row is None:
        return None
    explain = [s for s in (row.quote or {}).get("explain", []) if s.get("step") != "fees"]
    common: dict[str, Any] = {
        "kind": row.kind,
        "settled_at": row.settled_at,
        "gross_paisa": row.gross_paisa,
        "holdback_paisa": row.holdback_paisa,
        "kill_fee_paisa": row.kill_fee_paisa,
        "cpa_paisa": row.cpa_paisa,
        "views_settle": row.views_settle,
        "clicks_verified": row.clicks_verified,
        "recheck_due_at": row.recheck_due_at,
        "recheck_state": row.recheck_state,
        "released_holdback_paisa": row.released_holdback_paisa,
        "explain": explain,
    }
    if seller:
        return common | {
            "fee_paisa": row.fee_seller_paisa,
            "fee_discount_paisa": row.fee_discount_paisa,
            "refund_paisa": row.refund_seller_paisa + row.fee_seller_refund_paisa,
            "holdback_refund_paisa": row.holdback_refund_paisa,
            "fee_invoiced_paisa": row.direct_fee_paisa,
        }
    return common | {
        "fee_paisa": row.fee_creator_paisa,
        "tds_paisa": row.tds_paisa,
        "net_now_paisa": row.payable_now_paisa - row.fee_creator_paisa - row.tds_paisa,
    }


class HireMoney:
    def __init__(self, db: AsyncSession, settings: Settings, hires: HireService | None = None):
        self.db = db
        self.settings = settings
        self.hires = hires or HireService(db, settings)
        self.ledger = LedgerService(db)

    @property
    def platform(self) -> uuid.UUID:
        return self.settings.market_platform_tenant_id

    def _tds(self, amount: int) -> int:
        return share_paisa(amount, self.settings.market_creator_tds_bps)

    # ---------------------------------------------------------------- inputs ---

    async def _snapshots(self, row: HireDeliverable) -> list[Snapshot]:
        rows = await self.db.scalars(
            sa.select(MetricSnapshot)
            .where(
                MetricSnapshot.deliverable_id == row.id,
                MetricSnapshot.available.is_(True),
                MetricSnapshot.views.is_not(None),
            )
            .order_by(MetricSnapshot.read_at)
        )
        return [Snapshot(r.read_at, int(r.views or 0), r.source_level) for r in rows.all()]

    async def _clicks(self, hire: Hire, until: datetime) -> Clicks:
        if hire.link_id is None:
            return Clicks()
        with allow_cross_tenant("hire settlement: clicks on the hire's own link"):
            total, bots = (
                await self.db.execute(
                    sa.select(
                        sa.func.count(),
                        sa.func.coalesce(
                            sa.func.sum(sa.case((MarketLinkClick.is_bot.is_(True), 1), else_=0)),
                            0,
                        ),
                    ).where(
                        MarketLinkClick.link_id == hire.link_id,
                        MarketLinkClick.clicked_at <= until,
                    )
                )
            ).one()
        return Clicks(total=int(total or 0), bots=int(bots or 0))

    async def _orders(self, hire: Hire, since: datetime | None, until: datetime) -> list[int]:
        """The CPA part's V5 commissions in the window (reported; V5 pays them)."""
        if hire.v5_contract_id is None:
            return []
        with allow_cross_tenant("hire settlement: the CPA part's commissions"):
            rows = await self.db.execute(
                sa.select(MarketCommission.commission_paisa, MarketCommission.bonus_paisa).where(
                    MarketCommission.contract_id == hire.v5_contract_id,
                    MarketCommission.created_at >= (since or hire.created_at),
                    MarketCommission.created_at <= until,
                )
            )
        return [int(c or 0) + int(b or 0) for c, b in rows.tuples().all()]

    def _context(self, hire: Hire, row: HireDeliverable | None, *, ugc: bool) -> SettleContext:
        direct = hire.protection != Protection.ESCROW
        return SettleContext(
            published_at=row.published_at if row else None,
            seller_fee_bps=hire.seller_fee_bps,
            promo_to_bps=hire.promo_to_bps,
            promo_cap_paisa=hire.fee_discount_paisa,
            # DIRECT: ecomsbd holds nothing, so there is nothing to hold back or to
            # take a creator fee from.
            creator_fee_bps=0 if direct else hire.creator_fee_bps,
            holdback_bps=0 if direct else self.settings.hire_cpm_holdback_bps,
            integrity_hold=bool(row and row.integrity_hold) and not direct,
            removed_at=row.removed_at if row else None,
            ugc=ugc,
            recheck_days=self.settings.hire_recheck_days,
            recheck_drop_bps=self.settings.hire_recheck_drop_bps,
        )

    @staticmethod
    def held_for(hire: Hire, row: HireDeliverable | None) -> str | None:
        """Why no money of this hire may move by itself, or ``None``.

        * ``SANDBOX``: the post was read through TikTok's Sandbox app. That is a test.
        * ``TIKTOK_APP_APPROVAL_REQUIRED``: a price per TikTok view, while TikTok has not
          approved paying on its numbers (``verified_views`` in the manifest)."""
        if row is not None and (row.content_ref or {}).get("sandbox"):
            return "SANDBOX"
        if hire.platform == "tiktok":
            manifest = get_manifest("tiktok")
            by_views = CPM_MODELS & set(pricing_models(parse_terms(hire.terms)))
            if by_views and not manifest.verified_views:
                return manifest.blocked_code
        return None

    async def _wait_for_support(self, hire: Hire, reason: str, step: str) -> None:
        """Say once per ``step`` (SETTLE, RECHECK) that this hire's money waits, and why."""
        said = await self.db.scalars(
            sa.select(HireEvent.data).where(
                HireEvent.hire_id == hire.id, HireEvent.event == "MONEY_HELD"
            )
        )
        if any((data or {}).get("step") == step for data in said.all()):
            return
        log.warning(
            "hire money held", extra={"hire_id": str(hire.id), "reason": reason, "step": step}
        )
        await self.hires._note(hire, "MONEY_HELD", Party.SYSTEM, reason=reason, step=step)
        if reason != "SANDBOX":  # a test hire needs nobody
            await enqueue(
                self.db,
                OutboxTopic.STAFF_ALERT,
                {"kind": "HIRE_HELD", "id": str(hire.id)},
                tenant_id=hire.seller_tenant_id,
                dedupe_key=f"staff.alert:hire-held:{hire.id}:{step}",
            )

    # ------------------------------------------------------------------ settle ---

    async def settle_hire(
        self, hire: Hire, row: HireDeliverable, now: datetime | None = None
    ) -> HireSettlement | None:
        """The settle day (or the UGC hand-over). ``None`` while no API reading exists, or
        while the hire may not settle by itself (:meth:`held_for`)."""
        now = now or utc_now()
        existing = await self.db.scalar(
            sa.select(HireSettlement).where(HireSettlement.hire_id == hire.id)
        )
        if existing is not None:
            return existing
        held = self.held_for(hire, row)
        if held is not None:
            await self._wait_for_support(hire, held, "SETTLE")
            return None
        terms = parse_terms(hire.terms)
        ugc = not get_formats().require(hire.format).publishes
        context = self._context(hire, row, ugc=ugc)
        due = now if ugc or row.published_at is None else settle_due(terms, row.published_at)
        result = settle(
            terms,
            await self._snapshots(row),
            await self._clicks(hire, due),
            await self._orders(hire, row.published_at, due),
            context=context,
        )
        if result.state == AWAITING_READING:
            return None
        tds = self._tds(result.payable_now_paisa) if hire.protection == Protection.ESCROW else 0
        record = HireSettlement(
            seller_tenant_id=hire.seller_tenant_id,
            creator_tenant_id=hire.creator_tenant_id,
            hire_id=hire.id,
            kind="SETTLED",
            protection=hire.protection,
            settled_at=now,
            quote=result.as_dict(),
            gross_paisa=result.gross_paisa,
            fee_seller_paisa=result.fee_seller_paisa,
            fee_discount_paisa=hire_fee(hire, result.gross_paisa)[1],
            fee_creator_paisa=result.fee_creator_paisa,
            tds_paisa=tds,
            holdback_paisa=result.holdback_paisa,
            payable_now_paisa=result.payable_now_paisa,
            refund_seller_paisa=result.refund_seller_paisa,
            fee_seller_refund_paisa=result.fee_seller_refund_paisa,
            cpa_paisa=result.cpa_paisa,
            kill_fee_paisa=0,
            direct_fee_paisa=0,
            views_settle=result.views_settle,
            clicks_verified=result.clicks_verified,
            recheck_due_at=(
                None
                if ugc or row.published_at is None
                else recheck_due(
                    terms, row.published_at, recheck_days=self.settings.hire_recheck_days
                )
            ),
            recheck_state="NOTHING_HELD" if ugc else None,
            released_holdback_paisa=0,
            holdback_refund_paisa=0,
        )
        self.db.add(record)
        await self._pay(hire, record, result, "hire-release", EntryKind.HIRE_RELEASE)
        await self.promotion_settled(hire, result.gross_paisa)
        await self.hires.move(
            hire,
            S.SETTLED,
            "SETTLED",
            Party.SYSTEM,
            gross=result.gross_paisa,
            holdback=result.holdback_paisa,
        )
        return record

    async def promotion_settled(self, hire: Hire, paid_paisa: int) -> None:
        """What the creator's price came to: the hire's promotion costs that much."""
        if hire.promotion_id is not None:
            await Promotions(self.db, self.settings).settle(
                DealType.HIRE, hire.id, paid_paisa, bps=hire.seller_fee_bps
            )

    async def _pay(
        self,
        hire: Hire,
        record: HireSettlement,
        result: Settlement | None,
        key: str,
        kind: EntryKind,
    ) -> None:
        """Move what was decided: ESCROW through the ledger, DIRECT as milestones."""
        if hire.protection == Protection.COMMISSION_ONLY:
            return
        paid = record.payable_now_paisa
        if hire.protection == Protection.DIRECT_UNPROTECTED:
            record.direct_fee_paisa = record.fee_seller_paisa
            await self._direct_final(hire, record.kill_fee_paisa or record.gross_paisa)
            return
        held = record.holdback_paisa
        released_part = hire.reserved_paisa - held
        if released_part <= 0:
            return
        seller, creator = hire.seller_tenant_id, hire.creator_tenant_id
        if paid <= 0:
            await self.ledger.post(
                EntryKind.HIRE_REFUND,
                f"hire-refund:{hire.id}:{key}",
                unreserve_lines(seller, released_part),
                ref_type=_REF,
                ref_id=hire.id,
            )
        else:
            await self.ledger.lock(seller, A.SELLER_WALLET)
            await self.ledger.lock(creator, A.CREATOR_RECEIVABLE)
            receivable = await self.ledger.balance(creator, A.CREATOR_RECEIVABLE)
            await self.ledger.post(
                kind,
                f"{key}:{hire.id}",
                release_lines(
                    seller,
                    creator,
                    self.platform,
                    reserved=released_part,
                    net=paid - record.fee_creator_paisa - record.tds_paisa,
                    tds=record.tds_paisa,
                    fee=record.fee_seller_paisa + record.fee_creator_paisa,
                    receivable=receivable,
                ),
                ref_type=_REF,
                ref_id=hire.id,
            )
        cost = paid + record.fee_seller_paisa if paid > 0 else 0
        hire.refunded_paisa += released_part - cost
        hire.reserved_paisa = held

    async def _direct_final(self, hire: Hire, owed: int) -> None:
        """DIRECT: the seller pays what is owed less the advance, or the creator returns
        the difference (both confirmed by the other side, §2.7)."""
        advance = sum(
            m.amount_paisa
            for m in await self.hires.milestones(hire.id)
            if m.kind == MilestoneKind.ADVANCE and m.state == MilestoneState.CONFIRMED
        )
        due = utc_now() + timedelta(days=self.settings.market_statement_due_days)
        if owed > advance:
            self.hires._add_milestone(hire, MilestoneKind.FINAL, owed - advance, due)
        elif advance > owed:
            self.hires._add_milestone(hire, MilestoneKind.RETURN, advance - owed, due)
        await self.db.flush()

    # ----------------------------------------------------------------- recheck ---

    async def recheck_hire(
        self, hire: Hire, record: HireSettlement, row: HireDeliverable | None, now: datetime
    ) -> str | None:
        """The +30-day recheck (H4). ``None`` while waiting (no reading, under review)."""
        if record.recheck_state is not None:
            return record.recheck_state
        held = self.held_for(hire, row)
        if held is not None:
            await self._wait_for_support(hire, held, "RECHECK")
            return None
        if row is not None and row.integrity_hold:
            return None  # support decides the spike first
        if row is not None and row.missing_since is not None and row.removed_at is None:
            return None  # the post may come back: decide after its fix window
        terms = parse_terms(hire.terms)
        if record.holdback_paisa <= 0:
            outcome = Recheck(state="NOTHING_HELD")
        else:
            settled = Settlement(
                state="SETTLED",
                gross_paisa=record.gross_paisa,
                fee_seller_paisa=record.fee_seller_paisa,
                holdback_paisa=record.holdback_paisa,
                views_settle=record.views_settle,
            )
            context = self._context(hire, row, ugc=False)
            if record.recheck_due_at is not None and context.removed_at is not None:
                # Readings stop between the settle day and the recheck: a post found
                # gone at the recheck reading was removed before it could be read.
                context = replace(
                    context,
                    removed_at=min(
                        context.removed_at, record.recheck_due_at - timedelta(microseconds=1)
                    ),
                )
            outcome = recheck(
                terms,
                settled,
                await self._snapshots(row) if row else [],
                context=context,
            )
        if outcome.state == AWAITING_READING:
            return None
        record.recheck = outcome.as_dict()
        record.rechecked_at = now
        record.recheck_state = outcome.state
        if outcome.state == "HELD_FOR_DISPUTE":
            await self.hires.move(
                hire, S.DISPUTED, "HOLDBACK_HELD", Party.SYSTEM, reason="REMOVED_EARLY"
            )
            return outcome.state
        if outcome.state != "NOTHING_HELD":
            await self._holdback(hire, record, outcome)
            if outcome.state == "REDUCED" and row is not None:
                await self._recheck_flag(hire, row, record, outcome, now)
            await self.hires._note(hire, f"HOLDBACK_{outcome.state}", Party.SYSTEM)
        await self._close_contract(hire)
        await self.db.flush()
        return outcome.state

    async def _holdback(self, hire: Hire, record: HireSettlement, outcome: Recheck) -> None:
        held = record.holdback_paisa
        released = outcome.released_paisa
        refund = held - released
        fee_back = outcome.fee_seller_refund_paisa
        fee_creator = outcome.fee_creator_paisa
        tds = self._tds(released)
        record.released_holdback_paisa = released
        record.holdback_refund_paisa = refund + fee_back
        if refund:
            paid = record.gross_paisa - refund
            record.fee_discount_paisa = hire_fee(hire, paid)[1]
            await self.promotion_settled(hire, paid)
        if hire.protection != Protection.ESCROW or hire.reserved_paisa < held:
            return
        seller, creator = hire.seller_tenant_id, hire.creator_tenant_id
        receivable = 0
        if released > 0:
            await self.ledger.lock(creator, A.CREATOR_RECEIVABLE)
            receivable = await self.ledger.balance(creator, A.CREATOR_RECEIVABLE)
        net = released - fee_creator - tds
        paid_down = min(net, receivable)
        platform_fees = fee_creator - fee_back
        lines = [
            Line(seller, A.SELLER_RESERVE, Direction.DEBIT, held),
            Line(seller, A.SELLER_WALLET, Direction.CREDIT, refund + fee_back),
            Line(creator, A.CREATOR_RECEIVABLE, Direction.CREDIT, paid_down),
            Line(creator, A.CREATOR_AVAILABLE, Direction.CREDIT, net - paid_down),
            Line(self.platform, A.TDS_PAYABLE, Direction.CREDIT, tds),
            Line(
                self.platform,
                A.PLATFORM_FEES,
                Direction.CREDIT if platform_fees >= 0 else Direction.DEBIT,
                abs(platform_fees),
            ),
        ]
        await self.ledger.post(
            EntryKind.HIRE_HOLDBACK,
            f"hire-holdback:{hire.id}",
            lines,
            ref_type=_REF,
            ref_id=hire.id,
        )
        hire.reserved_paisa = 0
        hire.refunded_paisa += refund + fee_back

    async def _recheck_flag(
        self,
        hire: Hire,
        row: HireDeliverable,
        record: HireSettlement,
        outcome: Recheck,
        now: datetime,
    ) -> None:
        """RECHECK_DROP is decided by the formula itself: recorded as upheld."""
        self.db.add(
            MetricFlag(
                seller_tenant_id=hire.seller_tenant_id,
                creator_tenant_id=hire.creator_tenant_id,
                hire_id=hire.id,
                deliverable_id=row.id,
                code=FlagCode.RECHECK_DROP,
                state=FlagState.UPHELD,
                details={
                    "v_settle": record.views_settle,
                    "v_recheck": outcome.views_recheck,
                    "released_paisa": outcome.released_paisa,
                },
                raised_at=now,
                decided_at=now,
                decided_by="RULE",
            )
        )

    async def _close_contract(self, hire: Hire) -> None:
        """The CPA part's own V5 contract ends with the recheck (§2.10.2 link stays)."""
        if hire.contract_owned and hire.v5_contract_id is not None:
            try:
                await self.hires.contracts.end(
                    hire.v5_contract_id, side=Party.SELLER, reason="HIRE_ENDED"
                )
            except ConflictError:
                log.info("hire contract already ended", extra={"hire_id": str(hire.id)})

    # ---------------------------------------------------------------- kill fee ---

    async def reject(
        self, hire: Hire, deliverable_id: uuid.UUID, reason: str | None
    ) -> HireSettlement:
        """§2.6: the seller rejects a draft after the last revision round: the creator
        gets the kill fee (``HIRE_KILL_FEE_BPS`` of the FLAT part), the rest goes back."""
        row = await self.db.scalar(
            sa.select(HireDeliverable)
            .where(HireDeliverable.hire_id == hire.id, HireDeliverable.id == deliverable_id)
            .with_for_update()
        )
        if row is None:
            raise NotFoundError()
        if hire.state != S.DRAFT_SUBMITTED or row.state != D.IN_REVIEW:
            raise _state_error(hire.state)
        if row.revision_count < hire.revisions_allowed:
            raise ConflictError(
                "Ask for changes first: revision rounds are left",
                details={"reason": "revisions_left"},
                message_bn="আগে বদল চান: আরও রিভিশন বাকি আছে",
            )
        now = utc_now()
        kill = share_paisa(kill_fee_base(hire.terms), self.settings.hire_kill_fee_bps)
        escrow = hire.protection == Protection.ESCROW
        fee_seller, discount = hire_fee(hire, kill)
        fee_creator = fee_paisa(kill, hire.creator_fee_bps) if escrow else 0
        record = HireSettlement(
            seller_tenant_id=hire.seller_tenant_id,
            creator_tenant_id=hire.creator_tenant_id,
            hire_id=hire.id,
            kind="KILL_FEE",
            protection=hire.protection,
            settled_at=now,
            quote={
                "state": "KILL_FEE",
                "explain": [
                    {
                        "step": "kill_fee",
                        "flat_part_paisa": kill_fee_base(hire.terms),
                        "bps": self.settings.hire_kill_fee_bps,
                        "amount_paisa": kill,
                    }
                ],
            },
            gross_paisa=kill,
            fee_seller_paisa=fee_seller,
            fee_discount_paisa=discount,
            fee_creator_paisa=fee_creator,
            tds_paisa=self._tds(kill) if escrow else 0,
            holdback_paisa=0,
            payable_now_paisa=kill,
            refund_seller_paisa=0,
            fee_seller_refund_paisa=0,
            cpa_paisa=0,
            kill_fee_paisa=kill,
            direct_fee_paisa=0,
            recheck_state="NOTHING_HELD",
            released_holdback_paisa=0,
            holdback_refund_paisa=0,
        )
        self.db.add(record)
        await self._pay(hire, record, None, "hire-kill", EntryKind.HIRE_KILL_FEE)
        await self.promotion_settled(hire, kill)
        record.refund_seller_paisa = max(0, hire.funding_paisa - kill)
        record.fee_seller_refund_paisa = max(0, hire.seller_fee_paisa - fee_seller)
        row.state = D.REJECTED
        row.review_due_at = None
        await tracking.disable(self.db, hire)
        await self._close_contract(hire)
        hire.ended_at = now
        hire.ended_by = str(Party.SELLER)
        hire.end_reason = mask_contacts(reason).text[:300] if reason else None
        await self.hires.move(hire, S.CANCELLED, "KILL_FEE", Party.SELLER, kill_fee=kill)
        await self.hires._sync_campaign(hire)
        return record

    # --------------------------------------------------------------------- due ---

    async def run_due(self, now: datetime | None = None) -> dict[str, int]:
        """``hires_settle`` (system session, every 30 minutes): settle days, UGC hand-overs,
        rechecks. Bounded; posting is idempotent per hire."""
        now = now or utc_now()
        counts = {"settled": 0, "waiting": 0, "rechecked": 0}
        rows = await self.db.execute(
            sa.select(HireDeliverable, Hire)
            .join(Hire, Hire.id == HireDeliverable.hire_id)
            .where(
                sa.or_(
                    sa.and_(Hire.state == S.MEASURING, HireDeliverable.state == D.LIVE),
                    sa.and_(
                        Hire.state == S.DRAFT_APPROVED,
                        HireDeliverable.state == D.FILES_DELIVERED,
                    ),
                ),
                ~sa.exists().where(HireSettlement.hire_id == Hire.id),
            )
            .order_by(HireDeliverable.published_at)
            .limit(_BATCH)
            .with_for_update(skip_locked=True)
        )
        for row, hire in rows.tuples().all():
            if row.state == D.LIVE:
                if row.published_at is None:
                    continue
                if settle_due(parse_terms(hire.terms), row.published_at) > now:
                    continue
                if row.seller_confirm_due_at is not None and row.seller_confirmed_at is None:
                    counts["waiting"] += 1  # the seller (or the 72 h) confirms first
                    continue
            if await self.settle_hire(hire, row, now) is None:
                counts["waiting"] += 1
            else:
                counts["settled"] += 1
        due = await self.db.execute(
            sa.select(HireSettlement, Hire)
            .join(Hire, Hire.id == HireSettlement.hire_id)
            .where(
                HireSettlement.recheck_state.is_(None),
                HireSettlement.recheck_due_at <= now,
                Hire.state == S.SETTLED,
            )
            .order_by(HireSettlement.recheck_due_at)
            .limit(_BATCH)
            .with_for_update(skip_locked=True)
        )
        for record, hire in due.tuples().all():
            work = await self.db.scalar(
                sa.select(HireDeliverable).where(HireDeliverable.hire_id == hire.id)
            )
            if await self.recheck_hire(hire, record, work, now) is not None:
                counts["rechecked"] += 1
        await self.db.flush()
        return counts


async def hire_settlement(db: AsyncSession, hire_id: uuid.UUID) -> HireSettlement | None:
    return await db.scalar(sa.select(HireSettlement).where(HireSettlement.hire_id == hire_id))


async def milestones_owed(db: AsyncSession, hire_id: uuid.UUID) -> list[HireMilestone]:
    rows = await db.scalars(sa.select(HireMilestone).where(HireMilestone.hire_id == hire_id))
    return [*rows.all()]
