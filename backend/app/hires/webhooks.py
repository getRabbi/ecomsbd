"""V6 topics of the public webhooks (spec §8 H6): a shop's endpoints hear about its own
creator campaigns and hires. Scheduled by the hire outbox handlers on the system session
(``schedule_market_webhook``, as V5's market topics), never at enqueue: a creator's
session cannot write the shop's delivery rows. Identifiers and states only."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent

__all__ = ["BID_TOPICS", "CAMPAIGN_TOPICS", "HIRE_TOPICS", "TOPICS", "on_event"]

CAMPAIGN_TOPICS = {
    "APPROVED": "hire.campaign.approved",
    "REJECTED": "hire.campaign.rejected",
}
BID_TOPICS = {"RECEIVED": "hire.bid.received"}
#: event → topic; the event's name goes along as ``reason`` where several share a topic.
HIRE_TOPICS = {
    "FUNDED": "hire.started",
    "CONFIRMED": "hire.started",
    "LIVE_CHECK_OK": "hire.post.live",
    "SELLER_CONFIRMED": "hire.post.live",
    "SELLER_AUTO_CONFIRMED": "hire.post.live",
    "SETTLED": "hire.settled",
    "KILL_FEE": "hire.settled",
    "DECLINED": "hire.ended",
    "WITHDRAWN": "hire.ended",
    "CANCELLED": "hire.ended",
    "LATE_CANCELLED": "hire.ended",
    "OFFER_EXPIRED": "hire.ended",
    "FUNDING_EXPIRED": "hire.ended",
    "DISPUTE_OPENED": "hire.disputed",
    "DISPUTE_RESOLVED": "hire.dispute_resolved",
}
TOPICS = frozenset({*CAMPAIGN_TOPICS.values(), *BID_TOPICS.values(), *HIRE_TOPICS.values()})


async def on_event(
    session: AsyncSession,
    event: OutboxEvent,
    seller_tenant_id: uuid.UUID,
    data: dict[str, Any],
) -> None:
    """One delivery per endpoint for this outbox event (a replay finds its rows)."""
    from app.public_api.webhooks import schedule_market_webhook

    name = str((event.payload or {}).get("event") or "")
    topic = {
        "hire_campaign.changed": CAMPAIGN_TOPICS,
        "hire_bid.changed": BID_TOPICS,
        "hire.changed": HIRE_TOPICS,
    }.get(str(event.topic), {}).get(name)
    if topic is None:
        return
    await schedule_market_webhook(
        session,
        tenant_id=seller_tenant_id,
        topic=topic,
        data={k: v for k, v in {**data, "reason": name}.items() if v is not None},
        event_id=uuid.uuid5(event.id, topic),
    )
