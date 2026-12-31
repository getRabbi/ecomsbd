"""DIRECT platform fee invoices (V5 spec §3.9, WP-M4.2).

On the 1st of each month (10:15 BDT) every seller whose statements carried
platform fees last month gets one invoice:

    amount(M) = max(0, F(≤ M) − C(≤ M) − I(< M))

where F is the fee of every statement so far, C the fee given back by
clawbacks on statemented commissions so far, and I what earlier invoices
already asked for. F is after promotions; C also holds the discounts an admin cleared
after the deal had paid the full fee. A month whose credits exceed its fees carries the rest
forward by itself; nothing is invoiced twice.

The seller pays through the existing manual payment (TrxID) flow with purpose
``MARKET_FEE``; the operator's approval marks the invoice PAID and posts
``FEE_PAID``. An invoice still OPEN 15 days after issue makes the seller overdue
(:func:`app.market_ledger.statements.seller_overdue`): their listings take no
new contracts until it is paid.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import AdjustmentDirection, MarketCommission, MarketCommissionAdjustment
from app.core.clock import business_date, utc_now
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode, NotFoundError
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.market_ledger.book import fee_invoice_lines, fee_paid_lines
from app.market_ledger.models import (
    EntryKind,
    FeeInvoiceState,
    MarketFeeInvoice,
    MarketStatement,
)
from app.market_ledger.modes import money_event
from app.market_ledger.service import LedgerService

__all__ = ["FEE_DUE_DAYS", "FeeInvoiceService", "market_fee_invoices_monthly", "month_bounds"]

log = get_logger(__name__)

#: "unpaid fee invoice after 15 days → listings paused for new contracts".
FEE_DUE_DAYS = 15
_BDT = timedelta(hours=6)


def month_bounds(month: str) -> tuple[datetime, datetime]:
    """UTC ``[start, end)`` of a BDT calendar month ``YYYY-MM``."""
    year, number = (int(part) for part in month.split("-"))
    start = datetime(year, number, 1)
    end = datetime(year + (number == 12), number % 12 + 1, 1)
    from app.core.clock import ensure_utc

    return ensure_utc(start) - _BDT, ensure_utc(end) - _BDT


def previous_month(today: date) -> str:
    first = today.replace(day=1) - timedelta(days=1)
    return f"{first.year:04d}-{first.month:02d}"


class FeeInvoiceService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self._db = db
        self._settings = settings
        self._ledger = LedgerService(db)

    @staticmethod
    def _fees_sql(seller: uuid.UUID, end: datetime) -> sa.ColumnElement[int]:
        """Statements, and V6 DIRECT-Unprotected hires: their seller fee is invoiced monthly
        as here (§2.7)."""
        from app.hires.models import HireSettlement

        statements = sa.select(sa.func.coalesce(sa.func.sum(MarketStatement.fee_paisa), 0)).where(
            MarketStatement.seller_tenant_id == seller, MarketStatement.created_at < end
        )
        hires = sa.select(sa.func.coalesce(sa.func.sum(HireSettlement.direct_fee_paisa), 0)).where(
            HireSettlement.seller_tenant_id == seller, HireSettlement.settled_at < end
        )
        return statements.scalar_subquery() + hires.scalar_subquery()

    async def _fees_before(self, seller: uuid.UUID, end: datetime) -> int:
        return int(await self._db.scalar(sa.select(self._fees_sql(seller, end))) or 0)

    async def _discounts(self, seller: uuid.UUID, start: datetime, end: datetime) -> int:
        """What promotions took off this month's fees: shown, already left out of F."""
        from app.hires.models import HireSettlement, Protection

        statements = await self._db.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(MarketStatement.fee_discount_paisa), 0)).where(
                MarketStatement.seller_tenant_id == seller,
                MarketStatement.created_at >= start,
                MarketStatement.created_at < end,
            )
        )
        hires = await self._db.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(HireSettlement.fee_discount_paisa), 0)).where(
                HireSettlement.seller_tenant_id == seller,
                HireSettlement.protection == Protection.DIRECT_UNPROTECTED,
                HireSettlement.settled_at >= start,
                HireSettlement.settled_at < end,
            )
        )
        return int(statements or 0) + int(hires or 0)

    @staticmethod
    def _promo_credits_sql(seller: uuid.UUID, end: datetime) -> sa.ColumnElement[int]:
        from app.promotions.models import PromotionRedemption

        return (
            sa.select(sa.func.coalesce(sa.func.sum(PromotionRedemption.credited_paisa), 0))
            .where(
                PromotionRedemption.tenant_id == seller,
                PromotionRedemption.credited_to == "INVOICE",
                PromotionRedemption.credited_at < end,
            )
            .scalar_subquery()
        )

    async def _promo_credits_before(self, seller: uuid.UUID, end: datetime) -> int:
        return int(await self._db.scalar(sa.select(self._promo_credits_sql(seller, end))) or 0)

    @classmethod
    def _credits_sql(cls, seller: uuid.UUID, end: datetime) -> sa.ColumnElement[int]:
        returned = (
            sa.select(sa.func.coalesce(sa.func.sum(MarketCommissionAdjustment.fee_paisa), 0))
            .join(
                MarketCommission,
                MarketCommission.id == MarketCommissionAdjustment.commission_id,
            )
            .where(
                MarketCommissionAdjustment.seller_tenant_id == seller,
                MarketCommissionAdjustment.direction == AdjustmentDirection.DEBIT_CREATOR,
                MarketCommissionAdjustment.created_at < end,
                MarketCommission.statement_id.is_not(None),
            )
        )
        return cls._promo_credits_sql(seller, end) + returned.scalar_subquery()

    async def _credits_before(self, seller: uuid.UUID, end: datetime) -> int:
        return int(await self._db.scalar(sa.select(self._credits_sql(seller, end))) or 0)

    async def _due(self, seller: uuid.UUID, month: str, end: datetime) -> tuple[int, int, int]:
        """F, C and what an invoice for ``month`` asks for (the module's formula)."""
        invoiced = sa.select(sa.func.coalesce(sa.func.sum(MarketFeeInvoice.amount_paisa), 0)).where(
            MarketFeeInvoice.tenant_id == seller, MarketFeeInvoice.month < month
        )
        fees, credits, asked = (
            await self._db.execute(
                sa.select(
                    self._fees_sql(seller, end),
                    self._credits_sql(seller, end),
                    invoiced.scalar_subquery(),
                )
            )
        ).one()
        fees_total, credits_total = int(fees), int(credits)
        return fees_total, credits_total, max(0, fees_total - credits_total - int(asked))

    async def running(
        self, seller: uuid.UUID, now: datetime | None = None, *, parts: bool = False
    ) -> dict[str, Any]:
        """The bill of this month as it stands today: the same sum :meth:`issue` will ask.
        ``parts``: also how it adds up."""
        now = now or utc_now()
        month = business_date(at=now).strftime("%Y-%m")
        start, end = month_bounds(month)
        with allow_cross_tenant("market fees: one seller's running month"):
            fees, credits, amount = await self._due(seller, month, end)
            how: dict[str, int] = {}
            if parts:
                fees -= await self._fees_before(seller, start)
                credits -= await self._credits_before(seller, start)
                how = {
                    "fees_paisa": fees,
                    "discount_paisa": await self._discounts(seller, start, end),
                    "credits_paisa": credits,
                    # What was left of a month before: a credit bigger than its fees.
                    "before_paisa": amount - (fees - credits),
                }
        return how | {
            "month": month,
            "amount_paisa": amount,
            "comes_at": end,
            "due_days": FEE_DUE_DAYS,
        }

    async def issue(
        self, seller: uuid.UUID, month: str, now: datetime | None = None
    ) -> MarketFeeInvoice | None:
        """The seller's invoice for ``month`` (idempotent; ``None`` when nothing is due)."""
        now = now or utc_now()
        with allow_cross_tenant("market fees: one seller's invoice"):
            existing = await self._db.scalar(
                sa.select(MarketFeeInvoice).where(
                    MarketFeeInvoice.tenant_id == seller, MarketFeeInvoice.month == month
                )
            )
            if existing is not None:
                return existing
            start, end = month_bounds(month)
            fees_total, credits_total, amount = await self._due(seller, month, end)
            if amount == 0:
                return None
            row = MarketFeeInvoice(
                tenant_id=seller,
                month=month,
                fees_paisa=fees_total - await self._fees_before(seller, start),
                credits_paisa=credits_total - await self._credits_before(seller, start),
                discount_paisa=await self._discounts(seller, start, end),
                promo_credit_paisa=(
                    await self._promo_credits_before(seller, end)
                    - await self._promo_credits_before(seller, start)
                ),
                amount_paisa=amount,
                state=FeeInvoiceState.OPEN,
                issued_at=now,
                due_at=now + timedelta(days=FEE_DUE_DAYS),
            )
            self._db.add(row)
            await self._db.flush()
        await self._ledger.post(
            EntryKind.FEE_INVOICE,
            f"fee-invoice:{row.id}",
            fee_invoice_lines(seller, self._settings.market_platform_tenant_id, amount),
            memo=f"Platform fee {month}",
            ref_type="market_fee_invoice",
            ref_id=row.id,
        )
        await money_event(
            self._db, "FEE_INVOICE_ISSUED", seller_tenant_id=seller, invoice_id=row.id
        )
        return row

    async def sellers_with_fees(self, month: str) -> list[uuid.UUID]:
        start, end = month_bounds(month)
        with allow_cross_tenant("market fees: sellers with statements this month"):
            rows = (
                await self._db.scalars(
                    sa.select(MarketStatement.seller_tenant_id)
                    .where(
                        MarketStatement.created_at >= start,
                        MarketStatement.created_at < end,
                        MarketStatement.fee_paisa > 0,
                    )
                    .distinct()
                    .limit(5000)
                )
            ).all()
            from app.hires.models import HireSettlement

            hires = (
                await self._db.scalars(
                    sa.select(HireSettlement.seller_tenant_id)
                    .where(
                        HireSettlement.settled_at >= start,
                        HireSettlement.settled_at < end,
                        HireSettlement.direct_fee_paisa > 0,
                    )
                    .distinct()
                    .limit(5000)
                )
            ).all()
        return list(dict.fromkeys([*rows, *hires]))

    async def get(self, invoice_id: uuid.UUID) -> MarketFeeInvoice:
        row = await self._db.get(MarketFeeInvoice, invoice_id)
        if row is None:
            raise NotFoundError("Fee invoice not found")
        return row

    async def locked(self, invoice_id: uuid.UUID) -> MarketFeeInvoice:
        """The invoice as it is now, held until commit: every way of paying it (a TrxID, its
        approval, an online payment) decides under this lock."""
        row = await self._db.scalar(
            sa.select(MarketFeeInvoice)
            .where(MarketFeeInvoice.id == invoice_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise NotFoundError("Fee invoice not found")
        return row

    async def submitted(self, invoice: MarketFeeInvoice, submission_id: uuid.UUID) -> None:
        if invoice.state == FeeInvoiceState.PAID:
            raise AppError(
                code=ErrorCode.MARKET_STATEMENT_STATE,
                details={"state": invoice.state, "reason": "paid"},
            )
        invoice.state = FeeInvoiceState.SUBMITTED
        invoice.payment_submission_id = submission_id
        await self._db.flush()

    async def mark_paid(self, invoice_id: uuid.UUID, *, by: str = "SUPPORT") -> MarketFeeInvoice:
        """The operator approved the TrxID (admin session; names the row)."""
        with allow_cross_tenant("market fees: approve one invoice"):
            invoice = await self._db.scalar(
                sa.select(MarketFeeInvoice)
                .where(MarketFeeInvoice.id == invoice_id)
                .with_for_update()
            )
            if invoice is None:
                raise NotFoundError("Fee invoice not found")
            if invoice.state == FeeInvoiceState.PAID:
                return invoice
            invoice.state = FeeInvoiceState.PAID
            invoice.paid_at = utc_now()
            await self._db.flush()
        await self._ledger.post(
            EntryKind.FEE_PAID,
            f"fee-paid:{invoice.id}",
            fee_paid_lines(
                invoice.tenant_id, self._settings.market_platform_tenant_id, invoice.amount_paisa
            ),
            memo=f"Platform fee {invoice.month} paid",
            created_by=by,
            ref_type="market_fee_invoice",
            ref_id=invoice.id,
        )
        await money_event(
            self._db, "FEE_INVOICE_PAID", seller_tenant_id=invoice.tenant_id, invoice_id=invoice.id
        )
        return invoice

    async def payment_rejected(self, invoice_id: uuid.UUID, submission_id: uuid.UUID) -> None:
        with allow_cross_tenant("market fees: a rejected TrxID"):
            invoice = await self._db.get(MarketFeeInvoice, invoice_id)
            if (
                invoice is not None
                and invoice.state == FeeInvoiceState.SUBMITTED
                and invoice.payment_submission_id == submission_id
            ):
                invoice.state = FeeInvoiceState.OPEN
                await self._db.flush()

    async def announce_overdue(self, now: datetime | None = None) -> int:
        """Tell sellers once, the day an invoice passes its due date unpaid."""
        now = now or utc_now()
        with allow_cross_tenant("market fees: overdue invoices"):
            rows = (
                await self._db.scalars(
                    sa.select(MarketFeeInvoice)
                    .where(
                        MarketFeeInvoice.state == FeeInvoiceState.OPEN,
                        MarketFeeInvoice.due_at < now,
                        MarketFeeInvoice.due_at >= now - timedelta(days=1),
                    )
                    .limit(5000)
                )
            ).all()
        for row in rows:
            await money_event(
                self._db, "FEE_INVOICE_OVERDUE", seller_tenant_id=row.tenant_id, invoice_id=row.id
            )
        return len(rows)


async def market_fee_invoices_monthly(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """1st of the month, 10:15 BDT: last month's fee invoices (one transaction each)."""
    from app.core.clock import business_date
    from app.core.config import get_settings
    from app.db.session import system_session

    settings = get_settings()
    month = previous_month(business_date())
    async with system_session("market: fee invoice sellers") as db:
        sellers = await FeeInvoiceService(db, settings).sellers_with_fees(month)
    issued = failed = 0
    for seller in sellers:
        try:
            async with system_session("market: fee invoice") as db:
                issued += int(
                    await FeeInvoiceService(db, settings).issue(seller, month) is not None
                )
        except Exception:
            failed += 1
            log.exception("market fee invoice failed", extra={"seller_tenant_id": str(seller)})
    log.info("market fee invoices", extra={"month": month, "issued": issued, "failed": failed})
    return {"issued": issued, "failed": failed}
