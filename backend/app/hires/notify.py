"""Who hears about a campaign, a bid or a hire (V6 spec §2.10.10).

One ``HIRE_UPDATE`` notification per event and side, written in that workspace's own
session; the V5 dispatcher applies the market quiet hours and daily push cap.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.common.outbox import OutboxEvent
from app.core.logging import get_logger
from app.hire_campaigns.models import HireCampaign
from app.hires import webhooks
from app.hires.models import Hire
from app.market.deal_models import Party
from app.market.notify import _creator_name, _id, _notify, _seller_name
from app.social.models import SocialConnection
from app.tenants.roles import Permission

__all__ = ["RECIPIENTS", "on_bid_changed", "on_campaign_changed", "on_hire_changed", "recipients"]

log = get_logger(__name__)

_SELLER, _CREATOR, _BOTH = (Party.SELLER,), (Party.CREATOR,), (Party.SELLER, Party.CREATOR)

#: event → who is told; an empty tuple = the side that did not act.
RECIPIENTS: dict[str, tuple[Party, ...]] = {
    "CAMPAIGN_APPROVED": _SELLER,
    "CAMPAIGN_REJECTED": _SELLER,
    "CAMPAIGN_SLOTS_REFUNDED": _SELLER,
    "BID_INVITED": _CREATOR,
    "BID_RECEIVED": _SELLER,
    "BID_COUNTERED": _CREATOR,
    "BID_COUNTER_ACCEPTED": _SELLER,
    "BID_COUNTER_DECLINED": _SELLER,
    "BID_COUNTER_EXPIRED": _SELLER,
    "BID_DECLINED": _CREATOR,
    "BID_CLOSED": _CREATOR,
    "HIRE_OFFERED": _CREATOR,
    "HIRE_HIRED": _CREATOR,
    "HIRE_RESULT_CARD_REQUESTED": _SELLER,
    "HIRE_RESULT_CARD_ALLOWED": _CREATOR,
    "HIRE_RESULT_CARD_REFUSED": _CREATOR,
    "HIRE_JOINED": _SELLER,
    "HIRE_ACCEPTED": _SELLER,
    "HIRE_DECLINED": _SELLER,
    "HIRE_WITHDRAWN": _CREATOR,
    "HIRE_OFFER_EXPIRED": _BOTH,
    "HIRE_FUNDING_EXPIRED": _BOTH,
    "HIRE_FUNDED": _CREATOR,
    "HIRE_CONFIRMED": _SELLER,
    "HIRE_ADVANCE_MARKED": _CREATOR,
    "HIRE_ADVANCE_NOT_RECEIVED": _SELLER,
    "HIRE_RETURN_MARKED": _SELLER,
    "HIRE_RETURN_NOT_RECEIVED": _CREATOR,
    "HIRE_RETURN_RECEIVED": _CREATOR,
    "HIRE_CANCELLED": (),
    "HIRE_DRAFT_DUE": _CREATOR,
    "HIRE_SOCIAL_EXPIRED": _CREATOR,
    # H3.1 deliverables.
    "HIRE_DRAFT_SUBMITTED": _SELLER,
    "HIRE_REVISION_REQUESTED": _CREATOR,
    "HIRE_DRAFT_APPROVED": _CREATOR,
    "HIRE_DRAFT_AUTO_APPROVED": _BOTH,
    "HIRE_FILES_DELIVERED": _SELLER,
    "HIRE_FILES_REPLACED": _SELLER,
    "HIRE_PUBLISH_DUE": _CREATOR,
    "HIRE_PUBLISHED": _SELLER,
    "HIRE_REPUBLISHED": _SELLER,
    "HIRE_LIVE_CHECK_OK": _BOTH,
    "HIRE_LIVE_CHECK_FAILED": _BOTH,
    "HIRE_LIVE_CHECK_DISPUTED": _BOTH,
    "HIRE_SELLER_CONFIRMED": _CREATOR,
    "HIRE_SELLER_AUTO_CONFIRMED": _BOTH,
    "HIRE_LATE_CANCELLED": _CREATOR,
    # H3.3 metrics.
    "HIRE_CONTENT_MISSING": _BOTH,
    "HIRE_CONTENT_BACK": _BOTH,
    "HIRE_CONTENT_REMOVED": _BOTH,
    "HIRE_UNDER_REVIEW": _BOTH,
    # H3.4 settlement.
    "HIRE_SETTLED": _BOTH,
    "HIRE_HOLDBACK_RELEASED": _BOTH,
    "HIRE_HOLDBACK_REDUCED": _BOTH,
    "HIRE_HOLDBACK_REFUNDED": _BOTH,
    "HIRE_HOLDBACK_HELD": _BOTH,
    "HIRE_MONEY_HELD": _BOTH,
    "HIRE_KILL_FEE": _CREATOR,
    "HIRE_FINAL_MARKED": _CREATOR,
    "HIRE_FINAL_NOT_RECEIVED": _SELLER,
    "HIRE_FINAL_RECEIVED": _SELLER,
    # H3.5 disputes.
    "HIRE_DISPUTE_OPENED": (),
    "HIRE_DISPUTE_RESOLVED": _BOTH,
    # H6: only old rows carry it; app.reviews.notify tells about reviews now.
    "HIRE_REVIEWED": (),
    # H6: the 10:00 digest (app.hires.digest), ``{who}`` is how many.
    "DIGEST_CAMPAIGNS": _CREATOR,
    "DIGEST_BIDS": _SELLER,
    # WP "Two personas": support's network decision, sent by the decision route to the
    # workspace it decides on (a shop or a Studio), not through ``recipients``.
    "NETWORK_APPROVED": _BOTH,
    "NETWORK_DECLINED": _BOTH,
}
_PLATFORM_NAMES = {"facebook_page": "Facebook", "instagram": "Instagram", "tiktok": "TikTok"}


def recipients(event: str, actor: str) -> tuple[Party, ...]:
    if event == "HIRE_CONFIRMED" and actor == Party.SYSTEM:
        return ()  # nothing to pay: the acceptance already said it
    if event == "HIRE_REVIEWED":
        return ()  # ``market.review.changed`` knows who wrote first and who still has to
    sides = RECIPIENTS.get(event)
    if sides is None:
        # Told nobody rather than retried forever; the timeline still has it.
        log.info("hire event without a notice", extra={"hire_event": event})
        return ()
    if sides:
        return sides
    return tuple(side for side in _BOTH if side != actor)


#: Where a notice opens, per record and side (the clients map each route to a screen).
_ROUTES = {
    "hire": ("hire_seller", "hire_studio"),
    "campaign": ("hire_campaign", "hire_opportunity"),
}


async def _tell(
    session: AsyncSession,
    event: OutboxEvent,
    name: str,
    *,
    seller: uuid.UUID,
    creator: uuid.UUID | None,
    job: str,
    record: tuple[str, uuid.UUID],
) -> None:
    actor = str((event.payload or {}).get("actor") or Party.SYSTEM)
    kind, record_id = record
    params: dict[str, Any] = {"event": name, "job": job}
    if name == "HIRE_SETTLED" and await FeatureFlagService(session).is_enabled(
        FlagKey.MARKET_REVIEWS_ENABLED
    ):
        params["review"] = True  # the first request for a review is this notice's ending
    for side in recipients(name, actor):
        to_seller = side is Party.SELLER
        tenant_id = seller if to_seller else creator
        if tenant_id is None:
            continue
        if to_seller:
            who = await _creator_name(session, creator) if creator else ""
        else:
            who = await _seller_name(session, seller)
        await _notify(
            tenant_id,
            kind="HIRE_UPDATE",
            params={**params, "who": who},
            dedupe_key=f"hire-n:{event.id}:{side}",
            entity_type="hire" if kind == "hire" else "hire_campaign",
            entity_id=record_id,
            target={"route": _ROUTES[kind][0 if to_seller else 1], "id": str(record_id)},
            audience=Permission.HIRE_MANAGE if to_seller else Permission.MARKET_VIEW,
        )


async def on_campaign_changed(session: AsyncSession, event: OutboxEvent) -> None:
    payload = event.payload or {}
    row = await session.get(HireCampaign, _id(payload.get("campaign_id")))
    if row is not None:
        await _tell(
            session,
            event,
            f"CAMPAIGN_{payload.get('event')}",
            seller=row.tenant_id,
            creator=None,
            job=row.title,
            record=("campaign", row.id),
        )
        await webhooks.on_event(session, event, row.tenant_id, {"campaign_id": str(row.id)})


async def on_bid_changed(session: AsyncSession, event: OutboxEvent) -> None:
    payload = event.payload or {}
    row = await session.get(HireCampaign, _id(payload.get("campaign_id")))
    if row is not None:
        await _tell(
            session,
            event,
            f"BID_{payload.get('event')}",
            seller=row.tenant_id,
            creator=_id(payload.get("creator_tenant_id")),
            job=row.title,
            record=("campaign", row.id),
        )
        ids = {"campaign_id": str(row.id), "bid_id": payload.get("bid_id")}
        await webhooks.on_event(session, event, row.tenant_id, ids)


async def on_hire_changed(session: AsyncSession, event: OutboxEvent) -> None:
    payload = event.payload or {}
    if payload.get("event") == "SOCIAL_EXPIRED":
        await _social_expired(session, event)
        return
    hire = await session.get(Hire, _id(payload.get("hire_id")))
    if hire is not None:
        await _tell(
            session,
            event,
            f"HIRE_{payload.get('event')}",
            seller=hire.seller_tenant_id,
            creator=hire.creator_tenant_id,
            job=hire.title,
            record=("hire", hire.id),
        )
        ids = {
            "hire_id": str(hire.id),
            "campaign_id": str(hire.campaign_id) if hire.campaign_id else None,
            "status": hire.state,
        }
        await webhooks.on_event(session, event, hire.seller_tenant_id, ids)


async def _social_expired(session: AsyncSession, event: OutboxEvent) -> None:
    row = await session.get(SocialConnection, _id((event.payload or {}).get("connection_id")))
    if row is None:
        return
    name = _PLATFORM_NAMES.get(row.platform, row.platform)
    await _notify(
        row.tenant_id,
        kind="HIRE_UPDATE",
        params={"event": "HIRE_SOCIAL_EXPIRED", "who": name, "job": ""},
        dedupe_key=f"hire-n:{event.id}:CREATOR",
        entity_type="social_connection",
        entity_id=row.id,
        target={"route": "hire_channels"},
        audience=Permission.MARKET_VIEW,
    )
