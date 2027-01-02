"""Order endpoints (master spec section 39).

``POST /v1/orders`` creates an order and **does not book a courier**. Booking is
a separate explicit action that ships in Phase C. Section 62.17 is the reason:
an external courier create is irreversible, so it never happens as a side effect
of saving a record.
"""

from __future__ import annotations

import uuid
from typing import Annotated

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import selectinload

from app.api.deps import (
    DbSession,
    SettingsDep,
    TenantPrincipal,
    get_hasher,
    get_vault,
    require_permission,
)
from app.api.v1.commerce_schemas import (
    DuplicateCandidateResponse,
    DuplicateCheckResponse,
    OrderCreatePayload,
    OrderCreateResponse,
    OrderDetailResponse,
    OrderItemResponse,
    OrderResponse,
    OrderUpdatePayload,
    ParsedItemResponse,
    ParsePricing,
    ParseReaderResponse,
    ParseRequest,
    ParseResponse,
)
from app.chat_orders.service import price_pasted
from app.common.audit import AuditAction, record_audit
from app.common.pagination import Page, decode_cursor
from app.confirmations.service import start_for_new_order
from app.consignments.models import Consignment, ConsignmentStatus
from app.core.clock import utc_now
from app.core.errors import ErrorCode, ValidationError
from app.customers.service import CustomerService
from app.orders.desk import Desk, desk_clause
from app.orders.duplicates import DuplicateCheck
from app.orders.models import Order, OrderStatus
from app.orders.parser.enhanced import (
    EnhancedOrderParser,
    ai_reading_on,
    build_ai_parse_client,
    last_address_lookup,
)
from app.orders.service import OrderDraft, OrderItemDraft, OrderService
from app.tenants.roles import Permission

router = APIRouter(prefix="/orders", tags=["orders"])


async def _orders(db: DbSession, settings: SettingsDep) -> OrderService:
    customers = CustomerService(db, hasher=get_hasher(settings), vault=get_vault(settings))
    return OrderService(db, customers=customers)


OrderServiceDep = Annotated[OrderService, Depends(_orders)]


def _to_response(order: Order) -> OrderResponse:
    return OrderResponse.model_validate(order, from_attributes=True)


def _to_detail(order: Order) -> OrderDetailResponse:
    return OrderDetailResponse(
        **_to_response(order).model_dump(),
        items=[
            OrderItemResponse(
                id=item.id,
                product_id=item.product_id,
                product_name=item.product_name,
                sku=item.sku,
                variant_label=item.variant_label,
                variant_id=item.variant_id,
                quantity=item.quantity,
                unit_price_paisa=item.unit_price_paisa,
                unit_cost_snapshot_paisa=item.unit_cost_snapshot_paisa,
                discount_paisa=item.discount_paisa,
                line_total_paisa=item.line_total_paisa,
                note=item.note,
            )
            for item in order.items
        ],
        source_text=order.source_text,
        estimated_item_cost_paisa=order.estimated_item_cost_paisa,
        review_hold=(order.metadata_json or {}).get("review_hold"),
    )


def _to_duplicate_response(check: DuplicateCheck) -> DuplicateCheckResponse:
    return DuplicateCheckResponse(
        possible_duplicate=check.possible_duplicate,
        message=check.message,
        window_hours=check.window_hours,
        candidates=[
            DuplicateCandidateResponse(
                order_id=candidate.order_id,
                order_number=candidate.order_number,
                status=str(candidate.status),
                cod_amount_paisa=candidate.cod_amount_paisa,
                hours_ago=candidate.hours_ago,
                reasons=[str(reason) for reason in candidate.reasons],
                matching_item_names=list(candidate.matching_item_names),
                is_strong=candidate.is_strong,
            )
            for candidate in check.candidates
        ],
    )


