"""Seller Explore (V6 WP-H1.4, spec §3.2): filter, sort, compare, similar creators.

Reads only the creators' public projection (``market_public_creators``), so a
seller sees exactly what each creator published (invariant 7). The filtering is
pure Python over one bounded read of the light columns: JSON filters behave the
same on PostgreSQL and SQLite, and the read stays small at launch size
(``MAX_SCAN`` newest projections, no videos).

"Recommended" is an explainable score (niche overlap with the shop's own deals,
proven channel, typical views, rating, open for work) plus how close the creator's
V5 sketch is to the shop's categories, then V5's MMR so the top is not one niche
(WP-H5.4). "Best value" uses the conservative P25 of the view models, "Similar" the
sketches (``discovery.hire.match``). Scores rank; they move no money.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.creators.handles import normalize_handle
from app.discovery.vectors import fallback_sketch, mean, unit_cosine
from app.hires.terms import parse_terms, pricing_models
from app.market.models import ListingStatus, MarketListing, MarketPublicCreator

__all__ = [
    "ADVANCED",
    "SORTS",
    "Filters",
    "Row",
    "compare",
    "explore",
    "load",
    "matches",
    "similar",
]

MAX_SCAN = 2000
#: How much the V5 sketch adds next to the explained parts of "Recommended".
SKETCH_WEIGHT = 1.5
DIVERSE_HEAD = 24
#: A creator in no shared niche is similar only from this sketch cosine.
SIMILAR_FROM = 0.6
SORTS = ("recommended", "best_value", "most_views", "top_rated", "new")
#: Filters of the ``creator_explore_advanced_filters`` entitlement (STARTER and up);
#: niche, platform, district and text stay free.
ADVANCED = frozenset(
    {
        "min_followers",
        "max_followers",
        "min_median_views",
        "max_median_views",
        "min_price_paisa",
        "max_price_paisa",
        "format",
        "pricing_model",
        "language",
        "min_rating",
    }
)
_VERIFIED = ("L1", "L2")


@dataclass(frozen=True, slots=True)
class Filters:
    q: str | None = None
    platform: str | None = None
    niche: str | None = None
    district: str | None = None
    verified: bool = False
    available: bool = False
    min_followers: int | None = None
    max_followers: int | None = None
    min_median_views: int | None = None
    max_median_views: int | None = None
    min_price_paisa: int | None = None
    max_price_paisa: int | None = None
    format: str | None = None
    pricing_model: str | None = None
    language: str | None = None
    min_rating: float | None = None

    def advanced(self) -> list[str]:
        return sorted(name for name in ADVANCED if getattr(self, name) is not None)


@dataclass(slots=True)
class Row:
    handle: str
    display_name: str
    avatar_key: str | None
    niches: list[str]
    level: int
    rating: str | None
    delivered_band: str | None
    stats: list[dict[str, Any]]
    packages: list[dict[str, Any]]
    rate_from_paisa: int | None
    availability: dict[str, Any]
    about: dict[str, Any]
    created_at: datetime
    badges: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    score: float = 0.0
    #: H5 signals, for the order only: never in an answer.
    sketch: Any = None
    p25: dict[str, int] = field(default_factory=dict)
    #: The plain average and its count, from the first review (signed-in readers only).
    rating_avg: str | None = None
    reviews: int = 0

    def on(self, platform: str | None) -> list[dict[str, Any]]:
        return [s for s in self.stats if platform is None or s.get("platform") == platform]

    def followers(self, platform: str | None) -> int:
        return max((int(s.get("followers") or 0) for s in self.on(platform)), default=0)

    def median_views(self, platform: str | None) -> int | None:
        values = [int(s["median_views"]) for s in self.on(platform) if s.get("median_views")]
        return max(values) if values else None

    def proven(self, platform: str | None) -> bool:
        return any(s.get("source") in _VERIFIED for s in self.on(platform))

    def open_now(self) -> bool:
        status = self.availability.get("status")
        if status == "BUSY":
            until = self.availability.get("until")
            return bool(until) and datetime.fromisoformat(str(until)) <= utc_now()
        return status == "OPEN"


async def load(
    db: AsyncSession, *, handles: Sequence[str] | None = None, exclude_test: bool = False
) -> list[Row]:
    """Creators whose channel profile is on (``availability`` is only then written).

    ``exclude_test``: leave out test workspaces' creators (pilot prep ``is_test``),
    which only a test shop sees: no sample creator reaches a real seller."""
    from app.creators.models import CreatorProfile
    from app.db.tenancy import allow_cross_tenant
    from app.discovery.models import DiscoveryEntityStats

    m, stats = MarketPublicCreator, DiscoveryEntityStats
    stmt = (
        sa.select(
            stats.params["rating_avg"].as_string().label("rating_avg"),
            stats.params["reviews"].as_integer().label("reviews"),
            m.handle,
            m.display_name,
            m.avatar_key,
            m.niches,
            m.level,
            m.rating,
            m.delivered_band,
            m.channel_stats,
            m.rate_card,
            m.rate_from_paisa,
            m.availability,
            m.about,
            m.created_at,
            m.badges,
        )
        .outerjoin(CreatorProfile, CreatorProfile.id == m.id)
        # In this read, not in one of its own: the API is far from its database.
        .outerjoin(
            stats,
            sa.and_(
                stats.entity_type == "CREATOR",
                # SQLite keeps an id without its hyphens.
                sa.func.replace(stats.entity_id, "-", "")
                == sa.func.replace(sa.cast(CreatorProfile.tenant_id, sa.String(64)), "-", ""),
            ),
        )
        .order_by(m.created_at.desc())
        .limit(MAX_SCAN)
    )
    if handles is not None:
        stmt = stmt.where(m.handle.in_([normalize_handle(h) for h in handles]))
    if exclude_test:
        from app.tenants.models import test_tenant_ids

        stmt = stmt.where(
            sa.or_(
                CreatorProfile.tenant_id.is_(None),
                CreatorProfile.tenant_id.not_in(test_tenant_ids()),
            )
        )
    with allow_cross_tenant("explore: public rows; test creators are left out for a real shop"):
        found = (await db.execute(stmt)).all()
    return [
        Row(
            handle=r.handle,
            display_name=r.display_name,
            avatar_key=r.avatar_key,
            niches=list(r.niches or []),
            level=r.level,
            rating=r.rating,
            delivered_band=r.delivered_band,
            stats=list(r.channel_stats or []),
            packages=list((r.rate_card or {}).get("packages") or []),
            rate_from_paisa=r.rate_from_paisa,
            availability=dict(r.availability),
            about=dict(r.about or {}),
            created_at=r.created_at,
            badges=list(r.badges or []),
            rating_avg=r.rating_avg,
            reviews=r.reviews or 0,
        )
        for r in found
        if r.availability
    ]


def _between(value: int | None, low: int | None, high: int | None) -> bool:
    """An unknown value never passes a range filter: it is not inside it."""
    if low is None and high is None:
        return True
    return value is not None and (low is None or value >= low) and (high is None or value <= high)


def _rating(row: Row) -> float | None:
    try:
        return float(row.rating) if row.rating else None
    except ValueError:
        return None


def matches(row: Row, f: Filters) -> bool:
    if f.q:
        text = f"{row.handle} {row.display_name} {' '.join(row.about.get('style_tags') or [])}"
        if f.q.casefold() not in text.casefold():
            return False
    if f.platform and not row.on(f.platform):
        return False
    if f.niche and f.niche not in row.niches:
        return False
    if f.district and f.district not in (row.about.get("districts") or []):
        return False
    if f.verified and not row.proven(f.platform):
        return False
    if f.available and not row.open_now():
        return False
    if f.language and f.language not in (row.about.get("languages") or []):
        return False
    if not _between(row.followers(f.platform), f.min_followers, f.max_followers):
        return False
    if not _between(row.median_views(f.platform), f.min_median_views, f.max_median_views):
        return False
    if not _between(row.rate_from_paisa, f.min_price_paisa, f.max_price_paisa):
        return False
    if f.min_rating is not None and (_rating(row) or 0) < f.min_rating:
        return False
    if f.format or f.pricing_model:
        return any(
            (f.format is None or p.get("format") == f.format)
            and (f.platform is None or p.get("platform") in (None, f.platform))
            and (
                f.pricing_model is None
                or f.pricing_model in pricing_models(parse_terms(p["terms"]))
            )
            for p in row.packages
        )
    return True


def _value(row: Row, platform: str | None) -> float:
    """Conservative views (P25 of the model, else the typical ones) per taka of the
    cheapest fixed price; unknown = last."""
    modelled = [v for p, v in row.p25.items() if platform is None or p == platform]
    views = max(modelled) if modelled else row.median_views(platform)
    if not views or not row.rate_from_paisa:
        return -1.0
    return views * 100 / row.rate_from_paisa


def recommend(row: Row, shop_niches: set[str], platform: str | None) -> tuple[float, list[str]]:
    score, reasons = 0.0, []
    shared = shop_niches & set(row.niches)
    if shared:
        score += 3.0 * len(shared) / max(1, len(shop_niches))
        reasons.append("NICHE_MATCH")
    if row.proven(platform):
        score += 1.5
        reasons.append("VERIFIED_CHANNEL")
    views = row.median_views(platform)
    if views:
        score += math.log10(1 + views) / 3
    rating = _rating(row)
    if rating is not None and rating >= 4.5:
        score += 0.5
        reasons.append("TOP_RATED")
    if row.open_now():
        score += 0.5
        reasons.append("OPEN_FOR_WORK")
    if row.packages:
        score += 0.25
    return score + 0.1 * row.level, reasons


async def shop_niches(db: AsyncSession, seller_tenant_id: uuid.UUID) -> set[str]:
    rows = await db.scalars(
        sa.select(MarketListing.category)
        .where(
            MarketListing.tenant_id == seller_tenant_id,
            MarketListing.status == ListingStatus.ACTIVE,
        )
        .distinct()
        .limit(50)
    )
    return {str(c) for c in rows.all() if c}


async def explore(
    db: AsyncSession,
    seller_tenant_id: uuid.UUID,
    filters: Filters,
    sort: str,
    *,
    exclude_test: bool = False,
) -> list[Row]:
    everyone = await load(db, exclude_test=exclude_test)
    niches = await shop_niches(db, seller_tenant_id)
    # Of everyone, not of the filtered: the same answer then serves every filter.
    await _signals(db, everyone)
    rows = [r for r in everyone if matches(r, filters)]
    shop = mean([fallback_sketch(n) for n in sorted(niches)])
    for row in rows:
        row.score, row.reasons = recommend(row, niches, filters.platform)
        row.score += SKETCH_WEIGHT * _closeness(shop, row.sketch)
    platform = filters.platform
    if sort == "best_value":
        rows.sort(key=lambda r: (-_value(r, platform), r.handle))
    elif sort == "most_views":
        rows.sort(key=lambda r: (-(r.median_views(platform) or -1), r.handle))
    elif sort == "top_rated":
        rows.sort(key=lambda r: (-(_rating(r) or 0), r.handle))
    elif sort == "new":
        rows.sort(key=lambda r: (r.created_at, r.handle), reverse=True)
    else:
        rows.sort(key=lambda r: (-r.score, r.handle))
        rows = _diverse(rows)
    return rows


def _closeness(a: Any, b: Any) -> float:
    return max(0.0, unit_cosine(a, b)) if a is not None and b is not None else 0.0


async def _signals(db: AsyncSession, rows: Sequence[Row]) -> None:
    """The V5 sketch and the H5 view model of each creator (two bounded reads)."""
    from app.discovery.hire.match import explore_signals

    signals = await explore_signals(db, rows)
    for row in rows:
        row.sketch = signals.sketches.get(row.handle)
        row.p25 = signals.p25.get(row.handle, {})


def _diverse(rows: list[Row]) -> list[Row]:
    """V5's MMR over the first page; the rest keeps its order."""
    from app.discovery.recommend import CreatorPick, mmr_creators

    head = rows[:DIVERSE_HEAD]
    by_handle = {r.handle: r for r in head}
    picks = [
        CreatorPick(
            tenant_id=r.handle,
            handle=r.handle,
            name=r.display_name,
            level=r.level,
            niches=r.niches,
            districts=[],
            score=r.score,
            sketch=r.sketch,
        )
        for r in head
    ]
    return [by_handle[p.handle] for p in mmr_creators(picks, len(picks))] + rows[DIVERSE_HEAD:]


