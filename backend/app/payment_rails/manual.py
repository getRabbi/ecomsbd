"""The manual rail: staff send each withdrawal by hand and write down its TrxID.

:meth:`ManualRail.payout` only says PROCESSING. The staff panel's desk
(:mod:`app.market_ledger.payout_desk`) finishes the operation, through the same ledger path as
any other rail. Deposits and refunds are unsupported: this rail never takes a seller's money.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import sqlalchemy as sa

from app.payment_rails.port import (
    RailEvent,
    RailManifest,
    RailResult,
    RailStatementLine,
    RailStatus,
    load_rail_manifest,
)

__all__ = ["MANUAL", "ManualRail"]

MANUAL = "manual"


class ManualRail:
    name = MANUAL

    def __init__(self) -> None:
        manifest = load_rail_manifest(MANUAL)
        if manifest is None:  # pragma: no cover - the manifest ships with the module
            raise RuntimeError("app/payment_rails/manifests/manual.yaml is missing")
        self.manifest: RailManifest = manifest

    async def create_deposit(
        self, *, idempotency_key: str, tenant_id: uuid.UUID, amount_paisa: int
    ) -> RailResult:
        return RailResult(status=RailStatus.FAILED, failure_reason="UNSUPPORTED")

    async def refund(
        self, *, idempotency_key: str, tenant_id: uuid.UUID, amount_paisa: int
    ) -> RailResult:
        return RailResult(status=RailStatus.FAILED, failure_reason="UNSUPPORTED")

    async def payout(
        self,
        *,
        idempotency_key: str,
        tenant_id: uuid.UUID,
        amount_paisa: int,
        destination: dict[str, str],
    ) -> RailResult:
        return RailResult(status=RailStatus.PROCESSING)

    async def kyc_status(self, tenant_id: uuid.UUID) -> str:
        from app.db.session import system_session
        from app.tenants.models import NetworkStatus, Tenant

        async with system_session("manual rail: is the account verified") as db:
            status = await db.scalar(sa.select(Tenant.network_status).where(Tenant.id == tenant_id))
        return "VERIFIED" if status == NetworkStatus.APPROVED else "NOT_VERIFIED"

    async def statement(self, day: date) -> list[RailStatementLine]:
        """What staff wrote down as sent on ``day`` (Dhaka), from the audit log: another
        record than the operations it is compared with."""
        from app.common.audit import AuditAction, AuditLog
        from app.core.clock import business_day_bounds
        from app.db.session import system_session

        start, _ = business_day_bounds(day)
        async with system_session("manual rail: what was sent on a day") as db:
            rows = (
                await db.execute(
                    # The TrxID is the entry's reason: the context masks what looks like a number.
                    sa.select(AuditLog.reason, AuditLog.context).where(
                        AuditLog.action == str(AuditAction.ADMIN_PAYOUT_SENT),
                        AuditLog.created_at >= start,
                        AuditLog.created_at < start + timedelta(days=1),
                    )
                )
            ).all()
        return [
            RailStatementLine(
                provider_ref=str(reference),
                kind="PAYOUT",
                amount_paisa=int(context["sent_paisa"]),
                status=RailStatus.SUCCEEDED,
            )
            for reference, context in rows
        ]

    def parse_webhook(self, body: bytes) -> list[RailEvent]:
        return []
