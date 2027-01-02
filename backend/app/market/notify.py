"""What follows a deal event (WP-M2.1/M2.2, spec §3.15).

``market.contract.changed`` (the seller's outbox; payload ``event``, ``actor``
and the ids) and ``market.message.created`` (the recipient's outbox) land here
from :mod:`app.market.jobs`:

* the in-app notification (and, through the dispatcher, a push within the
  market quiet hours and daily cap) for whichever workspace did not act;
* the public projections a contract change moves (the deal's creators band, the
  creator's storefront);
* the seller's public webhooks ``market.contract.started`` / ``.ended``.

Notifications are written in a tenant-scoped session per recipient (the
``app.billing.jobs`` pattern); the dedupe key makes a replay add nothing.
Names only: never a customer, an amount or the text of a message.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent
from app.core.context import use_context
from app.core.logging import get_logger
from app.creators.models import CreatorProfile
from app.market.deal_models import MarketContract, MarketMessage, MarketThread, Party
from app.market.models import MarketListing, SellerMarketSettings
from app.tenants.models import Tenant

__all__ = [
    "CONTRACT_EVENTS",
    "commission_event",
    "on_commission_changed",
    "on_contract_changed",
    "on_dispute_changed",
    "on_level_changed",
    "on_listing_taken_down",
    "on_message_created",
    "on_money_changed",
    "recipients_for",
]

log = get_logger(__name__)

#: Events whose recipient is fixed, whoever acted.
_TO_SELLER = frozenset(
    {
        "APPLICATION_RECEIVED",
        "SAMPLE_REQUESTED",
        "TERMS_ACCEPTED",
        "INVITE_DECLINED",
        "CLAIM_SUBMITTED",
        # WP-M6.4 sponsored posts
        "SPONSOR_ACCEPTED",
        "SPONSOR_DECLINED",
        "SPONSOR_POST_SUBMITTED",
        "SPONSOR_CANCELLED",
        "SPONSOR_EXPIRED",
        "SPONSOR_AUTO_APPROVED",
    }
)
_TO_CREATOR = frozenset(
    {
        "INVITE_RECEIVED",
        "APPLICATION_DECLINED",
        "SAMPLE_APPROVED",
        "SAMPLE_DECLINED",
        "TERMS_UPDATED",
        "TERMS_PENDING",
        "TERMS_REDUCED",
        "LISTING_PAUSED",
        "LISTING_LIVE",
        "FIRST_CLICK",
        "CLAIM_APPROVED",
        "CLAIM_DECLINED",
        "SPONSOR_WITHDRAWN",
        "SPONSOR_CHANGES_REQUESTED",
        "SPONSOR_RELEASED",
    }
)
#: Events where the side that did not act hears about it (both for SYSTEM).
_OTHER_SIDE = frozenset({"STARTED", "PAUSED", "RESUMED", "ENDED"})
#: The deal itself stopped or came back: the creator's page lists live deals only.
_LISTING_MOVED = frozenset({"LISTING_PAUSED", "LISTING_LIVE"})
#: Both parties hear it, and no projection moves (WP-M6.4).
_BOTH = frozenset({"SPONSOR_REFUNDED"})
CONTRACT_EVENTS = _TO_SELLER | _TO_CREATOR | _OTHER_SIDE | _BOTH
_WEBHOOK_TOPICS = {"STARTED": "market.contract.started", "ENDED": "market.contract.ended"}


def _id(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def recipients_for(event: str, actor: str) -> list[Party]:
    if event in _TO_SELLER:
        return [Party.SELLER]
    if event in _TO_CREATOR:
        return [Party.CREATOR]
    if event in _BOTH:
        return [Party.SELLER, Party.CREATOR]
    if event in _OTHER_SIDE:
        if actor == Party.SELLER:
            return [Party.CREATOR]
        if actor == Party.CREATOR:
            return [Party.SELLER]
        return [Party.SELLER, Party.CREATOR]
    return []


async def _seller_name(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    public = await db.scalar(
        sa.select(SellerMarketSettings.public_name).where(
            SellerMarketSettings.tenant_id == tenant_id
        )
    )
    return public or await db.scalar(sa.select(Tenant.name).where(Tenant.id == tenant_id)) or ""


async def _creator_name(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    profile = await db.scalar(
        sa.select(CreatorProfile).where(CreatorProfile.tenant_id == tenant_id)
    )
    if profile is None:
        return ""
    return f"{profile.display_name} (@{profile.handle})" if profile.handle else profile.display_name


async def _notify(
    tenant_id: uuid.UUID,
    *,
    kind: str,
    params: dict[str, Any],
    dedupe_key: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    target: dict[str, Any],
    audience: Any = None,
) -> None:
    from app.db.session import session_scope
    from app.notifications.models import NotificationKind, Severity
    from app.notifications.service import NotificationService
    from app.notifications.templates import render
    from app.tenants.roles import Permission

    notification_kind = NotificationKind(kind)
    title, body = render(notification_kind, params, "en") or ("", "")
    with use_context(tenant_id=tenant_id):
        async with session_scope() as db:
            await NotificationService(db).notify(
                kind=notification_kind,
                severity=Severity.ACTION,
                title=title,
                body=body,
                dedupe_key=dedupe_key,
                entity_type=entity_type,
                entity_id=entity_id,
                audience=audience or Permission.MARKET_VIEW,
                payload={"params": params, "target": target},
            )


async def on_listing_taken_down(
    session: AsyncSession, event: OutboxEvent, listing_id: uuid.UUID
) -> None:
    """Staff took a live deal down: tell the shop. The reason is on its deals page."""
    listing = await session.get(MarketListing, listing_id)
    if listing is None:
        return
    await _notify(
        listing.tenant_id,
        kind="MARKET_DEAL_UPDATE",
        params={
            "event": "TAKEN_DOWN",
            "who": "ecomsbd",
            "deal": listing.title_en,
            "deal_bn": listing.title_bn or listing.title_en,
        },
        dedupe_key=f"mkt:{event.id}:SELLER",
        entity_type="market_listing",
        entity_id=listing.id,
        target={"route": "market_seller", "event": "TAKEN_DOWN", "listing_id": str(listing.id)},
    )


async def on_contract_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Handler body for ``market.contract.changed`` (the dispatcher's system session)."""
    from app.market.projections import sync_creator, sync_listing

    payload = event.payload or {}
    name = str(payload.get("event") or "")
    actor = str(payload.get("actor") or Party.SYSTEM)
    listing_id = _id(payload.get("listing_id"))
    contract_id = _id(payload.get("contract_id"))
    seller_tenant_id = event.tenant_id
    creator_tenant_id = _id(payload.get("creator_tenant_id"))
    contract = await session.get(MarketContract, contract_id) if contract_id else None
    if contract is not None:
        creator_tenant_id = contract.creator_tenant_id
        seller_tenant_id = contract.seller_tenant_id
        listing_id = contract.listing_id
    if name not in CONTRACT_EVENTS or seller_tenant_id is None or creator_tenant_id is None:
        log.error(
            "market contract event without its parties",
            extra={"outbox_event_id": str(event.id), "market_event": name},
        )
        return
    listing = await session.get(MarketListing, listing_id) if listing_id else None
    deal_en = listing.title_en if listing else ""
    deal_bn = (listing.title_bn or listing.title_en) if listing else ""
    names = {
        Party.SELLER: await _creator_name(session, creator_tenant_id),
        Party.CREATOR: await _seller_name(session, seller_tenant_id),
    }
    for side in recipients_for(name, actor):
        tenant_id = seller_tenant_id if side is Party.SELLER else creator_tenant_id
        target: dict[str, Any] = {
            "route": "market_seller" if side is Party.SELLER else "market_studio",
            "event": name,
        }
        for key in (
            "contract_id",
            "application_id",
            "invite_id",
            "sample_request_id",
            "claim_id",
            "sponsorship_id",
            "listing_id",
        ):
            if payload.get(key):
                target[key] = str(payload[key])
        await _notify(
            tenant_id,
            kind="MARKET_DEAL_UPDATE",
            params={"event": name, "who": names[side], "deal": deal_en, "deal_bn": deal_bn},
            dedupe_key=f"mkt:{event.id}:{side}",
            entity_type="market_contract" if contract_id else "market_listing",
            entity_id=contract_id or listing_id,
            target=target,
        )
    if name in _OTHER_SIDE and listing_id is not None:
        await sync_listing(session, listing_id)
        await sync_creator(session, creator_tenant_id)
    elif name in _LISTING_MOVED:
        await sync_creator(session, creator_tenant_id)
    topic = _WEBHOOK_TOPICS.get(name)
    if topic is not None and contract_id is not None:
        from app.public_api.webhooks import schedule_market_webhook

        await schedule_market_webhook(
            session,
            tenant_id=seller_tenant_id,
            topic=topic,
            data={"contract_id": str(contract_id), "listing_id": str(listing_id)},
            event_id=event.id,
        )
    if name == "STARTED":
        # WP-M6.2: both sides' first_contract funnel step.
        from app.market.funnel import record_steps
        from app.product_events.models import ProductEventName

        await record_steps(
            session, ProductEventName.FIRST_CONTRACT, seller_tenant_id, creator_tenant_id
        )


