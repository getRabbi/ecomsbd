"""Attribution (V5 WP-M3.1, spec §3.4).

Candidates come from where the order was made:

* the composer's "Creator code" field, the draft review field, the landing
  form (``CODE``, origin FIELD) and the customer's chat text (``CODE``,
  origin TEXT) — matched only against **this seller's** active promo codes;
* the landing form's link (``LANDING``) and a Messenger ``ref`` on the chat
  identity (``REF_LINK``, behind ``market_messenger_ref_enabled``);
* the seller picking a creator (``SELLER_TAG``).

Each is checked for eligibility (the code is ACTIVE on an ACTIVE contract; a
click was made while its contract was ACTIVE, within that contract's window;
the contract is this seller's) and handed to :func:`app.attribution.rules.decide`.
The chosen contract's terms at this moment are frozen on the attribution; the
TRACKED commission follows in the same transaction. Once a parcel is booked
the attribution is locked; only support (or a dispute outcome) revokes it.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.attribution.codes import detect_codes, normalize_code
from app.attribution.models import (
    AttributionMethod,
    AttributionStatus,
    ClaimState,
    MarketAttributionClaim,
    MarketOrderAttribution,
)
from app.attribution.rules import FIELD, TEXT, Candidate, Decision, decide
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.market.contracts import terms_at
from app.market.deal_models import (
    ContractStatus,
    MarketContract,
    MarketLinkClick,
    MarketPromoCode,
    MarketTrackingLink,
    Party,
)
from app.market.retention import click_evidence
from app.market.terms import TermsV1
from app.orders.models import Order, OrderItem, OrderStatus

__all__ = [
    "MARKET_LANDING_ACCOUNT",
    "AttributionService",
    "active_codes",
    "customer_discount_paisa",
    "has_active_attribution",
]

#: ``account_ref`` of the landing form's hidden capture connection.
MARKET_LANDING_ACCOUNT = "market-landing"


async def has_active_attribution(
    session: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID
) -> bool:
    """The one indexed lookup the enqueue-time fan-out makes (WP-M0.4 seam)."""
    found = await session.scalar(
        sa.select(MarketOrderAttribution.id)
        .where(
            MarketOrderAttribution.active_order_id == order_id,
            MarketOrderAttribution.seller_tenant_id == tenant_id,
        )
        .limit(1)
    )
    return found is not None


async def active_codes(db: AsyncSession, seller_tenant_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """This seller's active promo codes → contract id (ACTIVE contracts only)."""
    rows = (
        (
            await db.execute(
                sa.select(MarketPromoCode.code, MarketContract.id)
                .join(MarketContract, MarketContract.id == MarketPromoCode.contract_id)
                .where(
                    MarketPromoCode.seller_tenant_id == seller_tenant_id,
                    MarketPromoCode.disabled_at.is_(None),
                    MarketContract.status == ContractStatus.ACTIVE,
                )
            )
        )
        .tuples()
        .all()
    )
    return dict(rows)


def customer_discount_paisa(
    terms: TermsV1, items: list[Any], *, product_id: uuid.UUID, variant_ids: list[str]
) -> int:
    """The shopper's discount a code gives (``customer_discount_bps`` of the
    eligible lines), applied through the existing COD rule by the caller."""
    if terms.customer_discount_bps <= 0:
        return 0
    eligible = 0
    for item in items:
        price = int(getattr(item, "unit_price_paisa", 0) or 0)
        qty = int(getattr(item, "quantity", 0) or 0)
        same = getattr(item, "product_id", None) == product_id and (
            not variant_ids or str(getattr(item, "variant_id", None)) in variant_ids
        )
        if terms.scope == "WHOLE_ORDER" or same:
            eligible += max(0, price * qty)
    return eligible * terms.customer_discount_bps // 10_000


