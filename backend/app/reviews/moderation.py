"""Reported reviews: what waits for staff, and what they decide.

A low rating is not a reason to remove a review. ``HIDE_TEXT`` takes only the words away
(the stars still count), ``REMOVE`` takes the review out of every number, ``KEEP`` and
``RESTORE`` show it (again). A later decision replaces an earlier one; the audit log keeps
them all.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.market.deal_models import Party
from app.reviews.models import MarketReview, ModerationState
from app.reviews.nightly import refresh_numbers
from app.reviews.service import is_revealed

__all__ = ["DECISIONS", "decide", "reported"]

DECISIONS = {
    "KEEP": ModerationState.VISIBLE,
    "RESTORE": ModerationState.VISIBLE,
    "HIDE_TEXT": ModerationState.TEXT_HIDDEN,
    "REMOVE": ModerationState.REMOVED,
}
QUEUE_LIMIT = 100
DECIDED_LIMIT = 20


async def reported(db: AsyncSession) -> tuple[Sequence[MarketReview], Sequence[MarketReview]]:
    """``(waiting, the last decided)``: the longest wait first, the newest decision first."""
    waiting = await db.scalars(
        sa.select(MarketReview)
        .where(MarketReview.reported_at.is_not(None), MarketReview.moderated_at.is_(None))
        .order_by(MarketReview.reported_at)
        .limit(QUEUE_LIMIT)
    )
    decided = await db.scalars(
        sa.select(MarketReview)
        .where(MarketReview.moderated_at.is_not(None))
        .order_by(MarketReview.moderated_at.desc())
        .limit(DECIDED_LIMIT)
    )
    return waiting.all(), decided.all()


async def decide(
    db: AsyncSession, review_id: uuid.UUID, decision: str, *, reason: str, by: str, now: datetime
) -> MarketReview:
    """Apply one decision and bring the reviewed workspace's numbers and public page up to
    date. Staff do not see a review before its two sides can."""
    from app.market.projections import sync_creator, sync_seller

    row = await db.scalar(
        sa.select(MarketReview).where(MarketReview.id == review_id).with_for_update()
    )
    if row is None or not is_revealed(row, now):
        raise NotFoundError("Review not found")
    row.moderation_state = str(DECISIONS[decision])
    row.moderated_at = now
    row.moderated_by = by[:120]
    row.moderation_note = reason
    await db.flush()
    if row.author_side == Party.SELLER:
        await refresh_numbers(db, now, Party.CREATOR, row.creator_tenant_id)
        await sync_creator(db, row.creator_tenant_id)
    else:
        await refresh_numbers(db, now, Party.SELLER, row.seller_tenant_id)
        await sync_seller(db, row.seller_tenant_id)
    return row
