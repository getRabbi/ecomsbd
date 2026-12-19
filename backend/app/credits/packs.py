"""Spending, giving back and granting credit packs; SMS and calls share this code.

After the monthly benefit a shop's packs are spent in this order: the ad bonus, promotion
grants, then the oldest pack. Every spend is one conditional ``UPDATE`` whose ``WHERE``
holds the check, so two workers can never both take the last unit.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.errors import (
    AppError,
    ErrorCode,
    IdempotencyConflictError,
    NotFoundError,
    ValidationError,
)
from app.credits.models import PACK_TTL_DAYS, PackSource, SmsCreditPack
from app.pricing.schema import PackKind
from app.voice.models import VoiceCreditPack

__all__ = ["PACK_MODELS", "CreditPack", "give_back", "grant", "open_packs", "spend"]

type CreditPack = SmsCreditPack | VoiceCreditPack
type _Model = type[SmsCreditPack] | type[VoiceCreditPack]

PACK_MODELS: dict[PackKind, _Model] = {
    PackKind.SMS: SmsCreditPack,
    PackKind.CALLS: VoiceCreditPack,
}


async def open_packs(
    db: AsyncSession, model: _Model, tenant_id: uuid.UUID, *, now: datetime
) -> list[CreditPack]:
    """Unexpired packs with something left, in the order they are spent."""
    rows: Any = await db.scalars(
        sa.select(model)
        .where(model.tenant_id == tenant_id, model.remaining > 0, model.expires_at > now)
        .order_by(
            sa.case(
                (model.source == str(PackSource.AD_BONUS), 0),
                (model.source == str(PackSource.PROMO), 1),
                else_=2,
            ),
            model.created_at,
            model.id,
        )
        .execution_options(populate_existing=True)
    )
    return list(rows.all())


async def spend(
    db: AsyncSession, model: _Model, tenant_id: uuid.UUID, units: int, *, now: datetime
) -> list[tuple[uuid.UUID, int]]:
    """Take up to ``units`` from the shop's packs: which pack gave how many.

    It may come back short; the caller then gives it back or makes do.
    """
    taken: list[tuple[uuid.UUID, int]] = []
    for pack in await open_packs(db, model, tenant_id, now=now):
        if units <= 0:
            break
        part = min(units, pack.remaining)
        if await _take(db, model, tenant_id, pack.id, part, now):
            taken.append((pack.id, part))
            units -= part
    return taken


async def _take(
    db: AsyncSession,
    model: _Model,
    tenant_id: uuid.UUID,
    pack_id: uuid.UUID,
    units: int,
    now: datetime,
) -> bool:
    result = await db.execute(
        sa.update(model)
        .where(
            model.id == pack_id,
            model.tenant_id == tenant_id,
            model.remaining >= units,
            model.expires_at > now,
        )
        .values(remaining=model.remaining - units, updated_at=utc_now())
        .execution_options(synchronize_session=False)
    )
    return bool(cast("CursorResult[Any]", result).rowcount)


async def give_back(
    db: AsyncSession, model: _Model, tenant_id: uuid.UUID, pack_id: uuid.UUID, units: int
) -> None:
    """Return units to the pack they came from; never above its size."""
    await db.execute(
        sa.update(model)
        .where(
            model.id == pack_id,
            model.tenant_id == tenant_id,
            model.remaining + units <= model.units,
        )
        .values(remaining=model.remaining + units, updated_at=utc_now())
        .execution_options(synchronize_session=False)
    )


async def grant(
    db: AsyncSession,
    kind: PackKind,
    tenant_id: uuid.UUID,
    *,
    units: int,
    source: PackSource,
    grant_key: str,
    reason: str,
    granted_by: str,
    expires_at: datetime | None = None,
    payment_submission_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> tuple[CreditPack, bool]:
    """Give a shop a pack. Returns it and whether it is new: the same ``grant_key`` with
    the same terms returns the first pack. It lasts 90 days unless ``expires_at`` says
    otherwise."""
    model = PACK_MODELS[kind]
    reason, grant_key = reason.strip(), grant_key.strip()[:80]
    if not reason or not grant_key:
        raise ValidationError("A reason and an idempotency key are required")

    async def same_key() -> CreditPack | None:
        found: CreditPack | None = await db.scalar(
            sa.select(model).where(model.tenant_id == tenant_id, model.grant_key == grant_key)
        )
        if found is not None and (
            found.units,
            found.source,
            found.payment_submission_id,
        ) != (units, str(source), payment_submission_id):
            raise IdempotencyConflictError("This idempotency key granted a different pack")
        return found

    existing = await same_key()
    if existing is not None:
        return existing, False
    if payment_submission_id is not None:
        await _payment_is_free(db, tenant_id, payment_submission_id)
    at = now or utc_now()
    pack = model(
        tenant_id=tenant_id,
        units=units,
        remaining=units,
        expires_at=expires_at or at + timedelta(days=PACK_TTL_DAYS),
        source=str(source),
        grant_key=grant_key,
        payment_submission_id=payment_submission_id,
        granted_by=granted_by[:120],
        reason=reason[:400],
    )
    savepoint = await db.begin_nested()
    try:
        db.add(pack)
        await savepoint.commit()
    except IntegrityError:
        # A racing grant with the same key or payment won.
        await savepoint.rollback()
        winner = await same_key()
        if winner is None:
            raise _payment_invalid("ALREADY_USED") from None
        return winner, False
    return pack, True


async def _payment_is_free(
    db: AsyncSession, tenant_id: uuid.UUID, submission_id: uuid.UUID
) -> None:
    """One approved payment of this shop carries one pack, of either kind."""
    from app.billing.models import BillingPaymentSubmission, ManualPaymentState

    submission = await db.get(BillingPaymentSubmission, submission_id)
    if submission is None or submission.tenant_id != tenant_id:
        raise NotFoundError("Payment not found")
    if submission.state != ManualPaymentState.APPROVED:
        raise _payment_invalid("NOT_APPROVED")
    for model in PACK_MODELS.values():
        if await db.scalar(sa.select(model.id).where(model.payment_submission_id == submission_id)):
            raise _payment_invalid("ALREADY_USED")


def _payment_invalid(reason: str) -> AppError:
    messages = {
        "NOT_APPROVED": "Only an approved payment can carry a pack",
        "ALREADY_USED": "This payment already carries a pack",
    }
    return AppError(
        messages[reason], code=ErrorCode.VOICE_PACK_PAYMENT_INVALID, details={"reason": reason}
    )
