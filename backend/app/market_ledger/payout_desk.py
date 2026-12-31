"""The staff's desk for withdrawals that a person sends (``PAYMENT_RAIL=manual``).

    waits -> staff copy the number (logged) and send the money from the operator's account
          -> mark sent, with the TrxID and the exact sum    -> PAYOUT_PAID in the ledger
          -> or send back, with a reason the creator reads  -> all of it is in the balance again

Nothing here moves money by itself. Both ends go through
:meth:`~app.market_ledger.escrow.EscrowService.finish_by_hand`, so the ledger, the fee, the
notices and the recon are those of any other rail.

The person who sends is never the creator who asked: their panel account is compared with the
people of the creator's workspace, and somebody the panel does not know by name (a shared key)
cannot send at all.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.auth import AdminPrincipal
from app.admin.models import AdminPermission, PlatformAdmin
from app.auth.identities import AuthIdentity
from app.common.audit import AuditAction, record_audit
from app.common.outbox import OutboxEvent, OutboxTopic, enqueue
from app.common.safe_csv import rows_to_csv
from app.core.clock import business_date, ensure_utc, utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.creators.models import CreatorProfile
from app.creators.receive import open_destination, same_name
from app.market_ledger.escrow import EscrowService
from app.market_ledger.models import (
    AccountKind,
    Direction,
    MarketAccount,
    MarketJournalLine,
    MarketPayoutDeskEntry,
    MarketRailOperation,
    PayoutDeskKind,
    RailOperationKind,
    RailOperationStatus,
)
from app.market_ledger.withdrawals import is_paused
from app.payment_rails.manual import MANUAL
from app.payment_rails.registry import rail_for
from app.tenants.models import Tenant, TenantUser

__all__ = ["WAITING", "PayoutDesk", "market_payout_watch"]

#: Withdrawals that somebody has to send. Also the count on the panel's first page.
WAITING = (
    MarketRailOperation.kind == RailOperationKind.PAYOUT.value,
    MarketRailOperation.rail == MANUAL,
    MarketRailOperation.status.in_(
        [RailOperationStatus.REQUESTED.value, RailOperationStatus.PROCESSING.value]
    ),
)
#: Older than this and staff hear of it again, once a day.
LATE_AFTER = timedelta(hours=24)
#: A payout method changed this many days ago or less is said on the row.
CHANGED_LATELY = timedelta(days=7)
#: bKash and Nagad: 10 letters and digits. A bank's reference can be longer.
_REFERENCE = re.compile(r"^[A-Z0-9][A-Z0-9/_-]{5,39}$")
#: The number pasted in the place of the TrxID.
_A_NUMBER = re.compile(r"^(?:88)?01[3-9][0-9]{8}$")
_LIST = 200


def _refused(message: str, code: str) -> ConflictError:
    return ConflictError(message, details={"code": code})


def _names_somebody(row: PlatformAdmin | None) -> bool:
    return row is not None and (row.email is not None or row.user_id is not None)


async def _owed(db: AsyncSession) -> int:
    """Every creator's money together: what they can withdraw and what is on its way."""
    line = MarketJournalLine
    signed = sa.case(
        (line.direction == Direction.CREDIT.value, line.amount_paisa), else_=-line.amount_paisa
    )
    total = await db.scalar(
        sa.select(sa.func.coalesce(sa.func.sum(signed), 0))
        .select_from(line)
        .join(MarketAccount, MarketAccount.id == line.account_id)
        .where(
            MarketAccount.kind.in_(
                [AccountKind.CREATOR_AVAILABLE.value, AccountKind.CREATOR_PENDING.value]
            )
        )
    )
    return int(total or 0)


async def _partner(db: AsyncSession) -> MarketPayoutDeskEntry | None:
    entry = MarketPayoutDeskEntry
    row: MarketPayoutDeskEntry | None = await db.scalar(
        sa.select(entry)
        .where(entry.kind == PayoutDeskKind.BALANCE.value)
        .order_by(entry.created_at.desc(), entry.id.desc())
        .limit(1)
    )
    return row


