"""Staff panel: Money -> Withdrawals to send (``PAYMENT_RAIL=manual``).

    GET  /admin/withdrawals                   what waits, oldest first; ``done=true``: finished
    GET  /admin/withdrawals/summary           counts, what to send, balances, the own account
    POST /admin/withdrawals/{id}/number       the full number to send to (each look is logged)
    POST /admin/withdrawals/{id}/sent         sent, with its TrxID and the exact sum
    POST /admin/withdrawals/{id}/send-back    could not be sent: all of it goes back
    POST /admin/withdrawals/pause             stop new withdrawals, or let them in again
    POST /admin/withdrawals/balance           what the own account holds, typed in
    POST /admin/withdrawals/export            what waits as a CSV for the bank (logged)

Reading needs ``BILLING_READ``; everything else ``PAYOUT_SEND``. No route here sends money.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.core.clock import business_date
from app.market_ledger.models import MarketRailOperation
from app.market_ledger.payout_desk import PayoutDesk

__all__ = ["router"]

router = APIRouter(prefix="/admin/withdrawals", tags=["admin"], include_in_schema=False)


def _desk(admin: CurrentAdmin, db: AdminDb, settings: SettingsDep) -> PayoutDesk:
    return PayoutDesk(db, settings, admin)


Desk = Annotated[PayoutDesk, Depends(_desk)]


class SentPayload(BaseModel):
    reference: str = Field(min_length=6, max_length=60)
    #: The sum the person sent, as the panel showed it: a second look at the right row.
    sent_paisa: int = Field(gt=0)


class ReasonPayload(BaseModel):
    #: The creator reads it.
    reason: str = Field(min_length=3, max_length=300)


class PausePayload(BaseModel):
    paused: bool
    reason: str = Field(min_length=3, max_length=400)


class BalancePayload(BaseModel):
    amount_paisa: int = Field(ge=0, le=100_000_000_000)


def _done(row: MarketRailOperation, changed: bool) -> dict[str, Any]:
    return {
        "id": row.id,
        "status": row.status,
        "reference": row.provider_ref,
        "note": row.note,
        "completed_at": row.completed_at,
        "changed": changed,
    }


@router.get("", summary="Withdrawals to send, or the finished ones")
async def list_withdrawals(
    admin: CurrentAdmin,
    desk: Desk,
    done: bool = False,
    limit: Annotated[int, Query(ge=1, le=201)] = 50,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> list[dict[str, Any]]:
    admin.require(AdminPermission.BILLING_READ)
    return await desk.rows(waiting=not done, limit=limit, offset=offset)


@router.get("/summary", summary="Counts, sums and the operator's own account")
async def summary(admin: CurrentAdmin, desk: Desk) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    return await desk.summary()


@router.post("/pause", summary="Stop new withdrawals, or let them in again")
async def pause(payload: PausePayload, admin: CurrentAdmin, desk: Desk) -> dict[str, Any]:
    admin.require(AdminPermission.PAYOUT_SEND)
    changed = await desk.pause(payload.paused, reason=payload.reason)
    return {"paused": payload.paused, "changed": changed}


@router.post("/balance", summary="What the operator's own account holds")
async def set_balance(payload: BalancePayload, admin: CurrentAdmin, desk: Desk) -> dict[str, Any]:
    admin.require(AdminPermission.PAYOUT_SEND)
    entry = await desk.set_balance(payload.amount_paisa)
    return {"amount_paisa": entry.amount_paisa, "at": entry.created_at}


@router.post("/export", summary="What waits, as a CSV with the full numbers")
async def export(admin: CurrentAdmin, desk: Desk) -> Response:
    admin.require(AdminPermission.PAYOUT_SEND)
    name = f"withdrawals-{business_date().isoformat()}.csv"
    return Response(
        await desk.bank_list(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/{operation_id}/number", summary="The full number to send to")
async def number(
    operation_id: uuid.UUID, admin: CurrentAdmin, desk: Desk, response: Response
) -> dict[str, str]:
    admin.require(AdminPermission.PAYOUT_SEND)
    response.headers["Cache-Control"] = "no-store"
    return await desk.number(operation_id)


@router.post("/{operation_id}/sent", summary="The money was sent")
async def mark_sent(
    operation_id: uuid.UUID, payload: SentPayload, admin: CurrentAdmin, desk: Desk
) -> dict[str, Any]:
    admin.require(AdminPermission.PAYOUT_SEND)
    return _done(
        *await desk.mark_sent(
            operation_id, reference=payload.reference, sent_paisa=payload.sent_paisa
        )
    )


@router.post("/{operation_id}/send-back", summary="It could not be sent")
async def send_back(
    operation_id: uuid.UUID, payload: ReasonPayload, admin: CurrentAdmin, desk: Desk
) -> dict[str, Any]:
    admin.require(AdminPermission.PAYOUT_SEND)
    return _done(*await desk.send_back(operation_id, reason=payload.reason))
