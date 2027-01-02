"""A shop's payments to its creators as one list (seller final, S6): the weekly commission
payments and the parts of paid jobs, each with who gets it, where to (masked) and where it
stands. Both kinds go through the same four states, so a screen shows them the same way."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.pagination import Cursor
from app.core.clock import ensure_utc
from app.core.config import Settings
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.disputes.models import OPEN_DISPUTE_STATES, DisputeState, MarketDispute
from app.hires.models import Hire, HireMilestone, MilestoneKind, MilestoneState
from app.market.images import image_urls
from app.market_ledger.models import MarketStatement, StatementState
from app.market_ledger.owed import Owed, days_late
from app.market_ledger.statements import confirms_at, has_proof, reports_open_since

__all__ = [
    "DUE",
    "GOT",
    "REFUSED",
    "SENT",
    "as_owed",
    "one_payment",
    "open_payments",
    "sent_payments",
    "views",
]

#: To pay; sent and being checked; it arrived; the creator says it did not.
DUE, SENT, GOT, REFUSED = "DUE", "SENT", "GOT", "REFUSED"
_WEEK = {
    str(StatementState.OPEN): DUE,
    str(StatementState.OVERDUE): DUE,
    str(StatementState.PAID_MARKED): SENT,
    str(StatementState.SETTLED): GOT,
    str(StatementState.DISPUTED): REFUSED,
}
_JOB = {
    str(MilestoneState.DUE): DUE,
    str(MilestoneState.MARKED): SENT,
    str(MilestoneState.CONFIRMED): GOT,
}
#: Far more than one shop pays at a time; keeps the read bounded.
_LIMIT = 500


def _all(seller: uuid.UUID, states: Collection[str]) -> Any:
    """Both kinds in these states, as one table."""
    week, job = MarketStatement, HireMilestone
    return sa.union_all(
        sa.select(
            sa.literal("WEEK").label("kind"),
            week.id.label("id"),
            sa.cast(sa.null(), job.hire_id.type).label("hire_id"),
            sa.cast(sa.null(), sa.String(8)).label("part"),
            week.creator_tenant_id.label("creator"),
            week.commission_count.label("orders"),
            week.gross_paisa.label("gross"),
            week.credit_paisa.label("credit"),
            week.clawback_paisa.label("taken_off"),
            week.amount_paisa.label("amount"),
            week.state.label("state"),
            week.due_at.label("due_at"),
            week.trx_ref.label("trx_ref"),
            week.marked_at.label("marked_at"),
            week.confirmed_at.label("confirmed_at"),
            sa.cast(sa.null(), week.due_at.type).label("refused_at"),
            week.settled_reason.label("settled_reason"),
            week.proof_key.label("proof_key"),
            # A creator may say "I got it" before the shop marks it: that day counts then.
            sa.func.coalesce(week.marked_at, week.confirmed_at).label("sent_at"),
        ).where(
            week.seller_tenant_id == seller,
            week.state.in_([raw for raw, state in _WEEK.items() if state in states]),
            # A week that came to nothing was never paid.
            week.amount_paisa > 0,
        ),
        sa.select(
            sa.literal("JOB"),
            job.id,
            job.hire_id,
            job.kind,
            job.creator_tenant_id,
            sa.literal(0),
            job.amount_paisa,
            sa.literal(0),
            sa.literal(0),
            job.amount_paisa,
            job.state,
            job.due_at,
            job.trx_ref,
            job.marked_at,
            job.confirmed_at,
            job.refused_at,
            sa.cast(sa.null(), week.settled_reason.type),
            sa.cast(sa.null(), week.proof_key.type),
            sa.func.coalesce(job.marked_at, job.confirmed_at),
        ).where(
            job.seller_tenant_id == seller,
            # A return is money the creator sends back.
            job.kind != str(MilestoneKind.RETURN),
            job.state.in_([raw for raw, state in _JOB.items() if state in states]),
        ),
    ).subquery("payments")


def _with_names(rows: Any) -> Any:
    c = CreatorProfile
    return (
        sa.select(
            rows,
            Hire.title.label("title"),
            c.display_name,
            c.handle,
            c.avatar_key,
            c.receive_method_kind,
            c.receive_method_masked,
        )
        .outerjoin(c, c.tenant_id == rows.c.creator)
        .outerjoin(Hire, Hire.id == rows.c.hire_id)
    )


async def open_payments(db: AsyncSession, seller: uuid.UUID) -> list[Any]:
    """What is to pay, and what a creator says did not come. The oldest due date first."""
    rows = _all(seller, (DUE, REFUSED))
    with allow_cross_tenant("a shop's payments: its own rows and the creators' names"):
        return list(
            (
                await db.execute(_with_names(rows).order_by(rows.c.due_at, rows.c.id).limit(_LIMIT))
            ).all()
        )


async def sent_payments(
    db: AsyncSession,
    seller: uuid.UUID,
    *,
    after: Cursor | None = None,
    limit: int = 5,
) -> list[Any]:
    """What the shop sent, the newest first."""
    rows = _all(seller, (SENT, GOT))
    stmt = _with_names(rows).order_by(rows.c.sent_at.desc(), rows.c.id.desc()).limit(limit)
    if after is not None:
        stmt = stmt.where(
            sa.or_(
                rows.c.sent_at < after.created_at,
                sa.and_(rows.c.sent_at == after.created_at, rows.c.id < after.id),
            )
        )
    with allow_cross_tenant("a shop's payments: its own rows and the creators' names"):
        return list((await db.execute(stmt)).all())


async def one_payment(db: AsyncSession, seller: uuid.UUID, payment_id: uuid.UUID) -> Any | None:
    """A payment by its own link (a notification, Home), whatever its state."""
    rows = _all(seller, (DUE, SENT, GOT, REFUSED))
    with allow_cross_tenant("a shop's payments: its own rows and the creators' names"):
        return (await db.execute(_with_names(rows).where(rows.c.id == payment_id))).first()


def as_owed(rows: Sequence[Any]) -> list[Owed]:
    """The unpaid ones as :func:`app.market_ledger.owed.owed` answers them."""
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
        for r in rows
        if state_of(r) == DUE
    ]


def state_of(row: Any) -> str:
    return (_WEEK if row.kind == "WEEK" else _JOB)[str(row.state)]


async def views(
    db: AsyncSession, settings: Settings, rows: Sequence[Any], now: datetime
) -> list[dict[str, Any]]:
    """What the shop's screen shows of each. The full number is never here (D17)."""
    disputed = [r.id for r in rows if state_of(r) == REFUSED]
    disputes: dict[uuid.UUID, tuple[uuid.UUID, datetime | None]] = {}
    if disputed:
        found = await db.execute(
            sa.select(
                MarketDispute.statement_id,
                MarketDispute.id,
                # Nothing waits for the shop once it has answered.
                sa.case((MarketDispute.state == str(DisputeState.OPEN), MarketDispute.respond_by)),
            ).where(
                MarketDispute.statement_id.in_(disputed),
                MarketDispute.state.in_(OPEN_DISPUTE_STATES),
            )
        )
        disputes = {statement: (key, by) for statement, key, by in found.tuples() if statement}
    weeks_sent = any(r.kind == "WEEK" and state_of(r) == SENT for r in rows)
    since = await reports_open_since(db) if weeks_sent else None
    out = []
    for r in rows:
        state = state_of(r)
        photo = await image_urls(settings, [r.avatar_key] if r.avatar_key else [], limit=1)
        proof = await image_urls(settings, [r.proof_key] if r.proof_key else [], limit=1)
        dispute = disputes.get(r.id)
        week = r.kind == "WEEK"
        out.append(
            {
                "kind": r.kind,
                "id": r.id,
                "hire_id": r.hire_id,
                "title": r.title,
                "part": r.part,
                "orders": int(r.orders),
                "creator": {
                    "name": r.display_name or r.handle or "",
                    "handle": r.handle,
                    "avatar_url": photo[0] if photo else None,
                    "pay_to_kind": r.receive_method_kind,
                    "pay_to_masked": r.receive_method_masked,
                },
                "gross_paisa": int(r.gross),
                "credit_paisa": int(r.credit),
                "taken_off_paisa": int(r.taken_off),
                "amount_paisa": int(r.amount),
                "state": state,
                "due_at": ensure_utc(r.due_at),
                "days_late": days_late(ensure_utc(r.due_at), now) if state == DUE else 0,
                "trx_ref": r.trx_ref,
                "sent_at": ensure_utc(r.sent_at) if r.sent_at else None,
                # Said nothing by then: it counts as received. A job's payment waits for a yes.
                "check_until": (
                    confirms_at(r.marked_at, since, proof=has_proof(r.trx_ref, r.proof_key))
                    if week and state == SENT
                    else None
                ),
                "confirmed_at": ensure_utc(r.confirmed_at) if r.confirmed_at else None,
                "auto_confirmed": r.settled_reason == "AUTO_CONFIRMED",
                # They said "it did not come": a job's payment is then to pay again.
                "refused": state == REFUSED or (state == DUE and r.refused_at is not None),
                "dispute_id": dispute[0] if dispute else None,
                "answer_by": ensure_utc(dispute[1]) if dispute and dispute[1] else None,
                "proof_url": proof[0] if proof else None,
            }
        )
    return out
