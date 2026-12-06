"""Market fan-out at enqueue (V5 WP-M0.4, locked decision M13).

Commissions react to order and parcel outcomes, but those source topics already
have their one consumer each (integration pushes, public webhooks, automation).
A second ``register_handler`` on them would replace that consumer, and the
registry refuses it. So the market listens where the event is written:
``common.outbox.enqueue`` calls :func:`schedule_event` after the public-webhook
and automation hooks, inside the caller's transaction. The outcome event is
committed if and only if the order or parcel change is.

What it costs the hot path:

* any other topic returns before touching the database;
* a fan-out topic makes one indexed lookup ("does this order have an ACTIVE
  attribution?"); an order nobody attributed stops there;
* an attributed order adds one dedupe probe and exactly one
  ``market.order_outcome`` row, keyed ``mkt:{order_id}:{consignment_id}:{new_status}``,
  so replaying the same change adds nothing.

The ``market_enabled`` flag is deliberately not consulted here. An attribution
exists only for a shop that used the market, and an attributed order's
delivery must reach its commission even if the shop's market was switched off
in between: dropping the outcome would leave that commission stuck for ever
(financial correctness ranks above the flag, spec §1.1). The flag gates new
deals and screens, not the accounting of orders already attributed.

The attribution table arrives in WP-M3.1, which installs its lookup with
:func:`set_attribution_lookup`. Until then no order can be attributed, so the
hook returns without a query.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent, OutboxTopic, enqueue

__all__ = [
    "CREATED",
    "FAN_OUT_TOPICS",
    "NO_CONSIGNMENT",
    "AttributionLookup",
    "OrderOutcome",
    "schedule_event",
    "set_attribution_lookup",
]

#: Source topics whose outcome can move a commission (spec §2.2).
FAN_OUT_TOPICS: frozenset[str] = frozenset(
    {
        str(OutboxTopic.ORDER_CREATED),
        str(OutboxTopic.ORDER_STATUS_CHANGED),
        str(OutboxTopic.CONSIGNMENT_STATUS_CHANGED),
    }
)

#: Stands in for "no parcel" in the dedupe key of an order-level change.
NO_CONSIGNMENT = "-"
#: ``order.created`` carries no status. Never an ``OrderStatus`` value, so it
#: cannot collide with a later ``order.status_changed`` key.
CREATED = "CREATED"

#: ``(session, seller tenant id, order id) -> the order has an ACTIVE attribution``.
#: One indexed read; installed by WP-M3.1 with the attribution table.
AttributionLookup = Callable[[AsyncSession, uuid.UUID, uuid.UUID], Awaitable[bool]]

_attribution_lookup: AttributionLookup | None = None


def set_attribution_lookup(lookup: AttributionLookup | None) -> AttributionLookup | None:
    """Install the active-attribution lookup; returns the previous one.

    WP-M3.1 installs the real one at import of the attribution module. Tests
    install a fake and put the previous one back.
    """
    global _attribution_lookup
    previous = _attribution_lookup
    _attribution_lookup = lookup
    return previous


def _uuid(value: object) -> uuid.UUID | None:
    if value is None or value == "":
        return None
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


@dataclass(frozen=True, slots=True)
class OrderOutcome:
    """One order or parcel status change of an attributed order. Ids only."""

    order_id: uuid.UUID
    consignment_id: uuid.UUID | None
    source_topic: str
    old_status: str | None
    new_status: str

    @property
    def dedupe_key(self) -> str:
        consignment = str(self.consignment_id) if self.consignment_id else NO_CONSIGNMENT
        return f"mkt:{self.order_id}:{consignment}:{self.new_status}"

    def to_payload(self, source_event_id: uuid.UUID) -> dict[str, Any]:
        return {
            "order_id": str(self.order_id),
            "consignment_id": str(self.consignment_id) if self.consignment_id else None,
            "source_topic": self.source_topic,
            "source_event_id": str(source_event_id),
            "old_status": self.old_status,
            "new_status": self.new_status,
        }

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> OrderOutcome | None:
        """Read a ``market.order_outcome`` payload back; ``None`` if malformed."""
        order_id = _uuid(payload.get("order_id"))
        new_status = payload.get("new_status")
        topic = payload.get("source_topic")
        if order_id is None or not new_status or topic not in FAN_OUT_TOPICS:
            return None
        old_status = payload.get("old_status")
        return cls(
            order_id=order_id,
            consignment_id=_uuid(payload.get("consignment_id")),
            source_topic=str(topic),
            old_status=str(old_status) if old_status else None,
            new_status=str(new_status),
        )

    @classmethod
    def from_source(cls, event: OutboxEvent) -> OrderOutcome | None:
        """The outcome one source event announces; ``None`` if it names no order."""
        payload = event.payload or {}
        order_id = _uuid(payload.get("order_id"))
        if order_id is None:
            return None
        consignment_id: uuid.UUID | None = None
        if event.topic == OutboxTopic.CONSIGNMENT_STATUS_CHANGED:
            consignment_id = _uuid(payload.get("consignment_id"))
            if consignment_id is None:
                return None
            old, new = payload.get("old_status"), payload.get("new_status")
        elif event.topic == OutboxTopic.ORDER_STATUS_CHANGED:
            old, new = payload.get("from"), payload.get("to")
        else:
            old, new = None, CREATED
        if not new:
            return None
        return cls(
            order_id=order_id,
            consignment_id=consignment_id,
            source_topic=event.topic,
            old_status=str(old) if old else None,
            new_status=str(new),
        )


def _pending(session: AsyncSession, key: str) -> bool:
    """Already added in this transaction (not flushed yet)."""
    return any(isinstance(row, OutboxEvent) and row.dedupe_key == key for row in session.new)


async def schedule_event(session: AsyncSession, event: OutboxEvent) -> None:
    """Enqueue ``market.order_outcome`` for an attributed order's change."""
    if event.topic not in FAN_OUT_TOPICS:
        return
    lookup = _attribution_lookup
    if lookup is None or event.tenant_id is None:
        return
    outcome = OrderOutcome.from_source(event)
    if outcome is None:
        return
    if not await lookup(session, event.tenant_id, outcome.order_id):
        return
    key = outcome.dedupe_key
    # Same probe-then-insert as the other deduped producers: the order row and
    # the parcel row are locked by the change that got here, so two
    # transactions cannot announce the same change at once.
    if _pending(session, key):
        return
    seen = await session.scalar(sa.select(OutboxEvent.id).where(OutboxEvent.dedupe_key == key))
    if seen is not None:
        return
    await enqueue(
        session,
        OutboxTopic.MARKET_ORDER_OUTCOME,
        outcome.to_payload(event.id),
        tenant_id=event.tenant_id,
        dedupe_key=key,
    )
