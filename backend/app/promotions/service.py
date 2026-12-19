"""The operator's side of promotions: write, start, pause and end them, make codes, decide
the uses that were held back."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import AuditAction, record_audit
from app.core.clock import ensure_utc, utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.db.tenancy import allow_cross_tenant
from app.fees.quote import DealType, discount_of
from app.fees.rates import contract_fee_bps
from app.promotions.codes import ALPHABET, normalise, random_code
from app.promotions.engine import Promotions, body_of
from app.promotions.models import (
    CouponCode,
    LedgerKind,
    Promotion,
    PromotionRedemption,
    PromotionStatus,
    PromotionType,
    RedemptionState,
)
from app.promotions.schema import PromotionBody

__all__ = ["MAX_CODES", "PromotionService", "end_finished"]

MAX_CODES = 2000
_S = PromotionStatus
#: What may still change once shops have seen the offer: never the benefit itself.
_EDITABLE = frozenset(
    {
        "name_en",
        "name_bn",
        "rule_en",
        "rule_bn",
        "valid_to",
        "budget_paisa",
        "max_redemptions",
        "channel",
    }
)
_MOVES = {
    "activate": ((_S.DRAFT,), _S.ACTIVE),
    "pause": ((_S.ACTIVE,), _S.PAUSED),
    "resume": ((_S.PAUSED, _S.EXHAUSTED), _S.ACTIVE),
    "end": ((_S.ACTIVE, _S.PAUSED, _S.EXHAUSTED), _S.ENDED),
}


def _refused(message: str, reason: str) -> ConflictError:
    return ConflictError(message, details={"reason": reason})


class PromotionService:
    """Runs in the admin console's unscoped session."""

    def __init__(self, db: AsyncSession, settings: Settings, *, actor: str) -> None:
        self.db = db
        self.settings = settings
        self.actor = actor

    async def _audit(self, action: AuditAction, row: Promotion, **context: Any) -> None:
        await record_audit(
            self.db,
            action,
            entity_type="promotion",
            entity_id=row.id,
            context={"type": row.type, "status": row.status, "by": self.actor, **context},
        )

    # -------------------------------------------------------------- promotions ---

    async def promotions(self) -> list[Promotion]:
        rows = await self.db.scalars(
            sa.select(Promotion).order_by(Promotion.created_at.desc(), Promotion.id)
        )
        return list(rows.all())

    async def get(self, promotion_id: uuid.UUID, *, lock: bool = False) -> Promotion:
        stmt = sa.select(Promotion).where(Promotion.id == promotion_id)
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        row: Promotion | None = await self.db.scalar(stmt)
        if row is None:
            raise NotFoundError("Promotion not found")
        return row

    async def create(self, body: PromotionBody) -> Promotion:
        row = Promotion(
            **body.model_dump(mode="json", exclude={"valid_from", "valid_to"}),
            valid_from=body.valid_from,
            valid_to=body.valid_to,
            status=_S.DRAFT,
            used_paisa=0,
            redemption_count=0,
            created_by=self.actor[:120],
        )
        self.db.add(row)
        await self.db.flush()
        await self._audit(AuditAction.ADMIN_PROMOTION_SAVED, row, created=True)
        return row

    async def update(self, promotion_id: uuid.UUID, body: PromotionBody) -> Promotion:
        row = await self.get(promotion_id, lock=True)
        if row.status == _S.ENDED:
            raise _refused("It has ended: make a new one", "ended")
        old = body_of(row)
        changed = {
            name for name in PromotionBody.model_fields if getattr(old, name) != getattr(body, name)
        }
        if row.status != _S.DRAFT and changed - _EDITABLE:
            raise _refused(
                "Shops have seen this offer. Change its dates, budget or words only, "
                "or end it and make a new one.",
                "locked_fields",
            )
        if body.budget_paisa < row.used_paisa or body.max_redemptions < row.redemption_count:
            raise _refused("More than that is already promised", "below_use")
        values = body.model_dump(mode="json")
        for name in changed:
            moment = name in ("valid_from", "valid_to")
            setattr(row, name, getattr(body, name) if moment else values[name])
        await self.db.flush()
        await self._audit(AuditAction.ADMIN_PROMOTION_SAVED, row, changed=sorted(changed))
        return row

    async def move(self, promotion_id: uuid.UUID, step: str) -> Promotion:
        row = await self.get(promotion_id, lock=True)
        allowed, target = _MOVES[step]
        if row.status not in allowed:
            raise _refused(f"It is {row.status.lower()} now", "status")
        if target is _S.ACTIVE:
            if ensure_utc(row.valid_to) <= utc_now():
                raise _refused("Its last day has passed: change the dates first", "dates")
            if row.used_paisa >= row.budget_paisa or row.redemption_count >= row.max_redemptions:
                raise _refused("The budget is used up: raise it first", "budget")
            if row.type == PromotionType.COUPON and not await self.db.scalar(
                sa.select(CouponCode.id).where(CouponCode.promotion_id == row.id).limit(1)
            ):
                raise _refused("Make at least one code first", "no_codes")
            if row.type == PromotionType.REFERRAL and await self.db.scalar(
                sa.select(Promotion.id).where(
                    Promotion.type == PromotionType.REFERRAL,
                    Promotion.status == _S.ACTIVE,
                    Promotion.id != row.id,
                )
            ):
                raise _refused("Another referral offer is running", "one_referral")
            row.activated_at = row.activated_at or utc_now()
        row.status = target
        await self.db.flush()
        await self._audit(AuditAction.ADMIN_PROMOTION_MOVED, row, step=step)
        return row

    # ------------------------------------------------------------------- codes ---

    async def codes(self, promotion_id: uuid.UUID) -> list[CouponCode]:
        rows = await self.db.scalars(
            sa.select(CouponCode)
            .where(CouponCode.promotion_id == promotion_id)
            .order_by(CouponCode.created_at, CouponCode.code)
        )
        return list(rows.all())

    async def _coupon(self, promotion_id: uuid.UUID) -> Promotion:
        row = await self.get(promotion_id)
        if row.type != PromotionType.COUPON:
            raise _refused("Only a coupon has codes", "not_coupon")
        if row.status == _S.ENDED:
            raise _refused("It has ended: make a new one", "ended")
        return row

    async def add_code(
        self, promotion_id: uuid.UUID, code: str, *, channel: str | None = None
    ) -> CouponCode:
        """One shared code, as the admin writes it."""
        promotion = await self._coupon(promotion_id)
        written = code.strip().upper()
        normal = normalise(written)
        if normal is None:
            raise ValidationError("A code is 5 to 12 letters and digits", details={"field": "code"})
        if await self.db.scalar(
            sa.select(CouponCode.id).where(CouponCode.code_normalised == normal)
        ):
            raise _refused("This code (or one that looks like it) exists already", "code_taken")
        row = CouponCode(
            promotion_id=promotion.id,
            code=written[:16],
            code_normalised=normal,
            single_use=False,
            used_count=0,
            channel=channel or promotion.channel,
        )
        self.db.add(row)
        await self.db.flush()
        await self._audit(AuditAction.ADMIN_PROMOTION_CODES, promotion, count=1, shared=True)
        return row

    async def make_codes(
        self, promotion_id: uuid.UUID, *, count: int, prefix: str = "", channel: str | None = None
    ) -> list[CouponCode]:
        """Codes that work for one shop each."""
        promotion = await self._coupon(promotion_id)
        prefix = prefix.strip().upper()
        if len(prefix) > 6 or any(letter not in ALPHABET for letter in prefix):
            raise ValidationError(
                "Use up to 6 letters and digits, without 0, O, 1, I or L",
                details={"field": "prefix"},
            )
        if not 1 <= count <= MAX_CODES:
            raise ValidationError(
                f"Make 1 to {MAX_CODES} codes at a time", details={"field": "count"}
            )
        wanted: dict[str, str] = {}
        while len(wanted) < count:
            fresh = [random_code(prefix) for _ in range(count - len(wanted))]
            normal = {normalise(code) or code: code for code in fresh}
            taken = await self.db.scalars(
                sa.select(CouponCode.code_normalised).where(
                    CouponCode.code_normalised.in_(normal.keys())
                )
            )
            for used in taken:
                normal.pop(used, None)
            wanted |= normal
        rows = [
            CouponCode(
                promotion_id=promotion.id,
                code=code,
                code_normalised=normal_code,
                single_use=True,
                used_count=0,
                channel=channel or promotion.channel,
            )
            for normal_code, code in wanted.items()
        ]
        self.db.add_all(rows)
        await self.db.flush()
        await self._audit(
            AuditAction.ADMIN_PROMOTION_CODES, promotion, count=count, channel=channel
        )
        return rows

    # -------------------------------------------------------------------- uses ---

    async def redemptions(
        self,
        *,
        promotion_id: uuid.UUID | None = None,
        state: RedemptionState | None = None,
        code_id: uuid.UUID | None = None,
        limit: int = 100,
    ) -> list[PromotionRedemption]:
        stmt = sa.select(PromotionRedemption).where(
            PromotionRedemption.state != RedemptionState.HOLDOUT
        )
        if promotion_id is not None:
            stmt = stmt.where(PromotionRedemption.promotion_id == promotion_id)
        if state is not None:
            stmt = stmt.where(PromotionRedemption.state == state)
        if code_id is not None:
            stmt = stmt.where(PromotionRedemption.coupon_code_id == code_id)
        # The review queue is worked oldest first; a history is read newest first.
        order = (
            PromotionRedemption.created_at
            if state == RedemptionState.HELD
            else PromotionRedemption.created_at.desc()
        )
        with allow_cross_tenant("admin: promotion uses"):
            return list((await self.db.scalars(stmt.order_by(order).limit(limit))).all())

    async def _held(self, redemption_id: uuid.UUID) -> PromotionRedemption:
        row: PromotionRedemption | None = await self.db.scalar(
            sa.select(PromotionRedemption)
            .where(PromotionRedemption.id == redemption_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise NotFoundError("Not found")
        if row.state != RedemptionState.HELD:
            raise _refused("Somebody decided this already", "decided")
        return row

    async def decide(
        self, redemption_id: uuid.UUID, *, clear: bool, reason: str
    ) -> PromotionRedemption:
        """A held use: give the discount after all, as money back, or refuse it."""
        with allow_cross_tenant("admin: one held promotion use"):
            row = await self._held(redemption_id)
            engine = Promotions(self.db, self.settings)
            row.decided_by = self.actor[:120]
            row.decided_at = utc_now()
            row.decision_reason = reason.strip()[:300]
            if clear:
                row.state = RedemptionState.RESERVED
                await self.db.flush()
                await engine.write(LedgerKind.CLEAR, row, row.reserved_paisa, "review")
                await self._pay_back(engine, row)
            else:
                await engine.finish(row, reopen=False)
            promotion = await self.get(row.promotion_id)
            await record_audit(
                self.db,
                AuditAction.ADMIN_PROMOTION_REVIEWED,
                entity_type="promotion_redemption",
                entity_id=row.id,
                reason=row.decision_reason,
                context={
                    "type": promotion.type,
                    "cleared": clear,
                    "credited_paisa": row.credited_paisa,
                    "by": self.actor,
                },
                tenant_id=row.tenant_id,
            )
        return row

    async def _pay_back(self, engine: Promotions, row: PromotionRedemption) -> None:
        """The part of the deal that is already settled, now; the rest when it settles."""
        if row.deal_type == DealType.COMMISSION:
            await self._pay_back_orders(engine, row)
            return
        if row.settled_amount_paisa is None:
            return
        await engine.settle(
            row.deal_type,
            row.deal_id,
            row.settled_amount_paisa,
            bps=await self._deal_bps(row),
        )

    async def _deal_bps(self, row: PromotionRedemption) -> int:
        from app.hires.models import Hire
        from app.market.sponsor_models import MarketSponsorship

        column = (
            sa.select(Hire.seller_fee_bps).where(Hire.id == row.deal_id)
            if row.deal_type == DealType.HIRE
            else sa.select(MarketSponsorship.fee_bps).where(MarketSponsorship.id == row.deal_id)
        )
        return int(await self.db.scalar(column) or 0)

    async def _pay_back_orders(self, engine: Promotions, row: PromotionRedemption) -> None:
        """A contract: the orders that paid the full fee while the use was held. Orders from
        now on get the discount at once."""
        from app.commissions.models import MarketCommission
        from app.commissions.service import EARNED_ONWARD
        from app.market.deal_models import MarketContract

        contract = await self.db.get_one(MarketContract, row.deal_id)
        bps = await contract_fee_bps(self.db, contract)
        until = ensure_utc(row.window_ends_at) if row.window_ends_at else utc_now()
        orders = await self.db.scalars(
            sa.select(MarketCommission)
            .where(
                MarketCommission.contract_id == row.deal_id,
                MarketCommission.state.in_(EARNED_ONWARD),
                MarketCommission.earned_at >= row.created_at,
                MarketCommission.earned_at < until,
            )
            .order_by(MarketCommission.earned_at)
        )
        total = 0
        for order in orders:
            total += discount_of(
                order.commission_paisa + order.bonus_paisa,
                bps,
                row.to_bps,
                row.reserved_paisa - total,
            )
        if total:
            row.consumed_paisa = total
            await engine.write(LedgerKind.CONSUME, row, total, "review")
            await engine.credit(row, total)
        if total == row.reserved_paisa or until <= utc_now():
            await engine.finish(row)


async def end_finished(db: AsyncSession, now: datetime) -> int:
    """Promotions whose last day has passed."""
    rows = (
        await db.scalars(
            sa.select(Promotion)
            .where(
                Promotion.status.in_([_S.ACTIVE, _S.PAUSED, _S.EXHAUSTED]),
                Promotion.valid_to <= now,
            )
            .with_for_update(skip_locked=True)
        )
    ).all()
    for row in rows:
        row.status = _S.ENDED
    await db.flush()
    return len(rows)
