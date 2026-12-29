"""Who may apply or bid (V6 spec §2.5, §2.10.3–4). Deterministic, explained by codes.

``eligible()`` is pure over :class:`CreatorFacts`; numbers count only when an API
read them on a channel the creator proved. Paid work also needs the 18+
attestation and the creator's own availability; a shop without protected payment
may hire from level 2 only (§2.10.8), so a creator below it hears that before a bid.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.errors import AppError, ErrorCode
from app.creator_profiles.models import PortfolioItem
from app.creator_profiles.stats import Reading, median_views
from app.creators.models import CreatorProfile
from app.hire_campaigns.brief import Brief, Requirements
from app.hires.access import DIRECT_MIN_CREATOR_LEVEL
from app.hires.terms import funding_paisa, parse_terms
from app.social.models import ChannelStatus, SocialChannel
from app.social.port import SANDBOX_LEVEL

__all__ = [
    "REASONS",
    "CreatorFacts",
    "eligible",
    "facts_for",
    "needs_funding",
    "not_eligible",
    "pays_creators",
    "wanted_platforms",
]

REASONS = (
    "ONBOARDING",
    "ADULT_ATTESTATION",
    "NOT_AVAILABLE",
    "LEVEL",
    "PROTECTED_ONLY",
    "NICHE",
    "DISTRICT",
    "LANGUAGE",
    "FOLLOWERS",
    "MEDIAN_VIEWS",
)


@dataclass(frozen=True, slots=True)
class CreatorFacts:
    onboarded: bool = False
    adult: bool = False
    available: bool = True
    level: int = 1
    niches: frozenset[str] = frozenset()
    districts: frozenset[str] = frozenset()
    languages: frozenset[str] = frozenset()
    #: Per platform, proven channels only.
    followers: dict[str, int] = field(default_factory=dict)
    median_views: dict[str, int] = field(default_factory=dict)


def wanted_platforms(brief: Brief) -> set[str]:
    return {p for item in brief.items for p in item.platforms}


def needs_funding(brief: Brief) -> bool:
    """Every way this brief pays costs the shop money. Commission only (CPA) costs
    nothing up front, so any creator may take it."""
    if brief.fixed_terms is not None:
        return funding_paisa(parse_terms(brief.fixed_terms)) > 0
    return "CPA" not in brief.pricing_models


def pays_creators(brief: Brief) -> bool:
    """Some way this brief pays costs the shop money: not commission only."""
    if brief.fixed_terms is not None:
        return funding_paisa(parse_terms(brief.fixed_terms)) > 0
    return any(model != "CPA" for model in brief.pricing_models)


def not_eligible(reasons: list[str]) -> AppError:
    """The refusal of a bid or a slot, in words that fit the reason."""
    direct = "PROTECTED_ONLY" in reasons
    return AppError(
        "This shop cannot pay through protected payment yet." if direct else None,
        code=ErrorCode.MARKET_NOT_ELIGIBLE,
        details={"reasons": reasons},
        message_bn="এই শপ এখনো সুরক্ষিত পেমেন্টে টাকা দিতে পারে না।" if direct else None,
    )


def _best(values: dict[str, int], platforms: set[str]) -> int:
    return max((v for p, v in values.items() if not platforms or p in platforms), default=0)


def eligible(
    facts: CreatorFacts, wants: Requirements, platforms: set[str], *, direct: bool = False
) -> list[str]:
    """Reason codes why not; empty when the creator may apply. ``direct``: the shop would
    pay this work itself, without protected payment."""
    out: list[str] = []
    if not facts.onboarded:
        out.append("ONBOARDING")
    if not facts.adult:
        out.append("ADULT_ATTESTATION")
    if not facts.available:
        out.append("NOT_AVAILABLE")
    if facts.level < wants.min_level:
        out.append("LEVEL")
    if direct and facts.level < DIRECT_MIN_CREATOR_LEVEL:
        out.append("PROTECTED_ONLY")
    for wanted, have, code in (
        (wants.niches, facts.niches, "NICHE"),
        (wants.districts, facts.districts, "DISTRICT"),
        (wants.languages, facts.languages, "LANGUAGE"),
    ):
        if wanted and not set(wanted) & have:
            out.append(code)
    if wants.min_followers and _best(facts.followers, platforms) < wants.min_followers:
        out.append("FOLLOWERS")
    if wants.min_median_views and _best(facts.median_views, platforms) < wants.min_median_views:
        out.append("MEDIAN_VIEWS")
    return out


def _available(profile: CreatorProfile, now: datetime) -> bool:
    if profile.availability_status == "BUSY":
        return profile.available_from is not None and profile.available_from <= now
    return profile.availability_status == "OPEN"


async def facts_for(db: AsyncSession, creator_tenant_id: uuid.UUID) -> CreatorFacts:
    """Read in the creator's own scope (or a system session)."""
    profile = await db.scalar(
        sa.select(CreatorProfile).where(CreatorProfile.tenant_id == creator_tenant_id)
    )
    if profile is None:
        return CreatorFacts()
    channels = (
        await db.scalars(
            sa.select(SocialChannel).where(
                SocialChannel.tenant_id == creator_tenant_id,
                SocialChannel.status == ChannelStatus.VERIFIED,
                SocialChannel.verified_level != SANDBOX_LEVEL,
            )
        )
    ).all()
    followers: dict[str, int] = {}
    medians: dict[str, int] = {}
    for channel in channels:
        followers[channel.platform] = max(
            followers.get(channel.platform, 0), int(channel.followers or 0)
        )
        items = (
            await db.scalars(
                sa.select(PortfolioItem)
                .where(
                    PortfolioItem.tenant_id == creator_tenant_id,
                    PortfolioItem.channel_row_id == channel.id,
                    PortfolioItem.available,
                )
                .order_by(PortfolioItem.published_at.desc())
                .limit(30)
            )
        ).all()
        typical = median_views(
            [Reading(i.views, i.likes, i.comments, i.source_level, i.published_at) for i in items]
        )
        if typical is not None:
            medians[channel.platform] = max(medians.get(channel.platform, 0), typical)
    return CreatorFacts(
        onboarded=profile.onboarding_completed_at is not None,
        adult=profile.adult_attested_at is not None,
        available=_available(profile, utc_now()),
        level=profile.level,
        niches=frozenset(profile.niches or []),
        districts=frozenset(profile.audience_districts or []),
        languages=frozenset(profile.languages or []),
        followers=followers,
        median_views=medians,
    )
