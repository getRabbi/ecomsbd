"""Posting to the market ledger (V5 spec §6.5, WP-M4.1).

:meth:`LedgerService.post` is the only writer of journal entries and lines:

* the lines must balance (Σ debit = Σ credit), be non-negative and not all
  zero (:func:`app.market_ledger.book.validate`);
* the business key is unique: posting the same key with the same lines again
  returns the first entry and writes nothing; the same key with other lines is
  refused (``MARKET_LEDGER_KEY_REUSED``);
* every line lands on the account of its owner tenant, created on first use.

Lines belong to several tenants (seller, creator, platform), so the writes run
under ``allow_cross_tenant("market.ledger.post")`` inside the caller's own
transaction: a statement and its entry commit together or not at all.

Balances are Σ lines per account on its normal side. The nightly
``market_ledger_invariants`` job re-checks every entry and every balance in SQL
(only failures come back) and logs each failure at ERROR.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.market_ledger.book import LedgerError, Line, digest, normal_balance, validate
from app.market_ledger.models import (
    AccountKind,
    Direction,
    EntryKind,
    MarketAccount,
    MarketJournalEntry,
    MarketJournalLine,
)

__all__ = ["LedgerService", "market_ledger_invariants"]

log = get_logger(__name__)

_POST_SCOPE = "market.ledger.post"
#: Never below zero on their normal side (book.py).
NON_NEGATIVE = tuple(AccountKind)


class LedgerService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    # -------------------------------------------------------------- accounts ---

    async def account(self, tenant_id: uuid.UUID, kind: AccountKind) -> MarketAccount:
        """The owner's account of ``kind``, created on first use (race-safe)."""
        with allow_cross_tenant(_POST_SCOPE):
            found = await self._db.scalar(
                sa.select(MarketAccount).where(
                    MarketAccount.tenant_id == tenant_id, MarketAccount.kind == str(kind)
                )
            )
            if found is not None:
                return found
            savepoint = await self._db.begin_nested()
            try:
                row = MarketAccount(tenant_id=tenant_id, kind=str(kind))
                self._db.add(row)
                await self._db.flush()
                await savepoint.commit()
                return row
            except IntegrityError:
                await savepoint.rollback()
            found = await self._db.scalar(
                sa.select(MarketAccount).where(
                    MarketAccount.tenant_id == tenant_id, MarketAccount.kind == str(kind)
                )
            )
            if found is None:  # pragma: no cover - the insert failed for another reason
                raise AppError("Ledger account could not be opened", code=ErrorCode.INTERNAL_ERROR)
            return found

    async def lock(self, tenant_id: uuid.UUID, *kinds: AccountKind) -> None:
        """Serialise decisions that read a balance (wallet, available) per account."""
        accounts = [await self.account(tenant_id, kind) for kind in kinds]
        with allow_cross_tenant(_POST_SCOPE):
            await self._db.execute(
                sa.select(MarketAccount.id)
                .where(MarketAccount.id.in_([a.id for a in accounts]))
                .order_by(MarketAccount.id)
                .with_for_update()
            )

    # --------------------------------------------------------------- posting ---

    async def post(
        self,
        kind: EntryKind,
        business_key: str,
        lines: list[Line],
        *,
        memo: str | None = None,
        created_by: str = "SYSTEM",
        ref_type: str | None = None,
        ref_id: uuid.UUID | None = None,
        occurred_at: datetime | None = None,
    ) -> tuple[MarketJournalEntry, bool]:
        """Post one balanced entry; ``(entry, created)``. Idempotent per key + lines."""
        try:
            kept = validate(lines)
        except LedgerError as exc:
            log.error("market ledger refused an entry", extra={"entry_kind": str(kind)})
            raise AppError(str(exc), code=ErrorCode.MARKET_LEDGER_UNBALANCED) from exc
        key = business_key[:200]
        fingerprint = digest(kept)
        with allow_cross_tenant(_POST_SCOPE):
            existing = await self._db.scalar(
                sa.select(MarketJournalEntry).where(MarketJournalEntry.business_key == key)
            )
            if existing is not None:
                if existing.lines_digest != fingerprint:
                    log.error(
                        "market ledger key reused with other lines",
                        extra={"entry_kind": str(kind), "entry_id": str(existing.id)},
                    )
                    raise AppError(
                        "This business key was already posted with other lines",
                        code=ErrorCode.MARKET_LEDGER_KEY_REUSED,
                        details={"entry_id": str(existing.id)},
                    )
                return existing, False
            accounts = {
                (line.tenant_id, line.kind): await self.account(line.tenant_id, line.kind)
                for line in kept
            }
            entry = MarketJournalEntry(
                business_key=key,
                kind=str(kind),
                occurred_at=occurred_at or utc_now(),
                memo=(memo or None) and memo[:300],
                created_by=created_by[:60],
                lines_digest=fingerprint,
                ref_type=ref_type,
                ref_id=ref_id,
            )
            self._db.add(entry)
            await self._db.flush()
            for line in kept:
                self._db.add(
                    MarketJournalLine(
                        tenant_id=line.tenant_id,
                        entry_id=entry.id,
                        account_id=accounts[(line.tenant_id, line.kind)].id,
                        direction=str(line.direction),
                        amount_paisa=line.amount_paisa,
                    )
                )
            await self._db.flush()
        return entry, True

    # -------------------------------------------------------------- balances ---

    async def balance(self, tenant_id: uuid.UUID, kind: AccountKind) -> int:
        return (await self.balances(tenant_id, kinds=(kind,))).get(str(kind), 0)

    async def balances(
        self, tenant_id: uuid.UUID, *, kinds: tuple[AccountKind, ...] | None = None
    ) -> dict[str, int]:
        """Σ lines per account kind of one owner, on each account's normal side."""
        debit = sa.case(
            (MarketJournalLine.direction == Direction.DEBIT, MarketJournalLine.amount_paisa),
            else_=0,
        )
        credit = sa.case(
            (MarketJournalLine.direction == Direction.CREDIT, MarketJournalLine.amount_paisa),
            else_=0,
        )
        stmt = (
            sa.select(
                MarketAccount.kind,
                sa.func.coalesce(sa.func.sum(debit), 0),
                sa.func.coalesce(sa.func.sum(credit), 0),
            )
            .select_from(MarketAccount)
            .join(MarketJournalLine, MarketJournalLine.account_id == MarketAccount.id)
            .where(MarketAccount.tenant_id == tenant_id)
            .group_by(MarketAccount.kind)
        )
        if kinds:
            stmt = stmt.where(MarketAccount.kind.in_([str(k) for k in kinds]))
        with allow_cross_tenant("market.ledger.balance"):
            rows = (await self._db.execute(stmt)).all()
        return {str(kind): normal_balance(kind, int(d), int(c)) for kind, d, c in rows}

    async def history(
        self,
        tenant_id: uuid.UUID,
        *,
        kinds: tuple[AccountKind, ...],
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """One owner's lines on ``kinds``, newest first, with their entry's kind."""
        rows = (
            await self._db.execute(
                sa.select(MarketJournalLine, MarketAccount.kind, MarketJournalEntry)
                .join(MarketAccount, MarketAccount.id == MarketJournalLine.account_id)
                .join(MarketJournalEntry, MarketJournalEntry.id == MarketJournalLine.entry_id)
                .where(
                    MarketJournalLine.tenant_id == tenant_id,
                    MarketAccount.kind.in_([str(k) for k in kinds]),
                )
                .order_by(MarketJournalEntry.occurred_at.desc(), MarketJournalLine.id)
                .offset(offset)
                .limit(limit)
            )
        ).all()
        return [
            {
                "entry_id": entry.id,
                "entry_kind": entry.kind,
                "account": account_kind,
                "direction": line.direction,
                "amount_paisa": line.amount_paisa,
                "occurred_at": entry.occurred_at,
                "ref_type": entry.ref_type,
                "ref_id": entry.ref_id,
            }
            for line, account_kind, entry in rows
        ]

    # ------------------------------------------------------------ invariants ---

    async def check_invariants(self) -> dict[str, Any]:
        """Every entry balances; every account is ≥ 0 on its normal side.

        Two grouped queries return only the failures, so the job's memory does
        not grow with the ledger (§1.7).
        """
        debit = sa.case(
            (MarketJournalLine.direction == Direction.DEBIT, MarketJournalLine.amount_paisa),
            else_=0,
        )
        credit = sa.case(
            (MarketJournalLine.direction == Direction.CREDIT, MarketJournalLine.amount_paisa),
            else_=0,
        )
        with allow_cross_tenant("market.ledger.invariants"):
            unbalanced = (
                (
                    await self._db.execute(
                        sa.select(MarketJournalLine.entry_id)
                        .group_by(MarketJournalLine.entry_id)
                        .having(sa.func.sum(debit) != sa.func.sum(credit))
                        .limit(100)
                    )
                )
                .scalars()
                .all()
            )
            orphans = (
                (
                    await self._db.execute(
                        sa.select(MarketJournalEntry.id)
                        .outerjoin(
                            MarketJournalLine, MarketJournalLine.entry_id == MarketJournalEntry.id
                        )
                        .where(MarketJournalLine.id.is_(None))
                        .limit(100)
                    )
                )
                .scalars()
                .all()
            )
            totals = (
                await self._db.execute(
                    sa.select(
                        MarketAccount.id,
                        MarketAccount.tenant_id,
                        MarketAccount.kind,
                        sa.func.coalesce(sa.func.sum(debit), 0),
                        sa.func.coalesce(sa.func.sum(credit), 0),
                    )
                    .select_from(MarketAccount)
                    .join(MarketJournalLine, MarketJournalLine.account_id == MarketAccount.id)
                    .group_by(MarketAccount.id, MarketAccount.tenant_id, MarketAccount.kind)
                )
            ).all()
            entries = int(
                await self._db.scalar(sa.select(sa.func.count()).select_from(MarketJournalEntry))
                or 0
            )
        negative = [
            {
                "account_id": str(account_id),
                "tenant_id": str(tenant_id),
                "kind": kind,
                "balance_paisa": normal_balance(kind, int(d), int(c)),
            }
            for account_id, tenant_id, kind, d, c in totals
            if normal_balance(kind, int(d), int(c)) < 0
        ]
        return {
            "entries": entries,
            "accounts": len(totals),
            "unbalanced": [str(e) for e in unbalanced],
            "empty": [str(e) for e in orphans],
            "negative": negative,
            "ok": not unbalanced and not orphans and not negative,
        }


async def market_ledger_invariants(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Spec §8 ``market_ledger_invariants`` (04:30 BDT): alert on any failure."""
    from app.db.session import system_session

    async with system_session("market: ledger invariants") as db:
        result = await LedgerService(db).check_invariants()
    if not result["ok"]:
        log.error(
            "market ledger invariant failed",
            extra={
                "unbalanced": len(result["unbalanced"]),
                "empty": len(result["empty"]),
                "negative": len(result["negative"]),
            },
        )
    else:
        log.info(
            "market ledger invariants hold",
            extra={"entries": result["entries"], "accounts": result["accounts"]},
        )
    return {
        "ok": result["ok"],
        "entries": result["entries"],
        "unbalanced": len(result["unbalanced"]),
        "negative": len(result["negative"]),
    }
