"""Plans in the admin (PLANS_PROMPT.md Q2): subscriptions, the trial and the CEO numbers.

Read-only. Granting SMS or calls to one shop stays on ``/admin/sms/credits`` and
``/admin/voice/credits`` (audited, with a reason, written to the promotion ledger).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from app.admin.models import AdminPermission
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.billing import plan_admin
from app.core.clock import utc_now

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