async def compare(
    db: AsyncSession, handles: Sequence[str], *, exclude_test: bool = False
) -> list[Row]:
    """Up to four, in the order asked; a hidden or unknown creator is left out."""
    by_handle = {r.handle: r for r in await load(db, handles=handles, exclude_test=exclude_test)}
    return [by_handle[h] for h in map(normalize_handle, handles) if h in by_handle]


async def similar(
    db: AsyncSession, handle: str, *, limit: int = 8, exclude_test: bool = False
) -> list[Row]:
    """Sketch neighbours (what they say and film) and shared niches, half each; then
    shared platforms, then the closest typical views."""
    rows = await load(db, exclude_test=exclude_test)
    wanted = normalize_handle(handle)
    me = next((r for r in rows if r.handle == wanted), None)
    if me is None:
        return []
    await _signals(db, rows)
    platforms = {s.get("platform") for s in me.stats}
    views = math.log10(1 + (me.median_views(None) or 0))
    mine = set(me.niches)

    def key(row: Row) -> tuple[float, int, float, str]:
        theirs = set(row.niches)
        shared = len(mine & theirs) / len(mine | theirs) if mine | theirs else 0.0
        return (
            -round(0.5 * shared + 0.5 * _closeness(me.sketch, row.sketch), 3),
            -len(platforms & {s.get("platform") for s in row.stats}),
            abs(views - math.log10(1 + (row.median_views(None) or 0))),
            row.handle,
        )

    close = [
        r
        for r in rows
        if r.handle != wanted
        and (mine & set(r.niches) or _closeness(me.sketch, r.sketch) >= SIMILAR_FROM)
    ]
    return sorted(close, key=key)[:limit]
