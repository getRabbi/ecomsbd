"""Money routes (V5 §7, Phase M4): statements, fee invoices, wallet, payouts,
the creator's receive method, ledger history and disputes.

* ``creator_router`` (CREATOR): receive method, balance and withdrawals
  (ESCROW), Received / Not received on a statement.
* ``seller_router`` (SELLER, ``market_enabled``): Mark paid, fee invoices and
  their TrxID payment, wallet deposits and refunds (ESCROW).
* ``shared_router`` (both): statements, the money summary, ledger history,
  disputes.

Money reads need ``market.money`` in a shop; actions need ``market.money`` on
both sides. Disputes: open and answer with ``market.manage`` or
``market.money``; opening needs ``market_disputes_enabled``, except "I was not paid" for a
payment the seller marked as sent: silence can settle that one.

A seller sees the creator's receive method only on that seller's own DIRECT
statements (§3.13); a creator never sees the seller's platform fee.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine, Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import (
    DbSession,
    DistributionChannelDep,
    Principal,
    SettingsDep,
    get_tenant_principal,
)
from app.api.v1.billing_online import WebSession
from app.api.v1.market import market_access
from app.commissions.models import MarketCommission
from app.common.audit import AuditAction, record_audit
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import business_date, ensure_utc, utc_now
from app.core.config import Settings
from app.core.errors import ErrorCode, ForbiddenError, NotFoundError
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.disputes.models import (
    OPEN_DISPUTE_STATES,
    MarketDispute,
    MarketDisputeEvent,
)
from app.disputes.service import DisputeService
from app.hires.models import HireMilestone, MilestoneKind, MilestoneState
from app.market.analytics import day_from_number, dhaka_day, dhaka_day_number, dialect_of
from app.market.images import image_urls
from app.market_ledger.escrow import EscrowService
from app.market_ledger.fees import FeeInvoiceService, month_bounds
from app.market_ledger.models import (
    AccountKind,
    FeeInvoiceState,
    MarketFeeInvoice,
    MarketRailOperation,
    MarketStatement,
    RailOperationKind,
    RailOperationStatus,
    SettlementMode,
    StatementState,
)
from app.market_ledger.modes import settlement_mode_for
from app.market_ledger.owed import Owed, days_late, owed, split
from app.market_ledger.service import LedgerService
from app.market_ledger.statements import (
    MAX_PROOF_BYTES,
    StatementService,
    confirms_at,
    has_proof,
    reports_open_since,
)
from app.tenants.models import TenantKind
from app.tenants.roles import Permission

seller_router = APIRouter(prefix="/market", tags=["market-money"])
creator_router = APIRouter(prefix="/market", tags=["market-money"])
shared_router = APIRouter(prefix="/market", tags=["market-money"])

Viewer = Annotated[Principal, Depends(market_access(Permission.MARKET_VIEW))]
Money = Annotated[Principal, Depends(market_access(Permission.MARKET_MONEY))]


def _money_reader() -> Callable[..., Coroutine[Any, Any, Principal]]:
    """A shop's money people; anyone in a creator workspace (their own money)."""

    async def _dependency(
        principal: Annotated[Principal, Depends(get_tenant_principal)], db: DbSession
    ) -> Principal:
        creator = principal.tenant_kind == str(TenantKind.CREATOR)
        needed = Permission.MARKET_VIEW if creator else Permission.MARKET_MONEY
        return await market_access(needed)(principal, db)

    return _dependency


def _dispute_actor() -> Callable[..., Coroutine[Any, Any, Principal]]:
    async def _dependency(
        principal: Annotated[Principal, Depends(get_tenant_principal)], db: DbSession
    ) -> Principal:
        principal = await market_access(Permission.MARKET_VIEW)(principal, db)
        if not (principal.can(Permission.MARKET_MANAGE) or principal.can(Permission.MARKET_MONEY)):
            raise ForbiddenError("Your role does not allow disputes")
        return principal

    return _dependency


MoneyViewer = Annotated[Principal, Depends(_money_reader())]
DisputeActor = Annotated[Principal, Depends(_dispute_actor())]


def _is_creator(principal: Principal) -> bool:
    return principal.tenant_kind == str(TenantKind.CREATOR)


def _statements(
    db: DbSession,
    settings: SettingsDep,
    principal: Annotated[Principal, Depends(get_tenant_principal)],
) -> StatementService:
    return StatementService(db, settings, actor=str(principal.user_id or "SYSTEM"))


def _disputes(
    db: DbSession,
    settings: SettingsDep,
    principal: Annotated[Principal, Depends(get_tenant_principal)],
) -> DisputeService:
    return DisputeService(db, settings, actor=str(principal.user_id or "SYSTEM"))


def _escrow(
    db: DbSession,
    settings: SettingsDep,
    principal: Annotated[Principal, Depends(get_tenant_principal)],
) -> EscrowService:
    return EscrowService(db, settings, actor=str(principal.user_id or "SYSTEM"))


