"""Reviews of a hire (V6 spec §2.10.9), on the V5 review rules and table (§3.12).

The window opens when the hire's money is settled (settle day, UGC hand-over, kill fee
or a dispute's decision), or when the hire is called off after the work started, and stays
open for V5's 14 days. Each side writes one final
review (stars, tags of :data:`~app.reviews.trust.HIRE_TAGS`, a masked text); neither
reads the other's before both wrote one or the window closed. While the hire is disputed
nobody writes; a dispute decided before anyone wrote starts the window again, but never
once a review exists: the other side could already have read it.

Hire reviews count in the V5 rating of both sides (one rating per workspace), and
:func:`hire_record` puts the creator's finished hires, on-time share and reviews on the
public profile: each only from k = 5, without a text, a shop or a job. What counts is
decided in :mod:`app.reviews.counted`.
"""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ErrorCode
from app.disputes.models import MarketDispute
from app.hires.models import Hire, HireDeliverable, HireSettlement, HireState
from app.market.deal_models import Party
from app.reviews.counted import counted
from app.reviews.models import MarketReview
from app.reviews.service import (
    PENDING_LIMIT,
    OpenJob,
    clean_review,
    is_revealed,
    review_event,
    review_view,
    sides,
    written_by,
)
from app.reviews.summary import month_of
from app.reviews.trust import HIRE_TAGS, PUBLIC_MIN_REVIEWS, REVIEW_WINDOW_DAYS

__all__ = [
    "HireReviews",
    "hire_record",
    "jobs_done",
    "open_hires",
    "pending_hires",
    "review_window",
]

RECENT = 10


def review_window(
    state: str,
    settled_at: datetime | None,
    resolved_at: datetime | None,
    *,
    written: bool,
    started_at: datetime | None = None,
    ended_at: datetime | None = None,
) -> tuple[datetime | None, datetime | None]:
    """``(opens_at, closes_at)``; ``(None, None)`` while it cannot be reviewed."""
    if state == HireState.DISPUTED:
        return None, None
    # Called off after the work began: no money is settled, but there is much to say.
    called_off = ended_at if state == HireState.CANCELLED and started_at is not None else None
    if settled_at is None:
        opens = called_off
    elif written:
        # A window in which someone wrote never moves: it may be revealed by now.
        opens = min(settled_at, called_off) if called_off is not None else settled_at
    else:
        opens = max(settled_at, resolved_at) if resolved_at is not None else settled_at
    if opens is None:
        return None, None
    return opens, opens + timedelta(days=REVIEW_WINDOW_DAYS)


def _resolved_at(hire_id: Any) -> Any:
    """When the hire's newest dispute was decided."""
    return (
        sa.select(MarketDispute.resolved_at)
        .where(MarketDispute.hire_id == hire_id)
        .order_by(MarketDispute.created_at.desc())
        .limit(1)
        .scalar_subquery()
    )


