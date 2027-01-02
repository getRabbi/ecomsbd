"""How one hire's TikTok post is doing, for the two sides of that hire only.

The creator sees the tracked numbers (:mod:`app.metrics.tracking`), or the hire's own newest
reading when they have disconnected the account since. The shop sees the link it was given,
whether the post is still up, and its own sales side (:func:`app.hires.dashboard.sales_of`).
TikTok's numbers, title and picture are kept from it (``withheld``) while the manifest says
``shop_sees_numbers: false``. Of the creator nothing else is read for either side: not the
account's other videos, its connection or its bio.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import NotFoundError
from app.creator_profiles.models import PortfolioItem
from app.db.session import system_session
from app.hires.models import Hire, HireDeliverable
from app.hires.money import HireMoney
from app.metrics import tracking
from app.metrics.models import MetricSnapshot
from app.social.models import ConnectionStatus, SocialChannel, SocialConnection
from app.social.port import SANDBOX_LEVEL, withheld_from_shops

__all__ = ["COVER_FOR", "hire_performance", "item_performance", "refresh_hire", "video_view"]

#: TikTok's picture links work for six hours.
COVER_FOR = timedelta(hours=5, minutes=30)


def cover(row: PortfolioItem, now: datetime) -> str | None:
    """The picture link while it still works."""
    if row.cover_url is None or row.cover_read_at is None:
        return None
    return row.cover_url if now - tracking._aware(row.cover_read_at) < COVER_FOR else None


def video_view(row: PortfolioItem, now: datetime) -> dict[str, Any]:
    return {
        "content_id": row.content_id,
        "url": row.url,
        "title": row.title,
        "published_at": row.published_at,
        "duration_seconds": row.duration_seconds,
        "cover_url": cover(row, now),
        "available": row.available,
    }


def _numbers(row: PortfolioItem | MetricSnapshot, read_at: datetime | None) -> dict[str, Any]:
    """What TikTok said, and when."""
    return {
        "views": row.views,
        "likes": row.likes,
        "comments": row.comments,
        "shares": row.shares,
        "read_at": read_at,
        "sandbox": row.source_level == SANDBOX_LEVEL,
    }


async def _connected(db: AsyncSession, row: PortfolioItem) -> bool:
    status = await db.scalar(
        sa.select(SocialConnection.status)
        .join(SocialChannel, SocialChannel.connection_id == SocialConnection.id)
        .where(SocialChannel.id == row.channel_row_id, SocialConnection.tenant_id == row.tenant_id)
    )
    return status == ConnectionStatus.LIVE


async def item_performance(
    db: AsyncSession, settings: Settings, row: PortfolioItem
) -> dict[str, Any]:
    """One followed video: TikTok's numbers, what we work out from them, and the chart."""
    now = utc_now()
    points = await tracking.series(db, row)
    return {
        "video": video_view(row, now),
        "tiktok": _numbers(row, row.stats_read_at) if row.stats_read_at is not None else None,
        "derived": tracking.derived(row, points),
        "series": [
            {
                "read_at": p.read_at,
                "views": p.views,
                "likes": p.likes,
                "comments": p.comments,
                "shares": p.shares,
            }
            for p in points
        ],
        "health": tracking.health(row, await _connected(db, row), now, settings),
    }


async def _item(db: AsyncSession, hire: Hire) -> PortfolioItem | None:
    return await db.scalar(
        sa.select(PortfolioItem)
        .where(
            PortfolioItem.tenant_id == hire.creator_tenant_id,
            PortfolioItem.platform == "tiktok",
            PortfolioItem.hire_id == hire.id,
        )
        .limit(1)
    )


async def _from_snapshot(db: AsyncSession, row: HireDeliverable) -> dict[str, Any]:
    """The account is gone: the hire's own last reading stays, and says how old it is."""
    last = await db.scalar(
        sa.select(MetricSnapshot)
        .where(MetricSnapshot.deliverable_id == row.id, MetricSnapshot.available.is_(True))
        .order_by(MetricSnapshot.read_at.desc())
        .limit(1)
    )
    return _bare(row, last, "DISCONNECTED")


def _bare(row: HireDeliverable, last: MetricSnapshot | None, status: str) -> dict[str, Any]:
    """The post as the hire itself knows it, with ``last`` as its only reading."""
    ref = row.content_ref or {}
    return {
        "video": {
            "content_id": ref.get("content_id"),
            "url": row.published_url,
            "title": None,
            "published_at": row.published_at,
            "duration_seconds": None,
            "cover_url": None,
            "available": row.missing_since is None and row.removed_at is None,
        },
        "tiktok": _numbers(last, last.read_at) if last is not None else None,
        "derived": {
            "engagement_bps": (
                tracking.engagement_bps(last.views, last.likes, last.comments, last.shares)
                if last is not None
                else None
            ),
            "views_since_previous": None,
            "previous_read_at": None,
            "views_24h": None,
            "views_7d": None,
        },
        "series": [],
        "health": {
            "status": status,
            "followed": False,
            "every_minutes": None,
            "next_read_at": None,
            "failures": 0,
            "error": None,
        },
    }


async def hire_performance(
    settings: Settings, hire: Hire, row: HireDeliverable | None, *, for_shop: bool
) -> dict[str, Any]:
    """The caller has shown that ``hire`` is theirs. Only this hire's own post is read."""
    if hire.platform != "tiktok" or row is None or row.content_ref is None:
        raise NotFoundError()
    withheld = withheld_from_shops(hire.platform) if for_shop else None
    if withheld is not None:
        out = _bare(row, None, "WAITING")
    else:
        async with system_session("tiktok: the numbers of one hire's post") as db:
            item = await _item(db, hire)
            out = (
                await item_performance(db, settings, item)
                if item is not None
                else await _from_snapshot(db, row)
            )
    return {
        "hire_id": hire.id,
        **out,
        #: When we last looked whether the hire's post is up. Ours, not a TikTok number.
        "checked_at": row.last_read_at,
        #: Why TikTok's numbers are not in this answer, if they are kept back.
        "withheld": withheld,
        #: Why this hire's money waits for a person, if it does.
        "money_held": HireMoney.held_for(hire, row),
    }


async def refresh_hire(settings: Settings, hire: Hire) -> uuid.UUID | None:
    """Read this hire's post now; its row, or ``None`` when nothing is followed."""
    async with system_session("tiktok: refresh one hire's post") as db:
        item = await _item(db, hire)
        if item is None:
            return None
        await tracking.read_items(db, settings, hire.creator_tenant_id, [item])
        return item.id