Statements = Annotated[StatementService, Depends(_statements)]
Disputes = Annotated[DisputeService, Depends(_disputes)]
Escrow = Annotated[EscrowService, Depends(_escrow)]


# ----------------------------------------------------------------- views ---


def _statement_view(
    row: MarketStatement, *, seller: bool, since: datetime | None = None
) -> dict[str, Any]:
    view: dict[str, Any] = {
        "id": row.id,
        "seller_tenant_id": row.seller_tenant_id,
        "creator_tenant_id": row.creator_tenant_id,
        "period_start": row.period_start,
        "period_end": row.period_end,
        "commission_count": row.commission_count,
        "gross_paisa": row.gross_paisa,
        "credit_paisa": row.credit_paisa,
        "clawback_paisa": row.clawback_paisa,
        "amount_paisa": row.amount_paisa,
        "tds_paisa": row.tds_paisa,
        "state": row.state,
        "trx_ref": row.trx_ref,
        "marked_at": row.marked_at,
        "confirmed_at": row.confirmed_at,
        "settled_reason": row.settled_reason,
        "due_at": row.due_at,
        "overdue_at": row.overdue_at,
        "created_at": row.created_at,
        # Said nothing by then: it counts as received. ``None``: it waits for an answer.
        "check_until": (
            confirms_at(row.marked_at, since, proof=has_proof(row.trx_ref, row.proof_key))
            if row.state == StatementState.PAID_MARKED
            else None
        ),
    }
    if seller:
        view["days_late"] = (
            days_late(ensure_utc(row.due_at), utc_now())
            if row.state in (StatementState.OPEN, StatementState.OVERDUE)
            else 0
        )
        view["fee_paisa"] = row.fee_paisa
        view["fee_credit_paisa"] = row.fee_credit_paisa
        view["fee_discount_paisa"] = row.fee_discount_paisa
    return view


def _counterpart(name: str, handle: str | None) -> str:
    return f"{name} (@{handle})" if handle else name


async def _proof(settings: SettingsDep, row: MarketStatement, *, seller: bool) -> dict[str, Any]:
    """The seller's screenshot of the payment: theirs always, the creator's once it is sent."""
    if row.proof_key and (seller or row.marked_at is not None):
        urls = await image_urls(settings, [row.proof_key], limit=1)
        return {"proof": True, "proof_url": urls[0] if urls else None}
    return {"proof": False, "proof_url": None}