class PayoutDesk:
    """Runs in the staff panel's unscoped session: every query names its row or its filter."""

    def __init__(self, db: AsyncSession, settings: Settings, admin: AdminPrincipal) -> None:
        self._db = db
        self._settings = settings
        self._admin = admin

    # ------------------------------------------------------------ what staff see ---

    async def summary(self) -> dict[str, Any]:
        count, oldest, to_send = (
            await self._db.execute(
                sa.select(
                    sa.func.count(),
                    sa.func.min(MarketRailOperation.created_at),
                    sa.func.coalesce(
                        sa.func.sum(
                            MarketRailOperation.amount_paisa - MarketRailOperation.fee_paisa
                        ),
                        0,
                    ),
                ).where(*WAITING)
            )
        ).one()
        owed, partner = await _owed(self._db), await _partner(self._db)
        rail = rail_for(self._settings)
        return {
            "open": rail is not None and rail.name == MANUAL,
            "paused": await is_paused(self._db),
            #: Whether the person who asks may send: a shared key looks, and sends nothing.
            "can_send": self._admin.can(AdminPermission.PAYOUT_SEND)
            and _names_somebody(await self._row()),
            "waiting": int(count),
            "oldest_at": oldest,
            "to_send_paisa": int(to_send),
            "owed_paisa": owed,
            "partner": None
            if partner is None
            else {
                "amount_paisa": partner.amount_paisa,
                "at": partner.created_at,
                "by": partner.created_by,
                "covers": (partner.amount_paisa or 0) >= owed,
            },
        }

    async def rows(self, *, waiting: bool, limit: int, offset: int) -> list[dict[str, Any]]:
        op = MarketRailOperation
        stmt = sa.select(op)
        if waiting:
            stmt = stmt.where(*WAITING).order_by(op.created_at, op.id)
        else:
            stmt = stmt.where(
                op.kind == RailOperationKind.PAYOUT.value,
                op.rail == MANUAL,
                op.completed_at.is_not(None),
            ).order_by(op.completed_at.desc(), op.id.desc())
        found = (await self._db.scalars(stmt.limit(limit).offset(offset))).all()
        creators = {row.tenant_id for row in found}
        people = {
            row[0]: row[1:]
            for row in (
                await self._db.execute(
                    sa.select(
                        Tenant.id,
                        Tenant.name,
                        CreatorProfile.display_name,
                        CreatorProfile.handle,
                        CreatorProfile.receive_method_changed_at,
                    )
                    .outerjoin(CreatorProfile, CreatorProfile.tenant_id == Tenant.id)
                    .where(Tenant.id.in_(creators))
                )
            ).all()
        }
        sent = dict(
            (
                await self._db.execute(
                    sa.select(op.tenant_id, sa.func.count())
                    .where(
                        op.tenant_id.in_(creators),
                        op.kind == RailOperationKind.PAYOUT.value,
                        op.status == RailOperationStatus.SUCCEEDED.value,
                    )
                    .group_by(op.tenant_id)
                )
            )
            .tuples()
            .all()
        )
        return [
            self._view(row, people.get(row.tenant_id), sent.get(row.tenant_id, 0)) for row in found
        ]

    def _view(self, row: MarketRailOperation, person: Any, sent: int) -> dict[str, Any]:
        shop, name, handle, changed_at = person or (None, None, None, None)
        method = self._destination(row)
        account = method.get("account_name")
        changed = ensure_utc(changed_at) if changed_at is not None else None
        return {
            "id": row.id,
            "tenant_id": row.tenant_id,
            "name": name or shop,
            "handle": handle,
            "status": row.status,
            "amount_paisa": row.amount_paisa,
            "fee_paisa": row.fee_paisa,
            "send_paisa": row.amount_paisa - row.fee_paisa,
            "method": method.get("kind"),
            "destination": row.destination_masked,
            "name_check": "NOT_SAVED"
            if not account
            else ("MATCH" if same_name(account, name or shop) else "DIFFERENT"),
            "sent_before": sent,
            "method_changed_at": changed
            if changed is not None and utc_now() - changed <= CHANGED_LATELY
            else None,
            "created_at": row.created_at,
            "completed_at": row.completed_at,
            "reference": row.provider_ref,
            "note": row.note,
        }

    def _destination(self, row: MarketRailOperation) -> dict[str, str]:
        if row.destination_enc is None:
            return {}
        return open_destination(self._settings, row.tenant_id, row.destination_enc)

    # --------------------------------------------------------------- what staff do ---

    async def number(self, operation_id: uuid.UUID) -> dict[str, str]:
        """The full number to send to. Every look is written down."""
        row = await self._own_row(operation_id)
        if row.status not in (RailOperationStatus.REQUESTED, RailOperationStatus.PROCESSING):
            raise _refused("This withdrawal is finished", "ALREADY_DONE")
        await self._note(row, AuditAction.ADMIN_PAYOUT_NUMBER_SHOWN)
        return self._destination(row)

    async def mark_sent(
        self, operation_id: uuid.UUID, *, reference: str, sent_paisa: int
    ) -> tuple[MarketRailOperation, bool]:
        """The money was sent. The same TrxID again changes nothing."""
        reference = "".join(reference.split()).upper()
        if not _REFERENCE.match(reference) or _A_NUMBER.match(reference):
            raise ValidationError(
                "Write the TrxID as the message shows it", details={"code": "REFERENCE"}
            )
        row = await self._own_row(operation_id)
        if row.status == RailOperationStatus.SUCCEEDED and row.provider_ref == reference:
            return row, False
        self._still_waits(row)
        exact = row.amount_paisa - row.fee_paisa
        if sent_paisa != exact:
            raise ValidationError(
                "The sum is not the one to send",
                details={"code": "NOT_THE_EXACT_AMOUNT", "send_paisa": exact},
            )
        used = _refused("This TrxID belongs to another withdrawal", "REFERENCE_USED")
        op = MarketRailOperation
        if await self._db.scalar(
            sa.select(op.id).where(op.rail == MANUAL, op.provider_ref == reference, op.id != row.id)
        ):
            raise used
        await self._note(row, AuditAction.ADMIN_PAYOUT_SENT, reason=reference, sent_paisa=exact)
        try:
            await EscrowService(self._db, self._settings, actor=self._by).finish_by_hand(
                row, reference=reference
            )
        except IntegrityError as exc:  # Two people typed the same TrxID at the same moment.
            raise used from exc
        return row, True

    async def send_back(
        self, operation_id: uuid.UUID, *, reason: str
    ) -> tuple[MarketRailOperation, bool]:
        """It could not be sent: all of it is in the creator's balance again, without a fee."""
        reason = " ".join(reason.split())[:300]
        if len(reason) < 3:
            raise ValidationError("Say why, in words for the creator", details={"code": "REASON"})
        row = await self._own_row(operation_id)
        if row.status == RailOperationStatus.FAILED and row.note == reason:
            return row, False
        self._still_waits(row)
        await self._note(row, AuditAction.ADMIN_PAYOUT_SENT_BACK, reason=reason)
        await EscrowService(self._db, self._settings, actor=self._by).finish_by_hand(
            row, note=reason
        )
        return row, True

    async def pause(self, on: bool, *, reason: str) -> bool:
        """Stops new withdrawals, or lets them in again. Those on the list stay."""
        if await is_paused(self._db) == on:
            return False
        kind = PayoutDeskKind.PAUSED if on else PayoutDeskKind.RESUMED
        entry = await self._write(kind, note=reason)
        await record_audit(
            self._db,
            AuditAction.ADMIN_PAYOUTS_PAUSED if on else AuditAction.ADMIN_PAYOUTS_RESUMED,
            entity_type="market_payout_desk",
            entity_id=entry.id,
            reason=reason,
            context={"admin": self._admin.label},
        )
        return True

    async def set_balance(self, amount_paisa: int) -> MarketPayoutDeskEntry:
        """What the operator's own account holds, as a person read it just now."""
        entry = await self._write(PayoutDeskKind.BALANCE, amount_paisa=amount_paisa)
        await record_audit(
            self._db,
            AuditAction.ADMIN_PAYOUT_BALANCE_SET,
            entity_type="market_payout_desk",
            entity_id=entry.id,
            context={"admin": self._admin.label, "amount_paisa": amount_paisa},
        )
        return entry

    async def bank_list(self) -> bytes:
        """Everything that waits, with the full numbers, for a bank's bulk payment."""
        await self._known()
        found = (
            await self._db.scalars(
                sa.select(MarketRailOperation)
                .where(*WAITING)
                .order_by(MarketRailOperation.created_at, MarketRailOperation.id)
                .limit(_LIST)
            )
        ).all()
        await record_audit(
            self._db,
            AuditAction.ADMIN_PAYOUT_LIST_EXPORTED,
            entity_type="market_payout_desk",
            context={"admin": self._admin.label, "rows": len(found)},
        )
        lines = []
        for row in found:
            method = self._destination(row)
            send = row.amount_paisa - row.fee_paisa
            lines.append(
                (
                    str(row.id),
                    business_date(at=row.created_at).isoformat(),
                    method.get("kind", ""),
                    method.get("account_name", ""),
                    method.get("number") or method.get("account_number", ""),
                    method.get("bank_name", ""),
                    method.get("branch", ""),
                    f"{send // 100}.{send % 100:02d}",
                )
            )
        return rows_to_csv(
            (
                "request",
                "asked_on",
                "method",
                "account_name",
                "number",
                "bank",
                "branch",
                "send_bdt",
            ),
            lines,
        )

    # --------------------------------------------------------------------- inside ---

    @property
    def _by(self) -> str:
        return str(self._admin.admin_id or "SUPPORT")

    @staticmethod
    def _still_waits(row: MarketRailOperation) -> None:
        if row.status in (RailOperationStatus.SUCCEEDED, RailOperationStatus.FAILED):
            raise _refused("This withdrawal is finished", "ALREADY_DONE")

    async def _row(self) -> PlatformAdmin | None:
        if self._admin.admin_id is None:
            return None
        return await self._db.get(PlatformAdmin, self._admin.admin_id)

    async def _known(self) -> PlatformAdmin:
        """The panel's row of this person. A shared key names nobody."""
        row = await self._row()
        if row is not None and _names_somebody(row):
            return row
        raise ForbiddenError(
            "Sign in to the panel with your own e-mail to send withdrawals",
            details={"code": "WHO_IS_SENDING"},
        )

    async def _own_row(self, operation_id: uuid.UUID) -> MarketRailOperation:
        """The operation, locked, for somebody who is not of the creator's workspace."""
        person = await self._known()
        row: MarketRailOperation | None = await self._db.scalar(
            sa.select(MarketRailOperation)
            .where(
                MarketRailOperation.id == operation_id,
                MarketRailOperation.kind == RailOperationKind.PAYOUT.value,
                MarketRailOperation.rail == MANUAL,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise NotFoundError("No such withdrawal")
        same = [TenantUser.user_id == person.user_id] if person.user_id is not None else []
        if person.email is not None:
            same.append(
                TenantUser.user_id.in_(
                    sa.select(AuthIdentity.user_id).where(
                        AuthIdentity.normalized_email == person.email
                    )
                )
            )
        if await self._db.scalar(
            sa.select(TenantUser.id)
            .where(TenantUser.tenant_id == row.tenant_id, sa.or_(*same))
            .limit(1)
        ):
            raise ForbiddenError(
                "This is your own workspace's withdrawal: somebody else has to send it",
                details={"code": "OWN_WITHDRAWAL"},
            )
        return row

    async def _write(
        self, kind: PayoutDeskKind, *, amount_paisa: int | None = None, note: str | None = None
    ) -> MarketPayoutDeskEntry:
        entry = MarketPayoutDeskEntry(
            kind=kind, amount_paisa=amount_paisa, note=note, created_by=self._admin.label
        )
        self._db.add(entry)
        await self._db.flush()
        return entry

    async def _note(
        self,
        row: MarketRailOperation,
        action: AuditAction,
        *,
        reason: str | None = None,
        **context: Any,
    ) -> None:
        await record_audit(
            self._db,
            action,
            entity_type="market_rail_operation",
            entity_id=row.id,
            reason=reason,
            context={
                "admin": self._admin.label,
                "amount_paisa": row.amount_paisa,
                "destination": row.destination_masked,
                **context,
            },
            tenant_id=row.tenant_id,
        )


async def market_payout_watch(
    ctx: dict[str, Any] | None = None, *, now: datetime | None = None
) -> dict[str, Any]:
    """Hourly: withdrawals older than a day, and an account that no longer covers what
    creators have. Staff hear of each once a day."""
    from app.core.config import get_settings
    from app.db.session import system_session

    rail = rail_for(get_settings())
    if rail is None or rail.name != MANUAL:
        return {"skipped": "no_manual_rail"}
    now = now or utc_now()
    today = business_date(at=now).isoformat()
    async with system_session("market: withdrawals that wait too long") as db:
        late = (
            await db.scalars(
                sa.select(MarketRailOperation)
                .where(*WAITING, MarketRailOperation.created_at <= now - LATE_AFTER)
                .order_by(MarketRailOperation.created_at)
                .limit(_LIST)
            )
        ).all()
        if late:
            await _once_a_day(db, "WITHDRAWAL_LATE", late[0].id, today)
        partner = await _partner(db)
        short = partner is not None and (partner.amount_paisa or 0) < await _owed(db)
        if partner is not None and short:
            await _once_a_day(db, "PAYOUT_FUNDS", partner.id, today)
    return {"late": len(late), "short": short}


async def _once_a_day(db: AsyncSession, kind: str, subject_id: uuid.UUID, today: str) -> None:
    key = f"staff.alert:{kind.lower()}:{today}"
    if not await db.scalar(sa.select(OutboxEvent.id).where(OutboxEvent.dedupe_key == key)):
        await enqueue(
            db, OutboxTopic.STAFF_ALERT, {"kind": kind, "id": str(subject_id)}, dedupe_key=key
        )
