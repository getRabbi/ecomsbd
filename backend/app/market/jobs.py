"""Market outbox handlers and jobs (V5).

``market.listing.changed`` and ``market.public_profile.changed`` (WP-M1.4)
rewrite one public projection from its source rows; ``market_projection_sync``
rebuilds them all nightly.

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

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.outbox import OutboxEvent, OutboxTopic
from app.core.logging import get_logger
from app.market.hooks import OrderOutcome
from app.worker.jobs import register_handler

__all__ = [
    "OutcomeConsumer",
    "OutcomeNotConsumedError",
    "market_projection_sync",
    "market_retention_prune",
    "on_commission_changed",
    "on_contract_changed",
    "on_dispute_changed",
    "on_listing_changed",
    "on_message_created",
    "on_order_outcome",
    "on_public_profile_changed",
    "on_statement_changed",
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


def _id(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


@register_handler(OutboxTopic.MARKET_LISTING_CHANGED)
async def on_listing_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Rewrite one listing's public projection (the dispatcher's system session)."""
    from app.market.projections import sync_listing

    listing_id = _id((event.payload or {}).get("listing_id"))
    if listing_id is not None:
        await sync_listing(session, listing_id)


@register_handler(OutboxTopic.MARKET_PUBLIC_PROFILE_CHANGED)
async def on_public_profile_changed(session: AsyncSession, event: OutboxEvent) -> None:
    from app.market.projections import sync_creator, sync_seller

    payload = event.payload or {}
    tenant_id = _id(payload.get("tenant_id"))
    if tenant_id is None:
        return
    if payload.get("kind") == "CREATOR":
        await sync_creator(session, tenant_id)
    elif payload.get("kind") == "SELLER":
        await sync_seller(session, tenant_id)


@register_handler(OutboxTopic.MARKET_CONTRACT_CHANGED)
async def on_contract_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Notifications, projections and the seller's webhooks for a deal change."""
    from app.market.notify import on_contract_changed as handle

    await handle(session, event)


@register_handler(OutboxTopic.MARKET_COMMISSION_CHANGED)
async def on_commission_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Earning moments, the seller's first sale, commission webhooks (WP-M3.3)."""
    from app.market.notify import on_commission_changed as handle

    await handle(session, event)


@register_handler(OutboxTopic.MARKET_STATEMENT_CHANGED)
async def on_statement_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Statements, fee invoices, wallet and payout notices (WP-M4.2/M4.3)."""
    from app.market.notify import on_money_changed as handle

    await handle(session, event)


@register_handler(OutboxTopic.MARKET_DISPUTE_CHANGED)
async def on_dispute_changed(session: AsyncSession, event: OutboxEvent) -> None:
    """Tell the other side (both for mediation and outcomes) (WP-M4.4)."""
    from app.market.notify import on_dispute_changed as handle

    await handle(session, event)


@register_handler(OutboxTopic.MARKET_MESSAGE_CREATED)
async def on_message_created(session: AsyncSession, event: OutboxEvent) -> None:
    """Tell the recipient of a deal-chat message (never its text)."""
    from app.market.notify import on_message_created as handle

    await handle(session, event)


#: Spec §8 ``market_retention_prune``: clicks are kept 90 days.
CLICK_RETENTION_DAYS = 90
PRUNE_CHUNK = 5000
PRUNE_MAX_CHUNKS = 200


async def market_retention_prune(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Delete ``/go`` clicks older than 90 days, 5,000 rows per statement (§1.7)."""
    from datetime import timedelta

    import sqlalchemy as sa

    from app.core.clock import utc_now
    from app.db.session import system_session
    from app.market.deal_models import MarketLinkClick

    cutoff = utc_now() - timedelta(days=CLICK_RETENTION_DAYS)
    removed = 0
    for _ in range(PRUNE_MAX_CHUNKS):
        async with system_session("market: click retention prune") as db:
            ids = (
                await db.scalars(
                    sa.select(MarketLinkClick.id)
                    .where(MarketLinkClick.clicked_at < cutoff)
                    .limit(PRUNE_CHUNK)
                )
            ).all()
            if not ids:
                break
            await db.execute(sa.delete(MarketLinkClick).where(MarketLinkClick.id.in_(ids)))
            removed += len(ids)
        if len(ids) < PRUNE_CHUNK:
            break
    log.info("market clicks pruned", extra={"removed": removed})
    return {"clicks": removed}


async def market_projection_sync(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Nightly full rebuild of the public projections (spec §8), in chunks."""
    from app.db.session import system_session
    from app.market.projections import rebuild_all

    async with system_session("market: nightly projection rebuild") as db:
        counts = await rebuild_all(db)
    log.info("market projections rebuilt", extra=counts)
    return counts


# WP-M3.1/M3.3: installing the attribution lookup (the enqueue-time fan-out) and
# the commission consumer of market.order_outcome. Imported last: both modules
# reach back into this one.
import app.attribution.service  # noqa: E402
import app.commissions.service  # noqa: E402

# WP-M4.2: statements install the seller-overdue check into contracts.
import app.market_ledger.statements  # noqa: E402,F401
