"""The marketplace funnel (V5 WP-M6.2) through ``product_events``.

Seller: ``first_listing`` → ``first_contract`` → ``first_attributed_order`` →
``first_delivered_commission`` → ``first_settlement``. Creator:
``creator_created`` → ``creator_onboarded`` → the same four shared steps.
Both kinds are tenants, so each workspace reaches each step once (the
``product_events`` dedupe), and the admin funnel splits them by kind.

Recorded from the outbox handlers that already follow these moments, never in
the request that caused them: a step is a side effect. Best effort, like every
product event: a failure is logged by the service and never fails the handler.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.context import use_context
from app.product_events.models import ProductEventName

__all__ = ["commission_step", "record_steps"]


async def record_steps(
    session: AsyncSession, name: ProductEventName, *tenant_ids: uuid.UUID | None
) -> None:
    """Record ``name`` once for each workspace, each in its own tenant scope
    (the dispatcher's context is the event's tenant, not the other party)."""
    from app.product_events.service import ProductEventService

    service = ProductEventService(session)
    for tenant_id in tenant_ids:
        if tenant_id is None:
            continue
        with use_context(tenant_id=tenant_id):
            await service.record(name, tenant_id=tenant_id)


def commission_step(from_state: str | None, to_state: str) -> ProductEventName | None:
    """The funnel step a commission move reaches, for both parties."""
    if from_state is None and to_state in {"TRACKED", "PENDING"}:
        return ProductEventName.FIRST_ATTRIBUTED_ORDER
    if to_state == "EARNED":
        return ProductEventName.FIRST_DELIVERED_COMMISSION
    # DIRECT settles on the statement; ESCROW releases to the creator's balance.
    if to_state in {"SETTLED", "RELEASED"}:
        return ProductEventName.FIRST_SETTLEMENT
    return None