async def on_message_created(session: AsyncSession, event: OutboxEvent) -> None:
    """Handler body for ``market.message.created``: one notice per thread an hour."""
    from app.core.clock import utc_now

    payload = event.payload or {}
    message = await session.get(MarketMessage, _id(payload.get("message_id")))
    if message is None:
        return
    thread = await session.get(MarketThread, message.thread_id)
    if thread is None:
        return
    to_seller = str(payload.get("to")) == Party.SELLER
    recipient = thread.seller_tenant_id if to_seller else thread.creator_tenant_id
    who = (
        await _creator_name(session, thread.creator_tenant_id)
        if to_seller
        else await _seller_name(session, thread.seller_tenant_id)
    )
    listing = await session.get(MarketListing, thread.listing_id) if thread.listing_id else None
    subject = ""
    if listing is None:
        from app.hires.threads import subjects

        subject = (await subjects(session, [thread])).get(thread.id, "")
    hour = utc_now().strftime("%Y%m%d%H")
    await _notify(
        recipient,
        kind="MARKET_MESSAGE",
        params={
            "who": who,
            "deal": listing.title_en if listing else subject,
            "deal_bn": (listing.title_bn or listing.title_en) if listing else subject,
            "kind": message.kind,
        },
        dedupe_key=f"mkt-msg:{thread.id}:{hour}"
        if message.kind not in ("OFFER", "SPONSORED")
        else f"mkt-offer:{message.id}",
        entity_type="market_thread",
        entity_id=thread.id,
        target={
            "route": "market_seller_inbox" if to_seller else "market_studio_inbox",
            "thread_id": str(thread.id),
        },
    )


