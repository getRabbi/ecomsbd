"""V6 view-integrity review for support (spec §2.4, §6.4 "metric flags review", WP-H3.3).

``GET /admin/hire-metrics/flags``: flags waiting (or decided); ``POST
/admin/hire-metrics/flags/{id}/decide``: uphold or clear one, with a note. Clearing
a ``VIEW_SPIKE`` ends the holdback extension. Every decision is audited.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.common.audit import AuditAction, record_audit
from app.metrics.flags import FlagService
from app.metrics.models import FlagState, MetricFlag

__all__ = ["admin_router"]

admin_router = APIRouter(prefix="/admin/hire-metrics", tags=["admin"], include_in_schema=False)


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
    return {"items": [_flag_view(r) for r in rows]}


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
