"""Reviews of a hire (V6 spec §2.10.9), on the V5 review rules and table (§3.12).

The window opens when the hire's money is settled (settle day, UGC hand-over, kill fee
or a dispute's decision) and stays open for V5's 14 days. Each side writes one final
review (stars, tags of :data:`~app.reviews.trust.HIRE_TAGS`, a masked text); neither
reads the other's before both wrote one or the window closed. While the hire is disputed
nobody writes; a dispute decided before anyone wrote starts the window again, but never
once a review exists: the other side could already have read it.

Hire reviews count in the V5 rating of both sides (one rating per workspace), and
:func:`hire_record` puts the creator's finished hires, on-time share and reviews on the
public profile: each only from k = 5, without a text, a shop or a job.
"""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import DHAKA, utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ErrorCode
from app.hires.models import Hire, HireDeliverable, HireSettlement, HireState
from app.market.deal_models import Party
from app.reviews.models import MarketReview
from app.reviews.service import clean_review, is_revealed, review_view
from app.reviews.trust import HIRE_TAGS, PUBLIC_MIN_REVIEWS, REVIEW_WINDOW_DAYS

__all__ = ["HireReviews", "hire_record", "review_window"]

RECENT = 10


def review_window(
    state: str, settled_at: datetime | None, resolved_at: datetime | None, *, written: bool
) -> tuple[datetime | None, datetime | None]:
    """``(opens_at, closes_at)``; ``(None, None)`` while it cannot be reviewed."""
    if settled_at is None or state == HireState.DISPUTED:
        return None, None
    opens = settled_at
    if resolved_at is not None and resolved_at > settled_at and not written:
        opens = resolved_at
    return opens, opens + timedelta(days=REVIEW_WINDOW_DAYS)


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
        from app.hires.disputes import HireDisputes

        settled_at = await self.db.scalar(
            sa.select(HireSettlement.settled_at).where(HireSettlement.hire_id == hire.id)
        )
        dispute = await HireDisputes(self.db, self.settings).for_hire(hire.id)
        resolved = dispute.resolved_at if dispute is not None else None
        return review_window(hire.state, settled_at, resolved, written=bool(rows))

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
            "mine": review_view(mine, now) if mine else None,
            "theirs_submitted": theirs is not None,
            "theirs": review_view(theirs, now) if theirs and is_revealed(theirs, now) else None,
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
        from app.hires.service import HireService

        await HireService(self.db, self.settings)._note(hire, "REVIEWED", side)
        return row


# ---------------------------------------------------------- the public record ---


def _share_bps(part: int, whole: int) -> int:
    return part * 10_000 // whole


async def hire_record(
    db: AsyncSession, creator_tenant_id: uuid.UUID, now: datetime | None = None
) -> dict[str, Any] | None:
    """The creator's hires as the public profile shows them, or ``None`` under k = 5."""
    from app.market.projections import band
    from app.reviews.nightly import hire_ratings

    now = now or utc_now()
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
    out: dict[str, Any] = {}
    if finished := band(int(done or 0)):
        out["finished_band"] = finished
        out["on_time_bps"] = _share_bps(int(done) - int(late or 0), int(done))
    rating = (await hire_ratings(db, now, [creator_tenant_id])).get(creator_tenant_id)
    if rating is not None and rating["reviews"] >= PUBLIC_MIN_REVIEWS:
        rows = (
            await db.execute(
                sa.select(MarketReview.stars, MarketReview.tags, MarketReview.submitted_at)
                .where(
                    MarketReview.creator_tenant_id == creator_tenant_id,
                    MarketReview.hire_id.is_not(None),
                    MarketReview.author_side == str(Party.SELLER),
                    sa.or_(
                        MarketReview.revealed_at.is_not(None), MarketReview.reveal_due_at <= now
                    ),
                )
                .order_by(MarketReview.submitted_at.desc())
                .limit(200)
            )
        ).all()
        tags: Counter[str] = Counter(tag for _s, picked, _at in rows for tag in picked or [])
        out |= {
            "rating": rating["rating"],
            "reviews": rating["reviews"],
            # Only what at least two reviews say.
            "tags": [tag for tag, count in tags.most_common(6) if count >= 2],
            "recent": [
                {
                    "stars": stars,
                    "tags": list(picked or []),
                    "month": at.astimezone(DHAKA).strftime("%Y-%m"),
                }
                for stars, picked, at in rows[:RECENT]
            ],
        }
    return out or None
