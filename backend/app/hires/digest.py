"""``campaign_digest`` (V6 spec §6.5, 10:00 Dhaka): one notice a day at most.

* **Creators:** yesterday's public campaigns in their niches that they may take: how
  many, and the first one's title. Not the ones they answered or were invited to (those
  had their own notice), and nothing while they are closed for work.
* **Sellers:** bids that have waited since before this morning: how many, and the
  campaign with the most of them. A bid's own notice went out when it came in.

Switches: V5's ``market_digest_enabled``, the workspace's own "digest off", and the hire
flags. Reads only; the notices go through the V5 notifier with its quiet hours and daily
push cap. Creators in chunks within V5's job budget (§1.7).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import RateLimiter
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import business_date, utc_now
from app.core.config import get_settings
from app.core.logging import get_logger
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.discovery.budget import JobBudget
from app.discovery.notify import DIGEST_OFF_KEY, _tenant_settings
from app.hire_campaigns.brief import Brief
from app.hire_campaigns.eligibility import eligible, facts_for, needs_funding, wanted_platforms
from app.hire_campaigns.models import (
    BidState,
    HireCampaign,
    HireCampaignBid,
    HireCampaignInvite,
    HireCampaignState,
    Visibility,
)
from app.market.notify import _notify
from app.market_ledger.modes import escrow_sellers
from app.tenants.roles import Permission

__all__ = ["campaign_digest", "creators_told", "new_campaigns", "sellers_told"]

log = get_logger(__name__)

NEW_FOR = timedelta(hours=24)
#: A bid younger than this was announced today.
BID_WAITS = timedelta(hours=12)
CHUNK = 200
MAX_NEW = 200


async def new_campaigns(db: AsyncSession, now: datetime) -> list[HireCampaign]:
    rows = await db.scalars(
        sa.select(HireCampaign)
        .where(
            HireCampaign.state == HireCampaignState.OPEN,
            HireCampaign.visibility == Visibility.PUBLIC,
            HireCampaign.published_at > now - NEW_FOR,
            HireCampaign.apply_until > now,
        )
        .order_by(HireCampaign.published_at.desc())
        .limit(MAX_NEW)
    )
    return [*rows.all()]


async def _answered(
    db: AsyncSession, campaigns: Sequence[uuid.UUID], creators: Sequence[uuid.UUID]
) -> set[tuple[uuid.UUID, uuid.UUID]]:
    out: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for model in (HireCampaignBid, HireCampaignInvite):
        rows = await db.execute(
            sa.select(model.creator_tenant_id, model.campaign_id).where(
                model.campaign_id.in_(campaigns), model.creator_tenant_id.in_(creators)
            )
        )
        out |= {(creator, campaign) for creator, campaign in rows.all()}
    return out


async def creators_told(
    db: AsyncSession, fresh: Sequence[HireCampaign], profiles: Sequence[CreatorProfile]
) -> int:
    """Tell each of these creators about the new campaigns that suit them."""
    by_niche: dict[str, list[HireCampaign]] = defaultdict(list)
    for campaign in fresh:
        by_niche[campaign.category].append(campaign)
    wanted = {
        p.tenant_id: p
        for p in profiles
        if p.availability_status != "CLOSED" and set(p.niches or []) & by_niche.keys()
    }
    if not wanted:
        return 0
    answered = await _answered(db, [c.id for c in fresh], [*wanted])
    settings = await _tenant_settings(db, [str(t) for t in wanted])
    flags = FeatureFlagService(db)
    held = await escrow_sellers(db, get_settings(), {c.tenant_id for c in fresh})
    today, sent = business_date().isoformat(), 0
    for tenant_id, profile in wanted.items():
        if settings.get(str(tenant_id), {}).get(DIGEST_OFF_KEY):
            continue
        if not await flags.is_enabled(FlagKey.HIRE_ENABLED, tenant_id=tenant_id):
            continue
        facts = await facts_for(db, tenant_id)
        suits = []
        for campaign in fresh:
            if campaign.category not in (profile.niches or []):
                continue
            if (tenant_id, campaign.id) in answered:
                continue
            brief = Brief.model_validate(campaign.brief)
            direct = campaign.tenant_id not in held and needs_funding(brief)
            if not eligible(facts, brief.requirements, wanted_platforms(brief), direct=direct):
                suits.append(campaign)
        if not suits:
            continue
        target: dict[str, Any] = {"route": "hire_opportunity", "surface": "digest"}
        if len(suits) == 1:
            target["id"] = str(suits[0].id)
        await _notify(
            tenant_id,
            kind="HIRE_UPDATE",
            params={"event": "DIGEST_CAMPAIGNS", "who": str(len(suits)), "job": suits[0].title},
            dedupe_key=f"hire-dg:{tenant_id}:{today}",
            entity_type="hire_campaign",
            entity_id=suits[0].id,
            target=target,
        )
        sent += 1
    return sent


async def sellers_told(db: AsyncSession, now: datetime) -> int:
    """Tell each shop how many bids wait for its answer."""
    rows = await db.execute(
        sa.select(HireCampaign.tenant_id, HireCampaign.id, HireCampaign.title, sa.func.count())
        .join(HireCampaignBid, HireCampaignBid.campaign_id == HireCampaign.id)
        .where(
            HireCampaignBid.state == BidState.SUBMITTED,
            HireCampaignBid.created_at <= now - BID_WAITS,
            HireCampaign.state.in_((HireCampaignState.OPEN, HireCampaignState.REVIEWING)),
        )
        .group_by(HireCampaign.tenant_id, HireCampaign.id, HireCampaign.title)
    )
    waiting: dict[uuid.UUID, list[tuple[int, uuid.UUID, str]]] = defaultdict(list)
    for seller, campaign, title, count in rows.all():
        waiting[seller].append((int(count), campaign, str(title)))
    settings = await _tenant_settings(db, [str(t) for t in waiting])
    flags = FeatureFlagService(db)
    today, sent = business_date().isoformat(), 0
    for seller, found in waiting.items():
        if settings.get(str(seller), {}).get(DIGEST_OFF_KEY):
            continue
        if not await flags.is_enabled(FlagKey.HIRE_ENABLED, tenant_id=seller):
            continue
        _most, campaign, title = max(found, key=lambda row: (row[0], row[2]))
        target: dict[str, Any] = {"route": "hire_campaign", "surface": "digest"}
        if len(found) == 1:
            target["id"] = str(campaign)
        await _notify(
            seller,
            kind="HIRE_UPDATE",
            params={
                "event": "DIGEST_BIDS",
                "who": str(sum(row[0] for row in found)),
                "job": title,
            },
            dedupe_key=f"hire-dg:{seller}:{today}",
            entity_type="hire_campaign",
            entity_id=campaign,
            target=target,
            audience=Permission.HIRE_MANAGE,
        )
        sent += 1
    return sent


async def campaign_digest(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    async with system_session("hires: digest flags") as db:
        flags = FeatureFlagService(db)
        for flag in (FlagKey.MARKET_DIGEST_ENABLED, FlagKey.HIRE_CAMPAIGNS_ENABLED):
            if not await flags.is_enabled(flag):
                return {"skipped": f"{flag} off"}
    report: dict[str, Any] = {"creators": 0, "sellers": 0}
    budget = JobBudget.for_job("campaign_digest")
    now = utc_now()
    async with RateLimiter().lock("campaign_digest", ttl_seconds=1800) as acquired:
        if not acquired:
            return {"skipped": "locked"}
        async with system_session("hires: seller digest") as db:
            report["sellers"] = await sellers_told(db, now)
        last = uuid.UUID(int=0)
        while not budget.exhausted():
            async with system_session("hires: creator digest") as db:
                fresh = await new_campaigns(db, now)
                if not fresh:
                    break
                profiles = (
                    await db.scalars(
                        sa.select(CreatorProfile)
                        .where(
                            CreatorProfile.tenant_id > last,
                            CreatorProfile.onboarding_completed_at.is_not(None),
                            CreatorProfile.adult_attested_at.is_not(None),
                        )
                        .order_by(CreatorProfile.tenant_id)
                        .limit(CHUNK)
                    )
                ).all()
                report["creators"] += await creators_told(db, fresh, profiles)
            if len(profiles) < CHUNK:
                break
            last = profiles[-1].tenant_id
    report |= budget.report()
    log.info("campaign digest", extra={k: v for k, v in report.items() if v is not None})
    return report