_COMMISSION_WEBHOOKS = {
    "ATTRIBUTED": "market.order.attributed",
    "EARNED": "market.commission.earned",
    "RELEASABLE": "market.commission.released",
    "VOIDED": "market.commission.voided",
}


def commission_event(from_state: str | None, to_state: str, reason: str) -> str | None:
    """The name of one commission move for people (``None``: nothing to say)."""
    if reason.startswith("CLAWBACK"):
        return "CLAWBACK"
    if reason == "PARTIAL_ITEMS_UNKNOWN":
        return "PARTIAL_ITEMS_UNKNOWN"
    if from_state == to_state:
        # Same-state notes (integrity cleared, a dispute outcome or adjustment)
        # are told by their own events, never as a second EARNED or VOIDED.
        return None
    if from_state is None and to_state == "TRACKED":
        return "ATTRIBUTED"
    if to_state == "EARNED":
        return "EARNED"
    if to_state == "RELEASABLE":
        return "RELEASABLE"
    if to_state == "VOID" and from_state is not None:
        return "VOIDED"
    return None


async def _money_available(session: AsyncSession, creator: uuid.UUID) -> None:
    """Money reached the creator's balance. Many orders may do so in one run, so it is said
    once a day, with the whole balance."""
    from app.core.clock import business_date
    from app.market_ledger.models import AccountKind
    from app.market_ledger.service import LedgerService

    available = await LedgerService(session).balance(creator, AccountKind.CREATOR_AVAILABLE)
    if available <= 0:  # it went against what they owed
        return
    await _notify(
        creator,
        kind="MARKET_DEAL_UPDATE",
        params={"event": "MONEY_AVAILABLE", "amount_paisa": available},
        dedupe_key=f"mkt-money:MONEY_AVAILABLE:{business_date().isoformat()}",
        entity_type="market_money",
        entity_id=None,
        target={"route": "market_studio_earnings", "id": ""},
    )