async def open_hires(
    db: AsyncSession,
    now: datetime,
    *,
    side: Party | None = None,
    tenant_id: uuid.UUID | None = None,
    after: uuid.UUID | None = None,
    limit: int = 500,
) -> tuple[list[OpenJob], uuid.UUID | None]:
    """Hires whose window is open, in one statement (as ``open_deals`` for V5 deals)."""
    since = now - timedelta(days=REVIEW_WINDOW_DAYS)
    job = (MarketReview.hire_id, Hire.id)
    stmt = (
        sa.select(
            Hire.id,
            Hire.seller_tenant_id,
            Hire.creator_tenant_id,
            Hire.title,
            Hire.state,
            Hire.started_at,
            Hire.ended_at,
            HireSettlement.settled_at,
            HireSettlement.kind,
            _resolved_at(Hire.id).label("resolved_at"),
            written_by(job, Party.SELLER).label("seller_wrote"),
            written_by(job, Party.CREATOR).label("creator_wrote"),
        )
        .outerjoin(HireSettlement, HireSettlement.hire_id == Hire.id)
        .where(
            sa.or_(
                HireSettlement.settled_at > since,
                sa.and_(
                    HireSettlement.settled_at.is_not(None),
                    sa.exists().where(
                        MarketDispute.hire_id == Hire.id, MarketDispute.resolved_at > since
                    ),
                ),
                sa.and_(
                    Hire.state == str(HireState.CANCELLED),
                    Hire.started_at.is_not(None),
                    Hire.ended_at > since,
                ),
            )
        )
        .order_by(Hire.id)
        .limit(limit)
    )
    if tenant_id is not None:
        own = Hire.seller_tenant_id if side is Party.SELLER else Hire.creator_tenant_id
        stmt = stmt.where(own == tenant_id)
    if after is not None:
        stmt = stmt.where(Hire.id > after)
    out = []
    rows = (await db.execute(stmt)).all()
    for row in rows:
        wrote = sides(row.seller_wrote, row.creator_wrote)
        opens, closes = review_window(
            row.state,
            row.settled_at,
            row.resolved_at,
            written=bool(wrote),
            started_at=row.started_at,
            ended_at=row.ended_at,
        )
        if opens is None or closes is None or not opens <= now < closes:
            continue
        out.append(
            OpenJob(
                kind="HIRE",
                id=row.id,
                seller_tenant_id=row.seller_tenant_id,
                creator_tenant_id=row.creator_tenant_id,
                opens_at=opens,
                closes_at=closes,
                written=wrote,
                title=row.title,
                announced=row.kind == "SETTLED",
            )
        )
    return out, rows[-1].id if len(rows) == limit else None


async def pending_hires(
    db: AsyncSession, now: datetime, tenant_id: uuid.UUID, side: Party
) -> list[dict[str, Any]]:
    """Hires open for this side's review now, the soonest to close first."""
    found, _ = await open_hires(db, now, side=side, tenant_id=tenant_id)
    jobs = [job for job in found if str(side) not in job.written]
    jobs.sort(key=lambda job: job.closes_at)
    return [
        {
            "hire_id": str(job.id),
            "title": job.title,
            "opens_at": job.opens_at,
            "closes_at": job.closes_at,
            "tags": list(HIRE_TAGS[str(side)]),
        }
        for job in jobs[:PENDING_LIMIT]
    ]


class HireReviews:
    def __init__(
        self, db: AsyncSession, settings: Settings, *, now: datetime | None = None
    ) -> None:
        self.db = db
        self.settings = settings
        self._now = now

    def now(self) -> datetime:
        return self._now or utc_now()

    async def _rows(self, hire_id: uuid.UUID) -> list[MarketReview]:
        rows = await self.db.scalars(sa.select(MarketReview).where(MarketReview.hire_id == hire_id))
        return [*rows.all()]

    async def _window(
        self, hire: Hire, rows: list[MarketReview]
    ) -> tuple[datetime | None, datetime | None]:
        settled_at = await self.db.scalar(
            sa.select(HireSettlement.settled_at).where(HireSettlement.hire_id == hire.id)
        )
        return review_window(
            hire.state,
            settled_at,
            await self.db.scalar(sa.select(_resolved_at(hire.id))),
            written=bool(rows),
            started_at=hire.started_at,
            ended_at=hire.ended_at,
        )

    async def view(self, hire: Hire, side: Party) -> dict[str, Any]:
        """The window, my review, and theirs once revealed (before: only that it exists)."""
        now = self.now()
        rows = await self._rows(hire.id)
        opens, closes = await self._window(hire, rows)
        if opens is None or opens > now:
            state = "NOT_YET"
        else:
            state = "CLOSED" if closes is not None and closes <= now else "OPEN"
        mine = next((r for r in rows if r.author_side == side), None)
        theirs = next((r for r in rows if r.author_side != side), None)
        return {
            "state": state,
            "opens_at": opens,
            "closes_at": closes,
            "can_write": state == "OPEN" and mine is None,
            "tags": list(HIRE_TAGS[str(side)]),
            "mine": review_view(mine, now, side) if mine else None,
            "theirs_submitted": theirs is not None,
            "theirs": (
                review_view(theirs, now, side) if theirs and is_revealed(theirs, now) else None
            ),
        }

    async def submit(
        self,
        hire: Hire,
        side: Party,
        *,
        stars: int,
        tags: list[str],
        text: str | None,
        user_id: uuid.UUID | None,
    ) -> MarketReview:
        """``hire`` is locked by the caller, so two submissions take turns and the
        second one always sees the first."""
        stars, picked, clean, masked = clean_review(HIRE_TAGS[str(side)], stars, tags, text)
        now = self.now()
        rows = await self._rows(hire.id)
        opens, closes = await self._window(hire, rows)
        if opens is None or closes is None or opens > now:
            raise ConflictError(
                code=ErrorCode.MARKET_REVIEW_NOT_YET,
                details={"opens_at": opens.isoformat() if opens else None},
            )
        if any(r.author_side == side for r in rows):
            raise ConflictError(code=ErrorCode.MARKET_REVIEW_EXISTS)
        if closes <= now:
            raise ConflictError(code=ErrorCode.MARKET_REVIEW_CLOSED)
        row = MarketReview(
            seller_tenant_id=hire.seller_tenant_id,
            creator_tenant_id=hire.creator_tenant_id,
            hire_id=hire.id,
            author_side=str(side),
            author_user_id=user_id,
            stars=stars,
            tags=picked,
            text=clean,
            text_masked=masked,
            submitted_at=now,
            reveal_due_at=closes,
        )
        for theirs in rows:  # both written: both shown now
            row.revealed_at = now
            theirs.revealed_at = theirs.revealed_at or now
        self.db.add(row)
        await self.db.flush()
        await review_event(self.db, row, "WRITTEN")
        from app.hires.service import HireService

        await HireService(self.db, self.settings)._note(hire, "REVIEWED", side)
        return row


