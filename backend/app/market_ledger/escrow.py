"""ESCROW settlement through a payment rail (V5 spec §3.9, WP-M4.3).

Only when ``market_escrow_enabled`` is on, a rail is configured and the seller
is in ESCROW mode (:func:`app.market_ledger.modes.settlement_mode_for`):

* **deposit**: the seller adds money at the rail → ``SELLER_WALLET``;
* **reserve** at PENDING: the expected seller cost moves to ``SELLER_RESERVE``
  (as much as the wallet holds); a shortfall pauses the seller's live listings
  (``SELLER_FUNDING``) and the creator sees "seller funding pending";
* **release** at RELEASABLE: the cost leaves the reserve (topped up from the
  wallet), the creator's net becomes ``CREATOR_AVAILABLE`` (paying down what
  they owe first), TDS and the fee go to the platform → RELEASED;
* **clawback / dispute debit**: commission + fee back to the seller's wallet;
  the creator's part from available, the rest owed (``CREATOR_RECEIVABLE``);
* **payout** (its minimum, days between two and wait after a changed number:
  :mod:`app.market_ledger.withdrawals`; KYC when the rail needs it) and
  **refund** (the seller takes wallet money back) through the rail; the rail's
  answer (or its signed webhook) settles them; RELEASED → PAID_OUT;
* **recon** daily: the rail's statement against the ledger's operations.

The real partner is ``BLOCKED: PAYMENT_PARTNER_CONTRACT_REQUIRED``.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import (
    AdjustmentDirection,
    CommissionState,
    MarketCommission,
    MarketCommissionAdjustment,
)
from app.core.clock import business_date, utc_now
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, ErrorCode, ValidationError
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.fees.quote import fee_of
from app.market_ledger.book import (
    clawback_lines,
    credit_lines,
    deposit_lines,
    payout_failed_lines,
    payout_paid_lines,
    payout_request_lines,
    refund_failed_lines,
    refund_lines,
    release_lines,
    reserve_lines,
    unreserve_lines,
)
from app.market_ledger.models import (
    AccountKind,
    EntryKind,
    MarketAccount,
    MarketJournalLine,
    MarketRailOperation,
    MarketReconRun,
    RailOperationKind,
    RailOperationStatus,
    SettlementMode,
)
from app.market_ledger.modes import adjustment_parts, money_event
from app.market_ledger.service import LedgerService
from app.market_ledger.withdrawals import (
    PayoutRules,
    PayoutState,
    is_paused,
    method_ready,
    next_open,
    rules_of,
    state_of,
    tell_staff,
)
from app.payment_rails.port import PaymentRail, RailEvent, RailResult, RailStatus

__all__ = ["FUNDING_PAUSE_REASON", "EscrowService", "market_ledger_recon"]

log = get_logger(__name__)

FUNDING_PAUSE_REASON = "SELLER_FUNDING"
FUNDING_PENDING = "SELLER_FUNDING_PENDING"
_OPEN_FOR_RESERVE = (
    CommissionState.PENDING,
    CommissionState.EARNED,
    CommissionState.RELEASABLE,
)


def _unavailable() -> AppError:
    return AppError(code=ErrorCode.MARKET_RAIL_UNAVAILABLE)


class EscrowService:
    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        *,
        actor: str = "SYSTEM",
        rail: PaymentRail | None = None,
    ) -> None:
        self._db = db
        self._settings = settings
        self._actor = actor
        self._ledger = LedgerService(db)
        self._rail_override = rail

    @property
    def platform(self) -> uuid.UUID:
        return self._settings.market_platform_tenant_id

    def _rail(self) -> PaymentRail | None:
        from app.payment_rails.registry import rail_for

        return self._rail_override or rail_for(self._settings)

    def rail(self) -> PaymentRail:
        rail = self._rail()
        if rail is None:
            raise _unavailable()
        return rail

    async def require_enabled(self, seller_tenant_id: uuid.UUID | None = None) -> PaymentRail:
        """The flag, a rail and (for a seller) ESCROW mode, or 503 ``MARKET_RAIL_UNAVAILABLE``."""
        from app.common.feature_flags import FeatureFlagService, FlagKey
        from app.market_ledger.modes import settlement_mode_for

        if not await FeatureFlagService(self._db).is_enabled(FlagKey.MARKET_ESCROW_ENABLED):
            raise _unavailable()
        rail = self.rail()
        if seller_tenant_id is not None and (
            await settlement_mode_for(self._db, self._settings, seller_tenant_id)
            != SettlementMode.ESCROW
        ):
            raise _unavailable()
        return rail

    # ------------------------------------------------------------- balances ---

    async def seller_view(self, seller: uuid.UUID) -> dict[str, Any]:
        balances = await self._ledger.balances(
            seller, kinds=(AccountKind.SELLER_WALLET, AccountKind.SELLER_RESERVE)
        )
        short = await self._shortfall(seller)
        return {
            "wallet_paisa": balances.get(AccountKind.SELLER_WALLET, 0),
            "reserved_paisa": balances.get(AccountKind.SELLER_RESERVE, 0),
            "funding_needed_paisa": short,
            "min_wallet_to_publish_paisa": self._settings.market_min_wallet_to_publish_paisa,
        }

    async def creator_view(self, creator: uuid.UUID) -> dict[str, Any]:
        """The creator's money, and the one state their withdraw card shows."""
        balances = await self._ledger.balances(
            creator,
            kinds=(
                AccountKind.CREATOR_AVAILABLE,
                AccountKind.CREATOR_PENDING,
                AccountKind.CREATOR_RECEIVABLE,
            ),
        )
        available = balances.get(AccountKind.CREATOR_AVAILABLE, 0)
        bps, rules = await self._payout_terms()
        fee = fee_of(available, bps)
        account = await self._account(creator)
        history = await self._payout_history(creator)
        next_at = next_open(history["asked_at"], rules.cooldown_days)
        ready_at = method_ready(account["changed_at"], rules.method_wait_hours)
        last: MarketRailOperation | None = history["last"]
        # A failure on the method that was replaced since says nothing about the new one.
        failed = (
            last is not None
            and last.status == RailOperationStatus.FAILED
            and (account["changed_at"] is None or account["changed_at"] <= last.created_at)
        )
        state = state_of(
            now=utc_now(),
            approved=account["approved"],
            has_method=account["has_method"],
            in_progress=history["in_progress"],
            method_ready_at=ready_at,
            next_payout_at=next_at,
            last_failed=failed,
            available_paisa=available,
            min_paisa=rules.min_paisa,
        )
        shown = last if state in (PayoutState.IN_PROGRESS, PayoutState.FAILED) else None
        return {
            "available_paisa": available,
            "payout_pending_paisa": balances.get(AccountKind.CREATOR_PENDING, 0),
            "owed_paisa": balances.get(AccountKind.CREATOR_RECEIVABLE, 0),
            "min_payout_paisa": rules.min_paisa,
            # For the whole available balance, as the Withdraw button takes it.
            "payout_fee_bps": bps,
            "payout_fee_paisa": fee,
            "payout_net_paisa": available - fee,
            "state": state,
            "cooldown_days": rules.cooldown_days,
            # After the last one that counts; may be in the past.
            "next_payout_at": next_at,
            "method_ready_at": ready_at,
            "last_payout_at": history["paid_at"],
            "first_payout_at": history["first_paid_at"],
            "paid_total_paisa": history["paid_paisa"],
            # Nobody can ask now: staff stopped it, or no rail pays out yet. The state
            # above stays true.
            "paused": not self.pays_out() or await is_paused(self._db),
            # The withdrawal the state speaks of (on its way, or the one that failed).
            "current": None
            if shown is None
            else {
                "id": shown.id,
                "status": shown.status,
                "amount_paisa": shown.amount_paisa,
                "net_paisa": shown.amount_paisa - shown.fee_paisa,
                "destination": shown.destination_masked,
                "note": shown.note,
                "created_at": shown.created_at,
            },
        }

    async def has_balance_side(self, creator: uuid.UUID) -> bool:
        """Does any of this creator's money go through the wallets? A creator whose shops all
        pay straight has none: nothing may tell them that ecomsbd holds their money."""
        held = MarketCommission
        found = await self._db.scalar(
            sa.select(
                sa.or_(
                    sa.exists().where(
                        MarketAccount.tenant_id == creator,
                        MarketAccount.kind.in_(
                            [
                                AccountKind.CREATOR_AVAILABLE.value,
                                AccountKind.CREATOR_PENDING.value,
                                AccountKind.CREATOR_RECEIVABLE.value,
                            ]
                        ),
                        sa.exists().where(MarketJournalLine.account_id == MarketAccount.id),
                    ),
                    sa.exists().where(MarketRailOperation.tenant_id == creator),
                    sa.exists().where(
                        held.creator_tenant_id == creator,
                        sa.or_(
                            held.settlement_mode == SettlementMode.ESCROW.value,
                            held.reserved_paisa > 0,
                        ),
                    ),
                )
            )
        )
        return bool(found)

    async def creator_side(self, creator: uuid.UUID) -> dict[str, Any]:
        """How a creator is paid. ``settlement_mode`` is ``ESCROW`` once money of theirs went
        through a wallet; shops that pay straight may owe them more beside it.
        ``withdrawals_open``: withdrawals exist at all, so the card may say what they can take
        out (nothing yet, for most)."""
        from app.common.feature_flags import FeatureFlagService, FlagKey

        on = await FeatureFlagService(self._db).is_enabled(FlagKey.MARKET_ESCROW_ENABLED)
        return {
            "settlement_mode": str(
                SettlementMode.ESCROW
                if on and await self.has_balance_side(creator)
                else SettlementMode.DIRECT
            ),
            "withdrawals_open": on and self.pays_out(),
        }

    def pays_out(self) -> bool:
        rail = self._rail()
        return rail is not None and rail.manifest.supports("payout")

    async def _payout_terms(self) -> tuple[int, PayoutRules]:
        """Today's withdrawal fee rate, and the rules of the minimum and the days."""
        from app.pricing.service import active

        body = (await active(self._db)).body
        return body.payout_fee_bps, rules_of(body, self._settings)

    async def _account(self, creator: uuid.UUID) -> dict[str, Any]:
        """Is the account verified, has it a payout method, and when was that changed."""
        from app.creators.models import CreatorProfile
        from app.tenants.models import NetworkStatus, Tenant

        with allow_cross_tenant("market escrow: the creator's own account"):
            row = (
                await self._db.execute(
                    sa.select(
                        Tenant.network_status,
                        CreatorProfile.receive_method_enc.is_not(None),
                        CreatorProfile.receive_method_masked,
                        CreatorProfile.receive_method_changed_at,
                    )
                    .outerjoin(CreatorProfile, CreatorProfile.tenant_id == Tenant.id)
                    .where(Tenant.id == creator)
                )
            ).one_or_none()
        status, has_method, masked, changed_at = row if row is not None else (None,) * 4
        return {
            "approved": status == NetworkStatus.APPROVED,
            "has_method": bool(has_method),
            "masked": masked,
            "changed_at": changed_at,
        }

    async def _payout_history(self, creator: uuid.UUID) -> dict[str, Any]:
        """The creator's withdrawals in sums, and the newest one."""
        op = MarketRailOperation
        mine = (op.tenant_id == creator, op.kind == RailOperationKind.PAYOUT)
        paid = op.status == RailOperationStatus.SUCCEEDED
        with allow_cross_tenant("market escrow: the creator's withdrawals"):
            asked_at, running, paid_paisa, first_paid_at, paid_at = (
                await self._db.execute(
                    sa.select(
                        sa.func.max(op.created_at).filter(op.status != RailOperationStatus.FAILED),
                        sa.func.count().filter(
                            op.status.in_(
                                (RailOperationStatus.REQUESTED, RailOperationStatus.PROCESSING)
                            )
                        ),
                        sa.func.coalesce(sa.func.sum(op.amount_paisa).filter(paid), 0),
                        sa.func.min(op.completed_at).filter(paid),
                        sa.func.max(op.completed_at).filter(paid),
                    ).where(*mine)
                )
            ).one()
            last = await self._db.scalar(
                sa.select(op).where(*mine).order_by(op.created_at.desc(), op.id.desc()).limit(1)
            )
        return {
            "asked_at": asked_at,
            "in_progress": running > 0,
            "paid_paisa": int(paid_paisa),
            "first_paid_at": first_paid_at,
            "paid_at": paid_at,
            "last": last,
        }

    @staticmethod
    def _target(commission: MarketCommission) -> int:
        """What the seller must have reserved: the actual cost once EARNED, else the estimate."""
        if commission.state in (CommissionState.EARNED, CommissionState.RELEASABLE):
            return int(commission.seller_cost_paisa)
        return int((commission.expected_quote or {}).get("seller_cost_paisa") or 0)

    async def _escrow_open(self, seller: uuid.UUID) -> list[MarketCommission]:
        with allow_cross_tenant("market escrow: the seller's open commissions"):
            return list(
                (
                    await self._db.scalars(
                        sa.select(MarketCommission)
                        .where(
                            MarketCommission.seller_tenant_id == seller,
                            MarketCommission.state.in_(_OPEN_FOR_RESERVE),
                            sa.or_(
                                MarketCommission.settlement_mode.is_(None),
                                MarketCommission.settlement_mode == SettlementMode.ESCROW,
                            ),
                            sa.or_(
                                MarketCommission.reserved_paisa > 0,
                                MarketCommission.pending_reason == FUNDING_PENDING,
                            ),
                        )
                        .order_by(MarketCommission.created_at)
                        .limit(5000)
                    )
                ).all()
            )

    async def _shortfall(self, seller: uuid.UUID) -> int:
        return sum(
            max(0, self._target(c) - c.reserved_paisa) for c in await self._escrow_open(seller)
        )

    # ------------------------------------------------------ commission flows ---

    async def reserve(self, commission: MarketCommission) -> int:
        """Reserve the expected cost from the wallet; returns the shortfall."""
        seller = commission.seller_tenant_id
        target = self._target(commission)
        need = target - commission.reserved_paisa
        if need <= 0:
            return 0
        await self._ledger.lock(seller, AccountKind.SELLER_WALLET)
        wallet = await self._ledger.balance(seller, AccountKind.SELLER_WALLET)
        take = min(need, max(0, wallet))
        if take > 0:
            after = commission.reserved_paisa + take
            await self._ledger.post(
                EntryKind.RESERVE,
                f"reserve:{commission.id}:{after}",
                reserve_lines(seller, take),
                created_by=self._actor,
                ref_type="market_commission",
                ref_id=commission.id,
            )
            commission.reserved_paisa = after
        short = need - take
        if short > 0:
            commission.pending_reason = commission.pending_reason or FUNDING_PENDING
            await self._funding_short(seller, commission)
        elif commission.pending_reason == FUNDING_PENDING:
            commission.pending_reason = None
        await self._db.flush()
        return short

    async def unreserve(self, commission: MarketCommission) -> None:
        amount = commission.reserved_paisa
        if amount <= 0:
            return
        await self._ledger.post(
            EntryKind.UNRESERVE,
            f"unreserve:{commission.id}:{commission.version}",
            unreserve_lines(commission.seller_tenant_id, amount),
            created_by=self._actor,
            ref_type="market_commission",
            ref_id=commission.id,
        )
        commission.reserved_paisa = 0
        if commission.pending_reason == FUNDING_PENDING:
            commission.pending_reason = None
        await self._db.flush()

    async def release(self, commission: MarketCommission) -> bool:
        """RELEASABLE → RELEASED, or ``False`` while the seller's money is short."""
        from app.commissions.service import CommissionService

        if commission.state != CommissionState.RELEASABLE:
            return False
        seller, creator = commission.seller_tenant_id, commission.creator_tenant_id
        await self._ledger.lock(seller, AccountKind.SELLER_WALLET)
        await self._ledger.lock(creator, AccountKind.CREATOR_RECEIVABLE)
        cost = commission.seller_cost_paisa
        wallet = await self._ledger.balance(seller, AccountKind.SELLER_WALLET)
        if cost - commission.reserved_paisa > wallet:
            if commission.pending_reason != FUNDING_PENDING:
                commission.pending_reason = FUNDING_PENDING
                await self._funding_short(seller, commission)
            await self._db.flush()
            return False
        receivable = await self._ledger.balance(creator, AccountKind.CREATOR_RECEIVABLE)
        await self._ledger.post(
            EntryKind.RELEASE,
            f"release:{commission.id}",
            release_lines(
                seller,
                creator,
                self.platform,
                reserved=commission.reserved_paisa,
                net=commission.net_to_creator_paisa,
                tds=commission.tds_paisa,
                fee=commission.fee_paisa,
                receivable=receivable,
            ),
            created_by=self._actor,
            ref_type="market_commission",
            ref_id=commission.id,
        )
        commission.reserved_paisa = 0
        commission.pending_reason = None
        commission.released_at = utc_now()
        await CommissionService(self._db, self._settings, actor=self._actor).move(
            commission,
            CommissionState.RELEASABLE,
            CommissionState.RELEASED,
            "ESCROW_RELEASED",
            key="escrow",
        )
        return True

    async def apply_adjustment(
        self, adjustment: MarketCommissionAdjustment, commission: MarketCommission
    ) -> bool:
        """Apply an OPEN clawback or dispute adjustment now (ESCROW)."""
        if adjustment.state != "OPEN":
            return False
        seller, creator = commission.seller_tenant_id, commission.creator_tenant_id
        part, tds, fee = adjustment_parts(adjustment, commission)
        if adjustment.direction == AdjustmentDirection.DEBIT_CREATOR:
            await self._ledger.lock(creator, AccountKind.CREATOR_AVAILABLE)
            available = await self._ledger.balance(creator, AccountKind.CREATOR_AVAILABLE)
            lines = clawback_lines(
                seller,
                creator,
                self.platform,
                creator_part=part,
                tds=tds,
                fee=fee,
                available=max(0, available),
            )
            kind = EntryKind.CLAWBACK
        else:
            await self._ledger.lock(seller, AccountKind.SELLER_WALLET)
            wallet = await self._ledger.balance(seller, AccountKind.SELLER_WALLET)
            if wallet < part:
                return False
            receivable = await self._ledger.balance(creator, AccountKind.CREATOR_RECEIVABLE)
            lines = credit_lines(seller, creator, amount=part, receivable=receivable)
            kind = EntryKind.CREDIT
        if any(line.amount_paisa for line in lines):
            await self._ledger.post(
                kind,
                f"adj:{adjustment.id}",
                lines,
                created_by=self._actor,
                ref_type="market_commission_adjustment",
                ref_id=adjustment.id,
            )
        adjustment.applied_paisa = part
        adjustment.applied_at = utc_now()
        adjustment.state = "APPLIED"
        await self._db.flush()
        return True

    # ---------------------------------------------------------- the rail side ---

    async def _by_key(
        self, tenant_id: uuid.UUID, kind: RailOperationKind, amount: int | None, key: str
    ) -> MarketRailOperation | None:
        """The operation this key already made; ``amount`` None takes whatever it was."""
        with allow_cross_tenant("market escrow: rail operation by key"):
            found = await self._db.scalar(
                sa.select(MarketRailOperation).where(MarketRailOperation.idempotency_key == key)
            )
        if found is not None and (
            found.tenant_id != tenant_id
            or found.kind != kind
            or (amount is not None and found.amount_paisa != amount)
        ):
            raise AppError(
                "This request key was used for another operation",
                code=ErrorCode.IDEMPOTENCY_KEY_CONFLICT,
            )
        return found

    async def _operation(
        self, tenant_id: uuid.UUID, kind: RailOperationKind, amount: int, key: str
    ) -> tuple[MarketRailOperation, bool]:
        found = await self._by_key(tenant_id, kind, amount, key)
        if found is not None:
            return found, False
        return await self._new_operation(tenant_id, kind, amount, key), True

    async def _new_operation(
        self,
        tenant_id: uuid.UUID,
        kind: RailOperationKind,
        amount: int,
        key: str,
        *,
        fee_bps: int = 0,
        fee_paisa: int = 0,
        destination_enc: str | None = None,
        destination_masked: str | None = None,
    ) -> MarketRailOperation:
        rail = self.rail()
        row = MarketRailOperation(
            tenant_id=tenant_id,
            kind=str(kind),
            rail=rail.name,
            status=RailOperationStatus.REQUESTED,
            amount_paisa=amount,
            fee_bps=fee_bps,
            fee_paisa=fee_paisa,
            idempotency_key=key[:120],
            destination_enc=destination_enc,
            destination_masked=destination_masked,
        )
        with allow_cross_tenant("market escrow: rail operation"):
            self._db.add(row)
            await self._db.flush()
        return row

    @staticmethod
    def _amount(amount: int) -> int:
        if amount <= 0:
            raise ValidationError(
                "Enter an amount above zero",
                details={"field": "amount_paisa", "reason": "positive"},
                message_bn="শূন্যের বেশি টাকা লিখুন",
            )
        return amount

    async def deposit(self, seller: uuid.UUID, amount: int, *, key: str) -> MarketRailOperation:
        rail = await self.require_enabled(seller)
        if not rail.manifest.supports("deposit"):
            raise _unavailable()
        row, created = await self._operation(
            seller, RailOperationKind.DEPOSIT, self._amount(amount), f"dep:{seller}:{key}"
        )
        if not created:
            return row
        result = await rail.create_deposit(
            idempotency_key=row.idempotency_key, tenant_id=seller, amount_paisa=row.amount_paisa
        )
        row.provider_ref = result.provider_ref
        row.redirect_url = result.redirect_url
        await self._apply_result(row, result)
        return row

    async def _by_others(
        self,
        seller: uuid.UUID,
        kind: RailOperationKind,
        amount: int,
        *,
        key: str,
        rail: str,
        reference: str,
    ) -> MarketRailOperation | None:
        """An operation somebody else already carried out; ``None`` when it is known."""
        value = self._amount(amount)
        if await self._by_key(seller, kind, value, key) is not None:
            return None
        row = MarketRailOperation(
            tenant_id=seller,
            kind=str(kind),
            rail=rail,
            status=RailOperationStatus.REQUESTED,
            amount_paisa=value,
            provider_ref=reference[:80],
            idempotency_key=key[:120],
        )
        with allow_cross_tenant("market escrow: money that came or went outside the rail"):
            self._db.add(row)
            await self._db.flush()
        return row

    async def paid_in(
        self, seller: uuid.UUID, amount: int, *, key: str, rail: str, reference: str
    ) -> bool:
        """Money that has arrived (EPS): into the wallet, and on to what waits for it. Needs no
        switch: what came in is never left out of the books."""
        row = await self._by_others(
            seller, RailOperationKind.DEPOSIT, amount, key=key, rail=rail, reference=reference
        )
        return row is not None and await self._finish(row, RailStatus.SUCCEEDED, None)

    async def paid_back(
        self, seller: uuid.UUID, amount: int, *, key: str, rail: str, reference: str
    ) -> bool:
        """Wallet money that went back to the shop outside the rail. The caller holds the
        wallet's lock and has looked at its balance."""
        row = await self._by_others(
            seller, RailOperationKind.REFUND, amount, key=key, rail=rail, reference=reference
        )
        if row is None:
            return False
        await self._ledger.post(
            EntryKind.REFUND,
            f"refund:{row.id}",
            refund_lines(seller, self.platform, row.amount_paisa),
            created_by=self._actor,
            ref_type="market_rail_operation",
            ref_id=row.id,
        )
        return await self._finish(row, RailStatus.SUCCEEDED, None)

    async def request_payout(
        self,
        creator: uuid.UUID,
        amount: int | None,
        *,
        key: str,
        expected_fee: int | None = None,
    ) -> MarketRailOperation:
        """``amount`` (or everything) leaves the balance; the rail is given it less the fee.
        ``expected_fee`` is what the creator was shown: another fee today sends nothing.

        Everything that could change under a second click is checked after the lock, so two
        at the same moment make one withdrawal."""
        from app.common.feature_flags import FeatureFlagService, FlagKey
        from app.creators.receive import seal_destination

        if not await FeatureFlagService(self._db).is_enabled(FlagKey.MARKET_ESCROW_ENABLED):
            raise _unavailable()
        rail = self.rail()
        if not rail.manifest.supports("payout"):
            raise _unavailable()
        if not (await self._account(creator))["approved"]:
            raise AppError(
                "Get the blue tick to open withdrawals.",
                code=ErrorCode.MARKET_KYC_REQUIRED,
                message_bn="টাকা তুলতে আগে ব্লু টিক নিন।",
                details={"reason": "not_verified"},
            )
        destination = await self._destination(creator)
        if rail.manifest.kyc_required and await rail.kyc_status(creator) != "VERIFIED":
            raise AppError(code=ErrorCode.MARKET_KYC_REQUIRED)
        await self._ledger.lock(creator, AccountKind.CREATOR_AVAILABLE)
        # Before the balance: a repeat of a request that emptied it gets that request back.
        row_key = f"payout:{creator}:{key}"
        found = await self._by_key(creator, RailOperationKind.PAYOUT, amount, row_key)
        if found is not None:
            return found
        if await is_paused(self._db):
            raise AppError(
                "Withdrawals are paused for now. Your money is safe in your balance.",
                code=ErrorCode.MARKET_RAIL_UNAVAILABLE,
                message_bn="টাকা তোলা আপাতত বন্ধ আছে। আপনার টাকা ব্যালেন্সে নিরাপদ আছে।",
                details={"reason": "paused"},
            )
        bps, rules = await self._payout_terms()
        account = await self._account(creator)
        now = utc_now()
        ready_at = method_ready(account["changed_at"], rules.method_wait_hours)
        if ready_at is not None and now < ready_at:
            raise AppError(
                code=ErrorCode.MARKET_PAYOUT_METHOD_WAIT, details={"ready_at": ready_at.isoformat()}
            )
        next_at = next_open((await self._payout_history(creator))["asked_at"], rules.cooldown_days)
        if next_at is not None and now < next_at:
            raise AppError(
                code=ErrorCode.MARKET_PAYOUT_COOLDOWN,
                details={
                    "next_payout_at": next_at.isoformat(),
                    "cooldown_days": rules.cooldown_days,
                },
            )
        available = await self._ledger.balance(creator, AccountKind.CREATOR_AVAILABLE)
        value = available if amount is None else self._amount(amount)
        if value < rules.min_paisa:
            raise AppError(
                code=ErrorCode.MARKET_PAYOUT_BELOW_MINIMUM,
                details={"min_payout_paisa": rules.min_paisa},
            )
        if value > available:
            raise AppError(
                code=ErrorCode.MARKET_INSUFFICIENT_BALANCE, details={"available_paisa": available}
            )
        fee = fee_of(value, bps)
        if expected_fee is not None and expected_fee != fee:
            raise ConflictError(
                "The withdrawal fee has changed. Check the new amounts and confirm again.",
                message_bn="উত্তোলনের ফি বদলেছে। নতুন হিসাব দেখে আবার নিশ্চিত করুন।",
                details={
                    "reason": "fee_changed",
                    "amount_paisa": value,
                    "fee_bps": bps,
                    "fee_paisa": fee,
                    "net_paisa": value - fee,
                },
            )
        row = await self._new_operation(
            creator,
            RailOperationKind.PAYOUT,
            value,
            row_key,
            fee_bps=bps,
            fee_paisa=fee,
            destination_enc=seal_destination(self._settings, creator, destination),
            destination_masked=account["masked"],
        )
        await self._ledger.post(
            EntryKind.PAYOUT_REQUEST,
            f"payout-req:{row.id}",
            payout_request_lines(creator, value),
            created_by=self._actor,
            ref_type="market_rail_operation",
            ref_id=row.id,
        )
        result = await rail.payout(
            idempotency_key=row.idempotency_key,
            tenant_id=creator,
            amount_paisa=value - fee,
            destination=destination,
        )
        row.provider_ref = result.provider_ref
        await self._apply_result(row, result)
        await tell_staff(self._db, row)
        return row

    async def request_refund(
        self, seller: uuid.UUID, amount: int, *, key: str
    ) -> MarketRailOperation:
        rail = await self.require_enabled()
        if not rail.manifest.supports("refund"):
            raise _unavailable()
        value = self._amount(amount)
        await self._ledger.lock(seller, AccountKind.SELLER_WALLET)
        wallet = await self._ledger.balance(seller, AccountKind.SELLER_WALLET)
        if value > wallet:
            raise AppError(
                code=ErrorCode.MARKET_INSUFFICIENT_BALANCE, details={"available_paisa": wallet}
            )
        row, created = await self._operation(
            seller, RailOperationKind.REFUND, value, f"refund:{seller}:{key}"
        )
        if not created:
            return row
        await self._ledger.post(
            EntryKind.REFUND,
            f"refund:{row.id}",
            refund_lines(seller, self.platform, value),
            created_by=self._actor,
            ref_type="market_rail_operation",
            ref_id=row.id,
        )
        result = await rail.refund(
            idempotency_key=row.idempotency_key, tenant_id=seller, amount_paisa=value
        )
        row.provider_ref = result.provider_ref
        await self._apply_result(row, result)
        return row

    async def _destination(self, creator: uuid.UUID) -> dict[str, str]:
        from app.creators.receive import read_receive_method

        method = await read_receive_method(self._db, self._settings, creator)
        if method is None:
            raise AppError(code=ErrorCode.MARKET_RECEIVE_METHOD_REQUIRED)
        return method

    async def _apply_result(self, row: MarketRailOperation, result: RailResult) -> None:
        if result.status == RailStatus.PROCESSING:
            row.status = RailOperationStatus.PROCESSING
            await self._db.flush()
            return
        await self._finish(row, result.status, result.failure_reason)

    async def apply_rail_event(self, event: RailEvent) -> bool:
        """A verified webhook notice: finish the operation once."""
        with allow_cross_tenant("market escrow: rail webhook"):
            row = await self._db.scalar(
                sa.select(MarketRailOperation)
                .where(MarketRailOperation.provider_ref == event.provider_ref)
                .with_for_update()
            )
        if row is None or event.status == RailStatus.PROCESSING:
            return False
        return await self._finish(row, event.status, event.failure_reason)

    async def finish_by_hand(
        self, row: MarketRailOperation, *, reference: str | None = None, note: str | None = None
    ) -> None:
        """The manual rail's answer, from a person: sent with ``reference``, or sent back with
        a ``note`` the creator reads. The caller holds the row's lock."""
        if reference is not None:
            row.provider_ref = reference
            await self._finish(row, RailStatus.SUCCEEDED, None)
        else:
            row.note = note
            await self._finish(row, RailStatus.FAILED, "SENT_BACK")

    async def _finish(
        self, row: MarketRailOperation, status: RailStatus, failure: str | None
    ) -> bool:
        if row.status in (RailOperationStatus.SUCCEEDED, RailOperationStatus.FAILED):
            return False
        ok = status == RailStatus.SUCCEEDED
        row.status = RailOperationStatus.SUCCEEDED if ok else RailOperationStatus.FAILED
        row.failure_reason = None if ok else (failure or "RAIL_FAILED")[:80]
        row.completed_at = utc_now()
        with allow_cross_tenant("market escrow: rail operation result"):
            await self._db.flush()
        tenant = row.tenant_id
        kind = RailOperationKind(row.kind)
        if kind is RailOperationKind.DEPOSIT and ok:
            await self._ledger.post(
                EntryKind.DEPOSIT,
                f"deposit:{row.id}",
                deposit_lines(tenant, self.platform, row.amount_paisa),
                ref_type="market_rail_operation",
                ref_id=row.id,
            )
            await money_event(
                self._db, "DEPOSIT_RECEIVED", seller_tenant_id=tenant, operation_id=row.id
            )
            await self.after_funding(tenant)
        elif kind is RailOperationKind.PAYOUT:
            lines = (
                payout_paid_lines(tenant, self.platform, row.amount_paisa, row.fee_paisa)
                if ok
                else payout_failed_lines(tenant, row.amount_paisa)
            )
            await self._ledger.post(
                EntryKind.PAYOUT_PAID if ok else EntryKind.PAYOUT_FAILED,
                f"payout-done:{row.id}",
                lines,
                ref_type="market_rail_operation",
                ref_id=row.id,
            )
            if ok:
                await self._mark_paid_out(tenant)
            await money_event(
                self._db,
                "PAYOUT_PAID" if ok else "PAYOUT_FAILED",
                seller_tenant_id=None,
                creator_tenant_id=tenant,
                operation_id=row.id,
            )
        elif kind is RailOperationKind.REFUND and not ok:
            await self._ledger.post(
                EntryKind.REFUND_FAILED,
                f"refund-failed:{row.id}",
                refund_failed_lines(tenant, self.platform, row.amount_paisa),
                ref_type="market_rail_operation",
                ref_id=row.id,
            )
        return True

    async def _mark_paid_out(self, creator: uuid.UUID) -> None:
        """RELEASED → PAID_OUT, oldest first, within what payouts have paid so far."""
        from app.commissions.service import CommissionService

        with allow_cross_tenant("market escrow: the creator's released commissions"):
            paid = int(
                await self._db.scalar(
                    sa.select(
                        sa.func.coalesce(sa.func.sum(MarketRailOperation.amount_paisa), 0)
                    ).where(
                        MarketRailOperation.tenant_id == creator,
                        MarketRailOperation.kind == RailOperationKind.PAYOUT,
                        MarketRailOperation.status == RailOperationStatus.SUCCEEDED,
                    )
                )
                or 0
            )
            counted = int(
                await self._db.scalar(
                    sa.select(
                        sa.func.coalesce(sa.func.sum(MarketCommission.net_to_creator_paisa), 0)
                    ).where(
                        MarketCommission.creator_tenant_id == creator,
                        MarketCommission.state == CommissionState.PAID_OUT,
                    )
                )
                or 0
            )
            released = (
                await self._db.scalars(
                    sa.select(MarketCommission)
                    .where(
                        MarketCommission.creator_tenant_id == creator,
                        MarketCommission.state == CommissionState.RELEASED,
                    )
                    .order_by(MarketCommission.released_at)
                    .limit(5000)
                )
            ).all()
            budget = paid - counted
            mover = CommissionService(self._db, self._settings, actor=self._actor)
            for commission in released:
                if commission.net_to_creator_paisa > budget:
                    break
                budget -= commission.net_to_creator_paisa
                commission.settled_at = utc_now()
                await mover.move(
                    commission,
                    CommissionState.RELEASED,
                    CommissionState.PAID_OUT,
                    "PAYOUT_CONFIRMED",
                    key="payout",
                )

    # ----------------------------------------------------------- funding ---

    async def after_funding(self, seller: uuid.UUID) -> dict[str, int]:
        """New money: top up short reserves, retry releases and credits, resume listings."""
        from app.commissions.models import MarketCommissionAdjustment as Adjustment

        topped = released = credited = 0
        for commission in await self._escrow_open(seller):
            if commission.state == CommissionState.RELEASABLE:
                released += int(await self.release(commission))
            elif self._target(commission) > commission.reserved_paisa:
                topped += int(await self.reserve(commission) == 0)
        with allow_cross_tenant("market escrow: open credits"):
            rows = (
                await self._db.execute(
                    sa.select(Adjustment, MarketCommission)
                    .join(MarketCommission, MarketCommission.id == Adjustment.commission_id)
                    .where(
                        Adjustment.seller_tenant_id == seller,
                        Adjustment.state == "OPEN",
                        Adjustment.direction == AdjustmentDirection.CREDIT_CREATOR,
                        MarketCommission.settlement_mode == SettlementMode.ESCROW,
                    )
                    .order_by(Adjustment.created_at)
                    .limit(500)
                )
            ).all()
        for adjustment, commission in rows:
            credited += int(await self.apply_adjustment(adjustment, commission))
        if await self._shortfall(seller) == 0:
            await self._resume_listings(seller)
        return {"topped_up": topped, "released": released, "credited": credited}

    async def _funding_short(self, seller: uuid.UUID, commission: MarketCommission) -> None:
        from app.common.outbox import OutboxTopic, enqueue
        from app.market.contracts import ContractService
        from app.market.models import ListingStatus, MarketListing

        with allow_cross_tenant("market escrow: pause the seller's listings"):
            listings = (
                await self._db.scalars(
                    sa.select(MarketListing).where(
                        MarketListing.tenant_id == seller,
                        MarketListing.status == ListingStatus.ACTIVE,
                    )
                )
            ).all()
            for listing in listings:
                listing.status = ListingStatus.PAUSED
                listing.pause_reason = FUNDING_PAUSE_REASON
                await enqueue(
                    self._db,
                    OutboxTopic.MARKET_LISTING_CHANGED,
                    {"listing_id": str(listing.id)},
                    tenant_id=seller,
                )
                await ContractService(self._db, self._settings).listing_moved(
                    listing, ListingStatus.ACTIVE
                )
            await self._db.flush()
        await money_event(
            self._db,
            "FUNDING_PENDING",
            seller_tenant_id=seller,
            creator_tenant_id=commission.creator_tenant_id,
            commission_id=commission.id,
        )

    async def _resume_listings(self, seller: uuid.UUID) -> None:
        from app.common.outbox import OutboxTopic, enqueue
        from app.market.contracts import ContractService
        from app.market.models import ListingStatus, MarketListing

        with allow_cross_tenant("market escrow: resume the seller's listings"):
            listings = (
                await self._db.scalars(
                    sa.select(MarketListing).where(
                        MarketListing.tenant_id == seller,
                        MarketListing.status == ListingStatus.PAUSED,
                        MarketListing.pause_reason == FUNDING_PAUSE_REASON,
                    )
                )
            ).all()
            for listing in listings:
                listing.status = ListingStatus.ACTIVE
                listing.pause_reason = None
                await enqueue(
                    self._db,
                    OutboxTopic.MARKET_LISTING_CHANGED,
                    {"listing_id": str(listing.id)},
                    tenant_id=seller,
                )
                await ContractService(self._db, self._settings).listing_moved(
                    listing, ListingStatus.PAUSED
                )
            await self._db.flush()

    async def publish_problem(self, seller: uuid.UUID) -> str | None:
        """ESCROW: a listing needs ``MARKET_MIN_WALLET_TO_PUBLISH_PAISA`` in the wallet."""
        from app.market_ledger.modes import settlement_mode_for

        if await settlement_mode_for(self._db, self._settings, seller) != SettlementMode.ESCROW:
            return None
        wallet = await self._ledger.balance(seller, AccountKind.SELLER_WALLET)
        if wallet < self._settings.market_min_wallet_to_publish_paisa:
            return "wallet_low"
        return None

    # ------------------------------------------------------------- recon ---

    async def recon(self, day: date) -> MarketReconRun:
        """The rail's succeeded operations of ``day`` against ours (§8, 06:00)."""
        from datetime import timedelta

        from app.core.clock import ensure_utc

        rail = self.rail()
        key = day.isoformat()
        existing = await self._db.scalar(
            sa.select(MarketReconRun).where(
                MarketReconRun.rail == rail.name, MarketReconRun.day == key
            )
        )
        if existing is not None:
            return existing
        lines = await rail.statement(day) if rail.manifest.supports("statement") else []
        theirs = {line.provider_ref: line.amount_paisa for line in lines}
        start = ensure_utc(datetime(day.year, day.month, day.day)) - timedelta(hours=6)
        with allow_cross_tenant("market recon: every operation of the day"):
            rows = (
                await self._db.execute(
                    sa.select(
                        MarketRailOperation.provider_ref,
                        # What the rail was told to move: a payout's fee never left us.
                        MarketRailOperation.amount_paisa - MarketRailOperation.fee_paisa,
                    ).where(
                        MarketRailOperation.rail == rail.name,
                        MarketRailOperation.status == RailOperationStatus.SUCCEEDED,
                        MarketRailOperation.provider_ref.is_not(None),
                        MarketRailOperation.completed_at >= start,
                        MarketRailOperation.completed_at < start + timedelta(days=1),
                    )
                )
            ).all()
        ours = {str(ref): int(amount) for ref, amount in rows}
        mismatches: list[dict[str, Any]] = [
            {"provider_ref": ref, "rail_paisa": theirs.get(ref), "ledger_paisa": ours.get(ref)}
            for ref in sorted(set(theirs) | set(ours))
            if theirs.get(ref) != ours.get(ref)
        ]
        run = MarketReconRun(
            rail=rail.name,
            day=key,
            status="OK" if not mismatches else "MISMATCH",
            rail_total_paisa=sum(theirs.values()),
            ledger_total_paisa=sum(ours.values()),
            mismatches=mismatches[:200],
            ran_at=utc_now(),
        )
        self._db.add(run)
        await self._db.flush()
        if mismatches:
            log.error(
                "market rail recon mismatch",
                extra={"rail": rail.name, "day": key, "mismatches": len(mismatches)},
            )
        return run


async def market_ledger_recon(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 ``market_ledger_recon`` (06:00 BDT, ESCROW): yesterday's rail statement."""
    from datetime import timedelta

    from app.common.feature_flags import FeatureFlagService, FlagKey
    from app.core.config import get_settings
    from app.db.session import system_session
    from app.payment_rails.registry import rail_for

    settings = get_settings()
    if rail_for(settings) is None:
        return {"skipped": "no_rail"}
    async with system_session("market: rail recon") as db:
        if not await FeatureFlagService(db).is_enabled(FlagKey.MARKET_ESCROW_ENABLED):
            return {"skipped": "escrow_off"}
        run = await EscrowService(db, settings).recon(business_date() - timedelta(days=1))
        return {"status": run.status, "mismatches": len(run.mismatches)}
