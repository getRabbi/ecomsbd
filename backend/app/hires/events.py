"""What V6 tells the outbox: one topic each for campaigns, bids and hires (§6.4).

Payloads carry ids and an event name, never names, amounts or text: the handler
(:mod:`app.hires.notify`) reads the rows when it runs. Importing this module
registers the handlers, so no process can queue a V6 event it cannot handle.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxTopic, enqueue
from app.hire_campaigns.models import HireCampaign, HireCampaignBid
from app.hires.models import Hire
from app.market.deal_models import Party

__all__ = [
    "bid_event",
    "campaign_event",
    "connection_expired_event",
    "hire_event",
    "invite_event",
]


async def campaign_event(db: AsyncSession, row: HireCampaign, event: str) -> None:
    await enqueue(
        db,
        OutboxTopic.HIRE_CAMPAIGN_CHANGED,
        {"event": event, "campaign_id": str(row.id)},
        tenant_id=row.tenant_id,
        dedupe_key=f"hcamp:{row.id}:{event}:{row.version}",
    )


async def bid_event(db: AsyncSession, bid: HireCampaignBid, event: str, actor: Party) -> None:
    await enqueue(
        db,
        OutboxTopic.HIRE_BID_CHANGED,
        {
            "event": event,
            "actor": str(actor),
            "bid_id": str(bid.id),
            "campaign_id": str(bid.campaign_id),
            "creator_tenant_id": str(bid.creator_tenant_id),
        },
        tenant_id=bid.seller_tenant_id,
    )


async def invite_event(
    db: AsyncSession, campaign: HireCampaign, creator_tenant_id: uuid.UUID
) -> None:
    await enqueue(
        db,
        OutboxTopic.HIRE_BID_CHANGED,
        {
            "event": "INVITED",
            "actor": str(Party.SELLER),
            "campaign_id": str(campaign.id),
            "creator_tenant_id": str(creator_tenant_id),
        },
        tenant_id=campaign.tenant_id,
        dedupe_key=f"hinvite:{campaign.id}:{creator_tenant_id}",
    )


async def hire_event(db: AsyncSession, hire: Hire, event: str, actor: Party) -> None:
    await enqueue(
        db,
        OutboxTopic.HIRE_CHANGED,
        {
            "event": event,
            "actor": str(actor),
            "hire_id": str(hire.id),
            "creator_tenant_id": str(hire.creator_tenant_id),
        },
        tenant_id=hire.seller_tenant_id,
        dedupe_key=f"hire:{hire.id}:{event}:{hire.version}",
    )


async def connection_expired_event(
    db: AsyncSession, connection_id: uuid.UUID, tenant_id: uuid.UUID
) -> None:
    """A creator's social connection ran out (deferred from WP-H1.2)."""
    await enqueue(
        db,
        OutboxTopic.HIRE_CHANGED,
        {"event": "SOCIAL_EXPIRED", "connection_id": str(connection_id)},
        tenant_id=tenant_id,
    )


import app.hires.jobs  # noqa: E402,F401  (registers the handlers of these topics)
