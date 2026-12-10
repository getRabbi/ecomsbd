"""Pilot prep: the early-access queue and test workspaces in the admin console.

``GET /admin/early-access``
    Requests, newest first: who asked (name, email), the creator's channel links,
    when, and support's decision. Emails are shown in full: support decides who
    joins the pilot from them (operator brief, pilot prep).
``POST /admin/early-access/{id}/approve`` and ``.../decline``
    Creator waitlist rows only (seller features open per shop through flags).
    Approving lets that user create a creator workspace at once:
    :func:`app.creators.service.creator_signup_open` reads the row on every call,
    so nothing restarts. The decision is committed before the user is told: an
    email when the transactional email transport is configured, and in the app
    the sign-up screen shows the approval and the Studio form.
``PUT /admin/tenants/{id}/test``
    Mark a workspace as a release or pilot test account, or clear the mark. The
    workspace keeps working; metrics leave it out. Nothing is deleted.

``admin.pilot_manage`` (SUPPORT, OPS, SUPERADMIN) on every route; decisions and
marks are audited with the admin's label.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import SettingsDep, get_email_transport
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.auth.identities import AuthIdentity
from app.common.audit import AuditAction, record_audit
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.notifications.transport import EmailMessage
from app.site.models import CREATOR_WAITLIST, EarlyAccessRequest, EarlyAccessStatus
from app.tenants.models import Tenant, TenantUser
from app.tenants.roles import TenantRole
from app.users.models import User

__all__ = ["router"]

log = get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"], include_in_schema=False)

#: The most rows one list returns.
MAX_ROWS = 200


async def _emails(db: AdminDb, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """One address per user: a verified one first, then any."""
    if not user_ids:
        return {}
    rows = (
        await db.execute(
            sa.select(
                AuthIdentity.user_id, AuthIdentity.normalized_email, AuthIdentity.email_verified
            ).where(
                AuthIdentity.user_id.in_(user_ids),
                AuthIdentity.normalized_email.is_not(None),
            )
        )
    ).all()
    out: dict[uuid.UUID, str] = {}
    for user_id, email, _verified in sorted(rows, key=lambda row: not row[2]):
        out.setdefault(user_id, str(email))
    return out


async def _workspaces(
    db: AdminDb, user_ids: set[uuid.UUID]
) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """The workspaces each user owns, so support can mark a test account's."""
    if not user_ids:
        return {}
    rows = (
        await db.execute(
            sa.select(TenantUser.user_id, Tenant.id, Tenant.name, Tenant.kind, Tenant.is_test)
            .join(Tenant, Tenant.id == TenantUser.tenant_id)
            .where(
                TenantUser.user_id.in_(user_ids),
                TenantUser.role == str(TenantRole.OWNER),
                TenantUser.is_active.is_(True),
                Tenant.deleted_at.is_(None),
            )
            .order_by(Tenant.created_at)
        )
    ).all()
    out: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for user_id, tenant_id, name, kind, is_test in rows:
        out[user_id].append(
            {"tenant_id": tenant_id, "name": name, "kind": kind, "is_test": bool(is_test)}
        )
    return out


def _view(
    row: EarlyAccessRequest,
    user: User | None,
    email: str | None,
    workspaces: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "name": user.display_name if user else None,
        "email": email,
        "feature": row.feature,
        "channel_links": [str(link) for link in row.channel_links or []],
        "requested_at": row.created_at,
        "status": row.status,
        "decided_at": row.decided_at,
        "decided_by": row.decided_by,
        "decidable": row.feature == CREATOR_WAITLIST,
        "workspaces": workspaces,
    }


async def _views(db: AdminDb, rows: list[EarlyAccessRequest]) -> list[dict[str, Any]]:
    user_ids = {row.user_id for row in rows}
    users = (
        {u.id: u for u in (await db.scalars(sa.select(User).where(User.id.in_(user_ids)))).all()}
        if user_ids
        else {}
    )
    emails = await _emails(db, user_ids)
    owned = await _workspaces(db, user_ids)
    return [
        _view(row, users.get(row.user_id), emails.get(row.user_id), owned.get(row.user_id, []))
        for row in rows
    ]


@router.get("/early-access", summary="Early-access requests and the creator waitlist")
async def early_access_queue(
    admin: CurrentAdmin,
    db: AdminDb,
    status: Literal["PENDING", "APPROVED", "DECLINED", "ALL"] = "ALL",
    feature: Annotated[str | None, Query(max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_ROWS)] = 100,
) -> dict[str, Any]:
    admin.require(AdminPermission.PILOT_MANAGE)
    statement = sa.select(EarlyAccessRequest)
    if status != "ALL":
        statement = statement.where(EarlyAccessRequest.status == status)
    if feature:
        statement = statement.where(EarlyAccessRequest.feature == feature.strip().lower())
    rows = list(
        (
            await db.scalars(
                statement.order_by(
                    EarlyAccessRequest.created_at.desc(), EarlyAccessRequest.id
                ).limit(limit)
            )
        ).all()
    )
    return {"items": await _views(db, rows)}


class DecisionPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


def _approval_email(to: str, request_id: uuid.UUID, settings: Settings) -> EmailMessage:
    base = (settings.public_web_url or "https://app.ecomsbd.com").rstrip("/")
    link = f"{base}/sign-in"
    return EmailMessage(
        to_address=to,
        subject="You're in: create your ecomsbd creator Studio",
        text_body=(
            "Your request to join ecomsbd as a creator was approved.\n\n"
            f"Sign in to create your Studio: {link}\n\n"
            "ক্রিয়েটর হিসেবে ecomsbd-এ যোগ দেওয়ার অনুরোধ অনুমোদিত হয়েছে। "
            f"সাইন ইন করে আপনার স্টুডিও খুলুন: {link}\n\n"
            "If you did not ask to join, ignore this message."
        ),
        reply_to=settings.support_email,
        idempotency_key=f"early-access:{request_id}:approved",
    )


async def _decide(
    request_id: uuid.UUID,
    approve: bool,
    payload: DecisionPayload,
    admin: Any,
    db: Any,
    settings: Settings,
) -> dict[str, Any]:
    admin.require(AdminPermission.PILOT_MANAGE)
    row = await db.get(EarlyAccessRequest, request_id)
    if row is None:
        raise NotFoundError("Early-access request not found")
    if row.feature != CREATOR_WAITLIST:
        raise ValidationError(
            "Only creator waitlist requests are decided here; seller features open per shop",
            details={"field": "feature", "reason": "not_decidable"},
        )
    target = EarlyAccessStatus.APPROVED if approve else EarlyAccessStatus.DECLINED
    changed = row.status != target
    if changed:
        previous = row.status
        row.status = str(target)
        row.decided_at = utc_now()
        row.decided_by = admin.label
        await db.flush()
        await record_audit(
            db,
            AuditAction.ADMIN_EARLY_ACCESS_DECIDED,
            entity_type="early_access_requests",
            entity_id=row.id,
            reason=payload.reason,
            context={
                "feature": row.feature,
                "status": str(target),
                "previous": previous,
                "user_id": str(row.user_id),
                "admin": admin.label,
            },
        )
        # Durable before anyone is told, and before the user's next /me reads it.
        await db.commit()

    email_outcome = "NOT_SENT"
    if approve and changed:
        address = (await _emails(db, {row.user_id})).get(row.user_id)
        if address is None:
            email_outcome = "NO_EMAIL"
        else:
            try:
                result = await get_email_transport(settings).send(
                    _approval_email(address, row.id, settings)
                )
                email_outcome = str(result.outcome)
            except Exception:  # a notice must never undo the decision
                log.warning("early access approval email failed", exc_info=True)
                email_outcome = "FAILED"
    view = (await _views(db, [row]))[0]
    view["notice"] = {"email": email_outcome, "in_app": approve}
    view["changed"] = changed
    return view


@router.post("/early-access/{request_id}/approve", summary="Approve a creator waitlist request")
async def approve_early_access(
    request_id: uuid.UUID,
    payload: DecisionPayload,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await _decide(request_id, True, payload, admin, db, settings)


@router.post("/early-access/{request_id}/decline", summary="Decline a creator waitlist request")
async def decline_early_access(
    request_id: uuid.UUID,
    payload: DecisionPayload,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await _decide(request_id, False, payload, admin, db, settings)


class TestMarkPayload(BaseModel):
    is_test: bool
    reason: str = Field(min_length=3, max_length=200)


@router.put("/tenants/{tenant_id}/test", summary="Mark a workspace as a test account (or not)")
async def mark_test_workspace(
    tenant_id: uuid.UUID, payload: TestMarkPayload, admin: CurrentAdmin, db: AdminDb
) -> dict[str, Any]:
    admin.require(AdminPermission.PILOT_MANAGE)
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None or tenant.deleted_at is not None:
        raise NotFoundError("Workspace not found")
    previous = bool(tenant.is_test)
    if previous != payload.is_test:
        tenant.is_test = payload.is_test
        await db.flush()
        await record_audit(
            db,
            AuditAction.ADMIN_TENANT_TEST_MARKED,
            entity_type="tenants",
            entity_id=tenant.id,
            reason=payload.reason,
            context={"is_test": payload.is_test, "previous": previous, "admin": admin.label},
            tenant_id=tenant.id,
        )
        await db.commit()
    return {
        "tenant_id": tenant.id,
        "name": tenant.name,
        "kind": tenant.kind,
        "is_test": bool(tenant.is_test),
        "changed": previous != payload.is_test,
    }
