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
from app.billing.online_models import OnlinePayment, OnlinePaymentState
from app.billing.online_staff import WAITING as ONLINE_WAITING
from app.common.cache import RateLimiter
from app.core.clock import business_date, utc_now
from app.core.config import get_settings
from app.core.context import use_context
from app.core.logging import get_logger
from app.db.session import session_scope, system_session
from app.hires.models import Hire, HireEvent, HireState
from app.market_ledger.models import MarketRailOperation
from app.market_ledger.payout_desk import WAITING as WITHDRAWALS_WAITING
from app.market_ledger.wallet import held_paisa
from app.notifications.models import NotificationKind, Severity
from app.notifications.templates import render
from app.notifications.transport import EmailMessage
from app.tenants.models import NetworkStatus, Tenant

__all__ = ["alert_staff"]

log = get_logger("app.admin")

#: Who hears of it by e-mail.
_DECIDES = {
    "PAYMENT": AdminPermission.BILLING_GRANT,
    "ONLINE_PAYMENT": AdminPermission.BILLING_GRANT,
    "ONLINE_STRANDED": AdminPermission.BILLING_GRANT,
    "VERIFICATION": AdminPermission.PILOT_MANAGE,
    "HIRE_HELD": AdminPermission.MARKET_MODERATE,
    "WITHDRAWAL": AdminPermission.PAYOUT_SEND,
    "WITHDRAWAL_LATE": AdminPermission.PAYOUT_SEND,
    "PAYOUT_FUNDS": AdminPermission.PAYOUT_SEND,
    "MONEY_CLOSING": AdminPermission.PAYOUT_SEND,
}
#: How a payment was made, in the staff's words. A new method shows its own name.
METHODS = {"BKASH": "bKash", "NAGAD": "Nagad", "EPS": "Online payment (EPS)"}
#: Where a hire's money can wait (``HireMoney.held_for``).
_HELD_IN = (HireState.MEASURING, HireState.DRAFT_APPROVED, HireState.SETTLED)
#: One e-mail of a kind in this many seconds, whatever arrives.
EMAIL_EVERY = 900


async def alert_staff(kind: str, subject_id: uuid.UUID) -> str:
    """The ``staff.alert`` handler's work. Returns a machine code."""
    if kind not in _DECIDES:
        return "UNKNOWN_KIND"
    #: What makes this a new alert about the same thing.
    asked: object = None
    async with system_session("staff alert: what waits") as db:
        if kind == "PAYMENT":
            payment = await db.get(BillingPaymentSubmission, subject_id)
            if payment is None or payment.state != ManualPaymentState.SUBMITTED:
                return "GONE"
            shop = await db.get(Tenant, payment.tenant_id)
            method = METHODS.get(payment.method, payment.method)
            what = f"৳{payment.amount_paisa / 100:,.0f} · {method}"
            waiting = await db.scalar(
                sa.select(sa.func.count())
                .select_from(BillingPaymentSubmission)
                .where(BillingPaymentSubmission.state == str(ManualPaymentState.SUBMITTED))
            )
        elif kind in ("ONLINE_PAYMENT", "ONLINE_STRANDED"):
            online = await db.get(OnlinePayment, subject_id)
            if online is None:
                return "GONE"
            shop = await db.get(Tenant, online.tenant_id)
            why = online.reason if online.state == OnlinePaymentState.REVIEW else None
            if kind == "ONLINE_STRANDED":
                why = "EPS settings are missing"
            elif online.state == OnlinePaymentState.PAID:
                why = "delivered, but its discount was no longer covered"
            why = why or online.last_result or "look at it"
            what = f"৳{online.amount_paisa / 100:,.0f} · {METHODS['EPS']} · {why}"
            asked = f"{why}:{online.checks}"
            waiting = await db.scalar(
                sa.select(sa.func.count()).select_from(OnlinePayment).where(*ONLINE_WAITING)
            )
        elif kind in ("WITHDRAWAL", "WITHDRAWAL_LATE"):
            payout = await db.get(MarketRailOperation, subject_id)
            if payout is None or payout.completed_at is not None:
                return "GONE"
            shop = await db.get(Tenant, payout.tenant_id)
            send = (payout.amount_paisa - payout.fee_paisa) / 100
            what = f"৳{send:,.2f} · {payout.destination_masked}"
            if kind == "WITHDRAWAL_LATE":
                asked = business_date()
            waiting = await db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketRailOperation)
                .where(*WITHDRAWALS_WAITING)
            )
        elif kind == "PAYOUT_FUNDS":
            shop, asked, waiting = None, business_date(), 1
            what = "The account that pays creators holds less than all their balances together"
        elif kind == "MONEY_CLOSING":
            held = await held_paisa(db, subject_id)
            if not held:
                return "GONE"
            shop = await db.get(Tenant, subject_id)
            what = f"৳{held / 100:,.2f} is left here: pay it back before the account is gone"
            waiting = 1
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
        if shop and kind == "VERIFICATION":
            asked = shop.network_requested_at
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
    elif kind == "ONLINE_STRANDED":
        subject = "Online payments cannot be checked"
        first = f"EPS cannot be asked about payments that were started. The oldest: {name}, {what}."
        queue = "Put the EPS settings back for the API and the worker. Nothing is lost meanwhile."
    elif kind == "ONLINE_PAYMENT":
        subject = f"Online payment to look at: {name}"
        first = f"An online payment of {name} needs a person: {what}."
        queue = f"Online payments waiting: {waiting}."
    elif kind == "WITHDRAWAL":
        subject = f"Withdrawal to send: {name}"
        first = f"{name} asked for a withdrawal: {what}."
        queue = f"Withdrawals waiting: {waiting}."
    elif kind == "WITHDRAWAL_LATE":
        subject = f"A withdrawal waits for more than a day: {name}"
        first = f"The oldest one is of {name}: {what}."
        queue = f"Withdrawals waiting: {waiting}."
    elif kind == "PAYOUT_FUNDS":
        subject = "The account for withdrawals is too low"
        first = f"{what}."
        queue = "Top it up, or write down its balance again if that is old."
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
