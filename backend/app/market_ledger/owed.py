"""What a shop owes its creators now, in one read (seller final, D16): the weekly
commission payments and the parts of paid jobs it has not marked as sent.

Home, Payments and the number on the menu say the same thing because they all ask here."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import ensure_utc
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hires.models import HireMilestone, MilestoneKind, MilestoneState
from app.market.analytics import dhaka_day_number
from app.market_ledger.models import MarketStatement, StatementState

__all__ = ["Owed", "days_late", "owed", "split", "unpaid_jobs", "unpaid_weeks"]

#: Far more than one shop pays at a time; keeps the read bounded.
_LIMIT = 500


@dataclass(frozen=True, slots=True)
class Owed:
    #: ``WEEK`` (a statement) or ``JOB`` (a part of a paid job).
    kind: str
    id: uuid.UUID
    #: The job a ``JOB`` belongs to.
    hire_id: uuid.UUID | None
    creator_tenant_id: uuid.UUID
    amount_paisa: int
    due_at: datetime
    name: str
    handle: str | None


def unpaid_weeks(seller: uuid.UUID) -> list[sa.ColumnElement[bool]]:
    return [
        MarketStatement.seller_tenant_id == seller,
        MarketStatement.state.in_([str(StatementState.OPEN), str(StatementState.OVERDUE)]),
    ]


def unpaid_jobs(seller: uuid.UUID) -> list[sa.ColumnElement[bool]]:
    return [
        HireMilestone.seller_tenant_id == seller,
        HireMilestone.state == str(MilestoneState.DUE),
        # A return is money the creator sends back.
        HireMilestone.kind != str(MilestoneKind.RETURN),
    ]


async def owed(db: AsyncSession, seller: uuid.UUID) -> list[Owed]:
    """The oldest due date first."""
    week, job = MarketStatement, HireMilestone
    rows = sa.union_all(
        sa.select(
            sa.literal("WEEK").label("kind"),
            week.id.label("id"),
            sa.cast(sa.null(), job.hire_id.type).label("hire_id"),
            week.creator_tenant_id.label("creator"),
            week.amount_paisa.label("amount"),
            week.due_at.label("due_at"),
        ).where(*unpaid_weeks(seller)),
        sa.select(
            sa.literal("JOB"),
            job.id,
            job.hire_id,
            job.creator_tenant_id,
            job.amount_paisa,
            job.due_at,
        ).where(*unpaid_jobs(seller)),
    ).subquery("owed")
    stmt = (
        sa.select(rows, CreatorProfile.display_name, CreatorProfile.handle)
        .outerjoin(CreatorProfile, CreatorProfile.tenant_id == rows.c.creator)
        .order_by(rows.c.due_at, rows.c.id)
        .limit(_LIMIT)
    )
    with allow_cross_tenant("what a shop owes: its own payments and the creators' names"):
        found = (await db.execute(stmt)).all()
    return [
        Owed(
            kind=r.kind,
            id=r.id,
            hire_id=r.hire_id,
            creator_tenant_id=r.creator,
            amount_paisa=int(r.amount),
            due_at=ensure_utc(r.due_at),
            name=r.display_name or r.handle or "",
            handle=r.handle,
        )
        for r in found
    ]


def days_late(due_at: datetime, now: datetime) -> int:
    """Whole Dhaka days since the due date, at least one once it has passed; 0 before it."""
    if due_at >= now:
        return 0
    return max(1, dhaka_day_number(now) - dhaka_day_number(due_at))


def _group(rows: Sequence[Owed], now: datetime) -> dict[str, Any]:
    who = {r.creator_tenant_id for r in rows}
    first = rows[0] if rows else None
    return {
        "count": len(rows),
        "creators": len(who),
        "amount_paisa": sum(r.amount_paisa for r in rows),
        "due_at": first.due_at if first else None,
        "days_late": days_late(first.due_at, now) if first else 0,
        # The one to name: the only creator, or the one who waits longest.
        "name": first.name if first else None,
        "handle": first.handle if first else None,
    }


def split(rows: Sequence[Owed], now: datetime) -> dict[str, dict[str, Any]]:
    """``late`` (past its due date) and ``due``, each with its count, sum and first one."""
    return {
        "late": _group([r for r in rows if r.due_at < now], now),
        "due": _group([r for r in rows if r.due_at >= now], now),
    }
