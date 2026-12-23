"""Plans in the admin (PLANS_PROMPT.md Q2): subscriptions, the trial and the CEO numbers,
and moving one shop to a cheaper plan or to Free. Granting SMS or calls to one shop stays on ``/admin/sms/credits`` and
``/admin/voice/credits`` (audited, with a reason, written to the promotion ledger).
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import SettingsDep
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.billing import plan_admin
from app.billing.plans import lower_plan
from app.core.clock import utc_now
from app.entitlements.catalog import PlanCode

admin_router = APIRouter(prefix="/admin/plans", tags=["admin"], include_in_schema=False)


@admin_router.get("/subscriptions", summary="Shops on Growth or Pro, or on the trial")
async def list_subscriptions(
    db: AdminDb,
    admin: CurrentAdmin,
    plan: Annotated[str | None, Query(pattern="^(starter|pro)$")] = None,
) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    return {"items": await plan_admin.subscriptions(db, utc_now(), plan=plan)}


@admin_router.get("/trial", summary="The Growth trial: started, converted, flagged")
async def trial(db: AdminDb, admin: CurrentAdmin) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    return await plan_admin.trial_stats(db, utc_now())


@admin_router.get("/numbers", summary="The three numbers to watch (Part 1 §1.4)")
async def numbers(db: AdminDb, admin: CurrentAdmin) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_READ)
    return await plan_admin.ceo_numbers(db, utc_now())


class LowerIn(BaseModel):
    plan: Literal["free", "starter"]
    reason: str = Field(min_length=8, max_length=400)


@admin_router.post("/{tenant_id}/lower", summary="A cheaper plan or Free for one shop, from now on")
async def lower(
    tenant_id: uuid.UUID, body: LowerIn, admin: CurrentAdmin, db: AdminDb, settings: SettingsDep
) -> dict[str, Any]:
    admin.require(AdminPermission.BILLING_GRANT)
    row = await lower_plan(
        db, settings, tenant_id, to=PlanCode(body.plan), reason=body.reason, actor=admin.label
    )
    return {"plan": body.plan, "status": row.status, "period_end": row.current_period_end}