async def _creators(
    db: DbSession, settings: SettingsDep, ids: set[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """Who a shop pays: name, photo and where to, the number masked (D17)."""
    if not ids:
        return {}

    c = CreatorProfile
    with allow_cross_tenant("market money: the creators a shop pays, numbers masked"):
        found = (
            await db.execute(
                sa.select(
                    c.tenant_id,
                    c.display_name,
                    c.handle,
                    c.avatar_key,
                    c.receive_method_kind,
                    c.receive_method_masked,
                ).where(c.tenant_id.in_(ids))
            )
        ).all()
    out = {}
    for r in found:
        photo = await image_urls(settings, [r.avatar_key] if r.avatar_key else [], limit=1)
        out[r.tenant_id] = {
            "name": r.display_name,
            "handle": r.handle,
            "avatar_url": photo[0] if photo else None,
            "pay_to_kind": r.receive_method_kind,
            "pay_to_masked": r.receive_method_masked,
        }
    return out


async def _names(
    db: DbSession, rows: list[MarketStatement], *, seller: bool
) -> dict[uuid.UUID, str]:
    from app.market.models import SellerMarketSettings
    from app.tenants.models import Tenant

    ids = {r.creator_tenant_id if seller else r.seller_tenant_id for r in rows}
    if not ids:
        return {}
    with allow_cross_tenant("market money: counterpart names"):
        if seller:
            found = (
                await db.execute(
                    sa.select(
                        CreatorProfile.tenant_id, CreatorProfile.display_name, CreatorProfile.handle
                    ).where(CreatorProfile.tenant_id.in_(ids))
                )
            ).all()
            return {t: _counterpart(name, handle) for t, name, handle in found}
        public: dict[uuid.UUID, str | None] = {}
        for tenant, public_name in (
            await db.execute(
                sa.select(SellerMarketSettings.tenant_id, SellerMarketSettings.public_name).where(
                    SellerMarketSettings.tenant_id.in_(ids)
                )
            )
        ).all():
            public[tenant] = public_name
        names: dict[uuid.UUID, str] = {}
        for tenant, tenant_name in (
            await db.execute(sa.select(Tenant.id, Tenant.name).where(Tenant.id.in_(ids)))
        ).all():
            names[tenant] = tenant_name
    return {t: public.get(t) or names.get(t) or "" for t in ids}


def _invoice_view(row: MarketFeeInvoice) -> dict[str, Any]:
    return {
        "id": row.id,
        "month": row.month,
        "fees_paisa": row.fees_paisa,
        # Already taken off the fees; the cleared part of it is inside the credits.
        "discount_paisa": row.discount_paisa,
        "credits_paisa": row.credits_paisa,
        "promo_credit_paisa": row.promo_credit_paisa,
        "amount_paisa": row.amount_paisa,
        "state": row.state,
        "issued_at": row.issued_at,
        "due_at": row.due_at,
        "paid_at": row.paid_at,
        "payment_submission_id": row.payment_submission_id,
    }


def _operation_view(row: MarketRailOperation) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "status": row.status,
        "amount_paisa": row.amount_paisa,
        "fee_bps": row.fee_bps,
        "fee_paisa": row.fee_paisa,
        "net_paisa": row.amount_paisa - row.fee_paisa,
        "redirect_url": row.redirect_url if row.status != "SUCCEEDED" else None,
        "failure_reason": row.failure_reason,
        "created_at": row.created_at,
        "completed_at": row.completed_at,
        # A withdrawal: where it went, the sender's reference, and why it came back.
        "destination": row.destination_masked,
        "trx_ref": row.provider_ref
        if row.kind == RailOperationKind.PAYOUT and row.status == RailOperationStatus.SUCCEEDED
        else None,
        "note": row.note,
    }


async def _dispute_view(
    db: DbSession, settings: SettingsDep, row: MarketDispute, tenant_id: uuid.UUID, *, events: bool
) -> dict[str, Any]:
    side = DisputeService.side_of(row, tenant_id)
    view: dict[str, Any] = {
        "id": row.id,
        "kind": row.kind,
        "state": row.state,
        "outcome": row.outcome,
        "opened_by_side": row.opened_by_side,
        "mine": row.opened_by_side == str(side),
        "support_opened": row.support_opened,
        "commission_id": row.commission_id,
        "statement_id": row.statement_id,
        "contract_id": row.contract_id,
        "summary": row.summary,
        "respond_by": row.respond_by,
        "responded_at": row.responded_at,
        "escalated_at": row.escalated_at,
        "resolved_at": row.resolved_at,
        "resolution_note": row.resolution_note,
        "adjustment_direction": row.adjustment_direction,
        "adjustment_paisa": row.adjustment_paisa,
        "created_at": row.created_at,
    }
    if events:
        rows = (
            await db.scalars(
                sa.select(MarketDisputeEvent)
                .where(MarketDisputeEvent.dispute_id == row.id)
                .order_by(MarketDisputeEvent.created_at)
            )
        ).all()
        view["events"] = [
            {
                "id": e.id,
                "kind": e.kind,
                "actor_side": e.actor_side,
                "mine": e.actor_side == str(side),
                "body": e.body,
                "images": await image_urls(settings, e.attachments, limit=5),
                "created_at": e.created_at,
            }
            for e in rows
        ]
    return view


# --------------------------------------------------------- creator routes ---


class ReceiveMethodPayload(BaseModel):
    kind: str = Field(pattern="^(BKASH|NAGAD|BANK)$")
    number: str | None = Field(default=None, max_length=20)
    bank_name: str | None = Field(default=None, max_length=80)
    account_name: str | None = Field(default=None, max_length=80)
    account_number: str | None = Field(default=None, max_length=30)
    branch: str | None = Field(default=None, max_length=80)


def _receive_view(profile: CreatorProfile | None) -> dict[str, Any]:
    return {
        "set": bool(profile and profile.receive_method_enc),
        "kind": profile.receive_method_kind if profile else None,
        "masked": profile.receive_method_masked if profile else None,
        "changed_at": profile.receive_method_changed_at if profile else None,
    }


@creator_router.get("/creator/receive-method", summary="Where you receive money (masked)")
async def get_receive_method(principal: Viewer, db: DbSession) -> dict[str, Any]:
    profile = await db.scalar(
        sa.select(CreatorProfile).where(CreatorProfile.tenant_id == principal.require_tenant())
    )
    return _receive_view(profile)


@creator_router.put("/creator/receive-method", summary="Set where you receive money")
async def put_receive_method(
    payload: ReceiveMethodPayload, principal: Money, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    from app.creators.receive import set_receive_method

    profile = await set_receive_method(
        db, settings, principal.require_tenant(), payload.model_dump()
    )
    return _receive_view(profile)


class PayoutPayload(BaseModel):
    amount_paisa: int | None = Field(default=None, gt=0)
    request_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9\-_]+$")
    #: The fee the creator was shown. Another fee today: 409 ``fee_changed``, nothing sent.
    expected_fee_paisa: int | None = Field(default=None, ge=0)


@creator_router.post("/payout-requests", status_code=201, summary="Withdraw (ESCROW)")
async def request_payout(
    payload: PayoutPayload, principal: Money, escrow: Escrow
) -> dict[str, Any]:
    row = await escrow.request_payout(
        principal.require_tenant(),
        payload.amount_paisa,
        key=payload.request_key,
        expected_fee=payload.expected_fee_paisa,
    )
    return _operation_view(row)


@creator_router.post("/statements/{statement_id}/received", summary="I received this payment")
async def statement_received(
    statement_id: uuid.UUID, principal: Money, statements: Statements
) -> dict[str, Any]:
    row = await statements.confirm_received(
        statement_id, principal.require_tenant(), principal.user_id
    )
    return _statement_view(row, seller=False)


class NotReceivedPayload(BaseModel):
    summary: str = Field(min_length=3, max_length=1000)


@creator_router.post(
    "/statements/{statement_id}/not-received", status_code=201, summary="I was not paid (a dispute)"
)
async def statement_not_received(
    statement_id: uuid.UUID,
    payload: NotReceivedPayload,
    principal: Money,
    db: DbSession,
    settings: SettingsDep,
    statements: Statements,
    disputes: Disputes,
) -> dict[str, Any]:
    statement = await statements.get(statement_id)
    if statement.state in (StatementState.OPEN, StatementState.OVERDUE):
        # Nothing was marked as sent, so nothing can settle by itself: an ordinary dispute.
        await _require_disputes(db)
    row = await disputes.open(
        principal.require_tenant(),
        kind="NON_PAYMENT",
        summary=payload.summary,
        user_id=principal.user_id,
        statement_id=statement_id,
    )
    return await _dispute_view(db, settings, row, principal.require_tenant(), events=False)


# ---------------------------------------------------------- seller routes ---


class MarkPaidPayload(BaseModel):
    #: The column holds 40 (R2 F4: the web sends "bKash 8N7A…"); longer was a 500.
    trx_ref: str | None = Field(default=None, max_length=40)
    #: Correct the TrxID of a payment that is already marked as sent.
    change: bool = False


@seller_router.post("/statements/{statement_id}/mark-paid", summary="I paid this creator")
async def statement_mark_paid(
    statement_id: uuid.UUID,
    payload: MarkPaidPayload,
    principal: Money,
    statements: Statements,
    db: DbSession,
    settings: SettingsDep,
) -> dict[str, Any]:
    row = await statements.mark_paid(
        statement_id,
        principal.require_tenant(),
        principal.user_id,
        payload.trx_ref,
        change=payload.change,
    )
    since = await reports_open_since(db)
    return _statement_view(row, seller=True, since=since) | await _proof(settings, row, seller=True)


@seller_router.post(
    "/statements/{statement_id}/proof",
    status_code=201,
    summary="A screenshot of the payment (optional)",
)
async def statement_proof(
    statement_id: uuid.UUID,
    principal: Money,
    statements: Statements,
    db: DbSession,
    settings: SettingsDep,
    image: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    content = await image.read(MAX_PROOF_BYTES + 1)
    row = await statements.add_proof(statement_id, principal.require_tenant(), content)
    since = await reports_open_since(db)
    return _statement_view(row, seller=True, since=since) | await _proof(settings, row, seller=True)


@seller_router.get("/fee-invoices", summary="Monthly marketplace fee invoices")
async def fee_invoices(
    principal: Money,
    db: DbSession,
    settings: SettingsDep,
    channel: DistributionChannelDep,
    web: WebSession,
) -> dict[str, Any]:
    from app.billing.manual_payments import ManualPaymentService, PaymentPurpose
    from app.billing.online_payments import OnlinePaymentService

    rows = (
        await db.scalars(
            sa.select(MarketFeeInvoice)
            .where(MarketFeeInvoice.tenant_id == principal.require_tenant())
            .order_by(MarketFeeInvoice.month.desc())
            .limit(24)
        )
    ).all()
    manual = await ManualPaymentService(db, settings=settings).availability(
        principal.require_tenant(), channel, purpose=PaymentPurpose.MARKET_FEE
    )
    return {
        "items": [_invoice_view(r) for r in rows],
        "running": await FeeInvoiceService(db, settings).running(
            principal.require_tenant(), parts=True
        ),
        "manual": {"available": manual.available},
        "online": await OnlinePaymentService(db, settings).offer(
            principal.require_tenant(), PaymentPurpose.MARKET_FEE, web=web
        ),
    }


class FeePaymentPayload(BaseModel):
    method: str = Field(max_length=10)
    payer_number: str = Field(max_length=20)
    trx_id: str = Field(max_length=40)


@seller_router.post(
    "/fee-invoices/{invoice_id}/pay", status_code=201, summary="Pay a fee invoice with a TrxID"
)
async def pay_fee_invoice(
    invoice_id: uuid.UUID,
    payload: FeePaymentPayload,
    principal: Money,
    db: DbSession,
    settings: SettingsDep,
    channel: DistributionChannelDep,
) -> dict[str, Any]:
    from app.api.v1.billing import manual_payment_response
    from app.billing.manual_payments import ManualPaymentService

    row, _created = await ManualPaymentService(db, settings=settings).submit_fee(
        tenant_id=principal.require_tenant(),
        actor_id=principal.user_id,
        channel=channel,
        invoice_id=invoice_id,
        method=payload.method,
        payer_number=payload.payer_number,
        trx_id=payload.trx_id,
    )
    invoice = await db.get(MarketFeeInvoice, invoice_id)
    return {
        "payment": manual_payment_response(row).model_dump(mode="json"),
        "invoice": _invoice_view(invoice) if invoice else None,
    }


class AmountPayload(BaseModel):
    amount_paisa: int = Field(gt=0, le=100_000_000_00)
    request_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9\-_]+$")


@seller_router.get("/wallet", summary="The shop's wallet for creators, and how to fill it")
async def wallet(
    principal: Money, db: DbSession, settings: SettingsDep, escrow: Escrow, web: WebSession
) -> dict[str, Any]:
    from app.billing.manual_payments import PaymentPurpose
    from app.billing.online_payments import OnlinePaymentService
    from app.market_ledger.wallet import MAX_TOP_UP, MIN_TOP_UP

    tenant = principal.require_tenant()
    return {
        **await escrow.seller_view(tenant),
        "min_top_up_paisa": MIN_TOP_UP,
        "max_top_up_paisa": MAX_TOP_UP,
        "online": await OnlinePaymentService(db, settings).offer(
            tenant, PaymentPurpose.MARKET_WALLET, web=web
        ),
    }


@seller_router.post("/deposits", status_code=201, summary="Add money to the wallet (ESCROW)")
async def deposit(payload: AmountPayload, principal: Money, escrow: Escrow) -> dict[str, Any]:
    row = await escrow.deposit(
        principal.require_tenant(), payload.amount_paisa, key=payload.request_key
    )
    return _operation_view(row)


@seller_router.post("/wallet/refunds", status_code=201, summary="Take wallet money back (ESCROW)")
async def refund(payload: AmountPayload, principal: Money, escrow: Escrow) -> dict[str, Any]:
    row = await escrow.request_refund(
        principal.require_tenant(), payload.amount_paisa, key=payload.request_key
    )
    return _operation_view(row)


# ---------------------------------------------------------- shared routes ---


@shared_router.get("/money/summary", summary="Money at a glance (mode, due, overdue, balances)")
async def money_summary(
    principal: MoneyViewer, db: DbSession, settings: SettingsDep, escrow: Escrow
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    creator = _is_creator(principal)
    column = MarketStatement.creator_tenant_id if creator else MarketStatement.seller_tenant_id
    rows = (
        await db.execute(
            sa.select(
                MarketStatement.state,
                sa.func.count(),
                sa.func.coalesce(sa.func.sum(MarketStatement.amount_paisa), 0),
            )
            .where(column == tenant_id)
            .group_by(MarketStatement.state)
        )
    ).all()
    states = {state: {"count": int(n), "amount_paisa": int(total)} for state, n, total in rows}
    escrow_on = await FeatureFlagService(db).is_enabled(FlagKey.MARKET_ESCROW_ENABLED)
    summary: dict[str, Any] = {
        "statements": states,
        "disputes_enabled": await FeatureFlagService(db).is_enabled(
            FlagKey.MARKET_DISPUTES_ENABLED
        ),
        "escrow_enabled": escrow_on,
        "statement_due_days": settings.market_statement_due_days,
    }
    if creator:
        summary |= await escrow.creator_side(tenant_id)
        summary["balance"] = await escrow.creator_view(tenant_id)
        profile = await db.scalar(
            sa.select(CreatorProfile).where(CreatorProfile.tenant_id == tenant_id)
        )
        summary["receive_method"] = _receive_view(profile)
    else:
        summary |= await seller_summary(db, settings, escrow, tenant_id, await owed(db, tenant_id))
    return summary


async def seller_summary(
    db: DbSession,
    settings: Settings,
    escrow: EscrowService,
    tenant_id: uuid.UUID,
    unpaid: Sequence[Owed],
) -> dict[str, Any]:
    """What a shop owes (``unpaid``: its rows, already read), what it paid, and its bill."""
    from app.market_ledger.statements import overdue_clause

    mode = await settlement_mode_for(db, settings, tenant_id)
    # One round trip for both (Q-9): what is still to pay, and whether any of it is late.
    with allow_cross_tenant("market money: the shop's own open fees and overdue check"):
        count, total, overdue = (
            await db.execute(
                sa.select(
                    sa.func.count(),
                    sa.func.coalesce(sa.func.sum(MarketFeeInvoice.amount_paisa), 0),
                    overdue_clause(tenant_id),
                ).where(
                    MarketFeeInvoice.tenant_id == tenant_id,
                    MarketFeeInvoice.state != FeeInvoiceState.PAID,
                )
            )
        ).one()
    now = utc_now()
    return {
        "settlement_mode": str(mode),
        **(
            {"wallet": await escrow.seller_view(tenant_id)} if mode == SettlementMode.ESCROW else {}
        ),
        "fee_invoices_open": {"count": int(count), "amount_paisa": int(total)},
        "overdue": bool(overdue),
        **split(unpaid, now),
        "paid": await _paid_by_week(db, tenant_id, now),
        "fee_invoice": await _unpaid_bill(db, tenant_id, now) if count else None,
    }


PAID_WEEKS = 12


async def _paid_by_week(db: DbSession, seller: uuid.UUID, now: datetime) -> dict[str, Any]:
    """D16: what the shop said it sent, per week of Dhaka days (a week starts on Friday, when
    the payment lists close), and this month. Weekly payments and paid jobs together."""
    today = dhaka_day_number(now)
    this_week = today - (day_from_number(today).weekday() - 4) % 7
    first = this_week - 7 * (PAID_WEEKS - 1)
    month = dhaka_day_number(month_bounds(business_date(at=now).strftime("%Y-%m"))[0])
    since = datetime.fromtimestamp(min(first, month) * 86_400, UTC) - timedelta(hours=6)
    dialect = dialect_of(db)

    def per_day(at: Any, amount: Any, *where: Any) -> Any:
        day = dhaka_day(at, dialect).label("day")
        return (
            sa.select(day, sa.func.sum(amount).label("amount")).where(at >= since, *where)
        ).group_by(day)

    # A creator may say "I got it" before the shop marks it: that day counts then.
    sent = sa.func.coalesce(MarketStatement.marked_at, MarketStatement.confirmed_at)
    job_sent = sa.func.coalesce(HireMilestone.marked_at, HireMilestone.confirmed_at)
    rows = (
        await db.execute(
            sa.union_all(
                per_day(
                    sent,
                    MarketStatement.amount_paisa,
                    MarketStatement.seller_tenant_id == seller,
                ),
                per_day(
                    job_sent,
                    HireMilestone.amount_paisa,
                    HireMilestone.seller_tenant_id == seller,
                    HireMilestone.kind != str(MilestoneKind.RETURN),
                    HireMilestone.state.in_(
                        [str(MilestoneState.MARKED), str(MilestoneState.CONFIRMED)]
                    ),
                ),
            )
        )
    ).all()
    weeks = [0] * PAID_WEEKS
    this_month = 0
    for day, amount in rows:
        if int(day) >= first:
            weeks[min((int(day) - first) // 7, PAID_WEEKS - 1)] += int(amount)
        if int(day) >= month:
            this_month += int(amount)
    return {
        "weeks": [
            {"start": day_from_number(first + 7 * i).isoformat(), "amount_paisa": amount}
            for i, amount in enumerate(weeks)
        ],
        "total_paisa": sum(weeks),
        "month_paisa": this_month,
    }


async def _unpaid_bill(db: DbSession, seller: uuid.UUID, now: datetime) -> dict[str, Any] | None:
    """The ecomsbd bill that is due first."""
    row = await db.scalar(
        sa.select(MarketFeeInvoice)
        .where(MarketFeeInvoice.tenant_id == seller, MarketFeeInvoice.state != FeeInvoiceState.PAID)
        .order_by(MarketFeeInvoice.due_at)
        .limit(1)
    )
    if row is None:
        return None
    # A payment that waits for our check is not late.
    open_bill = row.state == FeeInvoiceState.OPEN
    return _invoice_view(row) | {
        "days_late": days_late(ensure_utc(row.due_at), now) if open_bill else 0
    }


@shared_router.get("/statements", summary="Weekly statements (DIRECT)")
async def list_statements(
    principal: MoneyViewer,
    db: DbSession,
    settings: SettingsDep,
    state: Annotated[str | None, Query(description="One state, or several with commas")] = None,
    offset: int = Query(default=0, ge=0, le=5000),
) -> dict[str, Any]:
    stmt = sa.select(MarketStatement)
    if state:
        stmt = stmt.where(MarketStatement.state.in_(state.upper().split(",")))
    rows = list(
        (
            await db.scalars(
                stmt.order_by(MarketStatement.period_end.desc(), MarketStatement.id)
                .offset(offset)
                .limit(51)
            )
        ).all()
    )
    seller = not _is_creator(principal)
    people = (
        await _creators(db, settings, {r.creator_tenant_id for r in rows[:50]}) if seller else {}
    )
    names = {} if seller else await _names(db, rows[:50], seller=False)
    marked = any(row.state == StatementState.PAID_MARKED for row in rows[:50])
    since = await reports_open_since(db) if marked else None
    items = []
    for row in rows[:50]:
        view = _statement_view(row, seller=seller, since=since)
        view |= await _proof(settings, row, seller=seller)
        if seller:
            who = people.get(row.creator_tenant_id)
            view["creator"] = who
            view["counterpart"] = _counterpart(who["name"], who["handle"]) if who else ""
        else:
            view["counterpart"] = names.get(row.seller_tenant_id, "")
        items.append(view)
    return {"items": items, "next_offset": offset + 50 if len(rows) > 50 else None}


@shared_router.get("/statements/{statement_id}", summary="One statement with its commissions")
async def get_statement(
    statement_id: uuid.UUID,
    principal: MoneyViewer,
    db: DbSession,
    settings: SettingsDep,
    number: Annotated[
        bool, Query(description="Where to send the money, in full. Each look is logged.")
    ] = True,
) -> dict[str, Any]:
    from app.attribution.models import MarketOrderAttribution
    from app.market.models import MarketListing

    row = await db.get(MarketStatement, statement_id)
    if row is None:
        raise NotFoundError("Statement not found")
    seller = not _is_creator(principal)
    since = await reports_open_since(db) if row.state == StatementState.PAID_MARKED else None
    view = _statement_view(row, seller=seller, since=since)
    view |= await _proof(settings, row, seller=seller)
    view["counterpart"] = (await _names(db, [row], seller=seller)).get(
        row.creator_tenant_id if seller else row.seller_tenant_id, ""
    )
    commissions = (
        await db.scalars(
            sa.select(MarketCommission)
            .where(MarketCommission.statement_id == row.id)
            .order_by(MarketCommission.releasable_at)
        )
    ).all()
    orders: dict[uuid.UUID, Any] = {}
    if commissions:
        with allow_cross_tenant("market money: the product of each order on a payment"):
            for found in (
                await db.execute(
                    sa.select(
                        MarketOrderAttribution.id,
                        MarketOrderAttribution.order_number,
                        MarketListing.title_en,
                        MarketListing.title_bn,
                    )
                    .outerjoin(MarketListing, MarketListing.id == MarketOrderAttribution.listing_id)
                    .where(MarketOrderAttribution.id.in_({c.attribution_id for c in commissions}))
                )
            ).all():
                orders[found.id] = found
    view["commissions"] = [
        {
            "id": c.id,
            "order_number": getattr(orders.get(c.attribution_id), "order_number", None),
            "title_en": getattr(orders.get(c.attribution_id), "title_en", None),
            "title_bn": getattr(orders.get(c.attribution_id), "title_bn", None),
            # The parcel arrived: the day the commission was earned.
            "earned_at": c.earned_at,
            "net_to_creator_paisa": c.net_to_creator_paisa,
            "state": c.state,
            **({"fee_paisa": c.fee_paisa} if seller else {}),
        }
        for c in commissions
    ]
    if seller and row.clawback_paisa:
        view["taken_off"] = await _taken_off(db, row.id)
    if seller and number and row.state != StatementState.SETTLED:
        # §3.13: the receive number on this seller's own statement, to pay it (D17: logged).
        from app.creators.receive import read_receive_method

        view["pay_to"] = await read_receive_method(db, settings, row.creator_tenant_id)
        if view["pay_to"]:
            await record_audit(
                db,
                AuditAction.MARKET_PAYOUT_NUMBER_VIEWED,
                entity_type="market_statement",
                entity_id=row.id,
            )
    open_dispute = await db.scalar(
        sa.select(MarketDispute.id).where(
            MarketDispute.statement_id == row.id, MarketDispute.state.in_(OPEN_DISPUTE_STATES)
        )
    )
    view["open_dispute_id"] = open_dispute
    view["payout_note"] = await _payout_note(db, row.seller_tenant_id)
    return view


async def _taken_off(db: DbSession, statement_id: uuid.UUID) -> list[dict[str, Any]]:
    """Why a payment is smaller than its orders: what came back after it was paid."""
    from app.attribution.models import MarketOrderAttribution
    from app.commissions.models import AdjustmentDirection, MarketCommissionAdjustment
    from app.market.models import MarketListing

    a, c, o = MarketCommissionAdjustment, MarketCommission, MarketOrderAttribution
    with allow_cross_tenant("market money: the orders behind a smaller payment"):
        found = await db.execute(
            sa.select(
                a.kind,
                a.applied_paisa,
                a.created_at,
                o.order_number,
                MarketListing.title_en,
                MarketListing.title_bn,
            )
            .join(c, c.id == a.commission_id)
            .outerjoin(o, o.id == c.attribution_id)
            .outerjoin(MarketListing, MarketListing.id == o.listing_id)
            .where(
                a.statement_id == statement_id,
                a.direction == AdjustmentDirection.DEBIT_CREATOR,
            )
            .order_by(a.created_at)
        )
    return [
        {
            # A return, or a problem that was decided for the shop.
            "returned": r.kind == "CLAWBACK",
            "amount_paisa": r.applied_paisa,
            "at": r.created_at,
            "order_number": r.order_number,
            "title_en": r.title_en,
            "title_bn": r.title_bn,
        }
        for r in found.all()
    ]


async def _payout_note(db: DbSession, seller_tenant_id: uuid.UUID) -> str | None:
    """Q-1 "Paying creators": the seller's note (how and when they pay), on the statement."""
    from app.market.models import SellerMarketSettings

    with allow_cross_tenant("market money: the seller's note on a statement"):
        return await db.scalar(
            sa.select(SellerMarketSettings.payout_note).where(
                SellerMarketSettings.tenant_id == seller_tenant_id
            )
        )


@shared_router.get("/ledger", summary="Your money lines (newest first)")
async def ledger_lines(
    principal: MoneyViewer,
    db: DbSession,
    offset: int = Query(default=0, ge=0, le=5000),
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    kinds = (
        (
            AccountKind.CREATOR_AVAILABLE,
            AccountKind.CREATOR_PENDING,
            AccountKind.CREATOR_RECEIVABLE,
            AccountKind.CREATOR_DUE,
        )
        if _is_creator(principal)
        else (AccountKind.SELLER_WALLET, AccountKind.SELLER_RESERVE, AccountKind.SELLER_PAYABLE)
    )
    ledger = LedgerService(db)
    return {
        "balances": await ledger.balances(tenant_id, kinds=kinds),
        "items": await ledger.history(tenant_id, kinds=kinds, limit=50, offset=offset),
    }


@shared_router.get("/rail-operations", summary="Deposits, refunds or withdrawals (ESCROW)")
async def rail_operations(principal: MoneyViewer, db: DbSession) -> dict[str, Any]:
    rows = (
        await db.scalars(
            sa.select(MarketRailOperation)
            .where(MarketRailOperation.tenant_id == principal.require_tenant())
            .order_by(MarketRailOperation.created_at.desc())
            .limit(50)
        )
    ).all()
    return {"items": [_operation_view(r) for r in rows]}


# --------------------------------------------------------------- disputes ---


async def _require_disputes(db: DbSession) -> None:
    if not await FeatureFlagService(db).is_enabled(FlagKey.MARKET_DISPUTES_ENABLED):
        raise ForbiddenError(
            code=ErrorCode.FEATURE_DISABLED, details={"feature": "market_disputes"}
        )


class DisputePayload(BaseModel):
    kind: str = Field(max_length=20)
    summary: str = Field(min_length=3, max_length=1000)
    commission_id: uuid.UUID | None = None
    statement_id: uuid.UUID | None = None
    contract_id: uuid.UUID | None = None


@shared_router.get("/disputes", summary="Disputes (yours and against you)")
async def list_disputes(
    principal: Viewer, db: DbSession, settings: SettingsDep, state: str | None = None
) -> dict[str, Any]:
    stmt = sa.select(MarketDispute)
    if state == "OPEN":
        stmt = stmt.where(MarketDispute.state.in_(OPEN_DISPUTE_STATES))
    elif state:
        stmt = stmt.where(MarketDispute.state == state.upper())
    rows = (await db.scalars(stmt.order_by(MarketDispute.created_at.desc()).limit(100))).all()
    tenant_id = principal.require_tenant()
    return {"items": [await _dispute_view(db, settings, r, tenant_id, events=False) for r in rows]}


@shared_router.post("/disputes", status_code=201, summary="Open a dispute")
async def open_dispute(
    payload: DisputePayload,
    principal: DisputeActor,
    db: DbSession,
    settings: SettingsDep,
    disputes: Disputes,
) -> dict[str, Any]:
    await _require_disputes(db)
    row = await disputes.open(
        principal.require_tenant(),
        kind=payload.kind,
        summary=payload.summary,
        user_id=principal.user_id,
        commission_id=payload.commission_id,
        statement_id=payload.statement_id,
        contract_id=payload.contract_id,
    )
    return await _dispute_view(db, settings, row, principal.require_tenant(), events=True)


@shared_router.get("/disputes/{dispute_id}", summary="One dispute with its events")
async def get_dispute(
    dispute_id: uuid.UUID, principal: Viewer, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    row = await db.get(MarketDispute, dispute_id)
    if row is None:
        raise NotFoundError("Dispute not found")
    return await _dispute_view(db, settings, row, principal.require_tenant(), events=True)


class DisputeEventPayload(BaseModel):
    action: str = Field(pattern="^(RESPOND|WITHDRAW|ESCALATE)$")
    body: str | None = Field(default=None, max_length=2000)


@shared_router.post(
    "/disputes/{dispute_id}/events", summary="Answer, withdraw or ask for mediation"
)
async def dispute_event(
    dispute_id: uuid.UUID,
    payload: DisputeEventPayload,
    principal: DisputeActor,
    db: DbSession,
    settings: SettingsDep,
    disputes: Disputes,
) -> dict[str, Any]:
    tenant_id = principal.require_tenant()
    if payload.action == "RESPOND":
        row = await disputes.respond(dispute_id, tenant_id, principal.user_id, payload.body or "")
    elif payload.action == "WITHDRAW":
        row = await disputes.withdraw(dispute_id, tenant_id, principal.user_id)
    else:
        row = await disputes.escalate(dispute_id, tenant_id)
    return await _dispute_view(db, settings, row, tenant_id, events=True)


@shared_router.post(
    "/disputes/{dispute_id}/evidence",
    status_code=201,
    summary="Add an image (≤ 5 MB, 5 per dispute)",
)
async def dispute_evidence(
    dispute_id: uuid.UUID,
    principal: DisputeActor,
    db: DbSession,
    settings: SettingsDep,
    disputes: Disputes,
    image: Annotated[UploadFile, File()],
    note: str | None = Query(default=None, max_length=500),
) -> dict[str, Any]:
    from app.disputes.service import MAX_EVIDENCE_BYTES

    tenant_id = principal.require_tenant()
    content = await image.read(MAX_EVIDENCE_BYTES + 1)
    await disputes.add_evidence(dispute_id, tenant_id, principal.user_id, content, note)
    row = await disputes.get(dispute_id)
    return await _dispute_view(db, settings, row, tenant_id, events=True)


__all__ = ["creator_router", "seller_router", "shared_router"]
