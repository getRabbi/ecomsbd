"""WP "Two personas, one key": the admin "Access requests" queue (brief B2).

``GET /admin/access-requests``
    One queue for both kinds: shops and creator workspaces with a network status,
    plus creator waitlist rows from before this release whose user has no Studio
    yet (``source: waitlist``, decided through ``/admin/early-access``). Filters:
    kind, status, profile completeness, connected channels, invited by a shop.
    Invited creators come first (fast track), then the oldest request.
``POST /admin/access-requests/{tenant_id}/verify`` and ``.../request-changes``
    (R2 R3 "Verification"; ``/approve`` and ``/decline`` stay as old names)
    Staff's decision with a reason (required to ask for changes), audited with the
    admin's label. It takes effect at once: the workspace's own flag rows are
    written and read on the next request. Then the owner gets an email (when the
    transactional email transport is configured) and an in-app notice.

``admin.pilot_manage`` (SUPPORT, OPS, SUPERADMIN) on every route.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.admin.models import AdminPermission
from app.api.deps import SettingsDep, get_email_transport
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.api.v1.early_access_admin import _emails
from app.common.audit import AuditAction, record_audit
from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.network.service import creator_checklist, decide, owner_user, verification_missing
from app.notifications.transport import EmailMessage
from app.site.models import CREATOR_WAITLIST, EarlyAccessRequest
from app.tenants.models import NetworkStatus, Tenant, TenantKind, TenantUser
from app.tenants.roles import TenantRole
from app.users.models import User

__all__ = ["router"]

log = get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"], include_in_schema=False)

MAX_ROWS = 200


async def _channels(db: AdminDb, tenant_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    from app.social.models import SocialChannel

    if not tenant_ids:
        return {}
    with allow_cross_tenant("access queue: connected channels per creator"):
        rows = (
            await db.execute(
                sa.select(SocialChannel.tenant_id, sa.func.count())
                .where(SocialChannel.tenant_id.in_(tenant_ids))
                .group_by(SocialChannel.tenant_id)
            )
        ).all()
    return {tenant_id: int(count) for tenant_id, count in rows}


async def _owners(db: AdminDb, tenant_ids: list[uuid.UUID]) -> dict[uuid.UUID, User]:
    if not tenant_ids:
        return {}
    rows = (
        await db.execute(
            sa.select(TenantUser.tenant_id, User)
            .join(User, User.id == TenantUser.user_id)
            .where(
                TenantUser.tenant_id.in_(tenant_ids),
                TenantUser.role == str(TenantRole.OWNER),
                TenantUser.is_active.is_(True),
            )
        )
    ).all()
    return {row[0]: row[1] for row in rows}


@router.get("/access-requests", summary="Network access requests (shops and creators)")
async def access_queue(
    admin: CurrentAdmin,
    db: AdminDb,
    kind: Literal["SELLER", "CREATOR", "ALL"] = "ALL",
    status: Literal["NONE", "REQUESTED", "APPROVED", "DECLINED", "ALL"] = "REQUESTED",
    complete: bool | None = None,
    min_channels: Annotated[int, Query(ge=0, le=20)] = 0,
    invited: bool | None = None,
    test: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_ROWS)] = 100,
) -> dict[str, Any]:
    admin.require(AdminPermission.PILOT_MANAGE)
    statement = sa.select(Tenant).where(
        Tenant.kind.in_([str(TenantKind.SELLER), str(TenantKind.CREATOR)]),
        Tenant.deleted_at.is_(None),
    )
    if kind != "ALL":
        statement = statement.where(Tenant.kind == kind)
    if status == "ALL":
        statement = statement.where(Tenant.network_status != str(NetworkStatus.NONE))
    else:
        statement = statement.where(Tenant.network_status == status)
    if test is not None:
        statement = statement.where(Tenant.is_test.is_(test))
    if invited is not None:
        statement = statement.where(
            Tenant.network_invited_by.is_not(None)
            if invited
            else Tenant.network_invited_by.is_(None)
        )
    tenants = list(
        (
            await db.scalars(
                statement.order_by(
                    Tenant.network_invited_by.is_(None),
                    Tenant.network_requested_at,
                    Tenant.created_at,
                ).limit(MAX_ROWS)
            )
        ).all()
    )
    ids = [t.id for t in tenants]
    channels = await _channels(db, ids)
    owners = await _owners(db, ids)
    emails = await _emails(db, {u.id for u in owners.values()})
    inviters = {
        t.id: t.name
        for t in (
            await db.scalars(
                sa.select(Tenant).where(
                    Tenant.id.in_([t.network_invited_by for t in tenants if t.network_invited_by])
                )
            )
        ).all()
    }
    items: list[dict[str, Any]] = []
    for tenant in tenants:
        checks = (
            await creator_checklist(db, tenant.id) if tenant.kind == TenantKind.CREATOR else None
        )
        is_complete = all(checks.values()) if checks is not None else None
        if complete is not None and is_complete is not complete:
            continue
        if channels.get(tenant.id, 0) < min_channels:
            continue
        owner = owners.get(tenant.id)
        items.append(
            {
                "source": "workspace",
                "tenant_id": tenant.id,
                "kind": tenant.kind,
                "name": tenant.name,
                "status": tenant.network_status,
                "requested_at": tenant.network_requested_at,
                "note": tenant.network_note,
                "decided_at": tenant.network_decided_at,
                "decided_by": tenant.network_decided_by,
                "reason": tenant.network_reason,
                "invited_by": (
                    {
                        "tenant_id": tenant.network_invited_by,
                        "name": inviters.get(tenant.network_invited_by),
                    }
                    if tenant.network_invited_by
                    else None
                ),
                "owner": {
                    "name": owner.display_name if owner else None,
                    "email": emails.get(owner.id) if owner else None,
                },
                "checklist": checks,
                "complete": is_complete,
                # R2 R3: the verification checklist's open items.
                "missing": await verification_missing(db, tenant),
                "channels": channels.get(tenant.id, 0),
                "is_test": bool(tenant.is_test),
            }
        )
        if len(items) >= limit:
            break
    if kind in ("ALL", "CREATOR") and status in ("ALL", "REQUESTED") and not invited and not test:
        items.extend(await _waitlist(db, limit - len(items)))
    return {"items": items[:limit]}


async def _waitlist(db: AdminDb, room: int) -> list[dict[str, Any]]:
    """Creator waitlist rows from before this release, for users with no Studio yet."""
    if room <= 0:
        return []
    studios = (
        sa.select(TenantUser.user_id)
        .join(Tenant, Tenant.id == TenantUser.tenant_id)
        .where(Tenant.kind == str(TenantKind.CREATOR), TenantUser.role == str(TenantRole.OWNER))
    )
    rows = list(
        (
            await db.scalars(
                sa.select(EarlyAccessRequest)
                .where(
                    EarlyAccessRequest.feature == CREATOR_WAITLIST,
                    EarlyAccessRequest.status == "PENDING",
                    EarlyAccessRequest.user_id.not_in(studios),
                )
                .order_by(EarlyAccessRequest.created_at)
                .limit(room)
            )
        ).all()
    )
    users = {
        u.id: u
        for u in (
            await db.scalars(sa.select(User).where(User.id.in_([r.user_id for r in rows])))
        ).all()
    }
    emails = await _emails(db, {r.user_id for r in rows})
    return [
        {
            "source": "waitlist",
            "request_id": row.id,
            "tenant_id": None,
            "kind": str(TenantKind.CREATOR),
            "name": users[row.user_id].display_name if row.user_id in users else None,
            "status": str(NetworkStatus.REQUESTED),
            "requested_at": row.created_at,
            "note": None,
            "channel_links": [str(link) for link in row.channel_links or []],
            "owner": {"name": None, "email": emails.get(row.user_id)},
            "checklist": None,
            "complete": False,
            "channels": 0,
            "invited_by": None,
            "is_test": False,
        }
        for row in rows
    ]


class DecisionPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


def _decision_email(
    to: str, tenant: Tenant, approve: bool, reason: str | None, settings: Settings
) -> EmailMessage:
    base = (settings.public_web_url or "https://app.ecomsbd.com").rstrip("/")
    link = f"{base}/sign-in"
    creator = tenant.kind == TenantKind.CREATOR
    if approve:
        subject = "Your ecomsbd account is verified"
        en = f"{tenant.name} is verified and can now " + (
            "apply, take deals, message shops and appear in search."
            if creator
            else "publish deals, invite creators, hire and message."
        )
        bn = "আপনার অ্যাকাউন্ট ভেরিফায়েড। এখন থেকে আপনি পুরো নেটওয়ার্ক ব্যবহার করতে পারবেন।"
    else:
        subject = "Your ecomsbd verification needs changes"
        en = (
            f"{tenant.name} needs a few changes before it can be verified."
            + (f" What to change: {reason}" if reason else "")
            + " Make them, then submit again."
        )
        bn = "ভেরিফিকেশনের আগে কিছু পরিবর্তন দরকার। পরিবর্তনগুলো করে আবার জমা দিন।"
    return EmailMessage(
        to_address=to,
        subject=subject,
        text_body=f"{en}\n\n{bn}\n\nSign in: {link}\n",
        reply_to=settings.support_email,
        idempotency_key=f"network-access:{tenant.id}:{'approved' if approve else 'declined'}:"
        f"{tenant.network_decided_at.isoformat() if tenant.network_decided_at else ''}",
    )


async def _notice(tenant: Tenant, approve: bool) -> bool:
    """The in-app notice in the workspace (its own session, after the commit)."""
    from app.market.notify import _notify

    try:
        await _notify(
            tenant.id,
            kind="HIRE_UPDATE",
            params={
                "event": "NETWORK_APPROVED" if approve else "NETWORK_DECLINED",
                "who": tenant.name,
                "job": tenant.name,
            },
            dedupe_key=f"network:{tenant.id}:{tenant.network_decided_at}"[:120],
            entity_type="tenant",
            entity_id=tenant.id,
            target={"route": "network_access"},
        )
    except Exception:  # a notice must never undo the decision
        log.warning("network access notice failed", exc_info=True)
        return False
    return True


async def _decide(
    tenant_id: uuid.UUID,
    approve: bool,
    payload: DecisionPayload,
    admin: Any,
    db: Any,
    settings: Settings,
) -> dict[str, Any]:
    admin.require(AdminPermission.PILOT_MANAGE)
    tenant = await db.get(Tenant, tenant_id)
    if (
        tenant is None
        or tenant.deleted_at is not None
        or tenant.kind
        not in (
            TenantKind.SELLER,
            TenantKind.CREATOR,
        )
    ):
        raise NotFoundError("Workspace not found")
    previous = tenant.network_status
    changed = await decide(db, tenant, approve=approve, reason=payload.reason, label=admin.label)
    if changed:
        await record_audit(
            db,
            AuditAction.ADMIN_NETWORK_ACCESS_DECIDED,
            entity_type="tenants",
            entity_id=tenant.id,
            reason=payload.reason,
            context={
                "kind": tenant.kind,
                "status": tenant.network_status,
                "previous": previous,
                "admin": admin.label,
            },
            tenant_id=tenant.id,
        )
        # Durable before anyone is told, and before the workspace's next request.
        await db.commit()

    email_outcome, in_app = "NOT_SENT", False
    if changed:
        in_app = await _notice(tenant, approve)
        owner = await owner_user(db, tenant.id)
        address = (await _emails(db, {owner})).get(owner) if owner else None
        if address is None:
            email_outcome = "NO_EMAIL"
        else:
            try:
                result = await get_email_transport(settings).send(
                    _decision_email(address, tenant, approve, payload.reason, settings)
                )
                email_outcome = str(result.outcome)
            except Exception:
                log.warning("network access email failed", exc_info=True)
                email_outcome = "FAILED"
    return {
        "tenant_id": tenant.id,
        "kind": tenant.kind,
        "name": tenant.name,
        "status": tenant.network_status,
        "decided_at": tenant.network_decided_at,
        "decided_by": tenant.network_decided_by,
        "reason": tenant.network_reason,
        "changed": changed,
        "notice": {"email": email_outcome, "in_app": in_app},
    }


@router.post("/access-requests/{tenant_id}/verify", summary="Verify the account (R2 R3)")
@router.post("/access-requests/{tenant_id}/approve", summary="Verify (old name)")
async def approve_access(
    tenant_id: uuid.UUID,
    payload: DecisionPayload,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await _decide(tenant_id, True, payload, admin, db, settings)


@router.post(
    "/access-requests/{tenant_id}/request-changes", summary="Ask for changes, with a reason (R2 R3)"
)
@router.post("/access-requests/{tenant_id}/decline", summary="Ask for changes (old name)")
async def decline_access(
    tenant_id: uuid.UUID,
    payload: DecisionPayload,
    admin: CurrentAdmin,
    db: AdminDb,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await _decide(tenant_id, False, payload, admin, db, settings)