# ---------------------------------------------------------- the public record ---


def _share_bps(part: int, whole: int) -> int:
    return part * 10_000 // whole


async def jobs_done(db: AsyncSession, creator_tenant_id: uuid.UUID) -> tuple[int, int]:
    """``(handed in, of them late)`` over all of the creator's hires."""
    d = HireDeliverable
    handed = sa.or_(d.published_at.is_not(None), d.files_delivered_at.is_not(None))
    done, late = (
        await db.execute(
            sa.select(
                sa.func.count().filter(handed),
                sa.func.count().filter(handed, d.published_late.is_(True)),
            ).where(d.creator_tenant_id == creator_tenant_id)
        )
    ).one()
    return int(done or 0), int(late or 0)


async def hire_record(
    db: AsyncSession, creator_tenant_id: uuid.UUID, now: datetime | None = None
) -> dict[str, Any] | None:
    """The creator's hires as the public profile shows them, or ``None`` under k = 5."""
    from app.market.projections import band
    from app.reviews.nightly import hire_ratings

    now = now or utc_now()
    done, late = await jobs_done(db, creator_tenant_id)
    out: dict[str, Any] = {}
    if finished := band(done):
        out["finished_band"] = finished
        out["on_time_bps"] = _share_bps(done - late, done)
    rating = (await hire_ratings(db, now, [creator_tenant_id])).get(creator_tenant_id)
    if rating is not None and rating["reviews"] >= PUBLIC_MIN_REVIEWS:
        c = counted(now, about=Party.CREATOR, tenants=[creator_tenant_id]).c
        rows = (
            await db.execute(
                sa.select(c.stars, c.tags, c.submitted_at)
                .where(c.hire_id.is_not(None))
                .order_by(c.submitted_at.desc(), c.id.desc())
                .limit(200)
            )
        ).all()
        tags: Counter[str] = Counter(tag for _s, picked, _at in rows for tag in picked or [])
        out |= {
            "rating": rating["rating"],
            "rating_avg": rating["rating_avg"],
            "reviews": rating["reviews"],
            # Only what at least two reviews say.
            "tags": [tag for tag, count in tags.most_common(6) if count >= 2],
            "recent": [
                {"stars": stars, "tags": list(picked or []), "month": month_of(at)}
                for stars, picked, at in rows[:RECENT]
            ],
        }
    return out or None