def _to_item_drafts(payload_items: list) -> list[OrderItemDraft]:
    return [
        OrderItemDraft(
            product_id=item.product_id,
            name=item.name,
            quantity=item.quantity,
            unit_price_paisa=item.unit_price_paisa,
            discount_paisa=item.discount_paisa,
            variant_label=item.variant_label,
            note=item.note,
            variant_id=item.variant_id,
        )
        for item in payload_items
    ]


@router.get(
    "",
    response_model=Page[OrderResponse],
    summary="List orders",
    dependencies=[Depends(require_permission(Permission.ORDER_VIEW))],
)
async def list_orders(
    principal: TenantPrincipal,
    orders: OrderServiceDep,
    db: DbSession,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    order_status: Annotated[OrderStatus | None, Query(alias="status")] = None,
    customer_id: Annotated[uuid.UUID | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    via_creator: Annotated[bool, Query()] = False,
    desk: Annotated[Desk | None, Query(description="One step of the Workstation's day")] = None,
) -> Page[OrderResponse]:
    """List orders newest first.

    Search covers the order number, the customer name and an exact phone, with
    Bangla numerals normalised first (master spec section 129).
    """
    rows = await orders.list_orders(
        limit=limit,
        cursor=decode_cursor(cursor) if cursor else None,
        status=order_status,
        customer_id=customer_id,
        search=search,
        via_creator=via_creator,
        where=desk_clause(desk, principal.require_tenant(), utc_now()) if desk else None,
    )
    couriers = await _courier_for_orders(db, [order.id for order in rows])
    creators = await _creator_for_orders(db, [order.id for order in rows])

    def serialize(order: Order) -> OrderResponse:
        response = _to_response(order)
        found = couriers.get(order.id)
        if found is not None:
            response.courier_provider, response.tracking_code, parcel = found
            response.fulfillment_state = _fulfillment_state(parcel)
        response.creator_handle = creators.get(order.id)
        return response

    return Page[OrderResponse].build(rows, limit=limit, serializer=serialize)


async def _creator_for_orders(db: DbSession, order_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """V5 WP-M3.5: the creator handle of each attributed order on the page (one
    bounded query; nothing when no order of the page counts for a creator)."""
    if not order_ids:
        return {}
    from app.attribution.models import MarketOrderAttribution
    from app.creators.models import CreatorProfile
    from app.db.tenancy import allow_cross_tenant

    with allow_cross_tenant("orders list: the handle of the creator an order counts for"):
        rows = (
            await db.execute(
                sa.select(MarketOrderAttribution.order_id, CreatorProfile.handle)
                .join(
                    CreatorProfile,
                    CreatorProfile.tenant_id == MarketOrderAttribution.creator_tenant_id,
                )
                .where(MarketOrderAttribution.active_order_id.in_(order_ids))
            )
        ).all()
    return {order_id: handle for order_id, handle in rows if handle}


async def _courier_for_orders(
    db: DbSession, order_ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[str, str | None, str]]:
    """The courier, tracking code and status of each order's current parcel.

    One bounded query for the whole page rather than a join on the list query
    or a lookup per row: the list query is the hottest read in the product and
    is left exactly as it was, and fifty orders cost one extra round trip
    instead of fifty.

    An order with several consignments — one cancelled, one reshipped — takes
    the newest, which is the parcel a seller means when they ask "where is it?".
    """
    if not order_ids:
        return {}

    rows = (
        await db.execute(
            sa.select(
                Consignment.order_id,
                Consignment.provider,
                Consignment.tracking_code,
                Consignment.status,
                Consignment.created_at,
            )
            .where(Consignment.order_id.in_(order_ids))
            .order_by(Consignment.order_id, Consignment.created_at.desc())
        )
    ).all()

    found: dict[uuid.UUID, tuple[str, str | None, str]] = {}
    for order_id, provider, tracking_code, parcel_status, _created_at in rows:
        # Ordered newest first, so the first row seen for an order is the one
        # that counts and later ones are its history.
        if order_id not in found:
            found[order_id] = (provider, tracking_code, parcel_status)
    return found


def _fulfillment_state(parcel_status: str) -> str:
    """Where the order's parcel is: the newest parcel's own status. A cancelled
    parcel is history (the order can go out again), so it reads as not booked."""
    if parcel_status == str(ConsignmentStatus.CANCELLED):
        return str(ConsignmentStatus.NOT_BOOKED)
    return parcel_status


@router.post(
    "",
    response_model=OrderCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an order",
    dependencies=[Depends(require_permission(Permission.ORDER_WRITE))],
)
async def create_order(
    payload: OrderCreatePayload,
    principal: TenantPrincipal,
    orders: OrderServiceDep,
    db: DbSession,
) -> OrderCreateResponse:
    """Create an order in ``DRAFT``.

    Returns the order together with any duplicate warning. The warning never
    blocks creation (master spec section 9): a customer ordering twice in a day
    is a real workflow, and the seller is the one who can tell the difference.

    No courier is contacted.
    """
    attribution = None
    if payload.creator_code:
        from app.attribution.codes import normalize_code
        from app.attribution.service import AttributionService
        from app.core.config import get_settings
        from app.hires.tracking import hire_codes

        attribution = AttributionService(db, get_settings())
        tenant_id = principal.require_tenant()
        if not await attribution.code_candidates(
            tenant_id, field_code=payload.creator_code
        ) and normalize_code(payload.creator_code) not in await hire_codes(db, tenant_id):
            raise ValidationError(
                "No active creator code like that in this shop",
                details={"field": "creator_code", "reason": "unknown"},
                message_bn="এই শপে এমন কোনো চালু ক্রিয়েটর কোড নেই",
            )
    order, duplicates = await orders.create(
        OrderDraft(
            phone=payload.phone,
            items=_to_item_drafts(payload.items),
            customer_name=payload.customer_name,
            address=payload.address,
            district=payload.district,
            area=payload.area,
            cod_amount_paisa=payload.cod_amount_paisa,
            discount_paisa=payload.discount_paisa,
            delivery_fee_paisa=payload.delivery_fee_paisa,
            note=payload.note,
            source_text=payload.source_text,
            channel=payload.channel,
            client_id=payload.client_id,
        )
    )
    if attribution is not None:
        await attribution.attach_from_composer(order, payload.creator_code)
    await start_for_new_order(db, orders, order, payload.confirmation, actor_id=principal.user_id)
    return OrderCreateResponse(
        order=_to_detail(order),
        duplicate_check=_to_duplicate_response(duplicates) if duplicates else None,
    )


@router.post(
    "/parse",
    response_model=ParseResponse,
    summary="Parse pasted order text",
    dependencies=[Depends(require_permission(Permission.ORDER_WRITE))],
)
async def parse_order_text(
    payload: ParseRequest,
    principal: TenantPrincipal,
    db: DbSession,
    settings: SettingsDep,
) -> ParseResponse:
    """Extract order fields from pasted Messenger or WhatsApp text.

    Deterministic first. With ``ai_parse_enabled`` on for the shop, fields
    that did not come from an explicit label are completed by a model (V4
    WP0.3), within the plan's monthly quota; if the model is unavailable the
    deterministic result comes back with the warning ``AI_PARSE_UNAVAILABLE``.
    Nothing is created or booked; the seller confirms and edits every field
    before saving (master spec section 7.1), and the original text is always
    echoed so a failed parse loses nothing.
    """
    customers = CustomerService(db, hasher=get_hasher(settings), vault=get_vault(settings))

    async def customer_id_for(phone: str) -> uuid.UUID | None:
        customer = await customers.find_by_phone(phone)
        return customer.id if customer is not None else None

    parser = EnhancedOrderParser(
        db,
        settings,
        client=build_ai_parse_client(settings),
        last_address=last_address_lookup(db, customer_id_for),
    )
    tenant_id = principal.require_tenant()
    parsed = await parser.parse(payload.text, tenant_id=tenant_id)
    # Priced like a phone share or extension draft: catalogue match, the COD
    # stated in the chat (never replaced) or the catalogue total + zone charge.
    pasted = await price_pasted(db, tenant_id, parsed)
    return ParseResponse(
        customer_name=parsed.customer_name,
        phones=parsed.phones,
        selected_phone=parsed.selected_phone,
        address=parsed.address,
        district=parsed.district,
        thana=parsed.thana,
        items=[
            ParsedItemResponse(
                name=item.name,
                quantity=item.quantity,
                size=item.size,
                color=item.color,
                unit_price_paisa=item.unit_price_paisa,
                match=line.get("match"),
            )
            for item, line in zip(parsed.items, pasted.items, strict=True)
        ],
        cod_amount_paisa=(
            pasted.cod_amount_paisa
            if parsed.cod_amount_paisa is None and parsed.paid_paisa
            else parsed.cod_amount_paisa
        ),
        paid_paisa=parsed.paid_paisa,
        confirm_cod=parsed.confirm_cod,
        delivery_fee_paisa=parsed.delivery_fee_paisa,
        delivery_included=parsed.delivery_included,
        items_total_paisa=pasted.items_total_paisa,
        calculated_paisa=pasted.calculated_paisa,
        notes=parsed.notes,
        confidence=parsed.confidence,
        parser=parsed.parser,
        warnings=parsed.warnings,
        uncertain_fields=parsed.uncertain_fields,
        needs_phone_selection=parsed.needs_phone_selection,
        is_low_confidence=parsed.is_low_confidence,
        source_text=parsed.source_text,
        pricing=ParsePricing(
            cod_amount_paisa=pasted.cod_amount_paisa,
            cod_source=pasted.cod_source,
            delivery_fee_paisa=pasted.delivery_fee_paisa,
            warnings=sorted(pasted.warnings),
        ),
    )


class DuplicateProbeRequest(BaseModel):
    phone: str = Field(min_length=6, max_length=24)
    cod_amount_paisa: int = Field(ge=0)
    item_names: list[str] = Field(default_factory=list)
    exclude_order_id: uuid.UUID | None = None


@router.post(
    "/check-duplicates",
    response_model=DuplicateCheckResponse,
    summary="Check for a similar recent order",
    dependencies=[Depends(require_permission(Permission.ORDER_VIEW))],
)
async def check_duplicates(
    payload: DuplicateProbeRequest,
    principal: TenantPrincipal,
    orders: OrderServiceDep,
) -> DuplicateCheckResponse:
    """Look for a similar recent order before the seller commits.

    Called while the order form is still open so the warning arrives in time to
    be useful. Advisory only.
    """
    check = await orders.check_duplicates_for(
        phone=payload.phone,
        cod_amount_paisa=payload.cod_amount_paisa,
        item_names=payload.item_names,
        exclude_order_id=payload.exclude_order_id,
    )
    return _to_duplicate_response(check)


@router.get(
    "/parse/reader",
    response_model=ParseReaderResponse,
    summary="Who reads a pasted message for this shop",
    dependencies=[Depends(require_permission(Permission.ORDER_WRITE))],
)
async def parse_reader(
    principal: TenantPrincipal, db: DbSession, settings: SettingsDep
) -> ParseReaderResponse:
    """What the paste box says about AI: on only when ``POST /orders/parse`` may send
    this shop's text to the model (platform flag, the shop's own switch and a provider)."""
    tenant_id = principal.require_tenant()
    return ParseReaderResponse(
        ai=build_ai_parse_client(settings) is not None and await ai_reading_on(db, tenant_id)
    )


@router.get(
    "/{order_id}",
    response_model=OrderDetailResponse,
    summary="Read an order",
    dependencies=[Depends(require_permission(Permission.ORDER_VIEW))],
)
async def get_order(
    order_id: uuid.UUID,
    principal: TenantPrincipal,
    orders: OrderServiceDep,
    db: DbSession,
) -> OrderDetailResponse:
    detail = _to_detail(await orders.get(order_id))
    # The newest parcel, so the order screen can offer "receive the return"
    # without a second round trip. One indexed query.
    parcel = (
        await db.execute(
            sa.select(Consignment)
            .where(Consignment.order_id == order_id)
            .options(selectinload(Consignment.items))
            .order_by(Consignment.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if parcel is not None:
        detail.consignment_id = parcel.id
        detail.consignment_status = parcel.status
        detail.fulfillment_state = _fulfillment_state(parcel.status)
        detail.courier_provider = parcel.provider
        detail.tracking_code = parcel.tracking_code
        detail.return_pending_units = sum(item.qty_return_pending for item in parcel.items)
        if parcel.status == str(ConsignmentStatus.NOT_BOOKED):
            await _booking_problem(db, detail, parcel)
    return detail


async def _booking_problem(db: DbSession, detail: OrderDetailResponse, parcel: Consignment) -> None:
    """Why a NOT_BOOKED parcel was refused, and whether it may be booked again now."""
    from app.couriers import create_refused
    from app.couriers.models import CourierAccount, CourierBookingAttempt

    code = await db.scalar(
        sa.select(CourierBookingAttempt.error_code)
        .where(CourierBookingAttempt.consignment_id == parcel.id)
        .order_by(CourierBookingAttempt.attempt_number.desc())
        .limit(1)
    )
    detail.booking_error_code = code
    if code == str(ErrorCode.COURIER_CREATE_REFUSED):
        account = await db.scalar(
            sa.select(CourierAccount).where(CourierAccount.provider == parcel.provider)
        )
        detail.book_again_allowed = account is not None and not create_refused.is_create_blocked(
            account
        )


@router.delete(
    "/{order_id}/review-hold",
    response_model=OrderDetailResponse,
    summary="Release a workflow's hold for review",
    dependencies=[Depends(require_permission(Permission.ORDER_WRITE))],
)
async def release_review_hold(
    order_id: uuid.UUID,
    principal: TenantPrincipal,
    orders: OrderServiceDep,
    db: DbSession,
) -> OrderDetailResponse:
    """A person reviewed the order. Workflows may book and push it again (V3.7)."""
    order = await orders.get(order_id)
    meta = dict(order.metadata_json or {})
    held = meta.pop("review_hold", None)
    if held is not None:
        order.metadata_json = meta
        await record_audit(
            db,
            AuditAction.ORDER_UPDATED,
            entity_type="order",
            entity_id=order.id,
            context={"review_hold": "RELEASED", "reason": held.get("reason")},
        )
        await db.flush()
    return _to_detail(order)


@router.patch(
    "/{order_id}",
    response_model=OrderDetailResponse,
    summary="Update an order",
    dependencies=[Depends(require_permission(Permission.ORDER_WRITE))],
)
async def update_order(
    order_id: uuid.UUID,
    payload: OrderUpdatePayload,
    principal: TenantPrincipal,
    orders: OrderServiceDep,
) -> OrderDetailResponse:
    """Edit an order, and/or move it to a new status.

    Fields are applied first, then the transition, so a seller can correct an
    order and confirm it in one call. An illegal transition is rejected rather
    than silently ignored.
    """
    has_field_changes = any(
        value is not None
        for value in (
            payload.items,
            payload.cod_amount_paisa,
            payload.discount_paisa,
            payload.delivery_fee_paisa,
            payload.note,
            payload.address,
            payload.district,
            payload.area,
        )
    )

    if has_field_changes:
        await orders.update(
            order_id,
            items=_to_item_drafts(payload.items) if payload.items is not None else None,
            cod_amount_paisa=payload.cod_amount_paisa,
            discount_paisa=payload.discount_paisa,
            delivery_fee_paisa=payload.delivery_fee_paisa,
            note=payload.note,
            address=payload.address,
            district=payload.district,
            area=payload.area,
            expected_version=payload.expected_version,
        )

    if payload.status is not None:
        await orders.transition(order_id, payload.status, reason=payload.cancellation_reason)

    return _to_detail(await orders.get(order_id))


__all__ = ["router"]
