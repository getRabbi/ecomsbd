"""V6 support routes: view-integrity review (WP-H3.3) and hire disputes (WP-H3.5).

``GET /admin/hire-metrics/flags``: flags waiting (or decided); ``POST
/admin/hire-metrics/flags/{id}/decide``: uphold or clear one, with a note. Clearing
a ``VIEW_SPIKE`` ends the holdback extension. Every decision is audited.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.admin.service import shop_names
from app.api.deps import SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.common.audit import AuditAction, record_audit
from app.disputes.models import HIRE_DISPUTE_KINDS, OPEN_DISPUTE_STATES, MarketDispute
from app.hires.disputes import HireDisputes
from app.hires.service import HireService
from app.metrics.flags import FlagService
from app.metrics.models import FlagState, MetricFlag

__all__ = ["admin_router", "disputes_router"]

admin_router = APIRouter(prefix="/admin/hire-metrics", tags=["admin"], include_in_schema=False)
disputes_router = APIRouter(prefix="/admin/hire-disputes", tags=["admin"], include_in_schema=False)


def _flag_view(row: MetricFlag) -> dict[str, Any]:
    return {
        "id": row.id,
        "hire_id": row.hire_id,
        "deliverable_id": row.deliverable_id,
        "seller_tenant_id": row.seller_tenant_id,
        "creator_tenant_id": row.creator_tenant_id,
        "code": row.code,
        "state": row.state,
        "details": row.details,
        "raised_at": row.raised_at,
        "decided_at": row.decided_at,
        "note": row.note,
    }


@admin_router.get("/flags", summary="View-integrity flags")
async def flags(
    admin: CurrentAdmin, db: AdminDb, settings: SettingsDep, state: FlagState = FlagState.OPEN
) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    rows = await FlagService(db, settings).open_flags(state)
    return {
        "items": [_flag_view(r) for r in rows],
        "shops": await shop_names(
            db, (side for r in rows for side in (r.seller_tenant_id, r.creator_tenant_id))
        ),
    }


class FlagDecision(BaseModel):
    upheld: bool
    note: str = Field(min_length=3, max_length=500)


@admin_router.post("/flags/{flag_id}/decide", summary="Uphold or clear a flag")
async def decide(
    flag_id: uuid.UUID,
    body: FlagDecision,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    row = await FlagService(db, settings).decide(
        flag_id, upheld=body.upheld, note=body.note, actor=admin.label
    )
    await record_audit(
        db,
        AuditAction.ADMIN_METRIC_FLAG_DECIDED,
        entity_type="metric_flags",
        entity_id=row.id,
        reason=body.note,
        context={"upheld": body.upheld, "code": row.code, "admin": admin.label},
        tenant_id=row.seller_tenant_id,
    )
    return _flag_view(row)


# -------------------------------------------------------------- disputes ---


@disputes_router.get("", summary="Open hire disputes with the suggested outcome")
async def hire_disputes(admin: CurrentAdmin, db: AdminDb, settings: SettingsDep) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    rows = (
        await db.scalars(
            sa.select(MarketDispute)
            .where(
                MarketDispute.hire_id.is_not(None),
                MarketDispute.kind.in_([str(k) for k in HIRE_DISPUTE_KINDS]),
                MarketDispute.state.in_(OPEN_DISPUTE_STATES),
            )
            .order_by(MarketDispute.created_at)
            .limit(100)
        )
    ).all()
    service = HireDisputes(db, settings)
    hires = HireService(db, settings)
    items = []
    for row in rows:
        if row.hire_id is None:  # pragma: no cover - selected above
            continue
        hire = await hires.get(row.hire_id)
        items.append(
            {
                "id": row.id,
                "hire_id": row.hire_id,
                "seller_tenant_id": row.seller_tenant_id,
                "creator_tenant_id": row.creator_tenant_id,
                "created_at": row.created_at,
                "kind": row.kind,
                "state": row.state,
                "opened_by_side": row.opened_by_side,
                "support_opened": row.support_opened,
                "summary": row.summary,
                "hire_from_state": row.hire_from_state,
                "protection": hire.protection,
                "reserved_paisa": hire.reserved_paisa,
                "suggestion": await service.suggestion(hire, row),
            }
        )
    return {
        "items": items,
        "shops": await shop_names(
            db, (side for row in rows for side in (row.seller_tenant_id, row.creator_tenant_id))
        ),
    }


class HireDecision(BaseModel):
    outcome: str = Field(min_length=6, max_length=8)
    note: str = Field(min_length=3, max_length=1000)
    #: To the creator out of what the hire still holds; the rest goes back.
    release_paisa: int | None = Field(default=None, ge=0)
    #: The hire goes back to where it was (nothing moves).
    resume: bool = False


@disputes_router.post("/{dispute_id}/resolve", summary="Decide a hire dispute with its money")
async def resolve_hire_dispute(
    dispute_id: uuid.UUID,
    body: HireDecision,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    admin.require(AdminPermission.MARKET_MODERATE)
    row = await HireDisputes(db, settings).resolve(
        dispute_id,
        outcome=body.outcome,
        note=body.note,
        admin_label=admin.label,
        release_paisa=body.release_paisa,
        resume=body.resume,
    )
    await record_audit(
        db,
        AuditAction.ADMIN_MARKET_DISPUTE_RESOLVED,
        entity_type="market_disputes",
        entity_id=row.id,
        reason=body.note,
        context={
            "hire_id": str(row.hire_id),
            "outcome": row.outcome,
            "release_paisa": row.adjustment_paisa,
            "resume": body.resume,
            "admin": admin.label,
        },
        tenant_id=row.seller_tenant_id,
    )
    return {
        "id": row.id,
        "state": row.state,
        "outcome": row.outcome,
        "release_paisa": row.adjustment_paisa,
    }