async def on_commission_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Handler body for ``market.commission.changed``: the creator's earning
    moments (§3.15, §5.5), the seller's first sale and tasks, public webhooks.
    Never a customer: the creator hears the deal, the amount and the date."""
    from app.commissions.models import CommissionState, MarketCommission
    from app.core.clock import business_date

    payload = event.payload or {}
    commission = await session.get(MarketCommission, _id(payload.get("commission_id")))
    if commission is None:
        return
    from_state = payload.get("from")
    to_state = str(payload.get("to") or "")
    if payload.get("reason") == "ESCROW_RELEASED":
        await _money_available(session, commission.creator_tenant_id)
        return
    name = commission_event(from_state, to_state, str(payload.get("reason") or ""))
    if name is None:
        return
    contract = await session.get(MarketContract, commission.contract_id)
    listing = await session.get(MarketListing, contract.listing_id) if contract else None
    params: dict[str, Any] = {
        "event": name,
        "deal": listing.title_en if listing else "",
        "deal_bn": (listing.title_bn or listing.title_en) if listing else "",
        "amount_paisa": commission.net_to_creator_paisa
        if name in ("EARNED", "RELEASABLE")
        else commission.commission_paisa + commission.bonus_paisa,
        "date": business_date(at=commission.hold_until).isoformat()
        if commission.hold_until
        else "",
    }
    if name == "PARTIAL_ITEMS_UNKNOWN":
        await _notify(
            commission.seller_tenant_id,
            kind="MARKET_DEAL_UPDATE",
            params={**params, "who": await _creator_name(session, commission.creator_tenant_id)},
            dedupe_key=f"mkt-partial:{commission.id}",
            entity_type="order",
            entity_id=commission.order_id,
            target={"route": "order", "id": str(commission.order_id)},
        )
        return
    # Where ecomsbd pays, "released" means nothing until the money is in the balance:
    # ``_money_available`` says that, once a day.
    if name != "RELEASABLE" or commission.settlement_mode != "ESCROW":
        await _notify(
            commission.creator_tenant_id,
            kind="MARKET_DEAL_UPDATE",
            params={**params, "who": await _seller_name(session, commission.seller_tenant_id)},
            dedupe_key=f"mkt-com:{commission.id}:{name}",
            entity_type="market_commission",
            entity_id=commission.id,
            target={"route": "market_studio_earnings", "commission_id": str(commission.id)},
        )
    if name == "EARNED":
        earned = await session.scalar(
            sa.select(sa.func.count())
            .select_from(MarketCommission)
            .where(
                MarketCommission.contract_id == commission.contract_id,
                MarketCommission.earned_at.is_not(None),
                MarketCommission.state != CommissionState.VOID,
            )
        )
        if int(earned or 0) <= 1:
            await _notify(
                commission.seller_tenant_id,
                kind="MARKET_DEAL_UPDATE",
                params={
                    **params,
                    "event": "FIRST_SALE",
                    "who": await _creator_name(session, commission.creator_tenant_id),
                },
                dedupe_key=f"mkt-first-sale:{commission.contract_id}",
                entity_type="market_contract",
                entity_id=commission.contract_id,
                target={"route": "market_seller", "contract_id": str(commission.contract_id)},
            )
    topic = _COMMISSION_WEBHOOKS.get(name)
    if topic is not None:
        from app.public_api.webhooks import schedule_market_webhook

        await schedule_market_webhook(
            session,
            tenant_id=commission.seller_tenant_id,
            topic=topic,
            data={
                "order_id": str(commission.order_id),
                "contract_id": str(commission.contract_id),
                "commission_id": str(commission.id),
            },
            event_id=event.id,
        )


# ------------------------------------------------------------ money (WP-M4) ---

#: ``market.statement.changed`` event → (seller event, creator event); ``None``
#: means that side is not told.
_MONEY_EVENTS: dict[str, tuple[str | None, str | None]] = {
    "STATEMENT_ISSUED": ("STATEMENT_DUE", "STATEMENT_READY"),
    "STATEMENT_PAID_MARKED": (None, "STATEMENT_PAID_MARKED"),
    "STATEMENT_UNANSWERED": (None, "STATEMENT_UNANSWERED"),
    "STATEMENT_SETTLED": ("STATEMENT_SETTLED", None),
    "STATEMENT_OVERDUE": ("STATEMENT_OVERDUE", "STATEMENT_LATE"),
    "FEE_INVOICE_ISSUED": ("FEE_INVOICE", None),
    "FEE_INVOICE_OVERDUE": ("FEE_OVERDUE", None),
    "FEE_INVOICE_PAID": ("FEE_PAID", None),
    "DEPOSIT_RECEIVED": ("DEPOSIT_RECEIVED", None),
    "FUNDING_PENDING": ("FUNDING_LOW", "FUNDING_PENDING"),
    "PAYOUT_PAID": (None, "PAYOUT_PAID"),
    "PAYOUT_FAILED": (None, "PAYOUT_FAILED"),
    "RECEIVE_METHOD_CHANGED": (None, "RECEIVE_METHOD_CHANGED"),
}


async def on_money_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Handler body for ``market.statement.changed`` (statements, fee invoices,
    wallet and payouts). Seller notices go to ``market.money`` holders."""
    from app.core.clock import business_date
    from app.market_ledger.models import MarketFeeInvoice, MarketRailOperation, MarketStatement
    from app.tenants.roles import Permission

    payload = event.payload or {}
    name = str(payload.get("event") or "")
    sides = _MONEY_EVENTS.get(name)
    if sides is None:
        log.error(
            "market money event without a known name",
            extra={"outbox_event_id": str(event.id), "market_event": name},
        )
        return
    seller = _id(payload.get("seller_tenant_id"))
    creator = _id(payload.get("creator_tenant_id"))
    params: dict[str, Any] = {"event": name}
    if name == "RECEIVE_METHOD_CHANGED":
        params["method"] = str(payload.get("method") or "")[:40]
    entity_type, entity_id = "market_money", None
    statement_id = _id(payload.get("statement_id"))
    if statement_id is not None:
        statement = await session.get(MarketStatement, statement_id)
        if statement is None:
            return
        seller, creator = statement.seller_tenant_id, statement.creator_tenant_id
        params["amount_paisa"] = statement.amount_paisa
        params["date"] = business_date(at=statement.due_at).isoformat()
        entity_type, entity_id = "market_statement", statement.id
        if name == "STATEMENT_SETTLED" and payload.get("reason") == "AUTO_CONFIRMED":
            sides = ("STATEMENT_SETTLED", "STATEMENT_AUTO_CONFIRMED")
        if name == "STATEMENT_SETTLED" and payload.get("reason") == "NOTHING_DUE":
            return
    invoice_id = _id(payload.get("invoice_id"))
    if invoice_id is not None:
        invoice = await session.get(MarketFeeInvoice, invoice_id)
        if invoice is None:
            return
        params["amount_paisa"] = invoice.amount_paisa
        params["date"] = business_date(at=invoice.due_at).isoformat()
        entity_type, entity_id = "market_fee_invoice", invoice.id
    operation_id = _id(payload.get("operation_id"))
    if operation_id is not None:
        operation = await session.get(MarketRailOperation, operation_id)
        if operation is not None:
            # "Sent to you" names what arrives; a failed withdrawal gives all of it back.
            fee = operation.fee_paisa if name == "PAYOUT_PAID" else 0
            params["amount_paisa"] = operation.amount_paisa - fee
            if name == "PAYOUT_FAILED" and operation.note:
                params["reason"] = operation.note
            entity_type, entity_id = "market_rail_operation", operation.id
    commission_id = _id(payload.get("commission_id"))
    if commission_id is not None and entity_id is None:
        from app.commissions.models import MarketCommission

        commission = await session.get(MarketCommission, commission_id)
        if commission is not None:
            params["amount_paisa"] = commission.net_to_creator_paisa or int(
                (commission.expected_quote or {}).get("net_to_creator_paisa") or 0
            )
        entity_type, entity_id = "market_commission", commission_id
    primary = entity_id or event.id
    seller_event, creator_event = sides
    if seller_event and seller is not None:
        await _notify(
            seller,
            kind="MARKET_DEAL_UPDATE",
            params={
                **params,
                "event": seller_event,
                "who": await _creator_name(session, creator) if creator else "",
            },
            dedupe_key=f"mkt-money:{seller_event}:{primary}",
            entity_type=entity_type,
            entity_id=entity_id,
            target={"route": "market_seller_money", "id": str(entity_id or "")},
            audience=Permission.MARKET_MONEY,
        )
    if creator_event and creator is not None:
        await _notify(
            creator,
            kind="MARKET_DEAL_UPDATE",
            params={
                **params,
                "event": creator_event,
                "who": await _seller_name(session, seller) if seller else "",
            },
            dedupe_key=f"mkt-money:{creator_event}:{primary}",
            entity_type=entity_type,
            entity_id=entity_id,
            target={"route": "market_studio_earnings", "id": str(entity_id or "")},
        )
    if name == "RECEIVE_METHOD_CHANGED" and creator is not None:
        await _mail_method_change(session, creator, params["method"], event.id)


