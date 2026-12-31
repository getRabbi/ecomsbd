"""A creator as a signed-in shop sees them on a card: the feed, the five matches of the day.

What the creator published (prices, channel numbers with their source, availability), what
their work earned (level, badges, delivered band from k = 5, reviews) and the newest review
in one line. Never money, contact or private data. A value that does not exist is null.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.clock import utc_now
from app.core.config import Settings
from app.creator_profiles.proof import proof_view
from app.creator_profiles.public import lowest_prices
from app.creators.models import CreatorChannel, CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.market.images import image_urls
from app.market.models import MarketPublicCreator
from app.reviews.summary import creator_lines, with_numbers
from app.tenants.models import NetworkStatus, Tenant

__all__ = ["creator_cards"]


async def creator_cards(
    db: AsyncSession, settings: Settings, ids: Sequence[str], *, include_test: bool = False
) -> dict[str, dict[str, Any]]:
    """``{creator workspace: card}``, in three reads. ``include_test``: a test shop also
    reads what test shops wrote, and sees test creators. The lists these ids come from are
    minutes old, so a workspace that is not verified (any more) is left out here."""
    if not ids:
        return {}
    uuids = [uuid.UUID(i) for i in ids]
    out: dict[str, dict[str, Any]] = {}
    shown = with_numbers(
        sa.select(CreatorProfile, MarketPublicCreator)
        .select_from(CreatorProfile)
        .join(Tenant, Tenant.id == CreatorProfile.tenant_id)
        .outerjoin(MarketPublicCreator, MarketPublicCreator.id == CreatorProfile.id)
        .where(
            CreatorProfile.tenant_id.in_(uuids),
            Tenant.network_status == NetworkStatus.APPROVED.value,
        ),
        profile_joined=True,
    )
    if not include_test:
        shown = shown.where(Tenant.is_test.is_(False))
    with allow_cross_tenant("creator cards: what a shop sees of these creators"):
        rows = (await db.execute(shown)).all()
        channels = (
            await db.execute(
                sa.select(
                    CreatorChannel.tenant_id,
                    CreatorChannel.platform,
                    CreatorChannel.followers_declared,
                    CreatorChannel.followers_verified,
                ).where(CreatorChannel.tenant_id.in_(uuids))
            )
        ).all()
    lines = await creator_lines(db, utc_now(), uuids, include_test=include_test)
    hiring = await FeatureFlagService(db).enabled_for(FlagKey.HIRE_ENABLED, uuids)
    for profile, public, rating_avg, reviews in rows:
        urls = await image_urls(
            settings, [profile.avatar_key] if profile.avatar_key else [], limit=1
        )
        stats = list(public.channel_stats or []) if public else []
        packages = ((public.rate_card if public else None) or {}).get("packages") or []
        out[str(profile.tenant_id)] = {
            "creator_tenant_id": str(profile.tenant_id),
            "handle": profile.handle,
            # Has a public profile now: verified, shown by the creator, not blocked.
            "listed": public is not None,
            "name": profile.display_name,
            "avatar_url": urls[0] if urls else None,
            "level": profile.level,
            "niches": list(profile.niches or []),
            "audience_districts": list(profile.audience_districts or []),
            "channels": [],
            "stats": stats,
            "median_views": max((s.get("median_views") or 0 for s in stats), default=0) or None,
            "rate_from_paisa": public.rate_from_paisa if public else None,
            "prices": lowest_prices(packages),
            "availability": public.availability if public else None,
            "hire_open": profile.tenant_id in hiring,
            "delivered_band": public.delivered_band if public else None,
            **proof_view(public.proof if public else None, public.hire_record if public else None),
            "badges": list(public.badges or []) if public else [],
            "rating_avg": rating_avg,
            "reviews": reviews,
            "review": lines.get(profile.tenant_id),
        }
    for tid, platform, declared, verified in channels:
        if str(tid) in out:
            out[str(tid)]["channels"].append(
                {
                    "platform": platform,
                    "followers": int(verified or declared or 0),
                    "verified": verified is not None,
                }
            )
    return out
