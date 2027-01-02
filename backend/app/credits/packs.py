"""Spending, giving back and granting credit packs; SMS and calls share this code.

After the plan's monthly benefit a shop's packs are spent in this order: the ad bonus,
grants (a coupon or an admin), then bought packs, oldest first (PLANS_PROMPT.md §1.3). Every spend is one conditional ``UPDATE`` whose ``WHERE``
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

__all__ = [
    "PACK_MODELS",
    "CreditPack",
    "bought_until",
    "give_back",
    "grant",
    "open_packs",
    "spend",
    "spend_rank",
    "take_back",
]

type CreditPack = SmsCreditPack | VoiceCreditPack
type _Model = type[SmsCreditPack] | type[VoiceCreditPack]

PACK_MODELS: dict[PackKind, _Model] = {
    PackKind.SMS: SmsCreditPack,
    PackKind.CALLS: VoiceCreditPack,
}


def spend_rank(model: _Model) -> sa.Case[int]:
    """What is spent first: the ad bonus, then grants, then bought packs."""
    return sa.case(
        (model.source == str(PackSource.AD_BONUS), 0),
        (model.source.in_([str(PackSource.PROMO), str(PackSource.ADMIN_GRANT)]), 1),
        else_=2,
    )


async def open_packs(
    db: AsyncSession, model: _Model, tenant_id: uuid.UUID, *, now: datetime
) -> list[CreditPack]:
    """Unexpired packs with something left, in the order they are spent."""
    rows: Any = await db.scalars(
        sa.select(model)
        .where(model.tenant_id == tenant_id, model.remaining > 0, model.expires_at > now)
        .order_by(spend_rank(model), model.created_at, model.id)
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


async def bought_until(db: AsyncSession) -> datetime | None:
    """The end of a pack bought today. Bought ahead, while SMS and calls are still free, its
    90 days start on the day they are first counted (E8)."""
    from app.pricing.service import metered_from

    starts = await metered_from(db)
    return starts + timedelta(days=PACK_TTL_DAYS) if starts is not None else None


async def take_back(
    db: AsyncSession,
    model: _Model,
    tenant_id: uuid.UUID,
    pack_id: uuid.UUID,
    *,
    units: int | None,
) -> tuple[int, int]:
    """A refunded pack's units, taken back: all of them (None) or ``units``. Returns (taken,
    already used). Never below zero. A pack refunded whole also ends now, so units that a
    failed SMS gives back later are not spent."""
    pack = cast(
        "CreditPack",
        (
            await db.execute(
                sa.select(model)
                .where(model.id == pack_id, model.tenant_id == tenant_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one(),
    )
    wanted = pack.units if units is None else min(units, pack.units)
    taken = min(wanted, pack.remaining)
    pack.remaining -= taken
    if units is None:
        pack.expires_at = min(pack.expires_at, utc_now())
    await db.flush()
    return taken, wanted - taken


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
    if kind is PackKind.SMS and source is not PackSource.AD_BONUS:
        # A top-up: campaigns paused for want of SMS go on (PLANS_PROMPT.md §1.3).
        from app.core.context import current_context
        from app.db.tenancy import allow_cross_tenant
        from app.messaging.campaigns import resume_paused_for_credit

        if current_context().tenant_id == tenant_id:
            await resume_paused_for_credit(db, tenant_id)
        else:
            with allow_cross_tenant("credits: a top-up resumes the shop's campaigns"):
                await resume_paused_for_credit(db, tenant_id)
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


async def ledger_admin_grant(
    db: AsyncSession,
    kind: PackKind,
    tenant_id: uuid.UUID,
    pack: CreditPack,
    *,
    reason: str,
    admin: str,
) -> None:
    """An admin's gift of SMS or calls is a GRANT in ``promotion_ledger`` (PLANS_PROMPT §1.3):
    valued at the cost basis, like the ad bonus."""
    from app.pricing.service import active
    from app.promotions.models import LedgerKind, PromotionLedger, PromotionType

    version = await active(db)
    units = pack.units
    cost = version.body.cost_basis
    sms, calls = (units, 0) if kind is PackKind.SMS else (0, units)
    db.add(
        PromotionLedger(
            tenant_id=tenant_id,
            kind=LedgerKind.GRANT,
            type=PromotionType.ADMIN_GRANT,
            amount_paisa=sms * cost.sms_paisa + calls * cost.call_paisa,
            sms_segments=sms,
            calls=calls,
            pricing_version_id=version.id,
            dedupe_key=f"admin_grant:{kind}:{pack.id}",
            context={"reason": reason[:300], "admin": admin[:120], "pack_id": str(pack.id)},
        )
    )
    await db.flush()