async def _mail_method_change(
    session: AsyncSession, creator: uuid.UUID, method: str, event_id: uuid.UUID
) -> None:
    """The same news to the owner's e-mail: whoever changed the number inside the app may
    also have read the notice there."""
    from app.api.deps import get_email_transport
    from app.api.v1.early_access_admin import _emails
    from app.core.config import get_settings
    from app.network.service import owner_user
    from app.notifications.transport import EmailMessage

    owner = await owner_user(session, creator)
    address = (await _emails(session, {owner})).get(owner) if owner else None
    if not address:
        return
    settings = get_settings()
    base = (settings.public_web_url or "https://app.ecomsbd.com").rstrip("/")
    try:
        await get_email_transport(settings).send(
            EmailMessage(
                to_address=address,
                subject="Your ecomsbd payout method was changed",
                text_body=(
                    f"Your money on ecomsbd now goes to {method}. If this was not you, sign in, "
                    f"change it back and tell us.\n\n"
                    f"আপনার টাকা এখন থেকে যাবে {method}-এ। আপনি না বদলে থাকলে সাইন ইন করে ঠিক করুন "
                    f"আর আমাদের জানান।\n\nSign in: {base}/sign-in\n"
                ),
                reply_to=settings.support_email,
                idempotency_key=f"receive-method:{event_id}",
            )
        )
    except Exception:  # the notice in the app is out already
        log.warning("payout method e-mail failed", exc_info=True)


