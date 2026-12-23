"""Who may enter the staff panel, and as what.

``GET /admin/people``
    Everyone with a way in, and those who were put out.
``POST /admin/people``
    Let a person in by e-mail address, with a role and optionally an end date. They get an
    e-mail with the panel's address, and the login in front of the panel lets them through.
``PUT /admin/people/{id}``
    Change the name, role or end date.
``POST /admin/people/{id}/revoke``
    Put them out. It works on their next click: every request reads the row.
``POST /admin/people/{id}/invite``
    Send the e-mail again, and repeat the outer door's update when that failed.

``admin.people_manage`` (SUPERADMIN) on every route, all of it audited. One SUPERADMIN who
comes in by e-mail and has no end date always stays.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator

from app.admin.access import sync_group
from app.admin.auth import AdminPrincipal
from app.admin.models import AdminPermission, PlatformAdmin, PlatformAdminRole
from app.api.deps import SettingsDep, get_email_transport
from app.api.v1.admin import AdminDb, CurrentAdmin
from app.auth.identities import MAX_EMAIL_LENGTH, normalize_email
from app.common.audit import AuditAction, record_audit
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError
from app.core.logging import get_logger
from app.core.redaction import mask_email
from app.notifications.transport import EmailMessage

__all__ = ["router"]

log = get_logger(__name__)


async def _people_manager(admin: CurrentAdmin) -> AdminPrincipal:
    admin.require(AdminPermission.PEOPLE_MANAGE)
    return admin


Manager = Annotated[AdminPrincipal, Depends(_people_manager)]

router = APIRouter(prefix="/admin/people", tags=["admin"], include_in_schema=False)


class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: PlatformAdminRole
    #: Days from now until it ends by itself; ``None`` = no end date.
    ends_in_days: int | None = Field(default=None, ge=1, le=730)

    @field_validator("name")
    @classmethod
    def _a_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or cleaned.lower().startswith("bootstrap:"):
            raise ValueError("Write the person's name")
        return cleaned

    def ends_at(self) -> datetime | None:
        return utc_now() + timedelta(days=self.ends_in_days) if self.ends_in_days else None


class InviteIn(BaseModel):
    #: Where the panel is, as the sender's browser sees it: the API does not know the address.
    panel: str = Field(pattern=r"^/[a-z0-9-]{12,64}$")


class NewPersonIn(PersonIn):
    email: str = Field(max_length=MAX_EMAIL_LENGTH)
    panel: str | None = Field(default=None, pattern=r"^/[a-z0-9-]{12,64}$")

    @field_validator("email")
    @classmethod
    def _an_address(cls, value: str) -> str:
        cleaned = normalize_email(value)
        if not re.fullmatch(r"[^@\s,;<>\"]{1,64}@[a-z0-9.\-]{1,255}\.[a-z]{2,}", cleaned):
            raise ValueError("Write one e-mail address")
        return cleaned


class ChangePersonIn(PersonIn):
    #: Leave the end date as it is; ``ends_in_days`` is then not read.
    keep_end: bool = False


class RevokeIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


def _view(row: PlatformAdmin, admin: AdminPrincipal) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.label,
        "email": row.email,
        "role": row.role,
        "live": row.is_usable(),
        "is_me": row.id == admin.admin_id,
        "added_at": row.created_at,
        "last_seen_at": row.last_used_at,
        "ends_at": row.expires_at,
        "revoked_at": row.revoked_at,
        "revoked_reason": row.revoked_reason,
    }


async def _live(db: AdminDb, person_id: uuid.UUID) -> PlatformAdmin:
    # Every live row is locked, so two people cannot put each other out at the same moment.
    rows = await db.scalars(
        sa.select(PlatformAdmin)
        .where(PlatformAdmin.revoked_at.is_(None))
        .order_by(PlatformAdmin.id)
        .with_for_update()
    )
    row = next((r for r in rows if r.id == person_id), None)
    if row is None:
        raise NotFoundError("Nobody with access has this id")
    return row


async def _keep_one_superadmin(db: AdminDb) -> None:
    """Called after the change and before the commit."""
    await db.flush()
    left = await db.scalar(
        sa.select(sa.func.count())
        .select_from(PlatformAdmin)
        .where(
            PlatformAdmin.role == str(PlatformAdminRole.SUPERADMIN),
            PlatformAdmin.email.is_not(None),
            PlatformAdmin.is_active.is_(True),
            PlatformAdmin.revoked_at.is_(None),
            PlatformAdmin.expires_at.is_(None),
        )
    )
    if not left:
        raise ConflictError("The last SUPERADMIN without an end date must stay")


def _stays(row: PlatformAdmin) -> bool:
    return (
        row.role == PlatformAdminRole.SUPERADMIN
        and row.email is not None
        and row.is_active
        and row.expires_at is None
    )


def _invitation(row: PlatformAdmin, panel: str, settings: Settings) -> EmailMessage:
    link = (settings.public_web_url or "https://app.ecomsbd.com").rstrip("/") + panel
    return EmailMessage(
        to_address=str(row.email),
        subject="ecomsbd staff panel: you have access",
        text_body=(
            f"{row.label}, you can now open the ecomsbd staff panel ({row.role}).\n\n"
            f"Open it here: {link}\n"
            f"Sign in with this e-mail address ({row.email}). Please keep the link to yourself.\n\n"
            "আপনি এখন ecomsbd স্টাফ প্যানেল খুলতে পারবেন। উপরের লিংকে গিয়ে এই ইমেইল দিয়ে "
            "সাইন ইন করুন। লিংকটি কাউকে দেবেন না।"
        ),
        reply_to=settings.support_email,
    )


async def _tell(row: PlatformAdmin, panel: str | None, settings: Settings) -> str:
    if panel is None:
        return "NOT_SENT"
    try:
        result = await get_email_transport(settings).send(_invitation(row, panel, settings))
        return str(result.outcome)
    except Exception:  # an e-mail must never undo the access
        log.warning("staff panel invitation failed", exc_info=True)
        return "FAILED"


@router.get("", summary="Who has access to the staff panel")
async def people(admin: Manager, db: AdminDb) -> dict[str, Any]:
    rows = (
        await db.scalars(
            sa.select(PlatformAdmin)
            .order_by(PlatformAdmin.revoked_at.is_not(None), PlatformAdmin.created_at.desc())
            .limit(200)
        )
    ).all()
    return {"items": [_view(row, admin) for row in rows]}


@router.post("", summary="Let a person in")
async def add_person(
    payload: NewPersonIn, admin: Manager, db: AdminDb, settings: SettingsDep
) -> dict[str, Any]:
    taken = await db.scalar(
        sa.select(PlatformAdmin.id).where(
            PlatformAdmin.revoked_at.is_(None),
            sa.or_(PlatformAdmin.email == payload.email, PlatformAdmin.label == payload.name),
        )
    )
    if taken is not None:
        raise ConflictError("Somebody with this e-mail address or name already has access")
    row = PlatformAdmin(
        label=payload.name,
        email=payload.email,
        role=str(payload.role),
        expires_at=payload.ends_at(),
    )
    db.add(row)
    await db.flush()
    await _audit(db, AuditAction.ADMIN_PERSON_ADDED, row, admin)
    # Durable before the door opens and before anyone is told.
    await db.commit()
    door = await sync_group(db, settings)
    return _view(row, admin) | {
        "door": door,
        "email_sent": await _tell(row, payload.panel, settings),
    }


@router.put("/{person_id}", summary="Change a person's name, role or end date")
async def change_person(
    person_id: uuid.UUID, payload: ChangePersonIn, admin: Manager, db: AdminDb
) -> dict[str, Any]:
    row = await _live(db, person_id)
    stayed = _stays(row)
    same_name = await db.scalar(
        sa.select(PlatformAdmin.id).where(
            PlatformAdmin.revoked_at.is_(None),
            PlatformAdmin.label == payload.name,
            PlatformAdmin.id != person_id,
        )
    )
    if same_name is not None:
        raise ConflictError("Somebody with this name already has access")
    before = {"role": row.role, "ends_at": row.expires_at}
    row.label, row.role = payload.name, str(payload.role)
    if not payload.keep_end:
        row.expires_at = payload.ends_at()
    if stayed:
        await _keep_one_superadmin(db)
    await _audit(db, AuditAction.ADMIN_PERSON_CHANGED, row, admin, before=before)
    return _view(row, admin)


@router.post("/{person_id}/revoke", summary="Put a person out")
async def revoke_person(
    person_id: uuid.UUID, payload: RevokeIn, admin: Manager, db: AdminDb, settings: SettingsDep
) -> dict[str, Any]:
    row = await _live(db, person_id)
    stayed = _stays(row)
    row.is_active, row.revoked_at, row.revoked_reason = False, utc_now(), payload.reason
    if stayed:
        await _keep_one_superadmin(db)
    await _audit(db, AuditAction.ADMIN_PERSON_REVOKED, row, admin, reason=payload.reason)
    await db.commit()
    return _view(row, admin) | {"door": await sync_group(db, settings)}


@router.post("/{person_id}/invite", summary="Send the invitation again")
async def invite_again(
    person_id: uuid.UUID, payload: InviteIn, admin: Manager, db: AdminDb, settings: SettingsDep
) -> dict[str, Any]:
    row = await db.get(PlatformAdmin, person_id)
    if row is None or row.email is None or not row.is_usable():
        raise NotFoundError("Nobody with access by e-mail has this id")
    door = await sync_group(db, settings)
    return _view(row, admin) | {
        "door": door,
        "email_sent": await _tell(row, payload.panel, settings),
    }


async def _audit(
    db: AdminDb,
    action: AuditAction,
    row: PlatformAdmin,
    admin: AdminPrincipal,
    *,
    before: dict[str, Any] | None = None,
    reason: str | None = None,
) -> None:
    def day(value: datetime | None) -> str | None:
        return value.isoformat() if value else None

    context: dict[str, Any] = {
        "admin": admin.label,
        "name": row.label,
        "address": mask_email(row.email) if row.email else None,
        "role": row.role,
        "ends_at": day(row.expires_at),
    }
    if before is not None:
        context["before"] = {"role": before["role"], "ends_at": day(before["ends_at"])}
    await record_audit(
        db,
        action,
        entity_type="platform_admin",
        entity_id=row.id,
        reason=reason,
        context=context,
    )
