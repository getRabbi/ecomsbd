"""The commission state machine (V5 spec §3.6, WP-M3.3/M3.4).

State-driven, not event-counting: :meth:`CommissionService.sync` reads the
attributed order and its parcels as they are now and moves each commission
forward. ``market.order_outcome`` (fanned out at enqueue, WP-M0.4) calls it,
so a replayed, late or out-of-order event changes nothing that is already
right, and an attribution made after the parcel moved catches up at once.

| From | When | To |
|---|---|---|
| — | attribution | TRACKED (expected quote, an estimate) |
| TRACKED | parcel BOOKED or later | PENDING |
| TRACKED/PENDING | order cancelled; parcel CANCELLED/RETURNED/LOST/DAMAGED/FAILED | VOID |
| PENDING | DELIVERED, or PARTIAL_DELIVERED with item quantities | EARNED (``compute()``, hold) |
| EARNED/RELEASABLE | return after delivery, before release | VOID ``POST_DELIVERY_RETURN`` |
| EARNED | hold over, not frozen, no integrity hold | RELEASABLE (release job) |
| released or later | return after release | unchanged + a CLAWBACK adjustment |
| RELEASABLE | DIRECT: weekly statement (WP-M4.2) | STATEMENTED → SETTLED |
| RELEASABLE | ESCROW: release journal (WP-M4.3) | RELEASED → PAID_OUT |

Money (WP-M4): the release job fixes each commission's settlement mode when it
becomes RELEASABLE (§3.9: a mode switch affects later releases only). In ESCROW
the expected cost is reserved at PENDING, given back on VOID, and released at
RELEASABLE; clawbacks and dispute adjustments are applied to the ledger at once.
In DIRECT they stay OPEN until the next weekly statement takes them off.

Every move is a ``market_commission_transitions`` row with a unique business
key (a replay inserts nothing) and bumps ``version`` under a row lock. Amounts
come only from :func:`app.commissions.engine.compute` with the attribution's
frozen terms, and never change once EARNED (invariant 4). ML is never asked
(invariant 6). Each move enqueues ``market.commission.changed``.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.attribution.models import AttributionStatus, MarketOrderAttribution
from app.commissions.engine import CommissionQuote, Line, ListingScope, compute
from app.commissions.hold import hold_for
from app.commissions.integrity import (
    CUSTOMER_BURST,
    RETURN_ANOMALY,
    SELF_PURCHASE,
    customer_burst,
    return_anomaly,
    self_purchase,
)
from app.commissions.models import (
    OPEN_STATES,
    RELEASED_STATES,
    UNRELEASED_STATES,
    AdjustmentDirection,
    CommissionState,
    MarketCommission,
    MarketCommissionAdjustment,
    MarketCommissionTransition,
)
from app.common.outbox import OutboxTopic, enqueue
from app.consignments.models import Consignment, ConsignmentItem, ConsignmentStatus
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.fees.rates import contract_fee_bps
from app.market.deal_models import MarketContract
from app.market.models import MarketListing
from app.market.terms import TermsV1
from app.orders.models import Order, OrderItem, OrderStatus
from app.promotions.engine import Promotions

__all__ = [
    "EARNED_ONWARD",
    "CommissionService",
    "commissions_release",
    "parcel_commission_cost",
]

log = get_logger(__name__)

#: States whose amounts are earned (they count as a cost of the sale).
EARNED_ONWARD = (*UNRELEASED_STATES, *RELEASED_STATES)
_MOVING = frozenset(
    {
        ConsignmentStatus.BOOKED,
        ConsignmentStatus.PICKED_UP,
        ConsignmentStatus.IN_TRANSIT,
        ConsignmentStatus.OUT_FOR_DELIVERY,
    }
)
_FAILED = frozenset(
    {
        ConsignmentStatus.CANCELLED,
        ConsignmentStatus.RETURNED,
        ConsignmentStatus.LOST,
        ConsignmentStatus.DAMAGED,
        ConsignmentStatus.FAILED,
    }
)
_RETURNING = frozenset(
    {
        ConsignmentStatus.RETURN_REQUESTED,
        ConsignmentStatus.RETURNING,
        ConsignmentStatus.RETURNED,
    }
)
RELEASE_BATCH = 500


async def parcel_commission_cost(db: AsyncSession, consignment_id: uuid.UUID) -> tuple[int, int]:
    """``(commission + bonus, platform fee)`` an EARNED-or-later commission adds to
    one parcel's costs, less any clawback (the creator gave it back)."""
    rows = (
        await db.execute(
            sa.select(
                MarketCommission.commission_paisa,
                MarketCommission.bonus_paisa,
                MarketCommission.fee_paisa,
                MarketCommission.id,
            ).where(
                MarketCommission.consignment_id == consignment_id,
                MarketCommission.state.in_(EARNED_ONWARD),
            )
        )
    ).all()
    if not rows:
        return 0, 0
    commission = sum(int(r[0]) + int(r[1]) for r in rows)
    fee = sum(int(r[2]) for r in rows)
    adjusted = (
        await db.execute(
            sa.select(
                MarketCommissionAdjustment.direction,
                sa.func.coalesce(sa.func.sum(MarketCommissionAdjustment.amount_paisa), 0),
                sa.func.coalesce(sa.func.sum(MarketCommissionAdjustment.fee_paisa), 0),
            )
            .where(MarketCommissionAdjustment.commission_id.in_([r[3] for r in rows]))
            .group_by(MarketCommissionAdjustment.direction)
        )
    ).all()
    for direction, amount, adjusted_fee in adjusted:
        sign = -1 if direction == AdjustmentDirection.DEBIT_CREATOR else 1
        commission += sign * int(amount)
        fee += sign * int(adjusted_fee)
    return max(0, commission), max(0, fee)


