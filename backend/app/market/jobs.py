"""Market outbox handlers (V5).

``market.order_outcome`` (WP-M0.4) carries one status change of an attributed
order to its commission. The commission state machine that consumes it is
WP-M3.3, which installs itself with :func:`set_outcome_consumer`.

Until a consumer is installed the handler **refuses** the event rather than
marking it done: the outbox retries it with backoff and finally parks it DEAD
for the operator, so an outcome is never acknowledged without reaching a
commission (spec §1.2: no no-op handlers). In practice nothing is produced
before then either: the fan-out needs WP-M3.1's attribution lookup.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.logging import get_logger
from app.market.hooks import OrderOutcome
from app.worker.jobs import register_handler

__all__ = [
    "OutcomeConsumer",
    "OutcomeNotConsumedError",
    "on_order_outcome",
    "set_outcome_consumer",
]

log = get_logger(__name__)

#: ``(outbox session, outcome)``; runs with the event's tenant in the request context.
OutcomeConsumer = Callable[[AsyncSession, OrderOutcome], Awaitable[None]]

_outcome_consumer: OutcomeConsumer | None = None


class OutcomeNotConsumedError(RuntimeError):
    """No commission consumer is installed yet; the event must be retried."""


def set_outcome_consumer(consumer: OutcomeConsumer | None) -> OutcomeConsumer | None:
    """Install the commission consumer (WP-M3.3); returns the previous one."""
    global _outcome_consumer
    previous = _outcome_consumer
    _outcome_consumer = consumer
    return previous


@register_handler(OutboxTopic.MARKET_ORDER_OUTCOME)
async def on_order_outcome(session: AsyncSession, event: OutboxEvent) -> None:
    outcome = OrderOutcome.from_payload(event.payload or {})
    if outcome is None:
        # Written only by app.market.hooks, so this is a bug, not a retry case.
        log.error(
            "market outcome event with an unreadable payload",
            extra={"outbox_event_id": str(event.id), "tenant_id": str(event.tenant_id)},
        )
        return
    consumer = _outcome_consumer
    if consumer is None:
        raise OutcomeNotConsumedError("no commission consumer is installed (WP-M3.3)")
    await consumer(session, outcome)
