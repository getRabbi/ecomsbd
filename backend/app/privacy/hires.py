"""The V6 part of account deletion (spec §2.10.11), after the V5 part
(:mod:`app.privacy.market`), on the same system session, for either kind.

**Stopped:** work that has not started is called off as if the workspace cancelled it:
offers, unpaid hires and funded hires before a draft (the seller gets everything back);
a shop's campaigns are cancelled (or closed while a hire runs), a creator's open bids
withdrawn. Work under way (a draft, a post, a reading) runs on to its settlement,
dispute or late-cancel rules: money in flight is never decided by a deletion.

**Deleted** (they identify a person): social connections with their tokens (TikTok is
told to end them first; the other platforms stop accepting them when they expire), proven
channels, the portfolio with the readings of its TikTok videos, rate
card, media kit and view models, a shop's shortlists, what shops saw of the creator in
the hire lists, and the words the workspace wrote in pitches, drafts and change requests.

**Retained:** hires, bids, deliverables, readings, settlements, disputes, overlay kits
and review stars, pointing at a workspace named "Deleted …" (V5 rule: records of money).
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant

__all__ = ["ANONYMISED", "RETAINED", "close_hires"]

log = get_logger(__name__)

ANONYMISED = (
    "Connected social accounts and their sign-in tokens, proven channels",
    "Portfolio with its video readings, rate card, media kit and view estimates",
    "Shortlists, and how often shops looked at the creator",
    "Words you wrote in bids, drafts and change requests",
)
RETAINED = (
    "Hires, deliverables, platform readings and settlements (records of money)",
    "Disputes and review star ratings",
)
REASON = "ACCOUNT_DELETED"


def _count(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


async def close_hires(
    db: AsyncSession, settings: Settings, tenant_id: uuid.UUID
) -> dict[str, int | str]:
    from app.creator_profiles.models import (
        MediaKit,
        PortfolioItem,
        RateCard,
        RateCardPackage,
        SellerShortlist,
    )
    from app.discovery.hire.models import CreatorMetricModel
    from app.discovery.hire.signals import CREATOR
    from app.discovery.models import DiscoveryItemDaily, DiscoveryItemMonthly
    from app.hire_campaigns.bids import BidService
    from app.hire_campaigns.models import (
        OPEN_BIDS,
        HireCampaign,
        HireCampaignBid,
        HireCampaignCounter,
        HireCampaignState,
    )
    from app.hire_campaigns.service import HireCampaignService
    from app.hires.models import BEFORE_DRAFT, Hire, HireDeliverable, HireState
    from app.hires.service import HireService
    from app.market.deal_models import Party
    from app.metrics.models import VideoReading
    from app.social.leaving import revoke_at_platform
    from app.social.models import SocialChannel, SocialConnection

    steps: dict[str, int | str] = {}
    with allow_cross_tenant("account deletion: the workspace's hire rows"):
        # 1. Work that has not started.
        hires = HireService(db, settings)
        rows = (
            await db.scalars(
                sa.select(Hire).where(
                    sa.or_(Hire.seller_tenant_id == tenant_id, Hire.creator_tenant_id == tenant_id),
                    Hire.state.in_([HireState.OFFERED, *BEFORE_DRAFT]),
                )
            )
        ).all()
        stopped = waiting = 0
        for hire in rows:
            side = Party.SELLER if hire.seller_tenant_id == tenant_id else Party.CREATOR
            try:
                if hire.state == HireState.OFFERED and side is Party.CREATOR:
                    await hires.decline(hire, REASON)
                else:
                    await hires.cancel(hire, side=side, reason=REASON)
                stopped += 1
            except AppError:
                # An advance marked as sent waits for the other side's answer.
                waiting += 1
                log.warning("hire left for support at deletion", extra={"hire_id": str(hire.id)})
        steps["hires_stopped"] = stopped
        steps["hires_left_for_support"] = waiting

        campaigns = HireCampaignService(db, settings)
        cancelled = closed = 0
        for campaign in (
            await db.scalars(
                sa.select(HireCampaign).where(
                    HireCampaign.tenant_id == tenant_id,
                    HireCampaign.state.not_in(
                        (HireCampaignState.CLOSED, HireCampaignState.CANCELLED)
                    ),
                )
            )
        ).all():
            try:
                await campaigns.cancel(campaign)
                cancelled += 1
            except AppError:
                await campaigns.close(campaign)  # a funded hire runs on
                closed += 1
        steps["campaigns_cancelled"] = cancelled
        steps["campaigns_closed"] = closed

        bids = BidService(db, settings)
        withdrawn = 0
        for bid in (
            await db.scalars(
                sa.select(HireCampaignBid).where(
                    HireCampaignBid.creator_tenant_id == tenant_id,
                    HireCampaignBid.state.in_(OPEN_BIDS),
                )
            )
        ).all():
            await bids.withdraw(bid)
            withdrawn += 1
        steps["bids_withdrawn"] = withdrawn

        # 2. Social accounts: tokens first, then the rows.
        connections = (
            await db.scalars(
                sa.select(SocialConnection).where(SocialConnection.tenant_id == tenant_id)
            )
        ).all()
        for row in connections:
            if row.platform == "tiktok" and row.token_enc:
                from app.social.tiktok import revoke_at_tiktok

                await revoke_at_tiktok(row, settings)
            else:
                await revoke_at_platform(db, settings, row)
            row.token_enc = None
            row.refresh_token_enc = None
            await db.flush()
        steps["social_tokens_deleted"] = len(connections)
        owned: tuple[Any, ...] = (
            VideoReading,
            SocialChannel,
            SocialConnection,
            PortfolioItem,
            RateCardPackage,
            RateCard,
            MediaKit,
            SellerShortlist,
        )
        for model in owned:
            steps[f"{model.__tablename__}_deleted"] = _count(
                await db.execute(sa.delete(model).where(model.tenant_id == tenant_id))
            )
        steps["creator_metric_models_deleted"] = _count(
            await db.execute(
                sa.delete(CreatorMetricModel).where(
                    CreatorMetricModel.creator_tenant_id == tenant_id
                )
            )
        )

        # 3. Words the workspace wrote to the other side.
        erased = _count(
            await db.execute(
                sa.update(HireCampaignBid)
                .where(HireCampaignBid.creator_tenant_id == tenant_id)
                .values(pitch="", samples=[])
            )
        )
        erased += _count(
            await db.execute(
                sa.update(HireDeliverable)
                .where(
                    HireDeliverable.creator_tenant_id == tenant_id,
                    HireDeliverable.draft_note.is_not(None),
                )
                .values(draft_note=None)
            )
        )
        erased += _count(
            await db.execute(
                sa.update(HireDeliverable)
                .where(
                    HireDeliverable.seller_tenant_id == tenant_id,
                    HireDeliverable.revision_note.is_not(None),
                )
                .values(revision_note=None)
            )
        )
        erased += _count(
            await db.execute(
                sa.update(HireCampaignCounter)
                .where(
                    HireCampaignCounter.seller_tenant_id == tenant_id,
                    HireCampaignCounter.message.is_not(None),
                )
                .values(message=None)
            )
        )
        steps["hire_texts_erased"] = erased

        # 4. What shops saw of the creator (aggregates about one person).
        seen = 0
        for table in (DiscoveryItemDaily, DiscoveryItemMonthly):
            seen += _count(
                await db.execute(
                    sa.delete(table).where(
                        table.entity_type == CREATOR, table.entity_id == tenant_id
                    )
                )
            )
        steps["hire_signals_deleted"] = seen
    await db.flush()
    steps["hire_records_retained"] = "hires, readings, settlements, disputes, review stars"
    return steps
