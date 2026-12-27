"""What other people read about a creator or a shop: the numbers and the reviews.

* :func:`summary`: the plain average, the count, the five star bars and the most used
  tags of one workspace, live, all from the same reviews that count;
* :func:`page`: those reviews, ten at a time, newest first;
* :func:`card_numbers`: the average and the count for a page of cards, from the nightly
  stats in one read; :func:`with_numbers`: the same inside a read of public creators.

A reader learns what kind of shop or creator wrote and in which month: never a name, an
id, a job or a day. Ids here are UUIDv7 and carry the moment they were made, so an item
has none, and the cursor is a hash of one.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from collections import Counter
from collections.abc import Iterable
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import DHAKA
from app.core.config import get_settings
from app.core.errors import ValidationError
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.discovery.models import DiscoveryEntityStats
from app.market.deal_models import Party
from app.market.models import MarketPublicCreator
from app.reviews.counted import counted, reviewed
from app.reviews.models import MarketReview, ModerationState
from app.reviews.trust import PUBLIC_MIN_REVIEWS, rating_text
from app.tenants.models import Tenant

__all__ = [
    "NO_NUMBERS",
    "PAGE",
    "card_numbers",
    "creator_lines",
    "month_of",
    "numbers_of",
    "page",
    "summary",
    "with_numbers",
]

PAGE = 10
TOP_TAGS = 6
#: The tags are counted over this many of the newest reviews.
TAG_SAMPLE = 500
#: How far back a cursor is looked for.
CURSOR_SCAN = 5_000

NO_NUMBERS: dict[str, Any] = {"rating_avg": None, "reviews": 0}

#: The last answers of :func:`creator_lines`, by creator and kind of reader: when it was
#: read, and the line, if there is one.
_LINES: dict[tuple[uuid.UUID, bool], tuple[float, dict[str, Any] | None]] = {}
_LINES_KEPT = 2_000


def month_of(at: datetime) -> str:
    return at.astimezone(DHAKA).strftime("%Y-%m")


def numbers_of(stats: dict[str, Any]) -> dict[str, Any]:
    """The average and the count a signed-in reader sees, from one stats row."""
    count = int(stats.get("reviews") or 0)
    return {"rating_avg": stats.get("rating_avg") if count else None, "reviews": count}


async def card_numbers(
    db: AsyncSession, about: Party, tenant_ids: Iterable[uuid.UUID | None]
) -> dict[uuid.UUID | None, dict[str, Any]]:
    """``{workspace: {rating_avg, reviews}}`` for a page of cards; none = no review."""
    ids = {str(tenant_id) for tenant_id in tenant_ids if tenant_id is not None}
    if not ids:
        return {}
    rows = await db.execute(
        sa.select(DiscoveryEntityStats.entity_id, DiscoveryEntityStats.params).where(
            DiscoveryEntityStats.entity_type == str(about),
            DiscoveryEntityStats.entity_id.in_(ids),
        )
    )
    return {uuid.UUID(key): numbers_of(dict(params or {})) for key, params in rows.all()}


def with_numbers(stmt: sa.Select[Any], *, profile_joined: bool = False) -> sa.Select[Any]:
    """A read of public creators with two more columns, ``rating_avg`` and ``reviews``.
    ``profile_joined``: the read already joins :class:`CreatorProfile`.

    In that read, not in one of its own: the API is far from its database. The caller
    allows the cross-tenant read: a public row is joined to whose it is."""
    stats = DiscoveryEntityStats
    stmt = stmt.add_columns(
        stats.params["rating_avg"].as_string().label("rating_avg"),
        sa.func.coalesce(stats.params["reviews"].as_integer(), 0).label("reviews"),
    )
    if not profile_joined:
        stmt = stmt.select_from(MarketPublicCreator).outerjoin(
            CreatorProfile, CreatorProfile.id == MarketPublicCreator.id
        )
    return stmt.outerjoin(
        stats,
        sa.and_(
            stats.entity_type == str(Party.CREATOR),
            # SQLite keeps an id without its hyphens.
            sa.func.replace(stats.entity_id, "-", "")
            == sa.func.replace(sa.cast(CreatorProfile.tenant_id, sa.String(64)), "-", ""),
        ),
    )


async def creator_lines(
    db: AsyncSession,
    now: datetime,
    creators: Iterable[uuid.UUID],
    *,
    include_test: bool = False,
) -> dict[uuid.UUID, dict[str, Any]]:
    """The newest review with words that counts, per creator, for one line on a card: in one
    read, and with no more about its author than :func:`page` says.

    The same for every shop, so the process keeps it for ``read_cache_ttl`` (30 seconds,
    off in tests); a review that staff hide is gone from the cards after that. Read only:
    copy before changing."""
    ids = set(creators)
    ttl, started = get_settings().read_cache_ttl, time.monotonic()
    out: dict[uuid.UUID, dict[str, Any] | None] = {}
    for i in ids if ttl else ():
        kept = _LINES.get((i, include_test))
        if kept is not None and started - kept[0] < ttl:
            out[i] = kept[1]
    if missing := ids - out.keys():
        read = await _read_lines(db, now, missing, include_test=include_test)
        out |= {i: read.get(i) for i in missing}
        if ttl:
            if len(_LINES) + len(missing) > _LINES_KEPT:
                _LINES.clear()
            _LINES.update({(i, include_test): (started, out[i]) for i in missing})
    return {i: line for i, line in out.items() if line is not None}


async def _read_lines(
    db: AsyncSession, now: datetime, ids: set[uuid.UUID], *, include_test: bool
) -> dict[uuid.UUID, dict[str, Any]]:
    c = counted(now, about=Party.CREATOR, tenants=ids, include_test=include_test).c
    newest = sa.func.row_number().over(
        partition_by=c.creator_tenant_id, order_by=(c.submitted_at.desc(), c.id.desc())
    )
    last = (
        sa.select(c.creator_tenant_id, c.seller_tenant_id, c.stars, c.text, c.submitted_at)
        .add_columns(newest.label("place"))
        .where(c.moderation_state == str(ModerationState.VISIBLE), c.text.is_not(None))
        .subquery("creator_lines")
    )
    with allow_cross_tenant("reviews: the newest words about each creator of a page"):
        rows = await db.execute(
            sa.select(last, Tenant.business_category)
            .outerjoin(Tenant, Tenant.id == last.c.seller_tenant_id)
            .where(last.c.place == 1)
        )
        return {
            row.creator_tenant_id: {
                "text": row.text,
                "stars": row.stars,
                "month": month_of(row.submitted_at),
                "author_kind": {"side": str(Party.SELLER), "category": row.business_category},
            }
            for row in rows.all()
        }


async def summary(
    db: AsyncSession,
    now: datetime,
    about: Party,
    tenant_id: uuid.UUID,
    *,
    include_test: bool = False,
) -> dict[str, Any]:
    c = counted(now, about=about, tenants=[tenant_id], include_test=include_test).c
    with allow_cross_tenant("reviews: the numbers of one workspace"):
        by_stars = dict(
            (await db.execute(sa.select(c.stars, sa.func.count()).group_by(c.stars))).tuples().all()
        )
        tags: Counter[str] = Counter()
        if by_stars:
            picked = await db.execute(
                sa.select(c.tags).order_by(c.submitted_at.desc(), c.id.desc()).limit(TAG_SAMPLE)
            )
            tags.update(tag for (row,) in picked.all() for tag in row or [])
    bars = {str(stars): int(by_stars.get(stars, 0)) for stars in range(5, 0, -1)}
    count = sum(bars.values())
    total = sum(int(stars) * n for stars, n in bars.items())
    return {
        "rating_avg": rating_text(total / count) if count else None,
        "count": count,
        "bars": bars,
        "top_tags": [{"tag": tag, "count": n} for tag, n in tags.most_common(TOP_TAGS)],
        "is_new": 0 < count < PUBLIC_MIN_REVIEWS,
    }


def _cursor(review_id: uuid.UUID) -> str:
    return hashlib.sha256(review_id.bytes).hexdigest()[:24]


async def _after(
    db: AsyncSession, about: Party, tenant_id: uuid.UUID, cursor: str
) -> tuple[datetime, uuid.UUID]:
    """The review a cursor names, whatever became of it since."""
    rows = await db.execute(
        sa.select(MarketReview.submitted_at, MarketReview.id)
        .where(reviewed(about) == tenant_id, MarketReview.author_side != str(about))
        .order_by(MarketReview.submitted_at.desc(), MarketReview.id.desc())
        .limit(CURSOR_SCAN)
    )
    for at, review_id in rows.tuples():
        if _cursor(review_id) == cursor:
            return at, review_id
    raise ValidationError(details={"field": "cursor", "reason": "unknown"})


async def _author_kinds(
    db: AsyncSession, about: Party, ids: set[uuid.UUID]
) -> dict[uuid.UUID, str | None]:
    """A shop's category or a creator's first niche: nothing that names either."""
    if not ids:
        return {}
    if about is Party.CREATOR:
        shops = await db.execute(
            sa.select(Tenant.id, Tenant.business_category).where(Tenant.id.in_(ids))
        )
        return {key: str(value) if value else None for key, value in shops.tuples()}
    creators = await db.execute(
        sa.select(CreatorProfile.tenant_id, CreatorProfile.niches).where(
            CreatorProfile.tenant_id.in_(ids)
        )
    )
    return {key: next(iter(niches or []), None) for key, niches in creators.tuples()}


async def page(
    db: AsyncSession,
    now: datetime,
    about: Party,
    tenant_id: uuid.UUID,
    *,
    cursor: str | None = None,
    include_test: bool = False,
) -> tuple[list[dict[str, Any]], str | None]:
    """``(items, next cursor)``."""
    c = counted(now, about=about, tenants=[tenant_id], include_test=include_test).c
    stmt = sa.select(*c).order_by(c.submitted_at.desc(), c.id.desc()).limit(PAGE + 1)
    author = Party.SELLER if about is Party.CREATOR else Party.CREATOR
    with allow_cross_tenant("reviews: what others wrote about one workspace"):
        if cursor:
            at, last = await _after(db, about, tenant_id, cursor)
            stmt = stmt.where(
                sa.or_(c.submitted_at < at, sa.and_(c.submitted_at == at, c.id < last))
            )
        rows = (await db.execute(stmt)).all()
        shown = rows[:PAGE]
        kinds = await _author_kinds(db, about, {reviewed(author, row) for row in shown})
    items = [
        {
            "stars": row.stars,
            "tags": list(row.tags or []),
            "text": row.text if row.moderation_state == ModerationState.VISIBLE else None,
            "text_hidden": row.moderation_state == ModerationState.TEXT_HIDDEN,
            "month": month_of(row.submitted_at),
            "author_kind": {"side": str(author), "category": kinds.get(reviewed(author, row))},
            "work": "HIRE" if row.hire_id else "DEAL",
            "reply": row.reply_text,
        }
        for row in shown
    ]
    return items, _cursor(shown[-1].id) if len(rows) > PAGE else None
