"""DIRECT settlement: weekly statements (V5 spec §3.9, WP-M4.2).

Every Friday 10:00 BDT the RELEASABLE DIRECT commissions of each (seller,
creator) pair roll into one statement for the week that just ended:

* gross = Σ net to the creator; open dispute credits are added; open clawbacks
  and dispute debits are taken off, oldest first, never below zero (what does
  not fit stays open for the next statement, §3.6 "deducted from the creator's
  next money");
* the commissions become STATEMENTED; the ledger gets a ``STATEMENT`` entry on
  the memo accounts (``SELLER_PAYABLE`` / ``CREATOR_DUE``);
* nothing left to pay → SETTLED at once (``NOTHING_DUE``).

The seller pays outside ecomsbd and taps **Mark paid** (TrxID optional); the
creator taps **Received** (or **Not received** → a NON_PAYMENT dispute, which
works with ``market_disputes_enabled`` off too). A PAID_MARKED statement
auto-confirms after 7 days unless disputed, and only with a TrxID or a screenshot
(:func:`has_proof`) and while that flag has been on for those 7 days: installed
phone apps hide **Not received** when it is off. The creator is reminded two days
before. The others wait for the creator or for support (:func:`held_clause`). Unpaid after
``MARKET_STATEMENT_DUE_DAYS`` → OVERDUE: the seller's listings take no new
contracts (:func:`seller_overdue`, installed into ``contracts.set_overdue_check``)
and both parties hear about it. An unpaid fee invoice past its due date counts
the same (:mod:`app.market_ledger.fees`).
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import (
    AdjustmentDirection,
    CommissionState,
    MarketCommission,
    MarketCommissionAdjustment,
)
from app.common.feature_flags import FeatureFlag, FlagKey
from app.core.clock import ensure_utc, utc_now
from app.core.config import Settings
from app.core.errors import (
    AppError,
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.disputes.models import OPEN_DISPUTE_STATES, MarketDispute
from app.market_ledger.book import statement_lines, statement_settled_lines
from app.market_ledger.models import (
    EntryKind,
    FeeInvoiceState,
    MarketFeeInvoice,
    MarketStatement,
    SettlementMode,
    StatementState,
)
from app.market_ledger.modes import adjustment_parts, money_event
from app.market_ledger.service import LedgerService

__all__ = [
    "AUTO_CONFIRM_DAYS",
    "STATEMENT_WEEKDAY",
    "StatementService",
    "confirms_at",
    "has_proof",
    "held_clause",
    "market_statements_daily",
    "market_statements_weekly",
    "next_period_end",
    "overdue_clause",
    "paid_ref",
    "period_end_for",
    "reports_open_since",
    "seller_overdue",
]

log = get_logger(__name__)

WEEK = timedelta(days=7)
AUTO_CONFIRM_DAYS = 7
#: A creator who has not answered by now is asked once more.
REMIND_AFTER_DAYS = 5
#: Friday (Monday is 0): the day the weekly lists close.
STATEMENT_WEEKDAY = 4
MAX_PROOF_BYTES = 5_000_000
_BDT = timedelta(hours=6)
_TRX = re.compile(r"[^A-Za-z0-9\-]")
#: How a seller paid. The web sends it before the reference: "bKash 8N7A2X".
_PAID_BY = {name.lower(): name for name in ("bKash", "Nagad", "Rocket", "Bank", "Cash")}
#: Pairs handled per weekly run (each in its own transaction).
PAIRS_PER_RUN = 5000


def period_end_for(now: datetime) -> datetime:
    """The latest Friday 10:00 BDT at or before ``now`` (UTC)."""
    local = now + _BDT
    friday = (local - timedelta(days=(local.weekday() - STATEMENT_WEEKDAY) % 7)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    if friday > local:
        friday -= WEEK
    return friday - _BDT


def next_period_end(now: datetime) -> datetime:
    """When the next weekly lists close (UTC)."""
    return period_end_for(now) + WEEK


def paid_ref(raw: str | None) -> str | None:
    """What the creator checks against the bKash SMS: how it was paid, then the TrxID."""
    words = (raw or "").split()
    how = _PAID_BY.get(words[0].lower()) if words else None
    ref = _TRX.sub("", "".join(words[1:] if how else words)).upper()
    return " ".join(part for part in (how, ref) if part)[:40] or None


async def reports_open_since(db: AsyncSession) -> datetime | None:
    """Since when every creator, on any app version, can answer "Not received"; ``None`` =
    not now. Any edit of the flag starts the days again: later is the safe side."""
    row = (
        await db.execute(
            sa.select(FeatureFlag.enabled, FeatureFlag.updated_at).where(
                FeatureFlag.key == str(FlagKey.MARKET_DISPUTES_ENABLED),
                FeatureFlag.tenant_id.is_(None),
            )
        )
    ).one_or_none()
    return ensure_utc(row.updated_at) if row is not None and row.enabled else None


def has_proof(trx_ref: str | None, proof_key: str | None) -> bool:
    """A TrxID (not only how it was paid) or a screenshot: something the creator, and
    support, can check. Without one the shop's word alone never settles a payment."""
    return bool(proof_key) or (bool(trx_ref) and str(trx_ref).lower() not in _PAID_BY)