#: ``market.dispute.changed`` event → who hears it.
_DISPUTE_TO_OTHER = frozenset({"OPENED", "RESPONDED", "MESSAGE", "EVIDENCE", "WITHDRAWN"})
_DISPUTE_TO_BOTH = frozenset({"ESCALATED", "RESOLVED"})


async def on_dispute_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Handler body for ``market.dispute.changed``: the other side (or both for
    mediation and outcomes). Never the dispute's text."""
    from app.disputes.models import MarketDispute
    from app.tenants.roles import Permission

    payload = event.payload or {}
    dispute = await session.get(MarketDispute, _id(payload.get("dispute_id")))
    if dispute is None:
        return
    name = str(payload.get("event") or "")
    actor = str(payload.get("actor") or "")
    if name in _DISPUTE_TO_BOTH or actor in ("SUPPORT", "SYSTEM"):
        sides = [Party.SELLER, Party.CREATOR]
    elif name in _DISPUTE_TO_OTHER:
        sides = [Party.CREATOR] if actor == Party.SELLER else [Party.SELLER]
    else:
        return
    for side in sides:
        tenant_id = dispute.seller_tenant_id if side is Party.SELLER else dispute.creator_tenant_id
        who = (
            await _creator_name(session, dispute.creator_tenant_id)
            if side is Party.SELLER
            else await _seller_name(session, dispute.seller_tenant_id)
        )
        await _notify(
            tenant_id,
            kind="MARKET_DEAL_UPDATE",
            params={"event": f"DISPUTE_{name}", "who": who, "outcome": dispute.outcome or ""},
            dedupe_key=f"mkt-dispute:{event.id}:{side}",
            entity_type="market_dispute",
            entity_id=dispute.id,
            target={
                "route": "market_seller_disputes"
                if side is Party.SELLER
                else "market_studio_disputes",
                "dispute_id": str(dispute.id),
            },
            audience=Permission.MARKET_VIEW,
        )


async def on_level_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Handler body for ``market.creator.level_changed``: a level up tells the
    creator (§3.15 "level up"); a level down is shown in the Studio only."""
    payload = event.payload or {}
    tenant_id = _id(payload.get("tenant_id"))
    before, after = int(payload.get("from") or 1), int(payload.get("to") or 1)
    if tenant_id is None or after <= before:
        return
    await _notify(
        tenant_id,
        kind="MARKET_DEAL_UPDATE",
        params={"event": "LEVEL_UP", "level": after},
        dedupe_key=f"mkt-level:{event.id}",
        entity_type="creator_profile",
        entity_id=None,
        target={"route": "market_studio_level"},
    )
