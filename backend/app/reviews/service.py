"""Double-blind reviews (V5 spec §3.12, WP-M6.1).

A contract opens for reviews when it ends, or 14 days after its first
released or settled commission, whichever comes first. The window stays open
14 days. Each side writes one final review (1-5 stars, up to 5 tags from its
side's list, an optional text masked like pre-contract chat). Neither side
reads the other's review until both have written one, or until the window
closes; after that nobody can write one for the contract any more, so a late
review is never written after reading the other side's.

Reads go through the ``PartyOwned`` guard (a third workspace gets 404). What
other people read about a workspace is in :mod:`app.reviews.summary`; which reviews
count, in :mod:`app.reviews.counted`. The two sides' own lists here show every
revealed review, a removed one marked as removed.

The reviewed side may answer a review once and report it once
(:meth:`ReviewService.reply`, :meth:`ReviewService.report`).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import MarketCommission
from app.core.clock import utc_now
from app.core.errors import (
    ConflictError,
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.db.tenancy import allow_cross_tenant
from app.market.deal_models import ContractSource, MarketContract, Party
from app.market.masking import mask_contacts
from app.reviews.counted import counted, revealed
from app.reviews.models import MarketReview, ModerationState, ReportReason
from app.reviews.trust import (
    MAX_TAGS,
    OPEN_AFTER_RELEASE_DAYS,
    REPLY_DAYS,
    REPLY_MAX,
    REVIEW_WINDOW_DAYS,
    TAGS,
    TEXT_MAX,
)

__all__ = [
    "Job",
    "OpenJob",
    "ReviewService",
    "clean_review",
    "is_revealed",
    "open_deals",
    "review_event",
    "review_view",
    "window_of",
]

PENDING_LIMIT = 50
LIST_LIMIT = 50


def is_revealed(row: MarketReview, now: datetime) -> bool:
    return row.revealed_at is not None or row.reveal_due_at <= now


def window_of(
    contract: MarketContract, first_release: datetime | None
) -> tuple[datetime | None, datetime | None]:
    """``(opens_at, closes_at)``; ``(None, None)`` while it is not reviewable yet.
    The contract a V6 hire opened for its CPA part never is: the hire itself is
    reviewed (``app.hires.reviews``), so one job gets one review per side."""
    return window_at(contract.source, contract.ended_at, first_release)


def window_at(
    source: str, ended_at: datetime | None, first_release: datetime | None
) -> tuple[datetime | None, datetime | None]:
    if source == ContractSource.HIRE:
        return None, None
    candidates = [ended_at] if ended_at is not None else []
    if first_release is not None:
        candidates.append(first_release + timedelta(days=OPEN_AFTER_RELEASE_DAYS))
    if not candidates:
        return None, None
    opens = min(candidates)
    return opens, opens + timedelta(days=REVIEW_WINDOW_DAYS)


def _reply_open(row: MarketReview, now: datetime) -> bool:
    shown_at = row.revealed_at or row.reveal_due_at
    return (
        row.reply_at is None
        and row.moderation_state != ModerationState.REMOVED
        and shown_at <= now < shown_at + timedelta(days=REPLY_DAYS)
    )


async def review_event(db: AsyncSession, row: MarketReview, event: str) -> None:
    """``WRITTEN`` or ``REPLIED``: who is told what is in :mod:`app.reviews.notify`."""
    from app.common.outbox import OutboxTopic, enqueue

    await enqueue(
        db,
        OutboxTopic.MARKET_REVIEW_CHANGED,
        {"event": event, "review_id": str(row.id)},
        tenant_id=row.seller_tenant_id,
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class Job:
    """A deal (its contract) or a hire: what a review is about."""

    kind: str  # DEAL | HIRE
    id: uuid.UUID
    seller_tenant_id: uuid.UUID
    creator_tenant_id: uuid.UUID
    listing_id: uuid.UUID | None = None
    title: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenJob(Job):
    """One whose review window is open now."""

    opens_at: datetime
    closes_at: datetime
    #: The sides that wrote already.
    written: frozenset[str]
    #: Both sides already had a notice that ended with "rate them" (a settled hire).
    announced: bool = False


def written_by(job: Any, side: Party) -> Any:
    """Whether ``side`` wrote its review of the row in ``job`` (a review column = its id)."""
    column, ident = job
    return sa.exists().where(column == ident, MarketReview.author_side == str(side))


def sides(seller: Any, creator: Any) -> frozenset[str]:
    return frozenset(
        str(side) for side, wrote in ((Party.SELLER, seller), (Party.CREATOR, creator)) if wrote
    )


async def open_deals(
    db: AsyncSession,
    now: datetime,
    *,
    side: Party | None = None,
    tenant_id: uuid.UUID | None = None,
    after: uuid.UUID | None = None,
    limit: int = 500,
) -> tuple[list[OpenJob], uuid.UUID | None]:
    """V5 deals whose window is open, in one statement: one workspace's (``side`` and
    ``tenant_id``), or everybody's from ``after`` on, by id (the daily job). With them,
    where the next chunk starts; ``None`` at the end."""
    c, m = MarketContract, MarketCommission
    window, lag = timedelta(days=REVIEW_WINDOW_DAYS), timedelta(days=OPEN_AFTER_RELEASE_DAYS)

    def first(column: Any) -> Any:
        return sa.select(sa.func.min(column)).where(m.contract_id == c.id).scalar_subquery()

    def released(column: Any) -> Any:
        return sa.exists().where(
            m.contract_id == c.id, column > now - lag - window, column <= now - lag
        )

    job = (MarketReview.contract_id, c.id)
    stmt = (
        sa.select(
            c.id,
            c.seller_tenant_id,
            c.creator_tenant_id,
            c.listing_id,
            c.ended_at,
            c.source,
            first(m.released_at),
            first(m.settled_at),
            written_by(job, Party.SELLER),
            written_by(job, Party.CREATOR),
        )
        .where(
            c.source != str(ContractSource.HIRE),
            sa.or_(
                sa.and_(c.ended_at > now - window, c.ended_at <= now),
                released(m.released_at),
                released(m.settled_at),
            ),
        )
        .order_by(c.id)
        .limit(limit)
    )
    if tenant_id is not None:
        stmt = stmt.where(
            (c.seller_tenant_id if side is Party.SELLER else c.creator_tenant_id) == tenant_id
        )
    if after is not None:
        stmt = stmt.where(c.id > after)
    out = []
    rows = (await db.execute(stmt)).all()
    for row in rows:
        firsts = [at for at in (row[6], row[7]) if at is not None]
        opens, closes = window_at(row.source, row.ended_at, min(firsts) if firsts else None)
        if opens is None or closes is None or not opens <= now < closes:
            continue
        out.append(
            OpenJob(
                kind="DEAL",
                id=row.id,
                seller_tenant_id=row.seller_tenant_id,
                creator_tenant_id=row.creator_tenant_id,
                opens_at=opens,
                closes_at=closes,
                written=sides(row[8], row[9]),
                listing_id=row.listing_id,
            )
        )
    return out, rows[-1].id if len(rows) == limit else None


def review_view(row: MarketReview, now: datetime, viewer: Party | None = None) -> dict[str, Any]:
    """One review for one of its two sides. ``viewer`` adds what that side may still do
    about it; only the reviewed side learns that it was reported."""
    state = row.moderation_state or str(ModerationState.VISIBLE)
    shown = is_revealed(row, now)
    received = viewer is not None and shown and row.author_side != viewer
    return {
        "id": str(row.id),
        "contract_id": str(row.contract_id) if row.contract_id else None,
        "hire_id": str(row.hire_id) if row.hire_id else None,
        "author_side": row.author_side,
        "stars": row.stars,
        "tags": list(row.tags or []),
        "text": row.text if state == ModerationState.VISIBLE else None,
        "text_masked": row.text_masked,
        "submitted_at": row.submitted_at,
        "revealed": shown,
        "moderation": state,
        "reply": (
            {"text": row.reply_text, "text_masked": bool(row.reply_masked), "at": row.reply_at}
            if row.reply_at is not None and row.reply_text
            else None
        ),
        "can_reply": received and _reply_open(row, now),
        "can_report": (received and row.reported_at is None and state != ModerationState.REMOVED),
        "reported": received and row.reported_at is not None,
    }


def _invalid(field: str, reason: str, en: str, bn: str) -> ValidationError:
    return ValidationError(en, details={"field": field, "reason": reason}, message_bn=bn)


def clean_review(
    allowed: tuple[str, ...], stars: int, tags: list[str], text: str | None
) -> tuple[int, list[str], str | None, bool]:
    """``(stars, tags, masked text, was anything masked)``, or a validation error."""
    if not isinstance(stars, int) or not 1 <= stars <= 5:
        raise _invalid("stars", "range", "Choose 1 to 5 stars", "১ থেকে ৫ তারা বেছে নিন")
    picked: list[str] = []
    for tag in tags:
        code = str(tag).strip().upper()
        if code not in allowed:
            raise _invalid("tags", "unknown", "Pick tags from the list", "তালিকা থেকে ট্যাগ বেছে নিন")
        if code not in picked:
            picked.append(code)
    if len(picked) > MAX_TAGS:
        raise _invalid("tags", "too_many", "Pick at most 5 tags", "সর্বোচ্চ ৫টি ট্যাগ বেছে নিন")
    clean = " ".join((text or "").split()) or None
    masked = False
    if clean is not None:
        if len(clean) > TEXT_MAX:
            raise _invalid("text", "length", "Keep it under 500 characters", "৫০০ অক্ষরের মধ্যে লিখুন")
        result = mask_contacts(clean)
        clean, masked = result.text, result.masked
    return stars, picked, clean, masked


class ReviewService:
    def __init__(self, db: AsyncSession, *, now: datetime | None = None) -> None:
        self._db = db
        self._now = now

    def now(self) -> datetime:
        return self._now or utc_now()

    @staticmethod
    def side_of(contract: MarketContract, tenant_id: uuid.UUID) -> Party:
        if tenant_id == contract.seller_tenant_id:
            return Party.SELLER
        if tenant_id == contract.creator_tenant_id:
            return Party.CREATOR
        raise NotFoundError("Contract not found")

    async def first_releases(self, contract_ids: list[uuid.UUID]) -> dict[uuid.UUID, datetime]:
        """The first released (ESCROW) or settled (DIRECT) commission per contract."""
        if not contract_ids:
            return {}
        out: dict[uuid.UUID, datetime] = {}
        for column in (MarketCommission.released_at, MarketCommission.settled_at):
            rows = (
                await self._db.execute(
                    sa.select(MarketCommission.contract_id, sa.func.min(column))
                    .where(MarketCommission.contract_id.in_(contract_ids), column.is_not(None))
                    .group_by(MarketCommission.contract_id)
                )
            ).all()
            for contract_id, at in rows:
                if at is not None and (contract_id not in out or at < out[contract_id]):
                    out[contract_id] = at
        return out

    async def _reviews(self, contract_ids: list[uuid.UUID]) -> list[MarketReview]:
        if not contract_ids:
            return []
        return list(
            (
                await self._db.scalars(
                    sa.select(MarketReview).where(MarketReview.contract_id.in_(contract_ids))
                )
            ).all()
        )

    # ------------------------------------------------------------- writing ---

    async def submit(
        self,
        tenant_id: uuid.UUID,
        contract_id: uuid.UUID,
        *,
        stars: int,
        tags: list[str],
        text: str | None,
        user_id: uuid.UUID | None,
    ) -> MarketReview:
        # The row lock makes the two sides' submissions take turns, so the
        # second one always sees the first and reveals both.
        contract = await self._db.scalar(
            sa.select(MarketContract).where(MarketContract.id == contract_id).with_for_update()
        )
        if contract is None:
            raise NotFoundError("Contract not found")
        side = self.side_of(contract, tenant_id)
        stars, picked, clean, masked = clean_review(TAGS[str(side)], stars, tags, text)
        now = self.now()
        first = (await self.first_releases([contract.id])).get(contract.id)
        opens, closes = window_of(contract, first)
        if opens is None or closes is None or opens > now:
            raise ConflictError(
                code=ErrorCode.MARKET_REVIEW_NOT_YET,
                details={"opens_at": opens.isoformat() if opens else None},
            )
        existing = await self._reviews([contract.id])
        if any(row.author_side == side for row in existing):
            raise ConflictError(code=ErrorCode.MARKET_REVIEW_EXISTS)
        if closes <= now:
            raise ConflictError(code=ErrorCode.MARKET_REVIEW_CLOSED)
        theirs = next((row for row in existing if row.author_side != side), None)
        row = MarketReview(
            seller_tenant_id=contract.seller_tenant_id,
            creator_tenant_id=contract.creator_tenant_id,
            contract_id=contract.id,
            author_side=str(side),
            author_user_id=user_id,
            stars=stars,
            tags=picked,
            text=clean,
            text_masked=masked,
            submitted_at=now,
            reveal_due_at=closes,
        )
        if theirs is not None:
            # Both written: both shown now.
            row.revealed_at = now
            if theirs.revealed_at is None:
                theirs.revealed_at = now
        self._db.add(row)
        await self._db.flush()
        await review_event(self._db, row, "WRITTEN")
        from app.discovery.events import emit_server

        await emit_server(
            "review_submitted",
            listing_id=contract.listing_id,
            creator_tenant_id=contract.creator_tenant_id,
        )
        return row

    # ------------------------------------------------------------- reading ---

    async def contract_view(self, tenant_id: uuid.UUID, contract: MarketContract) -> dict[str, Any]:
        """Where one contract stands for this side: the window, my review, and
        theirs once revealed (only whether it exists before that)."""
        side = self.side_of(contract, tenant_id)
        now = self.now()
        first = (await self.first_releases([contract.id])).get(contract.id)
        opens, closes = window_of(contract, first)
        rows = await self._reviews([contract.id])
        mine = next((r for r in rows if r.author_side == side), None)
        theirs = next((r for r in rows if r.author_side != side), None)
        if opens is None or opens > now:
            state = "NOT_YET"
        elif closes is not None and closes <= now:
            state = "CLOSED"
        else:
            state = "OPEN"
        return {
            "contract_id": str(contract.id),
            "side": str(side),
            "state": state,
            "opens_at": opens,
            "closes_at": closes,
            "can_write": state == "OPEN" and mine is None,
            "tags": list(TAGS[str(side)]),
            "mine": review_view(mine, now, side) if mine else None,
            "theirs_submitted": theirs is not None,
            "theirs": (
                review_view(theirs, now, side) if theirs and is_revealed(theirs, now) else None
            ),
        }

    async def pending(self, tenant_id: uuid.UUID, side: Party) -> list[dict[str, Any]]:
        """Contracts open for this side's review now, the soonest to close first."""
        found, _ = await open_deals(self._db, self.now(), side=side, tenant_id=tenant_id)
        jobs = [job for job in found if str(side) not in job.written]
        jobs.sort(key=lambda job: job.closes_at)
        return [
            {
                "contract_id": str(job.id),
                "listing_id": str(job.listing_id),
                "seller_tenant_id": str(job.seller_tenant_id),
                "creator_tenant_id": str(job.creator_tenant_id),
                "opens_at": job.opens_at,
                "closes_at": job.closes_at,
            }
            for job in jobs[:PENDING_LIMIT]
        ]

    async def listed(self, tenant_id: uuid.UUID, side: Party, scope: str) -> list[MarketReview]:
        """``given``: this side's reviews. ``received``: the other side's
        reviews of this workspace, revealed ones only."""
        now = self.now()
        own = (
            MarketReview.seller_tenant_id
            if side is Party.SELLER
            else MarketReview.creator_tenant_id
        )
        stmt = sa.select(MarketReview).where(own == tenant_id)
        if scope == "given":
            stmt = stmt.where(MarketReview.author_side == str(side))
        else:
            stmt = stmt.where(MarketReview.author_side != str(side), revealed(now))
        return list(
            (
                await self._db.scalars(
                    stmt.order_by(MarketReview.submitted_at.desc()).limit(LIST_LIMIT)
                )
            ).all()
        )

    async def about_creator(
        self, creator_tenant_id: uuid.UUID, limit: int = 20, *, include_test: bool = False
    ) -> list[dict[str, Any]]:
        """The reviews sellers wrote about one creator that count, for any seller
        choosing creators. No seller name, no contract, no deal."""
        c = counted(
            self.now(),
            about=Party.CREATOR,
            tenants=[creator_tenant_id],
            include_test=include_test,
        ).c
        with allow_cross_tenant("reviews: a creator's reviews from sellers"):
            rows = (
                await self._db.execute(
                    sa.select(c.stars, c.tags, c.text, c.moderation_state, c.submitted_at)
                    .order_by(c.submitted_at.desc(), c.id.desc())
                    .limit(limit)
                )
            ).all()
        return [
            {
                "stars": row.stars,
                "tags": list(row.tags or []),
                "text": row.text if row.moderation_state == ModerationState.VISIBLE else None,
                "submitted_at": row.submitted_at,
            }
            for row in rows
        ]

    # ------------------------------------------------- the reviewed side's answer ---

    async def _received(self, tenant_id: uuid.UUID, review_id: uuid.UUID) -> MarketReview:
        """A shown review of this workspace, locked. A stranger, and the reviewed side
        before it may read the review, find nothing."""
        row = await self._db.scalar(
            sa.select(MarketReview).where(MarketReview.id == review_id).with_for_update()
        )
        if row is None or tenant_id not in (row.seller_tenant_id, row.creator_tenant_id):
            raise NotFoundError("Review not found")
        mine = Party.SELLER if tenant_id == row.seller_tenant_id else Party.CREATOR
        if row.author_side == mine:
            raise ForbiddenError(code=ErrorCode.MARKET_REVIEW_NOT_ABOUT_YOU)
        if not is_revealed(row, self.now()):
            raise NotFoundError("Review not found")
        return row

    async def reply(
        self, tenant_id: uuid.UUID, review_id: uuid.UUID, *, text: str, user_id: uuid.UUID | None
    ) -> MarketReview:
        """The reviewed side's one answer: final, contact details masked."""
        row = await self._received(tenant_id, review_id)
        clean = " ".join(text.split())
        if not clean:
            raise _invalid("text", "required", "Write a reply", "উত্তর লিখুন")
        if len(clean) > REPLY_MAX:
            raise _invalid("text", "length", "Keep it under 300 characters", "৩০০ অক্ষরের মধ্যে লিখুন")
        if row.reply_at is not None:
            raise ConflictError(code=ErrorCode.MARKET_REVIEW_REPLY_EXISTS)
        now = self.now()
        if not _reply_open(row, now):
            raise ConflictError(code=ErrorCode.MARKET_REVIEW_REPLY_CLOSED)
        result = mask_contacts(clean)
        row.reply_text = result.text[:REPLY_MAX]
        row.reply_masked = result.masked
        row.reply_at = now
        row.reply_user_id = user_id
        await self._db.flush()
        await review_event(self._db, row, "REPLIED")
        return row

    async def report(
        self, tenant_id: uuid.UUID, review_id: uuid.UUID, *, reason: str, note: str | None
    ) -> MarketReview:
        """The reviewed side's one report; staff decide (:mod:`app.reviews.moderation`)."""
        row = await self._received(tenant_id, review_id)
        if reason not in set(ReportReason):
            raise _invalid("reason", "unknown", "Pick a reason", "একটি কারণ বেছে নিন")
        clean = " ".join((note or "").split()) or None
        if clean is not None and len(clean) > REPLY_MAX:
            raise _invalid("note", "length", "Keep it under 300 characters", "৩০০ অক্ষরের মধ্যে লিখুন")
        if row.reported_at is not None:
            raise ConflictError(code=ErrorCode.MARKET_REVIEW_REPORTED)
        row.report_reason = reason
        row.report_note = clean
        row.reported_at = self.now()
        # Staff may have looked at it before anyone reported it: it waits for them again.
        row.moderated_at = None
        await self._db.flush()
        return row