def confirms_at(
    marked_at: datetime | None, since: datetime | None, *, proof: bool
) -> datetime | None:
    """When silence counts as received; ``None`` while it does not (``since``:
    :func:`reports_open_since`, ``proof``: :func:`has_proof`)."""
    if marked_at is None or since is None or not proof:
        return None
    return max(ensure_utc(marked_at), since) + timedelta(days=AUTO_CONFIRM_DAYS)


def held_clause(now: datetime) -> sa.ColumnElement[bool]:
    """Marked paid, past the 7 days and still not answered: support looks at these."""
    return sa.and_(
        MarketStatement.state == StatementState.PAID_MARKED,
        MarketStatement.marked_at <= now - timedelta(days=AUTO_CONFIRM_DAYS),
    )


def _conflict(state: str, reason: str) -> AppError:
    return AppError(
        code=ErrorCode.MARKET_STATEMENT_STATE, details={"state": state, "reason": reason}
    )


def overdue_clause(seller_tenant_id: uuid.UUID) -> sa.ColumnElement[bool]:
    """§3.9/§3.10 ``UNPAID_STATEMENT`` as one SQL value: an overdue statement, or a
    fee invoice unpaid past its due date."""
    now = utc_now()
    late = sa.exists().where(
        MarketStatement.seller_tenant_id == seller_tenant_id,
        sa.or_(
            MarketStatement.state == StatementState.OVERDUE,
            sa.and_(MarketStatement.state == StatementState.OPEN, MarketStatement.due_at < now),
        ),
    )
    fee = sa.exists().where(
        MarketFeeInvoice.tenant_id == seller_tenant_id,
        MarketFeeInvoice.state == FeeInvoiceState.OPEN,
        MarketFeeInvoice.due_at < now,
    )
    return sa.or_(late.correlate(None), fee.correlate(None))


async def seller_overdue(db: AsyncSession, seller_tenant_id: uuid.UUID) -> bool:
    """:func:`overdue_clause` on its own. Runs in any session (a creator's take)."""
    with allow_cross_tenant("market overdue check: the seller's statements and fees"):
        return bool(await db.scalar(sa.select(overdue_clause(seller_tenant_id))))


