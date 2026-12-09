"""Chat about a campaign or a hire, in the V5 deal threads (V6 spec §2.10.1).

One thread per (campaign, creator): its invite, bids and hires all use it. A direct
hire has its own. Sending, unread counters and contact masking are V5's
(:class:`app.market.threads.ThreadService`); contacts are free once a hire is accepted.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.tenancy import allow_cross_tenant
from app.hire_campaigns.models import HireCampaign
from app.hires.models import Hire
from app.market.deal_models import MarketThread

__all__ = ["campaign_thread", "hire_thread", "subjects"]


async def campaign_thread(
    db: AsyncSession,
    *,
    seller_tenant_id: uuid.UUID,
    creator_tenant_id: uuid.UUID,
    campaign_id: uuid.UUID,
) -> MarketThread:
    """The one thread of a campaign and a creator, made on first use."""
    row = await db.scalar(
        sa.select(MarketThread).where(
            MarketThread.campaign_id == campaign_id,
            MarketThread.creator_tenant_id == creator_tenant_id,
        )
    )
    return row or await _open(db, seller_tenant_id, creator_tenant_id, campaign_id=campaign_id)


async def hire_thread(db: AsyncSession, hire: Hire) -> MarketThread:
    row = await db.get(MarketThread, hire.thread_id) if hire.thread_id else None
    if row is None and hire.campaign_id is not None:
        row = await campaign_thread(
            db,
            seller_tenant_id=hire.seller_tenant_id,
            creator_tenant_id=hire.creator_tenant_id,
            campaign_id=hire.campaign_id,
        )
    if row is None:
        row = await _open(db, hire.seller_tenant_id, hire.creator_tenant_id)
    hire.thread_id = row.id
    row.hire_id = hire.id
    await db.flush()
    return row


async def _open(
    db: AsyncSession,
    seller_tenant_id: uuid.UUID,
    creator_tenant_id: uuid.UUID,
    *,
    campaign_id: uuid.UUID | None = None,
) -> MarketThread:
    row = MarketThread(
        seller_tenant_id=seller_tenant_id,
        creator_tenant_id=creator_tenant_id,
        campaign_id=campaign_id,
        seller_unread=0,
        creator_unread=0,
    )
    db.add(row)
    await db.flush()
    return row


async def subjects(db: AsyncSession, rows: Sequence[MarketThread]) -> dict[uuid.UUID, str]:
    """What each thread without a deal is about: the campaign's or the hire's title."""
    campaigns = {r.campaign_id for r in rows if r.campaign_id}
    hires = {r.hire_id for r in rows if r.hire_id and not r.campaign_id}
    titles: dict[uuid.UUID, str] = {}
    with allow_cross_tenant("hire chat: the title of the campaign or hire it is about"):
        if campaigns:
            found = await db.execute(
                sa.select(HireCampaign.id, HireCampaign.title).where(HireCampaign.id.in_(campaigns))
            )
            titles.update(found.tuples().all())
        if hires:
            found = await db.execute(sa.select(Hire.id, Hire.title).where(Hire.id.in_(hires)))
            titles.update(found.tuples().all())
    out: dict[uuid.UUID, str] = {}
    for row in rows:
        key = row.campaign_id or row.hire_id
        if key is not None and key in titles:
            out[row.id] = titles[key]
    return out
