"""Badges, niche leaderboards and the Spotlight rail (V6 WP-H4, spec §5).

* **Badges** (nightly, on the public projection): ``VERIFIED_VIEWS`` (a proven
  channel with typical views read from the platform), ``TOP_RATED`` (rating ≥ 4.5 from
  reviews of their hires, or of their V5 deals while they have under 5 hire reviews),
  ``ON_TIME_PRO`` (≥ 5 hires handed in, ≥ 90 % on time, and fewer than one hire review
  in five says "slow to post"), ``RISING`` (a level up in
  60 days, or new in 90 days with verified views) and ``LIVE_SELLER`` (delivered
  sales through V5 deals in the last 30 days). Every badge comes from recorded
  facts; none is bought or declared.
* **Niche leaderboards** (monthly, opt-in with V5's ``leaderboard_opt_in``): per
  niche and for all, by verified sponsored views (settle-day API readings of hires
  settled this month) and by delivered sales (V5 commissions that reached EARNED
  this month, banded like V5's board, k ≥ 5).
* **Spotlight**: a weekly "Rising creators" rail on Explore — new or rising
  creators with a proven channel, in an order that changes every Dhaka week, so new
  supply gets seen (exploration). Computed on read; nothing is stored.

Pure rules (:func:`badges_for`, :func:`rank`, :func:`spotlight_order`) and bounded
reads; the job writes only the projection's ``badges`` and two GLOBAL stats rows.
"""

from __future__ import annotations

import hashlib
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import MarketCommission
from app.core.clock import DHAKA, business_date, utc_now
from app.core.logging import get_logger
from app.creators.models import CreatorLevelHistory, CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hires.models import Hire, HireDeliverable, HireSettlement
from app.market.models import MarketPublicCreator
from app.market.visibility import profile_shown
from app.reviews.counted import counted
from app.reviews.nightly import hire_ratings
from app.reviews.trust import PUBLIC_MIN_REVIEWS
from app.social.port import manifests
from app.tenants.models import test_tenant_ids

__all__ = [
    "BADGES",
    "Facts",
    "badges_for",
    "creator_growth_nightly",
    "has_verified_views",
    "niche_boards",
    "rank",
    "spotlight",
    "spotlight_order",
    "write_badges",
]

log = get_logger(__name__)

BADGES = ("VERIFIED_VIEWS", "TOP_RATED", "ON_TIME_PRO", "RISING", "LIVE_SELLER")
TOP_RATED_MIN = 4.5
ON_TIME_MIN_HIRES = 5
ON_TIME_MIN_BPS = 9000
NEW_DAYS = 90
LEVEL_UP_DAYS = 60
LIVE_SELLER_DAYS = 30
BOARD_SIZE = 20
SPOTLIGHT_SIZE = 8
METRICS = ("VIEWS", "SALES")
ALL = "ALL"
_VERIFIED = ("L1", "L2")
_K_MIN = 5


@dataclass(slots=True)
class Facts:
    verified_views: bool = False
    rating: float | None = None
    handed_in: int = 0
    on_time: int = 0
    new: bool = False
    levelled_up: bool = False
    delivered_recent: int = 0
    #: Revealed hire reviews, and how many of them say the creator was late.
    hire_reviews: int = 0
    said_late: int = 0


def badges_for(f: Facts) -> list[str]:
    """The badges these facts earn, in :data:`BADGES` order."""
    out: list[str] = []
    if f.verified_views:
        out.append("VERIFIED_VIEWS")
    if f.rating is not None and f.rating >= TOP_RATED_MIN:
        out.append("TOP_RATED")
    # Our own clock first; what the shops wrote can only take the badge away.
    said_late = f.hire_reviews >= PUBLIC_MIN_REVIEWS and f.said_late * 5 >= f.hire_reviews
    on_time = f.on_time * 10_000 >= ON_TIME_MIN_BPS * f.handed_in
    if f.handed_in >= ON_TIME_MIN_HIRES and on_time and not said_late:
        out.append("ON_TIME_PRO")
    if f.levelled_up or (f.new and f.verified_views):
        out.append("RISING")
    if f.delivered_recent > 0:
        out.append("LIVE_SELLER")
    return out


def has_verified_views(stats: list[dict[str, Any]]) -> bool:
    """Views from a platform whose manifest says they are verified (YouTube, for now)."""
    verified = {code for code, manifest in manifests().items() if manifest.verified_views}
    return any(
        s.get("source") in _VERIFIED and s.get("median_views") and s.get("platform") in verified
        for s in stats or []
    )


