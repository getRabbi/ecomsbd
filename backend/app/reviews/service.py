"""Double-blind reviews (V5 spec §3.12, WP-M6.1).

A contract opens for reviews when it ends, or 14 days after its first
released or settled commission, whichever comes first. The window stays open
14 days. Each side writes one final review (1-5 stars, up to 5 tags from its
side's list, an optional text masked like pre-contract chat). Neither side
reads the other's review until both have written one, or until the window
closes; after that nobody can write one for the contract any more, so a late
review is never written after reading the other side's.

Reads go through the ``PartyOwned`` guard (a third workspace gets 404). A
seller choosing a creator reads that creator's revealed reviews from other
sellers without any author name (:meth:`ReviewService.about_creator`).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.commissions.models import MarketCommission
from app.core.clock import utc_now
from app.core.errors import ConflictError, ErrorCode, NotFoundError, ValidationError
from app.db.tenancy import allow_cross_tenant
from app.market.deal_models import ContractSource, MarketContract, Party
from app.market.masking import mask_contacts
from app.reviews.models import MarketReview
from app.reviews.trust import MAX_TAGS, OPEN_AFTER_RELEASE_DAYS, REVIEW_WINDOW_DAYS, TAGS, TEXT_MAX

__all__ = ["ReviewService", "clean_review", "is_revealed", "review_view", "window_of"]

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
    if contract.source == ContractSource.HIRE:
        return None, None
    candidates = [contract.ended_at] if contract.ended_at is not None else []
    if first_release is not None:
        candidates.append(first_release + timedelta(days=OPEN_AFTER_RELEASE_DAYS))
    if not candidates:
        return None, None
    opens = min(candidates)
    return opens, opens + timedelta(days=REVIEW_WINDOW_DAYS)


def review_view(row: MarketReview, now: datetime) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "contract_id": str(row.contract_id) if row.contract_id else None,
        "hire_id": str(row.hire_id) if row.hire_id else None,
        "author_side": row.author_side,
        "stars": row.stars,
        "tags": list(row.tags or []),
        "text": row.text,
        "text_masked": row.text_masked,
        "submitted_at": row.submitted_at,
        "revealed": is_revealed(row, now),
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
            "mine": review_view(mine, now) if mine else None,
            "theirs_submitted": theirs is not None,
            "theirs": review_view(theirs, now) if theirs and is_revealed(theirs, now) else None,
        }

    async def pending(self, tenant_id: uuid.UUID, side: Party) -> list[dict[str, Any]]:
        """Contracts open for this side's review now, the soonest to close first."""
        now = self.now()
        own = (
            MarketContract.seller_tenant_id
            if side is Party.SELLER
            else MarketContract.creator_tenant_id
        )
        window = timedelta(days=REVIEW_WINDOW_DAYS)
        ended = set(
            (
                await self._db.scalars(
                    sa.select(MarketContract.id).where(
                        own == tenant_id,
                        MarketContract.ended_at.is_not(None),
                        MarketContract.ended_at > now - window,
                        MarketContract.ended_at <= now,
                    )
                )
            ).all()
        )
        commission_own = (
            MarketCommission.seller_tenant_id
            if side is Party.SELLER
            else MarketCommission.creator_tenant_id
        )
        released: set[uuid.UUID] = set()
        lag = timedelta(days=OPEN_AFTER_RELEASE_DAYS)
        for column in (MarketCommission.released_at, MarketCommission.settled_at):
            released |= set(
                (
                    await self._db.scalars(
                        sa.select(MarketCommission.contract_id)
                        .where(
                            commission_own == tenant_id,
                            column.is_not(None),
                            column > now - lag - window,
                            column <= now - lag,
                        )
                        .distinct()
                    )
                ).all()
            )
        ids = sorted(ended | released)
        if not ids:
            return []
        contracts = list(
            (
                await self._db.scalars(sa.select(MarketContract).where(MarketContract.id.in_(ids)))
            ).all()
        )
        firsts = await self.first_releases(ids)
        written = {r.contract_id for r in await self._reviews(ids) if r.author_side == str(side)}
        out: list[tuple[datetime, MarketContract, datetime]] = []
        for contract in contracts:
            if contract.id in written:
                continue
            opens, closes = window_of(contract, firsts.get(contract.id))
            if opens is None or closes is None or not opens <= now < closes:
                continue
            out.append((closes, contract, opens))
        out.sort(key=lambda item: item[0])
        return [
            {
                "contract_id": str(contract.id),
                "listing_id": str(contract.listing_id),
                "seller_tenant_id": str(contract.seller_tenant_id),
                "creator_tenant_id": str(contract.creator_tenant_id),
                "opens_at": opens,
                "closes_at": closes,
            }
            for closes, contract, opens in out[:PENDING_LIMIT]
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
            stmt = stmt.where(
                MarketReview.author_side != str(side),
                sa.or_(MarketReview.revealed_at.is_not(None), MarketReview.reveal_due_at <= now),
            )
        return list(
            (
                await self._db.scalars(
                    stmt.order_by(MarketReview.submitted_at.desc()).limit(LIST_LIMIT)
                )
            ).all()
        )

    async def about_creator(
        self, creator_tenant_id: uuid.UUID, limit: int = 20
    ) -> list[dict[str, Any]]:
        """Revealed reviews sellers wrote about one creator, for any seller
        choosing creators. No seller name, no contract, no deal."""
        now = self.now()
        with allow_cross_tenant("reviews: a creator's reviews from sellers"):
            rows = (
                await self._db.scalars(
                    sa.select(MarketReview)
                    .where(
                        MarketReview.creator_tenant_id == creator_tenant_id,
                        MarketReview.author_side == str(Party.SELLER),
                        sa.or_(
                            MarketReview.revealed_at.is_not(None),
                            MarketReview.reveal_due_at <= now,
                        ),
                    )
                    .order_by(MarketReview.submitted_at.desc())
                    .limit(limit)
                )
            ).all()
        return [
            {
                "stars": row.stars,
                "tags": list(row.tags or []),
                "text": row.text,
                "submitted_at": row.submitted_at,
            }
            for row in rows
        ]
