"""Free samples ("SEEDING", WP-M2.4, spec §3.2).

A creator asks for a sample of a listing whose terms allow samples, giving the
shipping details **with consent**. They are stored vault-encrypted and shown to
nobody: the seller decides on the district and the note. Approval creates a
zero-value order with channel ``SEEDING`` in the seller's shop (delivery fee
and COD 0), which the seller ships like any other order; it counts toward no
revenue and no order count, its costs still count (spec §6.3). The encrypted
copy is cleared once the request is decided: from then on only the order holds
the address, in the seller's own shop.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.ids import new_id
from app.market.contracts import ContractService, contract_event
from app.market.deal_models import (
    ContractStatus,
    MarketContract,
    MarketSampleRequest,
    Party,
    SampleState,
)
from app.market.terms import TermsV1
from app.orders.models import Order, OrderChannel
from app.orders.parser.districts import DISTRICTS

__all__ = ["SampleService"]


def _context(request_id: uuid.UUID) -> str:
    return f"market_sample:{request_id}"


class SampleService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self._db = db
        self._settings = settings
        self._contracts = ContractService(db, settings)

    def _vault(self) -> Any:
        from app.api.deps import get_vault

        return get_vault(self._settings)

    async def requests(self, *, state: str | None = None) -> list[MarketSampleRequest]:
        stmt = sa.select(MarketSampleRequest)
        if state:
            stmt = stmt.where(MarketSampleRequest.state == state)
        return list(
            (
                await self._db.scalars(
                    stmt.order_by(MarketSampleRequest.created_at.desc()).limit(200)
                )
            ).all()
        )

    async def get(self, request_id: uuid.UUID) -> MarketSampleRequest:
        row = await self._db.get(MarketSampleRequest, request_id)
        if row is None:
            raise NotFoundError("Sample request not found")
        return row

    async def request(
        self,
        creator_tenant_id: uuid.UUID,
        listing_id: uuid.UUID,
        *,
        name: str,
        phone: str,
        address: str,
        district: str,
        consent: bool,
        note: str | None,
    ) -> MarketSampleRequest:
        from app.common.phone import try_normalize_bd_phone

        if not consent:
            raise ValidationError(
                "Agree to share your address with the seller",
                details={"field": "consent", "reason": "required"},
                message_bn="বিক্রেতার সাথে ঠিকানা শেয়ার করতে সম্মতি দিন",
            )
        listing = await self._contracts.listing(listing_id)
        await self._contracts.require_open(listing)
        await self._contracts.require_not_self(listing.tenant_id, creator_tenant_id)
        await self._contracts.require_ready(creator_tenant_id)
        contract = await self._db.scalar(
            sa.select(MarketContract).where(
                MarketContract.listing_id == listing.id,
                MarketContract.creator_tenant_id == creator_tenant_id,
                MarketContract.status == ContractStatus.ACTIVE,
            )
        )
        terms = (
            TermsV1.model_validate(contract.terms_snapshot)
            if contract is not None
            else await self._contracts.listing_terms(listing)
        )
        if terms is None or not terms.samples_allowed:
            raise ConflictError(
                "This deal does not offer samples",
                details={"reason": "samples_off"},
                message_bn="এই ডিলে স্যাম্পল দেওয়া হয় না",
            )
        normalized = try_normalize_bd_phone(phone)
        if normalized is None:
            raise ValidationError(
                "A valid Bangladeshi mobile number is required",
                details={"field": "phone", "reason": "format"},
            )
        clean_name = " ".join(name.split())[:80]
        clean_address = " ".join(address.split())[:300]
        if len(clean_name) < 2 or len(clean_address) < 8:
            raise ValidationError(
                "Write your name and full address",
                details={"field": "address", "reason": "required"},
                message_bn="আপনার নাম ও পূর্ণ ঠিকানা লিখুন",
            )
        if district not in DISTRICTS:
            raise ValidationError(
                "Pick a district", details={"field": "district", "reason": "unknown"}
            )
        pending = await self._db.scalar(
            sa.select(MarketSampleRequest.id).where(
                MarketSampleRequest.listing_id == listing.id,
                MarketSampleRequest.creator_tenant_id == creator_tenant_id,
                MarketSampleRequest.state == SampleState.PENDING,
            )
        )
        if pending is not None:
            raise ConflictError(
                "You already asked for a sample of this deal",
                details={"reason": "already_requested"},
                message_bn="এই ডিলের স্যাম্পল আপনি আগেই চেয়েছেন",
            )
        request_id = new_id()
        shipping = json.dumps(
            {
                "name": clean_name,
                "phone": normalized.national,
                "address": clean_address,
                "district": district,
            },
            ensure_ascii=False,
        )
        row = MarketSampleRequest(
            id=request_id,
            seller_tenant_id=listing.tenant_id,
            creator_tenant_id=creator_tenant_id,
            listing_id=listing.id,
            contract_id=contract.id if contract is not None else None,
            state=SampleState.PENDING,
            shipping_enc=self._vault().encrypt(shipping, context=_context(request_id)),
            district=district,
            consent_at=utc_now(),
            note=" ".join((note or "").split())[:300] or None,
        )
        self._db.add(row)
        await self._db.flush()
        await contract_event(
            self._db,
            "SAMPLE_REQUESTED",
            seller_tenant_id=listing.tenant_id,
            actor=Party.CREATOR,
            listing_id=listing.id,
            sample_request_id=row.id,
            creator_tenant_id=creator_tenant_id,
        )
        return row

    async def approve(
        self, seller_tenant_id: uuid.UUID, request_id: uuid.UUID, *, user_id: uuid.UUID
    ) -> tuple[MarketSampleRequest, Order]:
        from app.api.deps import get_hasher
        from app.customers.service import CustomerService
        from app.orders.service import OrderDraft, OrderItemDraft, OrderService

        row = await self.get(request_id)
        if row.seller_tenant_id != seller_tenant_id:
            raise NotFoundError("Sample request not found")
        if row.state != SampleState.PENDING or row.shipping_enc is None:
            raise ConflictError("This request was already decided", details={"reason": "decided"})
        listing = await self._contracts.listing(row.listing_id)
        shipping = json.loads(self._vault().decrypt(row.shipping_enc, context=_context(row.id)))
        profile = await self._contracts.profile(row.creator_tenant_id)
        handle = profile.handle if profile is not None else None
        variant_id = uuid.UUID(listing.variant_ids[0]) if listing.variant_ids else None
        orders = OrderService(
            self._db,
            customers=CustomerService(
                self._db, hasher=get_hasher(self._settings), vault=self._vault()
            ),
        )
        order, _duplicates = await orders.create(
            OrderDraft(
                phone=shipping["phone"],
                customer_name=shipping["name"],
                address=shipping["address"],
                district=shipping["district"],
                items=[
                    OrderItemDraft(
                        product_id=listing.product_id,
                        quantity=1,
                        unit_price_paisa=0,
                        variant_id=variant_id,
                    )
                ],
                cod_amount_paisa=0,
                delivery_fee_paisa=0,
                note=f"Creator sample · @{handle}" if handle else "Creator sample",
                channel=OrderChannel.SEEDING,
            ),
            check_duplicates=False,
        )
        row.state = SampleState.APPROVED
        row.order_id = order.id
        row.shipping_enc = None
        row.decided_by_user_id = user_id
        row.decided_at = utc_now()
        await self._db.flush()
        await contract_event(
            self._db,
            "SAMPLE_APPROVED",
            seller_tenant_id=seller_tenant_id,
            actor=Party.SELLER,
            listing_id=row.listing_id,
            sample_request_id=row.id,
            creator_tenant_id=row.creator_tenant_id,
        )
        return row, order

    async def decline(
        self,
        seller_tenant_id: uuid.UUID,
        request_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        reason: str | None,
    ) -> MarketSampleRequest:
        row = await self.get(request_id)
        if row.seller_tenant_id != seller_tenant_id:
            raise NotFoundError("Sample request not found")
        if row.state != SampleState.PENDING:
            raise ConflictError("This request was already decided", details={"reason": "decided"})
        row.state = SampleState.DECLINED
        row.shipping_enc = None
        row.decided_by_user_id = user_id
        row.decided_at = utc_now()
        row.decline_reason = " ".join((reason or "").split())[:200] or None
        await self._db.flush()
        await contract_event(
            self._db,
            "SAMPLE_DECLINED",
            seller_tenant_id=seller_tenant_id,
            actor=Party.SELLER,
            listing_id=row.listing_id,
            sample_request_id=row.id,
            creator_tenant_id=row.creator_tenant_id,
        )
        return row

    async def withdraw(
        self, creator_tenant_id: uuid.UUID, request_id: uuid.UUID
    ) -> MarketSampleRequest:
        row = await self.get(request_id)
        if row.creator_tenant_id != creator_tenant_id:
            raise NotFoundError("Sample request not found")
        if row.state != SampleState.PENDING:
            raise ConflictError("This request was already decided", details={"reason": "decided"})
        row.state = SampleState.WITHDRAWN
        row.shipping_enc = None
        row.decided_at = utc_now()
        await self._db.flush()
        return row