def _month_start(now: datetime) -> datetime:
    local = now + timedelta(hours=6)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=6)


class CommissionService:
    def __init__(self, db: AsyncSession, settings: Settings, *, actor: str = "SYSTEM") -> None:
        self._db = db
        self._settings = settings
        self._actor = actor

    # ---------------------------------------------------------------- reads ---

    async def _lines(self, order_id: uuid.UUID) -> list[Line]:
        items = (
            await self._db.scalars(
                sa.select(OrderItem)
                .where(OrderItem.order_id == order_id)
                .order_by(OrderItem.position)
            )
        ).all()
        return [
            Line(
                key=str(item.id),
                product_id=str(item.product_id) if item.product_id else None,
                variant_id=str(item.variant_id) if item.variant_id else None,
                unit_price_paisa=item.unit_price_paisa,
                quantity=item.quantity,
                discount_paisa=item.discount_paisa,
            )
            for item in items
        ]

    async def _listing(self, listing_id: uuid.UUID) -> MarketListing | None:
        with allow_cross_tenant("market commission: the listing's product and category"):
            return await self._db.get(MarketListing, listing_id)

    @staticmethod
    def _scope(listing: MarketListing | None) -> ListingScope:
        if listing is None:
            return ListingScope(product_id="-")
        return ListingScope(
            product_id=str(listing.product_id), variant_ids=tuple(listing.variant_ids or ())
        )

    async def _month_count(self, contract_id: uuid.UUID, exclude: uuid.UUID, now: datetime) -> int:
        return int(
            await self._db.scalar(
                sa.select(sa.func.count())
                .select_from(MarketCommission)
                .where(
                    MarketCommission.contract_id == contract_id,
                    MarketCommission.state.in_(EARNED_ONWARD),
                    MarketCommission.earned_at >= _month_start(now),
                    MarketCommission.id != exclude,
                )
            )
            or 0
        )

    async def _new_customer(self, order: Order, delivered_at: datetime | None) -> bool:
        if order.customer_id is None:
            return False
        stmt = (
            sa.select(Consignment.id)
            .join(Order, Order.id == Consignment.order_id)
            .where(
                Order.tenant_id == order.tenant_id,
                Order.customer_id == order.customer_id,
                Order.id != order.id,
                Consignment.status.in_(
                    (ConsignmentStatus.DELIVERED, ConsignmentStatus.PARTIAL_DELIVERED)
                ),
            )
            .limit(1)
        )
        if delivered_at is not None:
            stmt = stmt.where(Consignment.delivered_at < delivered_at)
        return (await self._db.scalar(stmt)) is None

    async def _quote(
        self,
        commission: MarketCommission,
        attribution: MarketOrderAttribution,
        order: Order,
        delivered: dict[str, int],
        *,
        delivered_at: datetime | None,
    ) -> CommissionQuote:
        terms = TermsV1.model_validate(attribution.terms_snapshot)
        listing = await self._listing(attribution.listing_id)
        now = utc_now()
        contract = await self._db.get(MarketContract, commission.contract_id)
        if contract is None:
            raise LookupError(f"commission {commission.id} without its contract")
        return compute(
            terms,
            await self._lines(order.id),
            delivered,
            scope=self._scope(listing),
            order_discount_paisa=order.discount_paisa,
            delivered_in_month_before=await self._month_count(
                commission.contract_id, commission.id, now
            ),
            is_new_customer=await self._new_customer(order, delivered_at),
            fee_bps=await contract_fee_bps(self._db, contract),
            tds_bps=self._settings.market_creator_tds_bps,
        )

    # --------------------------------------------------------------- create ---

    async def create_for(
        self, attribution: MarketOrderAttribution, order: Order
    ) -> MarketCommission:
        """The TRACKED commission of a new attribution, with its expected quote."""
        lines = await self._lines(order.id)
        commission = MarketCommission(
            seller_tenant_id=attribution.seller_tenant_id,
            creator_tenant_id=attribution.creator_tenant_id,
            attribution_id=attribution.id,
            contract_id=attribution.contract_id,
            order_id=order.id,
            state=CommissionState.TRACKED,
            terms_version=attribution.terms_version,
            version=1,
            expected_quote={},
            explain=[],
        )
        self._db.add(commission)
        await self._db.flush()
        everything = {line.key: line.quantity for line in lines}
        expected = await self._quote(commission, attribution, order, everything, delivered_at=None)
        commission.expected_quote = {**expected.as_dict(), "estimate": True}
        await self._transition(
            commission, None, CommissionState.TRACKED, "ATTRIBUTED", key="create"
        )
        now = utc_now()
        if await self_purchase(
            self._db, customer_id=order.customer_id, creator_tenant_id=attribution.creator_tenant_id
        ):
            await self._void(commission, SELF_PURCHASE)
        elif await customer_burst(
            self._db,
            customer_id=order.customer_id,
            creator_tenant_id=attribution.creator_tenant_id,
            now=now,
        ):
            commission.integrity_hold = True
            commission.integrity_reason = CUSTOMER_BURST
        await self._db.flush()
        return commission

    # ----------------------------------------------------------------- sync ---

    async def sync(self, order_id: uuid.UUID) -> None:
        """Bring the order's commissions in line with its parcels (idempotent)."""
        attribution = await self._db.scalar(
            sa.select(MarketOrderAttribution).where(
                MarketOrderAttribution.active_order_id == order_id,
                MarketOrderAttribution.status == AttributionStatus.ACTIVE,
            )
        )
        if attribution is None:
            return
        order = await self._db.get(Order, order_id)
        if order is None:
            return
        commissions = list(
            (
                await self._db.scalars(
                    sa.select(MarketCommission)
                    .where(MarketCommission.attribution_id == attribution.id)
                    .order_by(MarketCommission.created_at)
                    .with_for_update()
                )
            ).all()
        )
        consignments = list(
            (
                await self._db.scalars(
                    sa.select(Consignment)
                    .where(Consignment.order_id == order.id)
                    .order_by(Consignment.created_at)
                )
            ).all()
        )
        if order.status == OrderStatus.CANCELLED:
            for commission in commissions:
                if commission.state in OPEN_STATES:
                    await self._void(commission, "ORDER_CANCELLED")
        for consignment in consignments:
            found: MarketCommission | None = next(
                (c for c in commissions if c.consignment_id == consignment.id), None
            )
            if found is None:
                found = next(
                    (c for c in commissions if c.consignment_id is None and c.state in OPEN_STATES),
                    None,
                )
                if found is None:
                    status = ConsignmentStatus(consignment.status)
                    if (
                        status in (ConsignmentStatus.NOT_BOOKED, ConsignmentStatus.CANCELLED)
                        or order.status == OrderStatus.CANCELLED
                    ):
                        continue
                    # A rebooked parcel after a cancelled one: a fresh commission.
                    found = await self.create_for(attribution, order)
                    commissions.append(found)
                    if found.state == CommissionState.VOID:
                        continue
                found.consignment_id = consignment.id
            commission = found
            await self._apply(commission, attribution, order, consignment)
        if consignments:
            latest = consignments[-1]
            attribution.last_consignment_status = latest.status
            if attribution.locked_at is None and any(
                ConsignmentStatus(c.status) in _MOVING
                or (ConsignmentStatus(c.status).is_terminal and c.booked_at is not None)
                for c in consignments
            ):
                # §3.4: decided at create/confirm, locked once a parcel is booked.
                attribution.locked_at = utc_now()
        await self._db.flush()

    async def _apply(
        self,
        commission: MarketCommission,
        attribution: MarketOrderAttribution,
        order: Order,
        consignment: Consignment,
    ) -> None:
        status = ConsignmentStatus(consignment.status)
        state = CommissionState(commission.state)
        if state == CommissionState.VOID:
            return
        delivered_before = consignment.delivered_at is not None
        if status in _RETURNING and delivered_before:
            await self._post_delivery_return(commission, consignment, order)
            return
        if status in _FAILED:
            if state in OPEN_STATES:
                await self._void(commission, f"CONSIGNMENT_{status.value}")
                await self._profit(consignment)
            return
        if status in _MOVING:
            if state == CommissionState.TRACKED:
                await self._transition(
                    commission, state, CommissionState.PENDING, "BOOKED", key=str(consignment.id)
                )
            return
        if status in (ConsignmentStatus.DELIVERED, ConsignmentStatus.PARTIAL_DELIVERED):
            if state == CommissionState.TRACKED:
                await self._transition(
                    commission, state, CommissionState.PENDING, "BOOKED", key=str(consignment.id)
                )
                state = CommissionState.PENDING
            if state != CommissionState.PENDING:
                return
            delivered = await self._delivered(order, consignment, status)
            if delivered is None:
                if commission.pending_reason != "PARTIAL_ITEMS_UNKNOWN":
                    commission.pending_reason = "PARTIAL_ITEMS_UNKNOWN"
                    await self._event(commission, state, state, "PARTIAL_ITEMS_UNKNOWN")
                return
            quote = await self._quote(
                commission, attribution, order, delivered, delivered_at=consignment.delivered_at
            )
            if quote.void_reason:
                await self._void(commission, quote.void_reason)
                await self._profit(consignment)
                return
            await self._earn(commission, attribution, order, consignment, quote)

    async def _delivered(
        self, order: Order, consignment: Consignment, status: ConsignmentStatus
    ) -> dict[str, int] | None:
        """Delivered units per order line, or ``None`` when a partial delivery
        has no item quantities yet (§3.5: never guessed)."""
        items = (
            await self._db.scalars(
                sa.select(ConsignmentItem).where(ConsignmentItem.consignment_id == consignment.id)
            )
        ).all()
        delivered = {str(item.order_item_id): item.qty_delivered for item in items}
        if status == ConsignmentStatus.PARTIAL_DELIVERED:
            if consignment.needs_quantity_resolution or not any(delivered.values()):
                return None
            return delivered
        if items and any(delivered.values()):
            return delivered
        if items:
            return {str(item.order_item_id): item.qty_shipped for item in items}
        # DELIVERED with no items: every unit of the order (§3.5).
        return {line.key: line.quantity for line in await self._lines(order.id)}

    async def _earn(
        self,
        commission: MarketCommission,
        attribution: MarketOrderAttribution,
        order: Order,
        consignment: Consignment,
        quote: CommissionQuote,
    ) -> None:
        terms = TermsV1.model_validate(attribution.terms_snapshot)
        listing = await self._listing(attribution.listing_id)
        hold = await hold_for(
            self._db,
            self._settings,
            category=listing.category if listing else "",
            district=order.delivery_district,
        )
        if terms.hold_days_override is not None:
            hold = max(hold, terms.hold_days_override)
        delivered_at = consignment.delivered_at or utc_now()
        discount, promotion_id = await Promotions(self._db, self._settings).take(
            commission.contract_id,
            commission.id,
            quote.commission_paisa + quote.bonus_paisa,
            bps=quote.fee_bps,
        )
        commission.base_paisa = quote.base_paisa
        commission.rate_bps = quote.rate_bps
        commission.commission_paisa = quote.commission_paisa
        commission.bonus_paisa = quote.bonus_paisa
        commission.fee_bps = quote.fee_bps
        commission.fee_paisa = quote.fee_paisa - discount
        commission.fee_discount_paisa = discount
        commission.promotion_id = promotion_id
        commission.tds_paisa = quote.tds_paisa
        commission.net_to_creator_paisa = quote.net_to_creator_paisa
        commission.seller_cost_paisa = quote.seller_cost_paisa - discount
        offer = [{"step": "fee_discount", "amount_paisa": discount}] if discount else []
        commission.explain = [*quote.explain, *offer, {"step": "hold", "days": hold}]
        commission.hold_days = hold
        commission.hold_until = delivered_at + timedelta(days=hold)
        commission.earned_at = utc_now()
        commission.pending_reason = None
        if not commission.integrity_hold and await return_anomaly(
            self._db,
            seller_tenant_id=commission.seller_tenant_id,
            creator_tenant_id=commission.creator_tenant_id,
        ):
            commission.integrity_hold = True
            commission.integrity_reason = RETURN_ANOMALY
        await self._transition(
            commission,
            CommissionState.PENDING,
            CommissionState.EARNED,
            "DELIVERED"
            if consignment.status == ConsignmentStatus.DELIVERED
            else "PARTIAL_DELIVERED",
            key=str(consignment.id),
        )
        await self._profit(consignment)

    async def _post_delivery_return(
        self, commission: MarketCommission, consignment: Consignment, order: Order
    ) -> None:
        state = CommissionState(commission.state)
        if state in OPEN_STATES or state in UNRELEASED_STATES:
            await self._void(commission, "POST_DELIVERY_RETURN")
            await self._profit(consignment)
        elif state in RELEASED_STATES:
            await self.clawback(commission, "POST_DELIVERY_RETURN")
            await self._profit(consignment)

    # ---------------------------------------------------------- transitions ---

    async def _transition(
        self,
        commission: MarketCommission,
        from_state: CommissionState | None,
        to_state: CommissionState,
        reason: str,
        *,
        key: str,
    ) -> bool:
        business_key = f"mkt-c:{commission.id}:{to_state}:{key}"[:200]
        exists = await self._db.scalar(
            sa.select(MarketCommissionTransition.id).where(
                MarketCommissionTransition.business_key == business_key
            )
        )
        if exists is not None:
            return False
        if from_state is not None and commission.state != from_state:
            raise ConflictError("The commission changed meanwhile", details={"reason": "version"})
        commission.state = to_state
        if from_state is not None:
            commission.version += 1
        now = utc_now()
        if to_state == CommissionState.RELEASABLE:
            commission.releasable_at = now
        if to_state == CommissionState.VOID:
            commission.voided_at = now
        self._db.add(
            MarketCommissionTransition(
                seller_tenant_id=commission.seller_tenant_id,
                creator_tenant_id=commission.creator_tenant_id,
                commission_id=commission.id,
                from_state=str(from_state) if from_state else None,
                to_state=str(to_state),
                reason_code=reason,
                actor=self._actor,
                business_key=business_key,
                amounts={
                    "commission_paisa": commission.commission_paisa,
                    "bonus_paisa": commission.bonus_paisa,
                    "fee_paisa": commission.fee_paisa,
                    "net_to_creator_paisa": commission.net_to_creator_paisa,
                },
                occurred_at=now,
            )
        )
        await self._db.flush()
        await self._money(commission, to_state)
        await self._event(commission, from_state, to_state, reason)
        return True

    async def move(
        self,
        commission: MarketCommission,
        from_state: CommissionState,
        to_state: CommissionState,
        reason: str,
        *,
        key: str,
    ) -> bool:
        """A money-side move (statements, ESCROW release, payouts, disputes)."""
        return await self._transition(commission, from_state, to_state, reason, key=key)

    async def _money(self, commission: MarketCommission, to_state: CommissionState) -> None:
        """ESCROW: reserve the estimate at PENDING and top it up to the actual
        cost at EARNED (a shortfall stays marked); give it back on VOID (WP-M4.3)."""
        if to_state == CommissionState.VOID and commission.reserved_paisa > 0:
            from app.market_ledger.escrow import EscrowService

            await EscrowService(self._db, self._settings, actor=self._actor).unreserve(commission)
        elif to_state in (CommissionState.PENDING, CommissionState.EARNED):
            from app.market_ledger.models import SettlementMode
            from app.market_ledger.modes import settlement_mode_for

            mode = await settlement_mode_for(self._db, self._settings, commission.seller_tenant_id)
            if mode == SettlementMode.ESCROW:
                from app.market_ledger.escrow import EscrowService

                await EscrowService(self._db, self._settings, actor=self._actor).reserve(commission)

    async def _void(self, commission: MarketCommission, reason: str) -> None:
        state = CommissionState(commission.state)
        if state == CommissionState.VOID:
            return
        commission.void_reason = reason
        await self._offer_back(commission)
        await self._transition(commission, state, CommissionState.VOID, reason, key=reason)

    async def _offer_back(self, commission: MarketCommission) -> None:
        """The fee is not charged after all, so its discount was not used either."""
        if commission.fee_discount_paisa:
            await Promotions(self._db, self._settings).give_back(
                commission.contract_id, commission.id, commission.fee_discount_paisa
            )

    async def clawback(
        self, commission: MarketCommission, reason: str, *, kind: str = "CLAWBACK"
    ) -> MarketCommissionAdjustment | None:
        """A return after release: the creator owes the commission back from their
        next money (never pulled from their bank, §3.6). The state stays."""
        key = f"mkt-adj:{commission.id}:{kind}:{reason}"[:200]
        if (
            await self._db.scalar(
                sa.select(MarketCommissionAdjustment.id).where(
                    MarketCommissionAdjustment.business_key == key
                )
            )
            is not None
        ):
            return None
        row = MarketCommissionAdjustment(
            seller_tenant_id=commission.seller_tenant_id,
            creator_tenant_id=commission.creator_tenant_id,
            commission_id=commission.id,
            kind=kind,
            direction=AdjustmentDirection.DEBIT_CREATOR,
            amount_paisa=commission.commission_paisa + commission.bonus_paisa,
            fee_paisa=commission.fee_paisa,
            state="OPEN",
            reason_code=reason,
            business_key=key,
        )
        self._db.add(row)
        await self._db.flush()
        await self._offer_back(commission)
        await self._apply_now(row, commission)
        state = CommissionState(commission.state)
        await self._event(commission, state, state, f"CLAWBACK:{reason}")
        return row

    async def _apply_now(
        self, adjustment: MarketCommissionAdjustment, commission: MarketCommission
    ) -> None:
        """ESCROW: post it now. DIRECT: the next weekly statement applies it."""
        from app.market_ledger.models import SettlementMode

        if commission.settlement_mode == SettlementMode.ESCROW:
            from app.market_ledger.escrow import EscrowService

            await EscrowService(self._db, self._settings, actor=self._actor).apply_adjustment(
                adjustment, commission
            )

    async def adjust(
        self,
        commission: MarketCommission,
        *,
        direction: AdjustmentDirection,
        amount_paisa: int,
        reason: str,
        dispute_id: uuid.UUID,
    ) -> MarketCommissionAdjustment | None:
        """A dispute outcome in money (§3.11): a new adjustment row, never an
        edit of the commission (invariant 4). No platform fee on it."""
        if amount_paisa <= 0:
            return None
        key = f"mkt-adj:{commission.id}:DISPUTE:{dispute_id}"[:200]
        if (
            await self._db.scalar(
                sa.select(MarketCommissionAdjustment.id).where(
                    MarketCommissionAdjustment.business_key == key
                )
            )
            is not None
        ):
            return None
        row = MarketCommissionAdjustment(
            seller_tenant_id=commission.seller_tenant_id,
            creator_tenant_id=commission.creator_tenant_id,
            commission_id=commission.id,
            kind="DISPUTE",
            direction=direction,
            amount_paisa=amount_paisa,
            fee_paisa=0,
            state="OPEN",
            reason_code=reason[:40],
            business_key=key,
            dispute_id=dispute_id,
        )
        self._db.add(row)
        await self._db.flush()
        await self._apply_now(row, commission)
        if commission.consignment_id is not None:
            parcel = await self._db.get(Consignment, commission.consignment_id)
            if parcel is not None:
                await self._profit(parcel)
        state = CommissionState(commission.state)
        await self._event(commission, state, state, f"ADJUSTED:{reason}")
        return row

    async def _event(
        self,
        commission: MarketCommission,
        from_state: CommissionState | None,
        to_state: CommissionState,
        reason: str,
    ) -> None:
        await enqueue(
            self._db,
            OutboxTopic.MARKET_COMMISSION_CHANGED,
            {
                "commission_id": str(commission.id),
                "order_id": str(commission.order_id),
                "contract_id": str(commission.contract_id),
                "from": str(from_state) if from_state else None,
                "to": str(to_state),
                "reason": reason,
            },
            tenant_id=commission.seller_tenant_id,
        )

    async def _profit(self, consignment: Consignment) -> None:
        """§6.4: a new profit revision when a commission is EARNED, VOID or adjusted."""
        if not ConsignmentStatus(consignment.status).is_terminal:
            return
        from app.profit.service import ProfitService

        try:
            await ProfitService(self._db).snapshot(
                consignment.id, reason="Creator commission changed"
            )
        except (ConflictError, NotFoundError):  # pragma: no cover - a parcel still moving
            log.info("profit revision skipped", extra={"consignment_id": str(consignment.id)})

    # --------------------------------------------------------- support side ---

    async def release_due(self, now: datetime | None = None, *, limit: int = RELEASE_BATCH) -> int:
        """EARNED → RELEASABLE once the hold is over (§3.6; every 15 minutes)."""
        now = now or utc_now()
        rows = (
            await self._db.scalars(
                sa.select(MarketCommission)
                .where(
                    MarketCommission.state == CommissionState.EARNED,
                    MarketCommission.hold_until <= now,
                    MarketCommission.frozen.is_(False),
                    MarketCommission.integrity_hold.is_(False),
                )
                .order_by(MarketCommission.hold_until)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        ).all()
        from app.market_ledger.escrow import EscrowService
        from app.market_ledger.models import SettlementMode
        from app.market_ledger.modes import settlement_mode_for

        escrow = EscrowService(self._db, self._settings, actor=self._actor)
        modes: dict[uuid.UUID, SettlementMode] = {}
        moved = 0
        for commission in rows:
            seller = commission.seller_tenant_id
            if seller not in modes:
                modes[seller] = await settlement_mode_for(self._db, self._settings, seller)
            commission.settlement_mode = str(modes[seller])
            changed = await self._transition(
                commission,
                CommissionState.EARNED,
                CommissionState.RELEASABLE,
                "HOLD_ENDED",
                key="hold",
            )
            moved += int(changed)
            if not changed:
                continue
            if modes[seller] == SettlementMode.ESCROW:
                await escrow.release(commission)
            elif commission.reserved_paisa > 0:
                await escrow.unreserve(commission)
        # ESCROW releases that waited for the seller's money, retried each run.
        waiting = (
            await self._db.scalars(
                sa.select(MarketCommission)
                .where(
                    MarketCommission.state == CommissionState.RELEASABLE,
                    MarketCommission.settlement_mode == SettlementMode.ESCROW,
                    MarketCommission.frozen.is_(False),
                    MarketCommission.integrity_hold.is_(False),
                )
                .order_by(MarketCommission.releasable_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for commission in waiting:
            await escrow.release(commission)
        return moved

    async def clear_integrity(self, commission_id: uuid.UUID) -> MarketCommission:
        commission = await self._db.get(MarketCommission, commission_id)
        if commission is None:
            raise NotFoundError("Commission not found")
        commission.integrity_hold = False
        await self._db.flush()
        state = CommissionState(commission.state)
        await self._event(commission, state, state, "INTEGRITY_CLEARED")
        return commission

    async def void_by_support(self, commission_id: uuid.UUID, reason: str) -> MarketCommission:
        commission = await self._db.get(MarketCommission, commission_id)
        if commission is None:
            raise NotFoundError("Commission not found")
        state = CommissionState(commission.state)
        if state in RELEASED_STATES:
            await self.clawback(commission, reason, kind="SUPPORT")
        else:
            await self._void(commission, reason)
        return commission


async def commissions_release(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Spec §8 ``commissions_release``: every 15 minutes, bounded batches."""
    from app.core.config import get_settings
    from app.db.session import system_session

    async with system_session("market: commission release") as db:
        moved = await CommissionService(db, get_settings()).release_due()
    log.info("market commissions released", extra={"releasable": moved})
    return {"releasable": moved}


async def consume_outcome(session: AsyncSession, outcome: Any) -> None:
    """The ``market.order_outcome`` consumer (installed below)."""
    from app.core.config import get_settings

    await CommissionService(session, get_settings()).sync(outcome.order_id)


def _install() -> None:
    from app.market.jobs import set_outcome_consumer

    set_outcome_consumer(consume_outcome)


_install()
