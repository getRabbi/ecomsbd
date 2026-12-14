"""What the endpoints and handlers tell discovery (V5 spec §4.3).

* :func:`record_action`: a creator saved, unsaved, hid, took, applied to or
  followed. One ``discovery_interactions`` row (the viewer's own, 180 days),
  one action event for the counters and the training samples, and the
  creator's cached feeds dropped so the next request reflects it.
* :func:`commission_signal`: ``market.commission.changed`` → the server events
  ``order_attributed`` (TRACKED), ``delivered`` (EARNED, with the delivered
  value), ``returned`` (VOID after a return) and ``commission_released``
  (RELEASABLE). Once per outbox event (a retry does not count twice).
* :func:`click_signal`: a human ``/go`` click → ``link_click``.

Counters only: nothing here may fail the request or the handler that called it.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import get_cache
from app.core.clock import utc_now
from app.core.logging import get_logger
from app.discovery.events import HIDE_REASONS, SURFACES, emit_action, emit_server
from app.discovery.models import DiscoveryInteraction, InteractionKind

__all__ = ["click_signal", "commission_signal", "record_action"]

log = get_logger(__name__)

_KINDS = {
    "save": InteractionKind.SAVE,
    "unsave": InteractionKind.UNSAVE,
    "hide": InteractionKind.HIDE,
    "unhide": InteractionKind.UNHIDE,
    "paid_interest": InteractionKind.PAID_INTEREST,
    "take": InteractionKind.TAKE,
    "apply": InteractionKind.APPLY,
    "follow_seller": InteractionKind.FOLLOW,
}


async def record_action(
    db: AsyncSession,
    action: str,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None,
    listing_id: uuid.UUID | None = None,
    seller_id: uuid.UUID | None = None,
    surface: str | None = None,
    request_id: str | None = None,
    position: int | None = None,
    reason: str | None = None,
) -> None:
    from app.discovery.feed import invalidate_viewer

    kind = _KINDS[action]
    surface = surface if surface in SURFACES else None
    db.add(
        DiscoveryInteraction(
            tenant_id=tenant_id,
            user_id=user_id,
            kind=str(kind),
            listing_id=listing_id,
            target_tenant_id=seller_id,
            reason=reason if reason in HIDE_REASONS else None,
            surface=surface,
            occurred_at=utc_now(),
        )
    )
    await db.flush()
    await emit_action(
        action,
        viewer=tenant_id,
        listing_id=listing_id,
        seller_id=seller_id,
        surface=surface,
        request_id=request_id,
        position=position if isinstance(position, int) and 0 < position <= 500 else None,
        extra=reason if action == "hide" else None,
    )
    await invalidate_viewer(tenant_id)


def _server_kind(from_state: str | None, to_state: str, reason: str) -> str | None:
    if from_state is None and to_state == "TRACKED":
        return "order_attributed"
    if to_state == "EARNED":
        return "delivered"
    if to_state == "RELEASABLE":
        return "commission_released"
    if to_state == "VOID" and "RETURN" in reason.upper():
        return "returned"
    return None


async def commission_signal(session: AsyncSession, event: Any) -> None:
    """Server events from one ``market.commission.changed`` outbox event."""
    from app.commissions.models import MarketCommission
    from app.market.deal_models import MarketContract

    payload = event.payload or {}
    kind = _server_kind(
        payload.get("from"), str(payload.get("to") or ""), str(payload.get("reason") or "")
    )
    if kind is None:
        return
    try:
        if not await get_cache().set_if_absent(f"disc:srv:{event.id}", "1", ttl_seconds=7 * 86_400):
            return
        commission = await session.get(
            MarketCommission, uuid.UUID(str(payload.get("commission_id")))
        )
        if commission is None:
            return
        listing_id = await session.scalar(
            sa.select(MarketContract.listing_id).where(MarketContract.id == commission.contract_id)
        )
        await emit_server(
            kind,
            listing_id=listing_id,
            creator_tenant_id=commission.creator_tenant_id,
            value_paisa=commission.base_paisa if kind == "delivered" else 0,
        )
    except Exception:
        log.warning("discovery commission signal not emitted", exc_info=True)


async def click_signal(db: AsyncSession, click_id: uuid.UUID) -> None:
    """A human click on a creator's link → ``link_click`` for the deal and the creator."""
    from app.market.deal_models import MarketContract, MarketLinkClick, MarketTrackingLink

    try:
        row = (
            await db.execute(
                sa.select(
                    MarketContract.listing_id,
                    MarketLinkClick.creator_tenant_id,
                    MarketLinkClick.is_bot,
                )
                .join(MarketTrackingLink, MarketTrackingLink.id == MarketLinkClick.link_id)
                .join(MarketContract, MarketContract.id == MarketTrackingLink.contract_id)
                .where(MarketLinkClick.id == click_id)
            )
        ).first()
        if row is None or row[2]:
            return
        await emit_server("link_click", listing_id=row[0], creator_tenant_id=row[1])
    except Exception:
        log.warning("discovery click signal not emitted", exc_info=True)
