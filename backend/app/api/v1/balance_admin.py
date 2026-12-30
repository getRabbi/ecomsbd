"""Staff panel: Payments -> Shop balances.

    GET  /admin/balances                      money held for shops, closing shops first
    GET  /admin/balances/{tenant_id}          one shop's movements
    POST /admin/balances/{tenant_id}/take-out money that was sent back, or a wrong top-up

Reading needs ``BILLING_READ``, writing ``BILLING_GRANT``. No route here sends money: a person
sends it and then writes it down.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.admin.models import AdminPermission
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.billing.balance import take_out
from app.billing.balance_models import BalanceEntry, BalanceEntryKind, ShopBalance
from app.core.errors import NotFoundError, ValidationError
from app.tenants.models import Tenant, TenantStatus

__all__ = ["router"]

router = APIRouter(prefix="/admin/balances", tags=["admin"], include_in_schema=False)


class StaffBalance(BaseModel):
    tenant_id: uuid.UUID
    shop_name: str
    #: The shop is being closed or is closed: what is left has to go back.
    closing: bool
    balance_paisa: int
    auto_renew: bool
    auto_plan_code: str | None
    auto_months: int | None
    auto_price_paisa: int | None


class StaffBalances(BaseModel):
    held_paisa: int
    shops: list[StaffBalance]


class StaffEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    amount_paisa: int
    balance_after_paisa: int
    payment_submission_id: uuid.UUID | None
    note: str | None
    made_by: str | None
    created_at: datetime


class StaffShopBalance(BaseModel):
    shop: StaffBalance
    entries: list[StaffEntry]


class TakeOutPayload(BaseModel):
    kind: Literal["PAID_BACK", "CORRECTION"]
    amount_paisa: int = Field(gt=0)
    #: The TrxID of the money that was sent, or of the top-up that was wrong.
    reference: str = Field(min_length=4, max_length=80)
    note: str = Field(min_length=3, max_length=300)
    #: The money has left our wallet (or the top-up was looked up), not only been planned.
    confirmed: bool


_CLOSING = sa.or_(
    Tenant.status == str(TenantStatus.PENDING_DELETION), Tenant.deleted_at.is_not(None)
)


def _shop(row: ShopBalance, tenant: Tenant) -> StaffBalance:
    return StaffBalance(
        tenant_id=row.tenant_id,
        shop_name=tenant.name,
        closing=tenant.status == TenantStatus.PENDING_DELETION or tenant.deleted_at is not None,
        balance_paisa=row.balance_paisa,
        auto_renew=row.auto_renew,
        auto_plan_code=row.auto_plan_code,
        auto_months=row.auto_months,
        auto_price_paisa=row.auto_price_paisa,
    )


@router.get("", response_model=StaffBalances, summary="Money held for shops")
async def list_balances(
    admin: CurrentAdmin,
    db: AdminDb,
    limit: Annotated[int, Query(ge=1, le=201)] = 50,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> StaffBalances:
    admin.require(AdminPermission.BILLING_READ)
    rows = await db.execute(
        sa.select(ShopBalance, Tenant)
        .join(Tenant, Tenant.id == ShopBalance.tenant_id)
        .where(sa.or_(ShopBalance.balance_paisa > 0, ShopBalance.auto_renew.is_(True)))
        .order_by(_CLOSING.desc(), ShopBalance.balance_paisa.desc(), ShopBalance.id)
        .limit(limit)
        .offset(offset)
    )
    held = await db.scalar(sa.select(sa.func.coalesce(sa.func.sum(ShopBalance.balance_paisa), 0)))
    return StaffBalances(
        held_paisa=int(held or 0), shops=[_shop(row, tenant) for row, tenant in rows.tuples()]
    )


async def _one(db: AdminDb, tenant_id: uuid.UUID) -> StaffShopBalance:
    found = (
        await db.execute(
            sa.select(ShopBalance, Tenant)
            .join(Tenant, Tenant.id == ShopBalance.tenant_id)
            .where(ShopBalance.tenant_id == tenant_id)
        )
    ).first()
    if found is None:
        raise NotFoundError("This shop has no balance")
    entries = await db.scalars(
        sa.select(BalanceEntry)
        .where(BalanceEntry.tenant_id == tenant_id)
        .order_by(BalanceEntry.created_at.desc(), BalanceEntry.id.desc())
        .limit(200)
    )
    return StaffShopBalance(
        shop=_shop(found[0], found[1]),
        entries=[StaffEntry.model_validate(entry) for entry in entries.all()],
    )


@router.get("/{tenant_id}", response_model=StaffShopBalance, summary="One shop's movements")
async def one_balance(tenant_id: uuid.UUID, admin: CurrentAdmin, db: AdminDb) -> StaffShopBalance:
    admin.require(AdminPermission.BILLING_READ)
    return await _one(db, tenant_id)


@router.post("/{tenant_id}/take-out", response_model=StaffShopBalance)
async def take_money_out(
    tenant_id: uuid.UUID, payload: TakeOutPayload, admin: CurrentAdmin, db: AdminDb
) -> StaffShopBalance:
    """Writes down what a person has already done. The same reference counts once."""
    admin.require(AdminPermission.BILLING_GRANT)
    if not payload.confirmed:
        raise ValidationError(
            "Write it down only after the money was sent",
            details={"code": "NOT_CONFIRMED"},
        )
    await take_out(
        db,
        tenant_id,
        kind=BalanceEntryKind(payload.kind),
        amount_paisa=payload.amount_paisa,
        reference=payload.reference,
        note=payload.note,
        admin=admin.label,
    )
    return await _one(db, tenant_id)
