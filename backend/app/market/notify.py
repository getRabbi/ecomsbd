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
    "on_message_created",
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
        "FIRST_CLICK",
        "CLAIM_APPROVED",
        "CLAIM_DECLINED",
    }
)
#: Events where the side that did not act hears about it (both for SYSTEM).
_OTHER_SIDE = frozenset({"STARTED", "PAUSED", "RESUMED", "ENDED"})
CONTRACT_EVENTS = _TO_SELLER | _TO_CREATOR | _OTHER_SIDE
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
                audience=Permission.MARKET_VIEW,
                payload={"params": params, "target": target},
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
    listing = await session.get(MarketListing, thread.listing_id)
    hour = utc_now().strftime("%Y%m%d%H")
    await _notify(
        recipient,
        kind="MARKET_MESSAGE",
        params={
            "who": who,
            "deal": listing.title_en if listing else "",
            "deal_bn": (listing.title_bn or listing.title_en) if listing else "",
            "kind": message.kind,
        },
        dedupe_key=f"mkt-msg:{thread.id}:{hour}"
        if message.kind != "OFFER"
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
    if from_state is None and to_state == "TRACKED":
        return "ATTRIBUTED"
    if to_state == "EARNED":
        return "EARNED"
    if to_state == "RELEASABLE":
        return "RELEASABLE"
    if to_state == "VOID" and from_state is not None:
        return "VOIDED"
    return None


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