def _rating(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None


async def _counts(db: AsyncSession, stmt: Any) -> dict[uuid.UUID, int]:
    return {k: int(v or 0) for k, v in (await db.execute(stmt)).tuples().all()}


async def _said_late(db: AsyncSession, now: datetime) -> dict[uuid.UUID, int]:
    """Hire reviews that count and carry the "slow to post" tag, per creator."""
    out: dict[uuid.UUID, int] = defaultdict(int)
    c = counted(now, about="CREATOR").c
    rows = await db.execute(sa.select(c.creator_tenant_id, c.tags).where(c.hire_id.is_not(None)))
    for creator, tags in rows.all():
        out[creator] += "SLOW_TO_POST" in (tags or [])
    return out


async def write_badges(db: AsyncSession, now: datetime | None = None) -> dict[str, int]:
    """Nightly: every public creator's badges from recorded facts (system session)."""
    now = now or utc_now()
    with allow_cross_tenant("creator badges: facts across creators"):
        profiles = {
            pid: (tenant_id, created_at)
            for pid, tenant_id, created_at in (
                await db.execute(
                    sa.select(
                        CreatorProfile.id, CreatorProfile.tenant_id, CreatorProfile.created_at
                    )
                )
            ).tuples()
        }
        handed = await _counts(
            db,
            sa.select(Hire.creator_tenant_id, sa.func.count())
            .join(HireDeliverable, HireDeliverable.hire_id == Hire.id)
            .where(
                sa.or_(
                    HireDeliverable.published_at.is_not(None),
                    HireDeliverable.files_delivered_at.is_not(None),
                )
            )
            .group_by(Hire.creator_tenant_id),
        )
        late = await _counts(
            db,
            sa.select(Hire.creator_tenant_id, sa.func.count())
            .join(HireDeliverable, HireDeliverable.hire_id == Hire.id)
            .where(HireDeliverable.published_late.is_(True))
            .group_by(Hire.creator_tenant_id),
        )
        ups = await _counts(
            db,
            sa.select(CreatorLevelHistory.tenant_id, sa.func.count())
            .where(
                CreatorLevelHistory.to_level > CreatorLevelHistory.from_level,
                CreatorLevelHistory.created_at >= now - timedelta(days=LEVEL_UP_DAYS),
            )
            .group_by(CreatorLevelHistory.tenant_id),
        )
        from app.reviews.nightly import delivered_clause

        sold = await _counts(
            db,
            sa.select(MarketCommission.creator_tenant_id, sa.func.count())
            .where(
                delivered_clause(),
                MarketCommission.earned_at >= now - timedelta(days=LIVE_SELLER_DAYS),
            )
            .group_by(MarketCommission.creator_tenant_id),
        )
        rated = await hire_ratings(db, now, [tenant for tenant, _at in profiles.values()])
        slow = await _said_late(db, now)
        changed = 0
        rows = (await db.scalars(sa.select(MarketPublicCreator))).all()
        for row in rows:
            tenant_id, created_at = profiles.get(row.id, (None, None))
            if tenant_id is None:
                continue
            done = handed.get(tenant_id, 0)
            hired = rated.get(tenant_id, {"reviews": 0, "rating": None})
            own = hired["reviews"] >= PUBLIC_MIN_REVIEWS
            facts = Facts(
                verified_views=has_verified_views(row.channel_stats),
                rating=_rating(hired["rating"] if own else row.rating),
                hire_reviews=int(hired["reviews"]),
                said_late=slow.get(tenant_id, 0),
                handed_in=done,
                on_time=done - min(done, late.get(tenant_id, 0)),
                new=created_at is not None and created_at >= now - timedelta(days=NEW_DAYS),
                levelled_up=ups.get(tenant_id, 0) > 0,
                delivered_recent=sold.get(tenant_id, 0),
            )
            badges = badges_for(facts)
            if list(row.badges or []) != badges:
                row.badges = badges
                changed += 1
        await db.flush()
    return {"creators": len(rows), "badges_changed": changed}


# ------------------------------------------------------------- leaderboards ---


def rank(values: dict[str, int]) -> list[tuple[str, int]]:
    """``{key: value}`` → ``[(key, value)]`` by value, then key (stable); zeros out."""
    rows = [(key, value) for key, value in values.items() if value > 0]
    rows.sort(key=lambda row: (-row[1], row[0]))
    return rows


def _band(count: int) -> str | None:
    if count < _K_MIN:
        return None
    for floor in (100, 50, 25, 10):
        if count >= floor:
            return f"{floor}+"
    return f"{_K_MIN}+"


def _month_start(now: datetime) -> datetime:
    local = now.astimezone(DHAKA).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return local.astimezone(now.tzinfo)


async def niche_boards(db: AsyncSession, now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """This month's boards, ``{"niche_board:<YYYY-MM>:<VIEWS|SALES>": board}``; only
    creators who opted in, per niche and for ``ALL``."""
    now = now or utc_now()
    start = _month_start(now)
    month = business_date(at=now).strftime("%Y-%m")
    with allow_cross_tenant("niche leaderboards: opted-in creators' results"):
        views = await _counts(
            db,
            sa.select(Hire.creator_tenant_id, sa.func.sum(HireSettlement.views_settle))
            .join(HireSettlement, HireSettlement.hire_id == Hire.id)
            .where(
                HireSettlement.settled_at >= start,
                HireSettlement.views_settle.is_not(None),
            )
            .group_by(Hire.creator_tenant_id),
        )
        from app.reviews.nightly import delivered_clause

        sales = await _counts(
            db,
            sa.select(MarketCommission.creator_tenant_id, sa.func.count())
            .where(delivered_clause(), MarketCommission.earned_at >= start)
            .group_by(MarketCommission.creator_tenant_id),
        )
        wanted = set(views) | set(sales)
        opted = (
            {
                tenant_id: (handle, name, list(niches or []))
                for tenant_id, handle, name, niches in (
                    await db.execute(
                        sa.select(
                            CreatorProfile.tenant_id,
                            CreatorProfile.handle,
                            CreatorProfile.display_name,
                            CreatorProfile.niches,
                        ).where(
                            CreatorProfile.tenant_id.in_(wanted),
                            CreatorProfile.leaderboard_opt_in.is_(True),
                            CreatorProfile.handle.is_not(None),
                            profile_shown(),
                            # Pilot prep: test creators never rank.
                            CreatorProfile.tenant_id.not_in(test_tenant_ids()),
                        )
                    )
                ).tuples()
            }
            if wanted
            else {}
        )
    out: dict[str, dict[str, Any]] = {}
    for metric, values in (("VIEWS", views), ("SALES", sales)):
        by_niche: dict[str, dict[str, int]] = defaultdict(dict)
        for tenant_id, (handle, _name, niches) in opted.items():
            value = values.get(tenant_id, 0)
            for niche in (ALL, *niches):
                by_niche[niche][str(handle)] = value
        names = {str(handle): name for handle, name, _n in opted.values()}
        niches_out: dict[str, Any] = {}
        for niche, scores in sorted(by_niche.items()):
            ranked = rank(scores)
            if not ranked:
                continue
            niches_out[niche] = {
                "count": len(ranked),
                "entries": [
                    {
                        "rank": i + 1,
                        "handle": handle,
                        "display_name": names.get(handle),
                        **(
                            {"views": value} if metric == "VIEWS" else {"orders_band": _band(value)}
                        ),
                    }
                    for i, (handle, value) in enumerate(ranked[:BOARD_SIZE])
                ],
            }
        out[f"niche_board:{month}:{metric}"] = {
            "month": month,
            "metric": metric,
            "updated_at": now.isoformat(),
            "niches": niches_out,
        }
    return out


# ---------------------------------------------------------------- spotlight ---


def spotlight_order(handles: list[str], week: str) -> list[str]:
    """The week's order: a hash of the week and the handle, so it is stable for a
    week, different the next, and the same for every seller."""
    return sorted(handles, key=lambda h: hashlib.sha256(f"{week}:{h}".encode()).hexdigest())


def _week(now: datetime) -> str:
    year, week, _day = now.astimezone(DHAKA).isocalendar()
    return f"{year}-W{week:02d}"


async def spotlight(
    db: AsyncSession, now: datetime | None = None, *, limit: int = SPOTLIGHT_SIZE
) -> tuple[str, list[Any]]:
    """``(week, rows)``: new or rising creators with a proven channel, open for work."""
    from app.creator_profiles import explore

    now = now or utc_now()
    rows = await explore.load(db, exclude_test=True)
    candidates = {
        r.handle: r
        for r in rows
        if r.proven(None)
        and r.open_now()
        and ("RISING" in r.badges or r.created_at >= now - timedelta(days=NEW_DAYS))
    }
    week = _week(now)
    return week, [candidates[h] for h in spotlight_order(list(candidates), week)[:limit]]


async def creator_growth_nightly(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """03:45 Dhaka (after the V5 stats at 02:00): badges, then this month's boards."""
    from app.db.session import system_session
    from app.discovery.stats import upsert_stats

    async with system_session("creator growth: badges") as db:
        report: dict[str, Any] = await write_badges(db)
    async with system_session("creator growth: niche leaderboards") as db:
        boards = await niche_boards(db)
        report["boards"] = await upsert_stats(db, "GLOBAL", boards)
    log.info("creator growth", extra=report)
    return report
