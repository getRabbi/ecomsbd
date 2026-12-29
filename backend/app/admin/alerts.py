"""Tell staff that somebody waits: a payment to check, an account to verify, a hire whose
money does not settle by itself.

One notice in the operator's own shop for each (``FEEDBACK_NOTIFY_TENANT_ID``; the normal
dispatcher pushes it to their phone), and an e-mail to the people of the panel who may decide
it. E-mails are held back in a busy hour: the next one says how many wait.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa

from app.admin.models import AdminPermission, PlatformAdmin, admin_permissions_for
from app.billing.models import BillingPaymentSubmission, ManualPaymentState
from app.common.cache import RateLimiter
from app.core.clock import utc_now
from app.core.config import get_settings
from app.core.context import use_context
from app.core.logging import get_logger
from app.db.session import session_scope, system_session
from app.hires.models import Hire, HireEvent, HireState
from app.notifications.models import NotificationKind, Severity
from app.notifications.templates import render
from app.notifications.transport import EmailMessage
from app.tenants.models import NetworkStatus, Tenant

__all__ = ["alert_staff"]

log = get_logger("app.admin")

#: Who hears of it by e-mail.
_DECIDES = {
    "PAYMENT": AdminPermission.BILLING_GRANT,
    "VERIFICATION": AdminPermission.PILOT_MANAGE,
    "HIRE_HELD": AdminPermission.MARKET_MODERATE,
}
#: Where a hire's money can wait (``HireMoney.held_for``).
_HELD_IN = (HireState.MEASURING, HireState.DRAFT_APPROVED, HireState.SETTLED)
#: One e-mail of a kind in this many seconds, whatever arrives.
EMAIL_EVERY = 900


async def alert_staff(kind: str, subject_id: uuid.UUID) -> str:
    """The ``staff.alert`` handler's work. Returns a machine code."""
    if kind not in _DECIDES:
        return "UNKNOWN_KIND"
    async with system_session("staff alert: what waits") as db:
        if kind == "PAYMENT":
            payment = await db.get(BillingPaymentSubmission, subject_id)
            if payment is None or payment.state != ManualPaymentState.SUBMITTED:
                return "GONE"
            shop = await db.get(Tenant, payment.tenant_id)
            method = "Nagad" if payment.method == "NAGAD" else "bKash"
            what = f"৳{payment.amount_paisa / 100:,.0f} · {method}"
            waiting = await db.scalar(
                sa.select(sa.func.count())
                .select_from(BillingPaymentSubmission)
                .where(BillingPaymentSubmission.state == str(ManualPaymentState.SUBMITTED))
            )
        elif kind == "HIRE_HELD":
            hire = await db.get(Hire, subject_id)
            if hire is None or hire.state not in _HELD_IN:
                return "GONE"
            shop = await db.get(Tenant, hire.seller_tenant_id)
            what = f"৳{(hire.reserved_paisa or hire.funding_paisa) / 100:,.0f} · {hire.platform}"
            waiting = await db.scalar(
                sa.select(sa.func.count(sa.distinct(Hire.id)))
                .join(HireEvent, HireEvent.hire_id == Hire.id)
                .where(HireEvent.event == "MONEY_HELD", Hire.state.in_(_HELD_IN))
            )
        else:
            shop = await db.get(Tenant, subject_id)
            if shop is None or shop.network_status != NetworkStatus.REQUESTED:
                return "GONE"
            what = "creator" if shop.kind == "CREATOR" else "shop"
            waiting = await db.scalar(
                sa.select(sa.func.count())
                .select_from(Tenant)
                .where(
                    Tenant.network_status == str(NetworkStatus.REQUESTED),
                    Tenant.deleted_at.is_(None),
                    Tenant.is_test.is_(False),
                )
            )
        people = (
            await db.scalars(
                sa.select(PlatformAdmin).where(
                    PlatformAdmin.email.is_not(None), PlatformAdmin.revoked_at.is_(None)
                )
            )
        ).all()
        now = utc_now()
        addresses = [
            str(person.email)
            for person in people
            if person.is_usable(at=now) and _DECIDES[kind] in admin_permissions_for(person.role)
        ]
        # The day of the request: one that is sent again is a new alert.
        asked = shop.network_requested_at if shop and kind == "VERIFICATION" else None
        name = " ".join((shop.name if shop else "").split())[:60]

    await _in_app(kind, subject_id, {"kind": kind, "shop": name, "what": what}, str(asked or ""))
    sent = await _email(kind, name, what, int(waiting or 1), addresses)
    return f"EMAILED_{sent}" if sent else "NOTIFIED"


async def _in_app(kind: str, subject_id: uuid.UUID, params: dict[str, str], round_: str) -> None:
    from app.notifications.service import NotificationService

    operator = get_settings().feedback_notify_tenant_id
    if operator is None:
        return
    title, body = render(NotificationKind.STAFF_ALERT, params, "en") or ("", "")
    with use_context(tenant_id=operator):
        async with session_scope() as db:
            await NotificationService(db).notify(
                kind=NotificationKind.STAFF_ALERT,
                severity=Severity.ACTION,
                title=title,
                body=body,
                dedupe_key=f"staff:{kind}:{subject_id}:{round_}"[:120],
                payload={"params": params, "target": {"route": "notifications"}},
            )


async def _email(kind: str, name: str, what: str, waiting: int, addresses: list[str]) -> int:
    from app.api.deps import get_email_transport

    if not addresses:
        return 0
    turn = await RateLimiter().hit("staff-alert", kind, limit=1, window_seconds=EMAIL_EVERY)
    if not turn.allowed:
        return 0
    settings = get_settings()
    if kind == "PAYMENT":
        subject = f"Payment to check: {name}"
        first = f"{name} sent a payment: {what}."
        queue = f"Payments waiting: {waiting}."
    elif kind == "HIRE_HELD":
        subject = f"A hire's payment waits: {name}"
        first = f"A hire of {name} does not settle by itself: {what}. Decide it as a dispute."
        queue = f"Hires waiting: {waiting}."
    else:
        subject = f"Account to verify: {name}"
        first = f"{name} ({what}) asks to be verified."
        queue = f"Accounts waiting: {waiting}."
    sent = 0
    for address in addresses:
        try:
            result = await get_email_transport(settings).send(
                EmailMessage(
                    to_address=address,
                    subject=subject,
                    # Never the panel's address: a mailbox is not a safe place for it.
                    text_body=f"{first}\n{queue}\n\nOpen the staff panel to decide.\n",
                )
            )
            sent += int(result.delivered)
        except Exception:  # an alert must never keep the event on the queue
            log.warning("staff alert e-mail failed", exc_info=True)
    return sent