class AttributionService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    # ---------------------------------------------------------------- reads ---

    async def active_for_order(self, order_id: uuid.UUID) -> MarketOrderAttribution | None:
        return await self._db.scalar(
            sa.select(MarketOrderAttribution).where(
                MarketOrderAttribution.active_order_id == order_id
            )
        )

    # ----------------------------------------------------------- candidates ---

    async def code_candidates(
        self,
        seller_tenant_id: uuid.UUID,
        *,
        field_code: str | None = None,
        text: str | None = None,
        text_codes: list[str] | None = None,
    ) -> list[Candidate]:
        codes = await active_codes(self._db, seller_tenant_id)
        if not codes:
            return []
        windows = await self._windows(set(codes.values()))
        found: list[Candidate] = []
        if field_code:
            code = normalize_code(field_code)
            if code in codes:
                found.append(
                    Candidate(
                        AttributionMethod.CODE,
                        codes[code],
                        origin=FIELD,
                        window_days=windows.get(codes[code], 7),
                        evidence={"code": code, "where": "FIELD"},
                    )
                )
        seen = {c.evidence.get("code") for c in found}
        text_hits = detect_codes(text, frozenset(codes)) if text else []
        for position, code in enumerate(text_codes or []):
            text_hits.append((normalize_code(code), position))
        for code, position in text_hits:
            if code in codes and code not in seen:
                seen.add(code)
                found.append(
                    Candidate(
                        AttributionMethod.CODE,
                        codes[code],
                        origin=TEXT,
                        position=position,
                        window_days=windows.get(codes[code], 7),
                        evidence={"code": code, "where": "TEXT"},
                    )
                )
        return found

    async def _windows(self, contract_ids: set[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not contract_ids:
            return {}
        rows = (
            await self._db.scalars(
                sa.select(MarketContract).where(MarketContract.id.in_(contract_ids))
            )
        ).all()
        return {
            row.id: TermsV1.model_validate(row.terms_snapshot).attribution_window_days
            for row in rows
        }

    async def link_candidate(
        self,
        seller_tenant_id: uuid.UUID,
        link_code: str,
        *,
        clicked_at: datetime,
        method: AttributionMethod,
    ) -> Candidate | None:
        """A LANDING / REF_LINK token, valid when its contract was ACTIVE at the click."""
        link = await self._db.scalar(
            sa.select(MarketTrackingLink).where(
                MarketTrackingLink.code == link_code.upper(),
                MarketTrackingLink.seller_tenant_id == seller_tenant_id,
            )
        )
        if link is None or link.contract_id is None:
            return None  # V6: a hire's own link, without a commission (hire_orders)
        contract = await self._db.get(MarketContract, link.contract_id)
        if contract is None or not self._active_at(contract, clicked_at):
            return None
        _version, snapshot = terms_at(contract, clicked_at)
        window_days = TermsV1.model_validate(snapshot).attribution_window_days
        return Candidate(
            method,
            contract.id,
            origin=method,
            clicked_at=clicked_at,
            window_days=window_days,
            evidence={
                "link_code": link.code,
                "clicked_at": clicked_at.isoformat(),
                # WP-M7.1 follow-up D1: the click itself (time, hashed address,
                # browser family, bot flag), so the evidence outlives the click
                # row (pruned after MARKET_RETENTION_CLICK_DAYS); None = none on
                # record.
                "click": click_evidence(await self._last_click(link.id, clicked_at, window_days)),
            },
        )

    async def _last_click(
        self, link_id: uuid.UUID, at: datetime, window_days: int
    ) -> MarketLinkClick | None:
        """The click that brought the shopper: the last one on the link up to
        ``at`` (a human one when there is one) within the window."""
        stmt = (
            sa.select(MarketLinkClick)
            .where(
                MarketLinkClick.link_id == link_id,
                MarketLinkClick.clicked_at <= at + timedelta(minutes=5),
                MarketLinkClick.clicked_at >= at - timedelta(days=window_days),
            )
            .order_by(MarketLinkClick.is_bot, MarketLinkClick.clicked_at.desc())
            .limit(1)
        )
        return await self._db.scalar(stmt)

    @staticmethod
    def _active_at(contract: MarketContract, at: datetime) -> bool:
        if contract.started_at > at:
            return False
        if contract.status == ContractStatus.ACTIVE:
            return True
        # A click made while ACTIVE stays valid for the window after the end.
        return (
            contract.ended_at is not None and contract.ended_at > at and contract.paused_at is None
        )

    async def tag_candidate(self, seller_tenant_id: uuid.UUID, contract_id: uuid.UUID) -> Candidate:
        contract = await self._db.get(MarketContract, contract_id)
        if (
            contract is None
            or contract.seller_tenant_id != seller_tenant_id
            or contract.status != ContractStatus.ACTIVE
        ):
            raise NotFoundError("No active contract with that creator")
        return Candidate(
            AttributionMethod.SELLER_TAG, contract.id, origin="TAG", evidence={"by": "SELLER"}
        )

    # --------------------------------------------------------------- attach ---

    async def attach(
        self,
        order: Order,
        candidates: list[Candidate],
        *,
        decision: Decision | None = None,
    ) -> MarketOrderAttribution | None:
        """Decide (rule v1) and record the order's one attribution, with its
        TRACKED commission. An order that already has one keeps it."""
        existing = await self.active_for_order(order.id)
        if existing is not None:
            return existing
        if order.channel == "SEEDING" or order.status == OrderStatus.CANCELLED:
            return None
        now = utc_now()
        decision = decision or decide(candidates, order_at=order.created_at or now)
        if decision is None:
            return None
        contract = await self._db.get(MarketContract, decision.contract_id)
        if contract is None or contract.seller_tenant_id != order.tenant_id:
            return None
        version, snapshot = terms_at(contract, now)
        items = (
            await self._db.scalars(
                sa.select(OrderItem)
                .where(OrderItem.order_id == order.id)
                .order_by(OrderItem.position)
            )
        ).all()
        attribution = MarketOrderAttribution(
            seller_tenant_id=contract.seller_tenant_id,
            creator_tenant_id=contract.creator_tenant_id,
            order_id=order.id,
            active_order_id=order.id,
            contract_id=contract.id,
            listing_id=contract.listing_id,
            method=str(decision.method),
            evidence=dict(decision.candidate.evidence),
            rule_version=decision.rule_version,
            status=AttributionStatus.ACTIVE,
            terms_version=version,
            terms_snapshot=snapshot,
            order_number=order.order_number,
            order_created_at=order.created_at or now,
            district=order.delivery_district,
            items_summary=[{"name": item.product_name, "qty": item.quantity} for item in items],
            item_revenue_paisa=sum(
                max(0, item.unit_price_paisa * item.quantity - item.discount_paisa)
                for item in items
            ),
        )
        self._db.add(attribution)
        await self._db.flush()
        from app.commissions.service import CommissionService

        commissions = CommissionService(self._db, self._settings)
        await commissions.create_for(attribution, order)
        await commissions.sync(order.id)
        return attribution

    async def attach_from_composer(
        self, order: Order, creator_code: str | None
    ) -> MarketOrderAttribution | None:
        if not creator_code:
            return None
        candidates = await self.code_candidates(order.tenant_id, field_code=creator_code)
        return await self._attach_or_hire(order, candidates, codes=[creator_code])

    async def _attach_or_hire(
        self,
        order: Order,
        candidates: list[Candidate],
        *,
        codes: list[str | None],
        link: tuple[str, datetime] | None = None,
    ) -> MarketOrderAttribution | None:
        """V5 attribution, else the V6 hire whose code or link brought the order."""
        attribution = await self.attach(order, candidates)
        if attribution is None:
            from app.hires.tracking import record_order

            await record_order(
                self._db,
                self._settings,
                order,
                codes=[normalize_code(c) for c in codes if c],
                link=link,
            )
        return attribution

    async def attach_from_draft(
        self, draft: Any, order: Order, *, creator_code: str | None
    ) -> MarketOrderAttribution | None:
        """On draft confirm, in the same transaction (§3.4, WP-M3.1)."""
        from app.chat_orders.models import ChatIdentity
        from app.common.feature_flags import FeatureFlagService, FlagKey

        field = creator_code or draft.attribution_code
        candidates = await self.code_candidates(
            order.tenant_id,
            field_code=field,
            text_codes=[draft.promo_code] if draft.promo_code else None,
        )
        link_code = draft.attribution_link_code
        link: tuple[str, datetime] | None = None
        if link_code:
            identity = await self._db.get(ChatIdentity, draft.identity_id)
            clicked_at = identity.ref_at if identity is not None else None
            landing = identity is not None and identity.account_ref == MARKET_LANDING_ACCOUNT
            if clicked_at is not None and (
                landing
                or await FeatureFlagService(self._db).is_enabled(
                    FlagKey.MARKET_MESSENGER_REF_ENABLED
                )
            ):
                candidate = await self.link_candidate(
                    order.tenant_id,
                    link_code,
                    clicked_at=clicked_at,
                    method=AttributionMethod.LANDING if landing else AttributionMethod.REF_LINK,
                )
                link = (link_code, clicked_at)
                if candidate is not None:
                    candidates.append(candidate)
        return await self._attach_or_hire(
            order, candidates, codes=[field, draft.promo_code], link=link
        )

    async def tag(
        self, seller_tenant_id: uuid.UUID, order_id: uuid.UUID, contract_id: uuid.UUID
    ) -> MarketOrderAttribution:
        """The seller picks the creator (``SELLER_TAG``) before the parcel is booked."""
        order = await self._db.scalar(
            sa.select(Order).where(Order.id == order_id, Order.tenant_id == seller_tenant_id)
        )
        if order is None:
            raise NotFoundError("Order not found")
        if await self.active_for_order(order.id) is not None:
            raise ConflictError(
                "This order already counts for a creator",
                details={"reason": "attributed"},
                message_bn="এই অর্ডারটি আগেই একজন ক্রিয়েটরের নামে আছে",
            )
        if await self._booked(order.id):
            raise ConflictError(
                "The parcel is already booked; ask support to change it",
                details={"reason": "locked"},
                message_bn="পার্সেল বুক হয়ে গেছে; বদলাতে সাপোর্টকে বলুন",
            )
        candidate = await self.tag_candidate(seller_tenant_id, contract_id)
        attribution = await self.attach(order, [candidate])
        if attribution is None:
            raise ConflictError(
                "This order cannot be attributed", details={"reason": "not_eligible"}
            )
        return attribution

    async def _booked(self, order_id: uuid.UUID) -> bool:
        from app.consignments.models import Consignment

        return (
            await self._db.scalar(
                sa.select(Consignment.id)
                .where(Consignment.order_id == order_id, Consignment.booked_at.is_not(None))
                .limit(1)
            )
        ) is not None

    # --------------------------------------------------------------- claims ---

    async def claim(
        self,
        creator_tenant_id: uuid.UUID,
        *,
        contract_id: uuid.UUID,
        order_number: str,
        note: str | None,
    ) -> MarketAttributionClaim:
        contract = await self._db.get(MarketContract, contract_id)
        if contract is None or contract.creator_tenant_id != creator_tenant_id:
            raise NotFoundError("Contract not found")
        number = " ".join(order_number.split()).upper()[:40]
        if len(number) < 3:
            raise ValidationError(
                "Write the seller's order number",
                details={"field": "order_number", "reason": "required"},
            )
        pending = await self._db.scalar(
            sa.select(MarketAttributionClaim.id).where(
                MarketAttributionClaim.contract_id == contract.id,
                MarketAttributionClaim.order_number == number,
                MarketAttributionClaim.state == ClaimState.PENDING,
            )
        )
        if pending is not None:
            raise ConflictError(
                "You already claimed this order", details={"reason": "already_claimed"}
            )
        row = MarketAttributionClaim(
            seller_tenant_id=contract.seller_tenant_id,
            creator_tenant_id=creator_tenant_id,
            contract_id=contract.id,
            order_number=number,
            note=" ".join((note or "").split())[:500] or None,
            state=ClaimState.PENDING,
        )
        self._db.add(row)
        await self._db.flush()
        await self._claim_event(row, "CLAIM_SUBMITTED", Party.CREATOR, contract.listing_id)
        return row

    async def decide_claim(
        self,
        seller_tenant_id: uuid.UUID,
        claim_id: uuid.UUID,
        *,
        approve: bool,
        user_id: uuid.UUID,
        reason: str | None,
    ) -> MarketAttributionClaim:
        claim = await self._db.get(MarketAttributionClaim, claim_id)
        if claim is None or claim.seller_tenant_id != seller_tenant_id:
            raise NotFoundError("Claim not found")
        if claim.state != ClaimState.PENDING:
            raise ConflictError("This claim was already decided", details={"reason": "decided"})
        contract = await self._db.get(MarketContract, claim.contract_id)
        if contract is None:
            raise NotFoundError("Contract not found")
        if approve:
            order = await self._db.scalar(
                sa.select(Order).where(
                    Order.tenant_id == seller_tenant_id, Order.order_number == claim.order_number
                )
            )
            if order is None:
                raise NotFoundError("No order with that number")
            if await self.active_for_order(order.id) is not None:
                raise ConflictError(
                    "That order already counts for a creator", details={"reason": "attributed"}
                )
            if order.created_at < contract.started_at:
                raise ConflictError(
                    "That order was made before the deal started",
                    details={"reason": "before_contract"},
                )
            attribution = await self.attach(
                order,
                [],
                decision=Decision(
                    Candidate(
                        AttributionMethod.CLAIM,
                        contract.id,
                        origin="CLAIM",
                        evidence={"claim_id": str(claim.id)},
                    )
                ),
            )
            if attribution is None:
                raise ConflictError(
                    "That order cannot be attributed", details={"reason": "not_eligible"}
                )
            claim.attribution_id = attribution.id
            claim.state = ClaimState.APPROVED
        else:
            claim.state = ClaimState.DECLINED
            claim.decline_reason = " ".join((reason or "").split())[:200] or None
        claim.decided_by_user_id = user_id
        claim.decided_at = utc_now()
        await self._db.flush()
        await self._claim_event(
            claim,
            "CLAIM_APPROVED" if approve else "CLAIM_DECLINED",
            Party.SELLER,
            contract.listing_id,
        )
        return claim

    async def _claim_event(
        self, claim: MarketAttributionClaim, event: str, actor: Party, listing_id: uuid.UUID
    ) -> None:
        from app.market.contracts import contract_event

        await contract_event(
            self._db,
            event,
            seller_tenant_id=claim.seller_tenant_id,
            actor=actor,
            listing_id=listing_id,
            claim_id=claim.id,
            creator_tenant_id=claim.creator_tenant_id,
        )

    # --------------------------------------------------------------- revoke ---

    async def revoke(
        self,
        attribution_id: uuid.UUID,
        *,
        reason: str,
        actor: str = "SUPPORT",
        reattribute_to: uuid.UUID | None = None,
    ) -> tuple[MarketOrderAttribution, MarketOrderAttribution | None]:
        """Support / dispute only (§3.4): REVOKED + optionally a new attribution."""
        from app.commissions.models import MarketCommission
        from app.commissions.service import CommissionService

        attribution = await self._db.get(MarketOrderAttribution, attribution_id)
        if attribution is None:
            raise NotFoundError("Attribution not found")
        if attribution.status != AttributionStatus.ACTIVE:
            raise ConflictError("Already revoked", details={"reason": "revoked"})
        attribution.status = AttributionStatus.REVOKED
        attribution.active_order_id = None
        attribution.revoked_reason = reason[:40]
        attribution.revoked_by = actor[:60]
        attribution.revoked_at = utc_now()
        await self._db.flush()
        commissions = CommissionService(self._db, self._settings, actor=actor)
        rows = (
            await self._db.scalars(
                sa.select(MarketCommission).where(MarketCommission.attribution_id == attribution.id)
            )
        ).all()
        for row in rows:
            await commissions.void_by_support(row.id, "ATTRIBUTION_REVOKED")
        replacement = None
        if reattribute_to is not None:
            order = await self._db.get(Order, attribution.order_id)
            contract = await self._db.get(MarketContract, reattribute_to)
            if order is None or contract is None or contract.seller_tenant_id != order.tenant_id:
                raise NotFoundError("Contract not found")
            replacement = await self.attach(
                order,
                [],
                decision=Decision(
                    Candidate(
                        AttributionMethod(attribution.method),
                        contract.id,
                        origin="SUPPORT",
                        evidence={"by": actor, "replaces": str(attribution.id)},
                    )
                ),
            )
        return attribution, replacement

    # ---------------------------------------------------- Messenger ref ---

    @staticmethod
    def record_ref(identity: Any, ref: str | None, at: datetime) -> bool:
        """Store a Messenger ``ref`` (a link code) on the chat identity.

        The caller checks ``market_messenger_ref_enabled``; the live Meta path is
        ``BLOCKED: META_OFFICIAL_PATH_REQUIRED`` until app review.
        """
        code = (ref or "").strip().upper()
        if not code or len(code) > 64:
            return False
        identity.ref_token = code
        identity.ref_at = at
        return True


def _install() -> None:
    from app.market.hooks import set_attribution_lookup

    set_attribution_lookup(has_active_attribution)


_install()
