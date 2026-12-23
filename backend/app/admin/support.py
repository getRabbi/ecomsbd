"""Answers and notes on a support case.

A **reply** goes to the shop: a notice in their app and an e-mail to the person who wrote
(or the owner). A **note** stays in the panel. The words are saved before anything is sent,
so an answer that could not be delivered is still there, with how it went out beside it.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.auth import AdminPrincipal
from app.admin.models import (
    AdminPermission,
    SupportCase,
    SupportCaseMessage,
    SupportCaseStatus,
    SupportMessageKind,
)
from app.auth.identities import AuthIdentity
from app.common.audit import AuditAction, record_audit
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.context import use_context
from app.core.errors import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.db.session import session_scope
from app.network.service import owner_user
from app.notifications.models import NotificationKind, Severity
from app.notifications.service import NotificationService
from app.notifications.templates import render
from app.notifications.transport import EmailMessage
from app.tenants.models import Tenant, TenantUser
from app.tenants.roles import Permission

__all__ = ["add_message", "case_messages", "message_view"]

log = get_logger("app.admin")


def message_view(row: SupportCaseMessage) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "body": row.body,
        "author": row.author,
        "delivery": row.delivery,
        "created_at": row.created_at,
    }


async def case_messages(db: AsyncSession, case_id: uuid.UUID) -> list[SupportCaseMessage]:
    rows = await db.scalars(
        sa.select(SupportCaseMessage)
        .where(SupportCaseMessage.case_id == case_id)
        .order_by(SupportCaseMessage.created_at, SupportCaseMessage.id)
    )
    return list(rows.all())


async def add_message(
    db: AsyncSession,
    admin: AdminPrincipal,
    settings: Settings,
    case_id: uuid.UUID,
    *,
    kind: SupportMessageKind,
    body: str,
    status: SupportCaseStatus | None = None,
) -> tuple[SupportCase, SupportCaseMessage]:
    """Write it, move the case if asked, and only then send it."""
    admin.require(AdminPermission.SUPPORT_CASE_WRITE)
    case = await db.get(SupportCase, case_id)
    if case is None:
        raise NotFoundError("No such support case")
    text = body.strip()
    if not text:
        raise ValidationError("Write something first", details={"field": "body"})
    reply = kind == SupportMessageKind.REPLY
    if reply and case.tenant_id is None:
        raise ValidationError("This case is about no shop, so there is nobody to answer")

    row = SupportCaseMessage(
        case_id=case.id, kind=str(kind), body=text, author=admin.label, delivery={}
    )
    db.add(row)
    if status is not None:
        case.status = str(status)
        case.resolved_at = utc_now() if status.is_terminal else None
        if status.is_terminal and not case.resolution:
            case.resolution = text
    elif case.status == SupportCaseStatus.OPEN:
        case.status = str(SupportCaseStatus.INVESTIGATING)
    if case.assigned_to is None:
        case.assigned_to = admin.label[:120]
    await db.flush()
    await record_audit(
        db,
        AuditAction.SUPPORT_CASE_REPLIED if reply else AuditAction.SUPPORT_CASE_NOTED,
        entity_type="support_case",
        entity_id=case.id,
        context={"admin": admin.label, "reference": case.reference, "status": case.status},
        tenant_id=case.tenant_id,
    )
    await db.commit()
    if reply:
        row.delivery = await _deliver(db, settings, case, row)
        await db.commit()
    return case, row


async def _deliver(
    db: AsyncSession, settings: Settings, case: SupportCase, row: SupportCaseMessage
) -> dict[str, Any]:
    if case.tenant_id is None:  # checked before it was written
        return {}
    shop = await db.get(Tenant, case.tenant_id)
    person = await _writer(db, case) or await owner_user(db, case.tenant_id)
    outcome: dict[str, Any] = {"in_app": False, "email": "NO_EMAIL"}
    if shop is None:
        return outcome
    try:
        await _notice(case, row, person)
        outcome["in_app"] = True
    except Exception:  # the answer is saved: a failed notice must not lose it
        log.warning("support reply notice failed", exc_info=True)
    address = (
        await db.scalar(
            sa.select(AuthIdentity.normalized_email)
            .where(AuthIdentity.user_id == person, AuthIdentity.normalized_email.is_not(None))
            .order_by(AuthIdentity.email_verified.desc())
            .limit(1)
        )
        if person
        else None
    )
    if address:
        from app.api.deps import get_email_transport

        try:
            sent = await get_email_transport(settings).send(
                _email(address, shop, case, row, settings)
            )
            outcome["email"] = str(sent.outcome)
        except Exception:
            log.warning("support reply e-mail failed", exc_info=True)
            outcome["email"] = "FAILED"
    return outcome


async def _writer(db: AsyncSession, case: SupportCase) -> uuid.UUID | None:
    """The member who sent the feedback, while they are still in the shop."""
    try:
        user_id = uuid.UUID(str((case.metadata_json or {}).get("user_id")))
    except ValueError:
        return None
    return await db.scalar(
        sa.select(TenantUser.user_id).where(
            TenantUser.tenant_id == case.tenant_id,
            TenantUser.user_id == user_id,
            TenantUser.is_active.is_(True),
        )
    )


async def _notice(case: SupportCase, row: SupportCaseMessage, person: uuid.UUID | None) -> None:
    params = {"reference": case.reference, "text": row.body}
    title, body = render(NotificationKind.SUPPORT_REPLY, params, "en") or ("", row.body)
    with use_context(tenant_id=case.tenant_id):
        async with session_scope() as db:
            await NotificationService(db).notify(
                kind=NotificationKind.SUPPORT_REPLY,
                severity=Severity.ACTION,
                title=title,
                body=body,
                dedupe_key=f"support:{row.id}",
                entity_type="support_case",
                entity_id=case.id,
                user_id=person,
                audience=None if person else Permission.SETTINGS_MANAGE,
                payload={"params": params, "target": {"route": "notifications"}},
            )


def _email(
    to: str, shop: Tenant, case: SupportCase, row: SupportCaseMessage, settings: Settings
) -> EmailMessage:
    asked = " ".join((case.detail or case.subject).split())[:300]
    return EmailMessage(
        to_address=to,
        subject=f"ecomsbd support: {case.reference}",
        text_body=(
            f"{row.body}\n\n"
            f"--\necomsbd support\n{shop.name}, {case.reference}\n"
            f"You wrote / আপনি লিখেছিলেন: {asked}\n\n"
            "To write back, reply to this e-mail or send feedback in the app.\n"
            "উত্তর দিতে এই ইমেইলে রিপ্লাই করুন, অথবা অ্যাপ থেকে ফিডব্যাক পাঠান।\n"
        ),
        reply_to=settings.support_email,
        idempotency_key=f"support-reply:{row.id}",
    )
