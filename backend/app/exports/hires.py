"""V6 datasets of the export page (spec §2.10.11): a workspace's own hire records.

* ``CREATOR_HIRES``: every hire and bid of the creator: what, for whom, the state, the
  most it pays after the fee, what settled, the post.
* ``CREATOR_CHANNELS``: proven channels, portfolio videos and rate-card packages.
* ``HIRES`` (shops): every campaign and hire: the creator's handle, the price, the fee,
  what settled, what came back.

Each side sees what its own pages show: never the other side's fee or net, a payout
detail or a customer.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.tenancy import allow_cross_tenant

__all__ = ["creator_channels", "creator_hires", "shop_hires"]

Table = tuple[Sequence[str], list[Sequence[Any]]]


async def _names(db: AsyncSession, sellers: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    from app.tenants.models import Tenant

    if not sellers:
        return {}
    with allow_cross_tenant("export: the shops of the creator's own hires"):
        rows = await db.execute(sa.select(Tenant.id, Tenant.name).where(Tenant.id.in_(sellers)))
    return dict(rows.tuples().all())


async def _handles(db: AsyncSession, creators: set[uuid.UUID]) -> dict[uuid.UUID, str | None]:
    from app.creators.models import CreatorProfile

    if not creators:
        return {}
    with allow_cross_tenant("export: the handles of the shop's own creators"):
        rows = await db.execute(
            sa.select(CreatorProfile.tenant_id, CreatorProfile.handle).where(
                CreatorProfile.tenant_id.in_(creators)
            )
        )
    return dict(rows.tuples().all())


async def _work(db: AsyncSession, ids: list[uuid.UUID]) -> tuple[dict[Any, Any], dict[Any, Any]]:
    from app.hires.models import HireDeliverable, HireSettlement

    if not ids:
        return {}, {}
    settled = {
        r.hire_id: r
        for r in (
            await db.scalars(sa.select(HireSettlement).where(HireSettlement.hire_id.in_(ids)))
        ).all()
    }
    posts = {
        r.hire_id: r
        for r in (
            await db.scalars(sa.select(HireDeliverable).where(HireDeliverable.hire_id.in_(ids)))
        ).all()
    }
    return settled, posts


async def creator_hires(db: AsyncSession, tenant_id: uuid.UUID) -> Table:
    from app.hire_campaigns.models import HireCampaign, HireCampaignBid
    from app.hires.models import Hire
    from app.hires.settlement import fee_paisa

    hires = (
        await db.scalars(
            sa.select(Hire).where(Hire.creator_tenant_id == tenant_id).order_by(Hire.created_at)
        )
    ).all()
    bids = (
        await db.scalars(
            sa.select(HireCampaignBid)
            .where(HireCampaignBid.creator_tenant_id == tenant_id)
            .order_by(HireCampaignBid.created_at)
        )
    ).all()
    with allow_cross_tenant("export: the titles of the campaigns the creator bid on"):
        titles = dict(
            (
                await db.execute(
                    sa.select(HireCampaign.id, HireCampaign.title).where(
                        HireCampaign.id.in_({b.campaign_id for b in bids})
                    )
                )
            )
            .tuples()
            .all()
        )
    shops = await _names(
        db, {h.seller_tenant_id for h in hires} | {b.seller_tenant_id for b in bids}
    )
    settled, posts = await _work(db, [h.id for h in hires])
    headers = [
        "record",
        "created_at",
        "title",
        "shop",
        "state",
        "format",
        "platform",
        "pricing_model",
        "protection",
        "most_you_get_paisa",
        "settled_paisa",
        "paid_now_paisa",
        "held_paisa",
        "recheck",
        "post_url",
        "published_at",
        "ended_at",
    ]
    out: list[Sequence[Any]] = []
    for h in hires:
        s, post = settled.get(h.id), posts.get(h.id)
        out.append(
            [
                "HIRE",
                h.created_at,
                h.title,
                shops.get(h.seller_tenant_id),
                h.state,
                h.format,
                h.platform,
                h.pricing_model,
                h.protection,
                h.funding_paisa - fee_paisa(h.funding_paisa, h.creator_fee_bps),
                s.gross_paisa if s else None,
                s.payable_now_paisa if s else None,
                s.holdback_paisa if s else None,
                s.recheck_state if s else None,
                post.published_url if post else None,
                post.published_at if post else None,
                h.ended_at,
            ]
        )
    for b in bids:
        out.append(
            [
                "BID",
                b.created_at,
                titles.get(b.campaign_id),
                shops.get(b.seller_tenant_id),
                b.state,
                b.format,
                b.platform,
                b.pricing_model,
                None,
                b.funding_paisa,
                *([None] * 7),
            ]
        )
    return headers, out


async def creator_channels(db: AsyncSession, tenant_id: uuid.UUID) -> Table:
    from app.creator_profiles.models import PortfolioItem, RateCard, RateCardPackage
    from app.social.models import SocialChannel

    headers = ["record", "platform", "title", "url", "followers", "views", "source", "created_at"]
    out: list[Sequence[Any]] = []
    for c in (
        await db.scalars(
            sa.select(SocialChannel)
            .where(SocialChannel.tenant_id == tenant_id)
            .order_by(SocialChannel.created_at)
        )
    ).all():
        out.append(
            [
                "CHANNEL",
                c.platform,
                c.title,
                c.url,
                c.followers,
                None,
                c.verified_level,
                c.created_at,
            ]
        )
    for v in (
        await db.scalars(
            sa.select(PortfolioItem)
            .where(PortfolioItem.tenant_id == tenant_id)
            .order_by(PortfolioItem.created_at)
        )
    ).all():
        out.append(
            ["VIDEO", v.platform, v.title, v.url, None, v.views, v.source_level, v.created_at]
        )
    for p in (
        await db.scalars(
            sa.select(RateCardPackage)
            .join(RateCard, RateCard.id == RateCardPackage.rate_card_id)
            .where(RateCard.tenant_id == tenant_id)
            .order_by(RateCardPackage.position)
        )
    ).all():
        out.append(
            ["PACKAGE", p.platform, p.title or p.format, None, None, None, None, p.created_at]
        )
    return headers, out


async def shop_hires(db: AsyncSession, tenant_id: uuid.UUID) -> Table:
    from app.hire_campaigns.models import HireCampaign
    from app.hires.models import Hire

    campaigns = (
        await db.scalars(
            sa.select(HireCampaign)
            .where(HireCampaign.tenant_id == tenant_id)
            .order_by(HireCampaign.created_at)
        )
    ).all()
    hires = (
        await db.scalars(
            sa.select(Hire).where(Hire.seller_tenant_id == tenant_id).order_by(Hire.created_at)
        )
    ).all()
    handles = await _handles(db, {h.creator_tenant_id for h in hires})
    settled, posts = await _work(db, [h.id for h in hires])
    headers = [
        "record",
        "created_at",
        "title",
        "creator",
        "state",
        "format",
        "platform",
        "pricing_model",
        "protection",
        "price_or_budget_paisa",
        "fee_paisa",
        "settled_paisa",
        "returned_paisa",
        "post_url",
        "ended_at",
    ]
    out: list[Sequence[Any]] = [
        [
            "CAMPAIGN",
            c.created_at,
            c.title,
            None,
            c.state,
            None,
            None,
            c.pricing_mode,
            None,
            c.budget_paisa,
            None,
            None,
            c.swarm_refunded_paisa or None,
            None,
            c.closed_at,
        ]
        for c in campaigns
    ]
    for h in hires:
        s, post = settled.get(h.id), posts.get(h.id)
        out.append(
            [
                "HIRE",
                h.created_at,
                h.title,
                handles.get(h.creator_tenant_id),
                h.state,
                h.format,
                h.platform,
                h.pricing_model,
                h.protection,
                h.funding_paisa,
                h.seller_fee_paisa,
                s.gross_paisa if s else None,
                h.refunded_paisa,
                post.published_url if post else None,
                h.ended_at,
            ]
        )
    return headers, out