class StatementService:
    def __init__(self, db: AsyncSession, settings: Settings, *, actor: str = "SYSTEM") -> None:
        self._db = db
        self._settings = settings
        self._actor = actor
        self._ledger = LedgerService(db)

    def _commissions(self) -> Any:
        from app.commissions.service import CommissionService

        return CommissionService(self._db, self._settings, actor=self._actor)

    # ------------------------------------------------------------------ issue ---

    async def due_pairs(self, period_end: datetime) -> list[tuple[uuid.UUID, uuid.UUID]]:
        direct = sa.or_(
            MarketCommission.settlement_mode.is_(None),
            MarketCommission.settlement_mode == SettlementMode.DIRECT,
        )
        releasable = (
            sa.select(MarketCommission.seller_tenant_id, MarketCommission.creator_tenant_id)
            .where(
                MarketCommission.state == CommissionState.RELEASABLE,
                MarketCommission.frozen.is_(False),
                MarketCommission.statement_id.is_(None),
                MarketCommission.releasable_at < period_end,
                direct,
            )
            .distinct()
        )
        credits = (
            sa.select(
                MarketCommissionAdjustment.seller_tenant_id,
                MarketCommissionAdjustment.creator_tenant_id,
            )
            .join(MarketCommission, MarketCommission.id == MarketCommissionAdjustment.commission_id)
            .where(
                MarketCommissionAdjustment.state == "OPEN",
                MarketCommissionAdjustment.direction == AdjustmentDirection.CREDIT_CREATOR,
                MarketCommissionAdjustment.created_at < period_end,
                direct,
            )
            .distinct()
        )
        pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
        with allow_cross_tenant("market statements: pairs due"):
            for stmt in (releasable, credits):
                pairs.update(
                    (row[0], row[1])
                    for row in (await self._db.execute(stmt.limit(PAIRS_PER_RUN))).all()
                )
        return sorted(pairs, key=lambda pair: (str(pair[0]), str(pair[1])))

    async def issue_for_pair(
        self, seller_tenant_id: uuid.UUID, creator_tenant_id: uuid.UUID, period_end: datetime
    ) -> MarketStatement | None:
        """One pair's statement for the week ending ``period_end`` (idempotent)."""
        existing = await self._db.scalar(
            sa.select(MarketStatement).where(
                MarketStatement.seller_tenant_id == seller_tenant_id,
                MarketStatement.creator_tenant_id == creator_tenant_id,
                MarketStatement.period_end == period_end,
            )
        )
        if existing is not None:
            return existing
        direct = sa.or_(
            MarketCommission.settlement_mode.is_(None),
            MarketCommission.settlement_mode == SettlementMode.DIRECT,
        )
        commissions = list(
            (
                await self._db.scalars(
                    sa.select(MarketCommission)
                    .where(
                        MarketCommission.seller_tenant_id == seller_tenant_id,
                        MarketCommission.creator_tenant_id == creator_tenant_id,
                        MarketCommission.state == CommissionState.RELEASABLE,
                        MarketCommission.frozen.is_(False),
                        MarketCommission.statement_id.is_(None),
                        MarketCommission.releasable_at < period_end,
                        direct,
                    )
                    .order_by(MarketCommission.releasable_at)
                    .with_for_update()
                )
            ).all()
        )
        adjustments = (
            await self._db.execute(
                sa.select(MarketCommissionAdjustment, MarketCommission)
                .join(
                    MarketCommission,
                    MarketCommission.id == MarketCommissionAdjustment.commission_id,
                )
                .where(
                    MarketCommissionAdjustment.seller_tenant_id == seller_tenant_id,
                    MarketCommissionAdjustment.creator_tenant_id == creator_tenant_id,
                    MarketCommissionAdjustment.state == "OPEN",
                    MarketCommissionAdjustment.created_at < period_end,
                    direct,
                )
                .order_by(MarketCommissionAdjustment.created_at)
                .with_for_update(of=MarketCommissionAdjustment)
            )
        ).all()
        credits_open = [
            (a, c) for a, c in adjustments if a.direction == AdjustmentDirection.CREDIT_CREATOR
        ]
        if not commissions and not credits_open:
            return None
        now = utc_now()
        gross = sum(c.net_to_creator_paisa for c in commissions)
        statement = MarketStatement(
            seller_tenant_id=seller_tenant_id,
            creator_tenant_id=creator_tenant_id,
            period_start=period_end - WEEK,
            period_end=period_end,
            commission_count=len(commissions),
            gross_paisa=gross,
            tds_paisa=sum(c.tds_paisa for c in commissions),
            fee_paisa=sum(c.fee_paisa for c in commissions),
            fee_discount_paisa=sum(c.fee_discount_paisa for c in commissions),
            due_at=now + timedelta(days=self._settings.market_statement_due_days),
            state=StatementState.OPEN,
            version=1,
        )
        self._db.add(statement)
        await self._db.flush()
        credit = 0
        for adjustment, commission in credits_open:
            part, _tds, _fee = adjustment_parts(adjustment, commission)
            take = part - adjustment.applied_paisa
            credit += take
            self._apply(adjustment, take, statement.id, now)
        room = gross + credit
        deducted = 0
        fee_credit = 0
        for adjustment, commission in adjustments:
            if adjustment.direction != AdjustmentDirection.DEBIT_CREATOR or room <= 0:
                continue
            part, _tds, fee = adjustment_parts(adjustment, commission)
            if adjustment.applied_paisa == 0:
                fee_credit += fee
            take = min(part - adjustment.applied_paisa, room)
            room -= take
            deducted += take
            self._apply(
                adjustment, take, statement.id, now, done=adjustment.applied_paisa + take >= part
            )
        statement.credit_paisa = credit
        statement.clawback_paisa = deducted
        statement.fee_credit_paisa = fee_credit
        statement.amount_paisa = gross + credit - deducted
        mover = self._commissions()
        for commission in commissions:
            commission.statement_id = statement.id
            await mover.move(
                commission,
                CommissionState.RELEASABLE,
                CommissionState.STATEMENTED,
                "WEEKLY_STATEMENT",
                key=str(statement.id),
            )
        await self._ledger.post(
            EntryKind.STATEMENT,
            f"stmt:{statement.id}",
            statement_lines(
                seller_tenant_id, creator_tenant_id, gross=gross + credit, deducted=deducted
            ),
            memo=f"Statement {period_end.date().isoformat()}: {len(commissions)} commissions",
            created_by=self._actor,
            ref_type="market_statement",
            ref_id=statement.id,
        )
        await self._db.flush()
        if statement.amount_paisa == 0:
            await self._settle(statement, by="SYSTEM", reason="NOTHING_DUE")
        else:
            await money_event(
                self._db,
                "STATEMENT_ISSUED",
                seller_tenant_id=seller_tenant_id,
                creator_tenant_id=creator_tenant_id,
                statement_id=statement.id,
            )
        return statement

    @staticmethod
    def _apply(
        adjustment: MarketCommissionAdjustment,
        take: int,
        statement_id: uuid.UUID,
        now: datetime,
        *,
        done: bool = True,
    ) -> None:
        adjustment.applied_paisa += take
        adjustment.statement_id = statement_id
        adjustment.applied_at = now
        if done:
            adjustment.state = "APPLIED"

    # ------------------------------------------------------------ the parties ---

    async def get(self, statement_id: uuid.UUID) -> MarketStatement:
        row = await self._db.get(MarketStatement, statement_id)
        if row is None:
            raise NotFoundError("Statement not found")
        return row

    async def _locked(self, statement_id: uuid.UUID) -> MarketStatement:
        # A row this session read before the lock may be old by now: take what the lock sees.
        row = await self._db.scalar(
            sa.select(MarketStatement)
            .where(MarketStatement.id == statement_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise NotFoundError("Statement not found")
        return row

    async def mark_paid(
        self,
        statement_id: uuid.UUID,
        seller_tenant_id: uuid.UUID,
        user_id: uuid.UUID | None,
        trx_ref: str | None,
        *,
        change: bool = False,
    ) -> MarketStatement:
        """``change``: the seller corrects the TrxID of a payment they marked; the creator
        is told again and has the full time to check it."""
        row = await self._locked(statement_id)
        if row.seller_tenant_id != seller_tenant_id:
            raise ForbiddenError("Only the seller marks a statement paid")
        ref = paid_ref(trx_ref)
        if row.state == StatementState.PAID_MARKED and (not change or ref == row.trx_ref):
            return row
        if row.state not in (
            StatementState.OPEN,
            StatementState.OVERDUE,
            StatementState.PAID_MARKED,
        ):
            raise _conflict(row.state, "not_payable")
        row.state = StatementState.PAID_MARKED
        row.trx_ref = ref
        row.marked_at = utc_now()
        row.marked_by_user_id = user_id
        row.version += 1
        await self._db.flush()
        await money_event(
            self._db,
            "STATEMENT_PAID_MARKED",
            seller_tenant_id=row.seller_tenant_id,
            creator_tenant_id=row.creator_tenant_id,
            statement_id=row.id,
        )
        return row

    async def add_proof(
        self, statement_id: uuid.UUID, seller_tenant_id: uuid.UUID, content: bytes
    ) -> MarketStatement:
        """The seller's screenshot of the payment, before or after "I sent it". One per
        payment: a new one replaces it. The creator sees it with the marked payment."""
        from app.market.listings import image_type

        row = await self._locked(statement_id)
        if row.seller_tenant_id != seller_tenant_id:
            raise ForbiddenError("Only the seller adds a payment proof")
        if row.state == StatementState.SETTLED:
            raise _conflict(row.state, "not_payable")
        if len(content) > MAX_PROOF_BYTES:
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
        storage = ObjectStorage(self._settings)
        old, key = row.proof_key, f"market/statements/{row.id}/{uuid.uuid4().hex}.{extension}"
        await storage.put(key, content, content_type)
        row.proof_key = key
        row.version += 1
        await self._db.flush()
        if old:
            await storage.delete(old)
        return row

    async def confirm_received(
        self, statement_id: uuid.UUID, creator_tenant_id: uuid.UUID, user_id: uuid.UUID | None
    ) -> MarketStatement:
        row = await self._locked(statement_id)
        if row.creator_tenant_id != creator_tenant_id:
            raise ForbiddenError("Only the creator confirms a payment")
        if row.state == StatementState.SETTLED:
            return row
        if row.state == StatementState.DISPUTED:
            raise _conflict(row.state, "disputed")
        await self._settle(row, by=str(user_id) if user_id else "CREATOR", reason="RECEIVED")
        return row

    async def _settle(self, row: MarketStatement, *, by: str, reason: str) -> None:
        now = utc_now()
        row.state = StatementState.SETTLED
        row.confirmed_at = now
        row.confirmed_by = by[:60]
        row.settled_reason = reason
        row.version += 1
        mover = self._commissions()
        commissions = (
            await self._db.scalars(
                sa.select(MarketCommission)
                .where(MarketCommission.statement_id == row.id)
                .with_for_update()
            )
        ).all()
        for commission in commissions:
            if commission.state == CommissionState.STATEMENTED:
                commission.settled_at = now
                await mover.move(
                    commission,
                    CommissionState.STATEMENTED,
                    CommissionState.SETTLED,
                    reason,
                    key=str(row.id),
                )
        if row.amount_paisa > 0:
            await self._ledger.post(
                EntryKind.STATEMENT_SETTLED,
                f"stmt-settled:{row.id}",
                statement_settled_lines(
                    row.seller_tenant_id, row.creator_tenant_id, row.amount_paisa
                ),
                memo=f"Statement settled ({reason})",
                created_by=self._actor,
                ref_type="market_statement",
                ref_id=row.id,
            )
        await self._db.flush()
        await money_event(
            self._db,
            "STATEMENT_SETTLED",
            seller_tenant_id=row.seller_tenant_id,
            creator_tenant_id=row.creator_tenant_id,
            statement_id=row.id,
            reason=reason,
        )

    # ----------------------------------------------------------- disputes ---

    async def mark_disputed(self, statement_id: uuid.UUID) -> MarketStatement:
        row = await self._locked(statement_id)
        if row.state == StatementState.SETTLED:
            raise _conflict(row.state, "settled")
        if row.state != StatementState.DISPUTED:
            row.state = StatementState.DISPUTED
            row.version += 1
            await self._db.flush()
        return row

    async def after_dispute(self, statement_id: uuid.UUID, *, paid: bool | None) -> MarketStatement:
        """A dispute about it ended: ``paid=True`` (the seller did pay) settles it;
        ``False`` (not paid) or ``None`` (withdrawn, or about something else) puts it
        back. It stays DISPUTED while another dispute about it is open."""
        row = await self._locked(statement_id)
        if row.state != StatementState.DISPUTED:
            return row
        other = await self._db.scalar(
            sa.select(MarketDispute.id)
            .where(
                MarketDispute.statement_id == row.id, MarketDispute.state.in_(OPEN_DISPUTE_STATES)
            )
            .limit(1)
        )
        if other is not None:
            if paid is False:
                row.marked_at = row.trx_ref = row.proof_key = None
                row.version += 1
                await self._db.flush()
            return row
        if paid:
            await self._settle(row, by="SUPPORT", reason="DISPUTE_REJECTED")
            return row
        now = utc_now()
        if paid is None and row.marked_at is not None:
            row.state = StatementState.PAID_MARKED
        elif row.due_at < now:
            row.state = StatementState.OVERDUE
            row.overdue_at = row.overdue_at or now
        else:
            row.state = StatementState.OPEN
        if paid is False:
            # The seller's "Mark paid" did not hold: no auto-confirm on it.
            row.marked_at = None
            row.trx_ref = None
            row.proof_key = None
        row.version += 1
        await self._db.flush()
        return row

    # ------------------------------------------------------------- daily jobs ---

    async def mark_overdue(self, now: datetime | None = None) -> int:
        now = now or utc_now()
        rows = (
            await self._db.scalars(
                sa.select(MarketStatement)
                .where(MarketStatement.state == StatementState.OPEN, MarketStatement.due_at < now)
                .limit(PAIRS_PER_RUN)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for row in rows:
            row.state = StatementState.OVERDUE
            row.overdue_at = now
            row.version += 1
            await money_event(
                self._db,
                "STATEMENT_OVERDUE",
                seller_tenant_id=row.seller_tenant_id,
                creator_tenant_id=row.creator_tenant_id,
                statement_id=row.id,
            )
        await self._db.flush()
        return len(rows)

    async def auto_confirm(self, now: datetime | None = None) -> int:
        """Silence counts as received only when the creator could say "Not received" for all
        of the 7 days and the shop showed how it paid (:func:`has_proof`); otherwise the
        payment is held (:func:`held_clause`)."""
        now = now or utc_now()
        days = now - timedelta(days=AUTO_CONFIRM_DAYS)
        since = await reports_open_since(self._db)
        if since is None or since > days:
            return 0
        # A dispute that is open, or ended inside the 7 days (the creator could not answer
        # while it ran).
        disputed = sa.exists().where(
            MarketDispute.statement_id == MarketStatement.id,
            sa.or_(MarketDispute.state.in_(OPEN_DISPUTE_STATES), MarketDispute.resolved_at > days),
        )
        # :func:`has_proof` as SQL.
        shown = sa.or_(
            MarketStatement.proof_key.is_not(None),
            sa.func.lower(MarketStatement.trx_ref).not_in(list(_PAID_BY)),
        )
        rows = (
            await self._db.scalars(
                sa.select(MarketStatement)
                .where(held_clause(now), ~disputed, shown)
                .limit(PAIRS_PER_RUN)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for row in rows:
            await self._settle(row, by="SYSTEM", reason="AUTO_CONFIRMED")
        return len(rows)

    async def remind_unanswered(self, now: datetime | None = None) -> int:
        """Ask a creator once more about a payment the shop says it sent. The notice's own key
        makes it one per payment, however often the job runs."""
        now = now or utc_now()
        rows = (
            await self._db.scalars(
                sa.select(MarketStatement)
                .where(
                    MarketStatement.state == StatementState.PAID_MARKED,
                    MarketStatement.marked_at <= now - timedelta(days=REMIND_AFTER_DAYS),
                    MarketStatement.marked_at > now - timedelta(days=AUTO_CONFIRM_DAYS),
                )
                .limit(PAIRS_PER_RUN)
            )
        ).all()
        for row in rows:
            await money_event(
                self._db,
                "STATEMENT_UNANSWERED",
                seller_tenant_id=row.seller_tenant_id,
                creator_tenant_id=row.creator_tenant_id,
                statement_id=row.id,
            )
        return len(rows)


async def market_statements_weekly(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Spec §8 ``market_statements_weekly`` (Fri 10:00 BDT): one transaction per pair."""
    from app.core.config import get_settings
    from app.db.session import system_session

    settings = get_settings()
    period_end = period_end_for(utc_now())
    async with system_session("market: statement pairs") as db:
        pairs = await StatementService(db, settings).due_pairs(period_end)
    issued = failed = 0
    for seller_tenant_id, creator_tenant_id in pairs:
        try:
            async with system_session("market: weekly statement") as db:
                row = await StatementService(db, settings).issue_for_pair(
                    seller_tenant_id, creator_tenant_id, period_end
                )
                issued += int(row is not None)
        except Exception:  # one pair's problem never stops the others
            failed += 1
            log.exception(
                "market statement failed",
                extra={
                    "seller_tenant_id": str(seller_tenant_id),
                    "creator_tenant_id": str(creator_tenant_id),
                },
            )
    log.info("market statements issued", extra={"issued": issued, "failed": failed})
    return {"issued": issued, "failed": failed}


async def market_statements_daily(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Spec §8: overdue marking daily 10:30 BDT, plus the 7-day auto-confirm and
    the fee invoices that passed their due date."""
    from app.core.config import get_settings
    from app.db.session import system_session
    from app.market_ledger.fees import FeeInvoiceService

    settings = get_settings()
    async with system_session("market: statements daily") as db:
        service = StatementService(db, settings)
        overdue = await service.mark_overdue()
        confirmed = await service.auto_confirm()
        reminded = await service.remind_unanswered()
        held = int(
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketStatement)
                .where(held_clause(utc_now()))
            )
            or 0
        )
        fees_overdue = await FeeInvoiceService(db, settings).announce_overdue()
    log.info(
        "market statements daily",
        extra={
            "overdue": overdue,
            "auto_confirmed": confirmed,
            "reminded": reminded,
            "held": held,
            "fees_overdue": fees_overdue,
        },
    )
    return {
        "overdue": overdue,
        "auto_confirmed": confirmed,
        "reminded": reminded,
        "held": held,
        "fees_overdue": fees_overdue,
    }


def _install() -> None:
    from app.market.contracts import set_overdue_check

    set_overdue_check(seller_overdue)


_install()
