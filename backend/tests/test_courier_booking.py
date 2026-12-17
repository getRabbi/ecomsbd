"""Booking parcels, and recovering the ones whose answer was lost.

Every test here defends a claim that costs a seller real money if it breaks.
The three that matter most:

* an ambiguous create becomes ``BOOKING_UNKNOWN``, never ``FAILED``, and the
  order cannot be booked again from the normal path;
* a bulk request whose answer is lost is **not resent**, and each of its items
  is recoverable independently by its own invoice;
* a 404 from the recovery lookup does not prove the parcel is absent, because
  the provider documents no "not found" response.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.consignments.models import Consignment, ConsignmentStatus
from app.consignments.service import ConsignmentService
from app.core.context import RequestContext, set_context
from app.core.errors import ConflictError
from app.core.security import CredentialVault
from app.couriers.accounts import ConnectRequest, CourierAccountService
from app.couriers.booking import CourierBookingService, merchant_reference_for
from app.couriers.metrics import CourierMetric, metrics_snapshot
from app.couriers.models import (
    BookingAttemptState,
    CourierBookingAttempt,
    CourierEvent,
)
from app.couriers.recovery import BookingRecoveryService, RecoveryOutcome
from app.couriers.registry import CourierAdapterRegistry
from app.couriers.steadfast.adapter import SteadfastAdapter
from app.couriers.steadfast.client import SteadfastClient, SteadfastConfig
from app.couriers.steadfast.errors import SteadfastAmbiguousError
from app.couriers.steadfast.transport import FakeSteadfastTransport
from app.money.models import CodReceivable
from app.money.service import ReceivableService
from app.products.models import Product, StockMovement
from tests.conftest_commerce import create_order, create_product, signed_in_shop
from tests.fixtures.steadfast import bodies
from tests.test_auth_flow import auth_header

# Each test here is about a courier a shop may use, so the kill switches are on.
pytestmark = pytest.mark.usefixtures("courier_flags_on")

API_KEY = "sfk-booking-test-key-abcd"
SECRET_KEY = "sfs-booking-test-secret-wxyz"


async def _no_sleep(_seconds: float) -> None:
    return None


@pytest.fixture
def transport() -> FakeSteadfastTransport:
    return FakeSteadfastTransport()


@pytest.fixture
def registry(transport: FakeSteadfastTransport) -> CourierAdapterRegistry:
    def _factory() -> SteadfastAdapter:
        return SteadfastAdapter(
            SteadfastClient(
                transport,
                config=SteadfastConfig(bulk_chunk_size=2, max_read_retries=0),
                sleep=_no_sleep,
            )
        )

    return CourierAdapterRegistry({"steadfast": _factory})


@pytest.fixture
async def shop(client: AsyncClient, unique_phone: str) -> dict[str, Any]:
    session = await signed_in_shop(client, unique_phone, shop_name="Booking Shop")
    set_context(RequestContext(trace_id="test", tenant_id=uuid.UUID(session["tenant_id"])))
    return session


@pytest.fixture
async def accounts(
    db, settings, registry: CourierAdapterRegistry, transport: FakeSteadfastTransport, shop
) -> CourierAccountService:
    service = CourierAccountService(db, vault=CredentialVault(settings), registry=registry)
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    await service.connect(
        ConnectRequest(provider="steadfast", api_key=API_KEY, secret_key=SECRET_KEY)
    )
    # Committed so this session stops holding a write transaction. On SQLite a
    # second connection — the HTTP client creating orders — would otherwise
    # block on the file lock; on PostgreSQL it is simply tidy.
    await db.commit()
    return service


@pytest.fixture
def booking(db, settings, accounts: CourierAccountService) -> CourierBookingService:
    return CourierBookingService(
        db,
        accounts=accounts,
        consignments=ConsignmentService(db, receivables=ReceivableService(db)),
        vault=CredentialVault(settings),
        settings=settings,
    )


@pytest.fixture
def recovery(db, settings, accounts: CourierAccountService) -> BookingRecoveryService:
    return BookingRecoveryService(
        db,
        accounts=accounts,
        consignments=ConsignmentService(db, receivables=ReceivableService(db)),
        settings=settings,
    )


async def _order(
    client: AsyncClient,
    shop: dict[str, Any],
    *,
    product: dict[str, Any] | None = None,
    quantity: int = 1,
    cod_paisa: int = 125_000,
) -> dict[str, Any]:
    """A bookable order: a real product, a phone number and a delivery address.

    The address matters — booking refuses an order without one before anything
    reaches the provider, which is a separate test.
    """
    if product is None:
        product = await create_product(
            client, shop, name="Booking Item", sku=f"SKU-{uuid.uuid4().hex[:6]}"
        )
    created = await create_order(
        client,
        shop,
        items=[
            {
                "product_id": product["id"],
                "quantity": quantity,
                "unit_price_paisa": cod_paisa // quantity,
            }
        ],
        cod_amount_paisa=cod_paisa,
        address="House 12, Road 3, Mirpur 10, Dhaka",
    )
    return created["order"]


async def _consignment(db, order_id: str) -> Consignment | None:
    return (
        (
            await db.execute(
                sa.select(Consignment).where(Consignment.order_id == uuid.UUID(order_id))
            )
        )
        .scalars()
        .first()
    )


async def _attempts(db, consignment_id: uuid.UUID) -> list[CourierBookingAttempt]:
    return list(
        (
            await db.execute(
                sa.select(CourierBookingAttempt)
                .where(CourierBookingAttempt.consignment_id == consignment_id)
                .order_by(CourierBookingAttempt.attempt_number)
            )
        )
        .scalars()
        .all()
    )


# ------------------------------------------------------------- reference --


def test_the_merchant_reference_is_stable_and_never_reused() -> None:
    """The property the whole recovery model rests on."""
    assert merchant_reference_for("CP-20260911-0042", 1) == "CP-20260911-0042"
    # A *replacement* parcel gets a new reference, so a courier statement
    # naming the original is unambiguously about the original, forever.
    assert merchant_reference_for("CP-20260911-0042", 2) == "CP-20260911-0042-2"
    assert merchant_reference_for("CP-20260911-0042", 3) == "CP-20260911-0042-3"


# ------------------------------------------------------ successful booking --


async def test_a_successful_booking_records_provider_identity(
    client, shop, db, booking, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))

    report = await booking.book(uuid.UUID(order["id"]))

    assert report.booked == 1
    assert report.ambiguous == 0
    item = report.items[0]
    assert item.outcome == str(ConsignmentStatus.BOOKED)
    assert item.merchant_reference == order["order_number"]
    assert item.tracking_code == "TESTAA01"

    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    assert consignment.consignment_status is ConsignmentStatus.BOOKED
    assert consignment.provider_consignment_id == "9900001"
    assert consignment.next_poll_at is not None


async def test_a_successful_booking_moves_stock_and_opens_a_receivable(
    client, shop, db, booking, transport
) -> None:
    """Only a confirmed parcel leaves the shelf."""
    product = await create_product(
        client, shop, name="Stocked", sku=f"SKU-{uuid.uuid4().hex[:6]}", opening_stock=10
    )
    order = await _order(client, shop, product=product, quantity=3, cod_paisa=300_000)
    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))

    await booking.book(uuid.UUID(order["id"]))

    stock = await db.scalar(
        sa.select(Product.stock_on_hand).where(Product.id == uuid.UUID(product["id"]))
    )
    assert stock == 7

    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    receivable = await db.scalar(
        sa.select(CodReceivable).where(CodReceivable.consignment_id == consignment.id)
    )
    assert receivable is not None


async def test_the_booking_attempt_is_persisted_before_the_call(
    client, shop, db, booking, transport
) -> None:
    """The invoice has to survive a crash mid-call, or recovery is impossible."""
    order = await _order(client, shop)
    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))

    await booking.book(uuid.UUID(order["id"]))
    consignment = await _consignment(db, order["id"])
    assert consignment is not None

    attempts = await _attempts(db, consignment.id)
    assert len(attempts) == 1
    assert attempts[0].merchant_reference == order["order_number"]
    assert attempts[0].attempt_state is BookingAttemptState.SUCCEEDED
    assert attempts[0].requested_cod_taka is not None


async def test_the_stored_request_masks_the_customer_phone(
    client, shop, db, booking, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))

    await booking.book(uuid.UUID(order["id"]))

    from app.couriers.models import CourierRawPayload

    payload = (
        (
            await db.execute(
                sa.select(CourierRawPayload).order_by(CourierRawPayload.created_at.desc())
            )
        )
        .scalars()
        .first()
    )
    assert payload is not None
    rendered = str(payload.request_payload)
    assert "****" in rendered
    assert "recipient_email" not in rendered or "[redacted]" in rendered


# -------------------------------------------------------- safe failure ----


async def test_a_rejected_booking_leaves_the_order_bookable(
    client, shop, db, booking, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue(
        "POST", "/create_order", status_code=422, body=bodies.CREATE_VALIDATION_FAILURE
    )

    report = await booking.book(uuid.UUID(order["id"]))

    assert report.failed == 1
    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    assert consignment.consignment_status is ConsignmentStatus.NOT_BOOKED

    # Nothing moved: a refused create created nothing.
    receivable = await db.scalar(
        sa.select(CodReceivable).where(CodReceivable.consignment_id == consignment.id)
    )
    assert receivable is None


async def test_a_safe_failure_may_be_retried_with_the_same_reference(
    client, shop, db, booking, transport
) -> None:
    """The provider said no, so nothing exists under that invoice — reuse it."""
    order = await _order(client, shop)
    transport.enqueue("POST", "/create_order", status_code=422, body="{}")
    await booking.book(uuid.UUID(order["id"]))

    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))
    report = await booking.book(uuid.UUID(order["id"]))

    assert report.booked == 1
    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    attempts = await _attempts(db, consignment.id)
    assert len(attempts) == 2
    assert attempts[0].merchant_reference == attempts[1].merchant_reference


UNAUTHENTICATED = '{"message": "Unauthenticated."}'


async def test_a_create_refused_with_a_working_key_says_the_account_is_the_problem(
    client, shop, db, booking, transport
) -> None:
    """Launch run 18: create 401 while get_balance works → not "reconnect your key"."""
    order = await _order(client, shop)
    transport.enqueue("POST", "/create_order", status_code=401, body=UNAUTHENTICATED)
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    balance_calls = len(transport.calls_to("GET", "/get_balance"))

    report = await booking.book(uuid.UUID(order["id"]))

    (item,) = report.items
    assert report.failed == 1 and item.outcome == "NOT_BOOKED"
    assert item.error_code == "COURIER_CREATE_REFUSED"
    assert "accepts your API key but refused to create this parcel" in (item.message or "")
    assert "Nothing was booked" in (item.message or "")
    assert item.message_bn and "কিছুই বুক হয়নি" in item.message_bn
    assert len(transport.calls_to("GET", "/get_balance")) == balance_calls + 1, "one safe read"
    as_json = report.as_dict()["items"][0]
    assert as_json["message_bn"] == item.message_bn
    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    assert consignment.consignment_status is ConsignmentStatus.NOT_BOOKED


async def _auth_failures(db) -> int:
    """Steadfast auth failures recorded so far (health rows can outlive a test)."""
    from app.common.provider_health import ProviderHealth

    total = await db.scalar(
        sa.select(sa.func.coalesce(sa.func.sum(ProviderHealth.auth_failure_count), 0)).where(
            ProviderHealth.provider == "steadfast"
        )
    )
    return int(total or 0)


async def test_a_refused_key_still_says_reconnect(client, shop, db, booking, transport) -> None:
    """The bad-key path is unchanged: reconnect copy, an auth failure, NEEDS_RECONNECT."""
    order = await _order(client, shop)
    transport.enqueue("POST", "/create_order", status_code=401, body=UNAUTHENTICATED)
    transport.enqueue("GET", "/get_balance", status_code=401, body=UNAUTHENTICATED)
    before = await _auth_failures(db)

    report = await booking.book(uuid.UUID(order["id"]))

    (item,) = report.items
    assert item.error_code == "INVALID_COURIER_CREDENTIALS"
    assert (item.message or "").startswith("Steadfast rejected the API key saved in ecomsbd")
    assert item.message_bn and "আবার যুক্ত করুন" in item.message_bn
    assert await _auth_failures(db) == before + 1, "NEEDS_RECONNECT path, as before"
    account = await booking._accounts.for_provider("steadfast")
    assert account is not None and account.public_view()["status_reason"] is None


@pytest.mark.parametrize(
    "answer",
    ["server-error", "network"],
)
async def test_a_re_check_with_no_answer_is_not_called_a_rejected_key(
    client, shop, db, booking, transport, answer: str
) -> None:
    """Timeout / 5xx / network on the re-check: retryable, nothing marked bad."""
    order = await _order(client, shop)
    transport.enqueue("POST", "/create_order", status_code=401, body=UNAUTHENTICATED)
    if answer == "network":
        transport.enqueue_error("GET", "/get_balance", SteadfastAmbiguousError("read timed out"))
    else:
        transport.enqueue("GET", "/get_balance", status_code=503, body="{}")
    before = await _auth_failures(db)

    report = await booking.book(uuid.UUID(order["id"]))

    (item,) = report.items
    assert item.outcome == "NOT_BOOKED"
    assert item.error_code == "COURIER_CHECK_UNAVAILABLE"
    assert item.message == (
        "Steadfast is not answering right now. Book again in a little while. Nothing was booked."
    )
    assert item.message_bn == ("Steadfast এখন উত্তর দিচ্ছে না। কিছুক্ষণ পর আবার বুক করুন। কিছু বুক হয়নি।")
    from app.core.errors import AppError, ErrorCode

    assert AppError(code=ErrorCode.COURIER_CHECK_UNAVAILABLE).retryable is True
    assert await _auth_failures(db) == before, "not counted against the key"
    account = await booking._accounts.for_provider("steadfast")
    assert account is not None
    view = account.public_view()
    assert view["status"] == "CONNECTED" and not view["needs_reconnect"]
    assert view["status_reason"] is None
    # Retryable: the next booking goes out (and lands).
    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))
    again = await booking.book(uuid.UUID(order["id"]))
    assert again.booked == 1


async def test_other_refusals_skip_the_key_check_and_keep_their_message(
    client, shop, booking, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue(
        "POST", "/create_order", status_code=422, body=bodies.CREATE_VALIDATION_FAILURE
    )
    balance_calls = len(transport.calls_to("GET", "/get_balance"))

    report = await booking.book(uuid.UUID(order["id"]))

    (item,) = report.items
    assert item.error_code != "COURIER_CREATE_REFUSED"
    assert item.message_bn is None
    assert len(transport.calls_to("GET", "/get_balance")) == balance_calls, "no extra read"


async def test_a_bulk_create_refused_with_a_working_key_checks_the_key_once(
    client, shop, booking, transport
) -> None:
    orders = [await _order(client, shop) for _ in range(2)]
    transport.enqueue("POST", "/create_order/bulk-order", status_code=401, body=UNAUTHENTICATED)
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    balance_calls = len(transport.calls_to("GET", "/get_balance"))

    report = await booking.book_bulk([uuid.UUID(o["id"]) for o in orders])

    assert report.failed == 2
    assert {item.error_code for item in report.items} == {"COURIER_CREATE_REFUSED"}
    assert len(transport.calls_to("GET", "/get_balance")) == balance_calls + 1


# ------------------------------------- CREATE_NOT_PERMITTED on the account --


async def _alerts(db) -> list[Any]:
    from app.notifications.models import Notification

    rows = await db.scalars(
        sa.select(Notification)
        .where(Notification.kind == "COURIER_CREATE_NOT_PERMITTED")
        .order_by(Notification.created_at)
    )
    return list(rows)


async def _refuse(client, shop, booking, transport) -> dict[str, Any]:
    order = await _order(client, shop)
    transport.enqueue("POST", "/create_order", status_code=401, body=UNAUTHENTICATED)
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    report = await booking.book(uuid.UUID(order["id"]))
    assert report.items[0].error_code == "COURIER_CREATE_REFUSED"
    # Committed, so the HTTP client creating the next order is not blocked by
    # this session's write lock (SQLite).
    await booking._db.commit()
    return order


async def test_a_create_refused_with_a_working_key_marks_the_account_not_reconnect(
    client, shop, db, booking, transport
) -> None:
    before = await _auth_failures(db)
    order = await _refuse(client, shop, booking, transport)

    account = await booking._accounts.for_provider("steadfast")
    assert account is not None
    view = account.public_view()
    # Credentials stay saved; the status stays CONNECTED; the reason is distinct.
    assert account.has_credentials and view["status"] == "CONNECTED"
    assert not view["needs_reconnect"]
    assert view["status_reason"] == "CREATE_NOT_PERMITTED"
    assert view["book_again_allowed"] is False
    assert "press Check again" in view["status_reason_message"]
    assert view["status_reason_message_bn"] and view["panel_hint_bn"]
    assert view["panel_hint"].startswith("In Steadfast: open the API page")
    assert await _auth_failures(db) == before, "not an auth failure"
    # Recorded on the order's booking attempt.
    attempt = await db.scalar(
        sa.select(CourierBookingAttempt).where(
            CourierBookingAttempt.order_id == uuid.UUID(order["id"])
        )
    )
    assert attempt is not None and attempt.error_code == "COURIER_CREATE_REFUSED"
    # One notification for the centre, routed to Couriers.
    (alert,) = await _alerts(db)
    assert alert.severity == "CRITICAL" and alert.resolved_at is None
    assert alert.entity_type == "courier_account" and alert.entity_id == account.id


async def test_no_automatic_retry_and_book_again_waits_for_check_again(
    client, shop, db, booking, transport
) -> None:
    await _refuse(client, shop, booking, transport)
    creates = len(transport.calls_to("POST", "/create_order"))
    second = await _order(client, shop)

    with pytest.raises(ConflictError) as refused:
        await booking.book(uuid.UUID(second["id"]))
    assert str(refused.value.code) == "COURIER_CREATE_REFUSED"
    assert len(transport.calls_to("POST", "/create_order")) == creates, "nothing sent"

    # The daily key check is not the seller pressing Check again.
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    await booking._accounts.test_connection("steadfast")
    daily = await booking._accounts.for_provider("steadfast")
    assert daily is not None and daily.public_view()["book_again_allowed"] is False

    # "Check again": the key reads, so one booking may go out again.
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    await booking._accounts.test_connection("steadfast", seller_check=True)
    account = await booking._accounts.for_provider("steadfast")
    assert account is not None
    assert account.public_view()["book_again_allowed"] is True
    assert account.public_view()["status_reason"] == "CREATE_NOT_PERMITTED", "not cleared yet"

    # Refused again after the re-check: blocked again, still one alert.
    transport.enqueue("POST", "/create_order", status_code=401, body=UNAUTHENTICATED)
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    report = await booking.book(uuid.UUID(second["id"]))
    assert report.items[0].error_code == "COURIER_CREATE_REFUSED"
    assert account.public_view()["book_again_allowed"] is False
    assert len(await _alerts(db)) == 1, "one push per account per 24 h"


async def test_a_booking_that_lands_after_check_again_clears_the_reason(
    client, shop, db, booking, transport
) -> None:
    order = await _refuse(client, shop, booking, transport)
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    await booking._accounts.test_connection("steadfast", seller_check=True)

    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))
    report = await booking.book(uuid.UUID(order["id"]))

    assert report.booked == 1
    account = await booking._accounts.for_provider("steadfast")
    assert account is not None
    view = account.public_view()
    assert view["status_reason"] is None and view["book_again_allowed"] is True
    (alert,) = await _alerts(db)
    assert alert.resolved_at is not None


async def test_reconnecting_with_a_working_key_allows_book_again(
    client, shop, booking, transport
) -> None:
    await _refuse(client, shop, booking, transport)
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    await booking._accounts.connect(
        ConnectRequest(provider="steadfast", api_key=API_KEY, secret_key=SECRET_KEY)
    )
    account = await booking._accounts.for_provider("steadfast")
    assert account is not None
    assert account.public_view()["book_again_allowed"] is True


async def test_the_create_refused_alert_pushes_at_most_once_per_account_per_day(
    client, shop, db, booking, transport
) -> None:
    from datetime import timedelta

    from app.core.clock import utc_now
    from app.notifications.smart import courier_create_refused_changed

    await _refuse(client, shop, booking, transport)
    account = await booking._accounts.for_provider("steadfast")
    assert account is not None
    now = utc_now()

    async def refused(at, *, still: bool = True) -> int:
        return await courier_create_refused_changed(
            db, account_id=account.id, provider="steadfast", refused=still, now=at
        )

    assert await refused(now + timedelta(hours=1)) == 0, "open, inside the cooldown"
    # Resolved, then refused again the same day: re-opened silently.
    assert await refused(now + timedelta(hours=2), still=False) == 0
    assert await refused(now + timedelta(hours=3)) == 0
    (alert,) = await _alerts(db)
    assert alert.resolved_at is None
    # A day later, still refused: one reminder, i.e. the second push.
    assert await refused(now + timedelta(hours=25)) == 1
    assert len(await _alerts(db)) == 2
    assert await refused(now + timedelta(hours=26)) == 0


async def test_a_bulk_refusal_stops_sending_the_rest_of_the_selection(
    client, shop, booking, transport
) -> None:
    """Chunk size is 2: the first chunk is refused, the second is never sent."""
    orders = [await _order(client, shop) for _ in range(3)]
    transport.enqueue("POST", "/create_order/bulk-order", status_code=401, body=UNAUTHENTICATED)
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    bulk_calls = len(transport.calls_to("POST", "/create_order/bulk-order"))
    single_calls = len(transport.calls_to("POST", "/create_order"))
    balance_calls = len(transport.calls_to("GET", "/get_balance"))

    report = await booking.book_bulk([uuid.UUID(o["id"]) for o in orders])

    assert report.failed == 3 and report.booked == 0
    assert {item.error_code for item in report.items} == {"COURIER_CREATE_REFUSED"}
    assert {item.outcome for item in report.items} == {"NOT_BOOKED"}
    assert len(transport.calls_to("POST", "/create_order/bulk-order")) == bulk_calls + 1
    assert len(transport.calls_to("POST", "/create_order")) == single_calls
    assert len(transport.calls_to("GET", "/get_balance")) == balance_calls + 1


# ------------------------------------------ whose problem is it (health) ----


async def _health_row(db, scope: str) -> Any:
    from app.common.provider_health import ProviderHealth

    return await db.scalar(
        sa.select(ProviderHealth).where(
            ProviderHealth.provider == "steadfast",
            ProviderHealth.capability == "create_single",
            ProviderHealth.scope_key == scope,
        )
    )


async def _platform_auth_failures(db) -> int:
    row = await _health_row(db, "*")
    return int(row.auth_failure_count) if row is not None else 0


async def test_a_refused_key_is_this_shops_problem_not_everyones(
    client, shop, db, booking, transport
) -> None:
    """One seller's bad key used to mark Steadfast NEEDS_RECONNECT for every shop."""
    order = await _order(client, shop)
    transport.enqueue("POST", "/create_order", status_code=401, body=UNAUTHENTICATED)
    transport.enqueue("GET", "/get_balance", status_code=401, body=UNAUTHENTICATED)
    platform_before = await _platform_auth_failures(db)

    report = await booking.book(uuid.UUID(order["id"]))

    assert report.items[0].error_code == "INVALID_COURIER_CREDENTIALS"
    own = await _health_row(db, shop["tenant_id"])
    assert own is not None and own.state == "NEEDS_RECONNECT"
    assert own.breaker_state == "OPEN"
    platform = await _health_row(db, "*")
    assert await _platform_auth_failures(db) == platform_before
    assert platform is None or platform.state != "NEEDS_RECONNECT"

    # This shop's next booking says "reconnect", not "try again shortly", and
    # sends nothing.
    creates = len(transport.calls_to("POST", "/create_order"))
    with pytest.raises(ConflictError) as refused:
        await booking.book(uuid.UUID(order["id"]))
    assert str(refused.value.code) == "COURIER_ACCOUNT_NEEDS_RECONNECT"
    assert "rejected the API key" in str(refused.value)
    assert len(transport.calls_to("POST", "/create_order")) == creates
    bookable = {row.provider: row for row in await booking._accounts.bookable_couriers()}
    assert str(bookable["steadfast"].reason) == "NEEDS_RECONNECT"

    # A key that reads (Check again / reconnect) heals the shop at once.
    transport.enqueue("GET", "/get_balance", body=bodies.BALANCE_OK)
    await booking._accounts.test_connection("steadfast", seller_check=True)
    assert own.state == "HEALTHY" and own.breaker_state == "CLOSED"
    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))
    assert (await booking.book(uuid.UUID(order["id"]))).booked == 1


async def test_an_address_refusal_does_not_count_against_the_courier(
    client, shop, db, booking, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue(
        "POST", "/create_order", status_code=422, body=bodies.CREATE_VALIDATION_FAILURE
    )
    platform = await _health_row(db, "*")
    streak = platform.consecutive_failures if platform is not None else 0
    errors = platform.error_count if platform is not None else 0

    report = await booking.book(uuid.UUID(order["id"]))

    assert report.failed == 1
    platform = await _health_row(db, "*")
    assert (platform.consecutive_failures if platform is not None else 0) == streak
    assert (platform.error_count if platform is not None else 0) == errors
    assert await _health_row(db, shop["tenant_id"]) is None


async def test_a_mistyped_key_in_the_connect_form_marks_nothing(db, accounts, transport) -> None:
    from app.common.provider_health import ProviderHealth
    from app.core.errors import ValidationError

    async def auth_failures() -> int:
        total = await db.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(ProviderHealth.auth_failure_count), 0)).where(
                ProviderHealth.provider == "steadfast"
            )
        )
        return int(total or 0)

    before = await auth_failures()
    transport.enqueue("GET", "/get_balance", status_code=401, body=UNAUTHENTICATED)
    with pytest.raises(ValidationError):
        await accounts.connect(
            ConnectRequest(provider="steadfast", api_key="typo-key-0000", secret_key="typo-sec")
        )
    assert await auth_failures() == before


# ---------------------------------------------------- ambiguous booking ----


async def test_a_lost_answer_becomes_booking_unknown_not_failed(
    client, shop, db, booking, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue_error(
        "POST", "/create_order", SteadfastAmbiguousError("The courier did not answer in time")
    )

    report = await booking.book(uuid.UUID(order["id"]))

    assert report.ambiguous == 1
    assert report.failed == 0
    item = report.items[0]
    assert item.outcome == str(ConsignmentStatus.BOOKING_UNKNOWN)
    assert "আবার বুক করবেন না" in (item.message or "")

    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    assert consignment.consignment_status is ConsignmentStatus.BOOKING_UNKNOWN


async def test_an_ambiguous_booking_moves_no_stock_and_no_money(
    client, shop, db, booking, transport
) -> None:
    """A parcel that may not exist has not left the shelf."""
    product = await create_product(
        client, shop, name="Untouched", sku=f"SKU-{uuid.uuid4().hex[:6]}", opening_stock=10
    )
    order = await _order(client, shop, product=product, quantity=4, cod_paisa=400_000)
    transport.enqueue_error("POST", "/create_order", SteadfastAmbiguousError("lost"))

    await booking.book(uuid.UUID(order["id"]))

    stock = await db.scalar(
        sa.select(Product.stock_on_hand).where(Product.id == uuid.UUID(product["id"]))
    )
    assert stock == 10, "an unconfirmed parcel must not decrement stock"

    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    receivable = await db.scalar(
        sa.select(CodReceivable).where(CodReceivable.consignment_id == consignment.id)
    )
    assert receivable is None


async def test_an_ambiguous_booking_cannot_be_rebooked(
    client, shop, db, booking, transport
) -> None:
    """The whole point. A second parcel would be shipped and billed."""
    order = await _order(client, shop)
    transport.enqueue_error("POST", "/create_order", SteadfastAmbiguousError("lost"))
    await booking.book(uuid.UUID(order["id"]))

    sent_before = len(transport.calls_to("POST", "/create_order"))
    with pytest.raises(ConflictError) as caught:
        await booking.book(uuid.UUID(order["id"]))

    assert "not been confirmed" in str(caught.value)
    assert len(transport.calls_to("POST", "/create_order")) == sent_before
    assert metrics_snapshot().get(
        f"{CourierMetric.DUPLICATE_PREVENTED}{{provider=steadfast,state=BOOKING_UNKNOWN}}"
    )


async def test_an_unexpected_exception_is_treated_as_ambiguous(
    client, shop, db, booking, transport
) -> None:
    """An adapter bug is not evidence that nothing happened."""
    order = await _order(client, shop)

    class _Boom(Exception):
        pass

    transport.enqueue_error("POST", "/create_order", _Boom("kaboom"))  # type: ignore[arg-type]

    report = await booking.book(uuid.UUID(order["id"]))

    assert report.ambiguous == 1


# ----------------------------------------------------------- recovery ----


async def test_recovery_promotes_a_proven_parcel_to_booked(
    client, shop, db, booking, recovery, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue_error("POST", "/create_order", SteadfastAmbiguousError("lost"))
    await booking.book(uuid.UUID(order["id"]))

    # The provider answers about the invoice, which proves the parcel exists.
    transport.enqueue(
        "GET",
        f"/status_by_invoice/{order['order_number']}",
        body=bodies.status_body("in_review"),
    )
    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    attempt = (await _attempts(db, consignment.id))[0]

    result = await recovery.recover(attempt)

    assert result.outcome is RecoveryOutcome.RECOVERED
    assert attempt.attempt_state is BookingAttemptState.RECOVERED
    await db.refresh(consignment)
    assert consignment.consignment_status is ConsignmentStatus.BOOKED
    assert consignment.provider_raw_status == "in_review"


async def test_recovery_opens_the_receivable_it_had_deferred(
    client, shop, db, booking, recovery, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue_error("POST", "/create_order", SteadfastAmbiguousError("lost"))
    await booking.book(uuid.UUID(order["id"]))
    consignment = await _consignment(db, order["id"])
    assert consignment is not None

    transport.enqueue(
        "GET", f"/status_by_invoice/{order['order_number']}", body=bodies.status_body("pending")
    )
    await recovery.recover((await _attempts(db, consignment.id))[0])

    receivable = await db.scalar(
        sa.select(CodReceivable).where(CodReceivable.consignment_id == consignment.id)
    )
    assert receivable is not None, "the parcel is proven to exist, so the money is expected"


async def test_a_404_does_not_prove_the_parcel_is_absent(
    client, shop, db, booking, recovery, transport
) -> None:
    """The document describes no 'not found' body, so absence is unprovable.

    Treating a 404 as "safe to rebook" is the most expensive mistake available
    in this integration, and it would be invisible until the seller was billed
    for two deliveries.
    """
    order = await _order(client, shop)
    transport.enqueue_error("POST", "/create_order", SteadfastAmbiguousError("lost"))
    await booking.book(uuid.UUID(order["id"]))
    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    attempt = (await _attempts(db, consignment.id))[0]

    transport.enqueue(
        "GET", f"/status_by_invoice/{order['order_number']}", status_code=404, body="{}"
    )
    result = await recovery.recover(attempt)

    assert result.outcome is RecoveryOutcome.INCONCLUSIVE
    assert attempt.attempt_state is BookingAttemptState.UNKNOWN
    await db.refresh(consignment)
    assert consignment.consignment_status is ConsignmentStatus.BOOKING_UNKNOWN
    assert attempt.next_recovery_at is not None, "it is asked again, not abandoned"


async def test_a_provider_outage_during_recovery_is_inconclusive(
    client, shop, db, booking, recovery, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue_error("POST", "/create_order", SteadfastAmbiguousError("lost"))
    await booking.book(uuid.UUID(order["id"]))
    consignment = await _consignment(db, order["id"])
    assert consignment is not None

    transport.always(status_code=503, body="{}")
    result = await recovery.recover((await _attempts(db, consignment.id))[0])

    assert result.outcome is RecoveryOutcome.INCONCLUSIVE


async def test_recovery_gives_up_to_a_person_after_the_attempt_budget(
    client, shop, db, booking, recovery, transport, settings
) -> None:
    order = await _order(client, shop)
    transport.enqueue_error("POST", "/create_order", SteadfastAmbiguousError("lost"))
    await booking.book(uuid.UUID(order["id"]))
    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    attempt = (await _attempts(db, consignment.id))[0]

    transport.always(status_code=500, body="{}")
    for _ in range(settings.courier_recovery_max_attempts):
        attempt.next_recovery_at = None
        await recovery.recover(attempt)

    assert attempt.attempt_state is BookingAttemptState.MANUAL_REVIEW
    await db.refresh(consignment)
    # Still unknown. Manual review is not a resolution, it is a queue.
    assert consignment.consignment_status is ConsignmentStatus.BOOKING_UNKNOWN


async def test_a_disconnected_account_does_not_consume_the_attempt_budget(
    client, shop, db, booking, recovery, transport, accounts
) -> None:
    order = await _order(client, shop)
    transport.enqueue_error("POST", "/create_order", SteadfastAmbiguousError("lost"))
    await booking.book(uuid.UUID(order["id"]))
    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    attempt = (await _attempts(db, consignment.id))[0]

    await accounts.disconnect("steadfast")
    result = await recovery.recover(attempt)

    assert result.outcome is RecoveryOutcome.CANNOT_ASK
    assert attempt.recovery_attempts == 0


async def test_only_a_person_can_declare_a_parcel_was_never_created(
    client, shop, db, booking, recovery, transport
) -> None:
    """The one path that makes an order bookable again after an ambiguous create."""
    order = await _order(client, shop)
    transport.enqueue_error("POST", "/create_order", SteadfastAmbiguousError("lost"))
    await booking.book(uuid.UUID(order["id"]))
    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    attempt = (await _attempts(db, consignment.id))[0]

    await recovery.resolve_manually(
        attempt.id, parcel_exists=False, reason="Checked the Steadfast portal; no such parcel."
    )

    assert attempt.attempt_state is BookingAttemptState.ABANDONED
    await db.refresh(consignment)
    assert consignment.consignment_status is ConsignmentStatus.NOT_BOOKED

    # And now — only now — booking again is allowed.
    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))
    report = await booking.book(uuid.UUID(order["id"]))
    assert report.booked == 1


async def test_manual_resolution_requires_a_reason(
    client, shop, db, booking, recovery, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue_error("POST", "/create_order", SteadfastAmbiguousError("lost"))
    await booking.book(uuid.UUID(order["id"]))
    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    attempt = (await _attempts(db, consignment.id))[0]

    with pytest.raises(Exception, match="reason"):
        await recovery.resolve_manually(attempt.id, parcel_exists=False, reason="   ")


# ---------------------------------------------------------------- bulk ----


async def test_bulk_books_each_order_with_its_own_reference(
    client, shop, db, booking, transport
) -> None:
    orders = [await _order(client, shop) for _ in range(3)]
    invoices = [o["order_number"] for o in orders]
    # Chunk size is 2, so this is two requests.
    transport.enqueue(
        "POST",
        "/create_order/bulk-order",
        body=bodies.bulk_result(
            [
                {"invoice": invoices[0], "consignment_id": 9900001, "tracking_code": "T1"},
                {"invoice": invoices[1], "consignment_id": 9900002, "tracking_code": "T2"},
            ]
        ),
    )
    transport.enqueue(
        "POST",
        "/create_order/bulk-order",
        body=bodies.bulk_result(
            [{"invoice": invoices[2], "consignment_id": 9900003, "tracking_code": "T3"}]
        ),
    )

    report = await booking.book_bulk([uuid.UUID(o["id"]) for o in orders])

    assert report.booked == 3
    assert len(transport.calls_to("POST", "/create_order/bulk-order")) == 2
    assert sorted(item.merchant_reference for item in report.items) == sorted(invoices)


async def test_one_failed_bulk_item_does_not_fail_the_batch(
    client, shop, db, booking, transport
) -> None:
    orders = [await _order(client, shop) for _ in range(2)]
    invoices = [o["order_number"] for o in orders]
    transport.enqueue(
        "POST",
        "/create_order/bulk-order",
        body=bodies.bulk_result(
            [
                {"invoice": invoices[0], "consignment_id": 9900001, "tracking_code": "T1"},
                {
                    "invoice": invoices[1],
                    "consignment_id": None,
                    "tracking_code": None,
                    "status": "error",
                },
            ]
        ),
    )

    report = await booking.book_bulk([uuid.UUID(o["id"]) for o in orders])

    assert report.booked == 1
    assert report.failed == 1
    assert report.ambiguous == 0

    booked = await _consignment(db, orders[0]["id"])
    refused = await _consignment(db, orders[1]["id"])
    assert booked is not None and booked.consignment_status is ConsignmentStatus.BOOKED
    assert refused is not None and refused.consignment_status is ConsignmentStatus.NOT_BOOKED


async def test_a_bulk_timeout_is_never_resent_and_every_item_is_unknown(
    client, shop, db, booking, transport
) -> None:
    """Brief section 12. Resending a batch after a timeout is N duplicate parcels."""
    orders = [await _order(client, shop) for _ in range(2)]
    transport.enqueue_error(
        "POST", "/create_order/bulk-order", SteadfastAmbiguousError("The courier did not answer")
    )

    report = await booking.book_bulk([uuid.UUID(o["id"]) for o in orders])

    assert report.ambiguous == 2
    assert report.booked == 0
    assert len(transport.calls_to("POST", "/create_order/bulk-order")) == 1

    for order in orders:
        consignment = await _consignment(db, order["id"])
        assert consignment is not None
        assert consignment.consignment_status is ConsignmentStatus.BOOKING_UNKNOWN


async def test_each_bulk_item_is_recovered_independently_by_its_own_invoice(
    client, shop, db, booking, recovery, transport
) -> None:
    orders = [await _order(client, shop) for _ in range(2)]
    transport.enqueue_error("POST", "/create_order/bulk-order", SteadfastAmbiguousError("lost"))
    await booking.book_bulk([uuid.UUID(o["id"]) for o in orders])

    # The first parcel exists; the second cannot be confirmed.
    transport.enqueue(
        "GET",
        f"/status_by_invoice/{orders[0]['order_number']}",
        body=bodies.status_body("pending"),
    )
    transport.enqueue(
        "GET", f"/status_by_invoice/{orders[1]['order_number']}", status_code=500, body="{}"
    )

    outcomes = []
    for order in orders:
        consignment = await _consignment(db, order["id"])
        assert consignment is not None
        attempt = (await _attempts(db, consignment.id))[0]
        outcomes.append((await recovery.recover(attempt)).outcome)

    assert outcomes == [RecoveryOutcome.RECOVERED, RecoveryOutcome.INCONCLUSIVE]

    first = await _consignment(db, orders[0]["id"])
    second = await _consignment(db, orders[1]["id"])
    assert first is not None and first.consignment_status is ConsignmentStatus.BOOKED
    assert second is not None and second.consignment_status is ConsignmentStatus.BOOKING_UNKNOWN


async def test_a_duplicated_order_in_one_selection_is_booked_once(
    client, shop, db, booking, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue(
        "POST",
        "/create_order/bulk-order",
        body=bodies.bulk_result(
            [{"invoice": order["order_number"], "consignment_id": 9900001, "tracking_code": "T1"}]
        ),
    )

    order_id = uuid.UUID(order["id"])
    report = await booking.book_bulk([order_id, order_id, order_id])

    assert len(report.items) == 1
    assert report.booked == 1


# ---------------------------------------------------------------- guards --


async def test_booking_without_a_connected_account_refuses_cleanly(
    client, shop, db, settings, registry, transport
) -> None:
    """Manual courier mode stays available; the failure names it."""
    accounts = CourierAccountService(db, vault=CredentialVault(settings), registry=registry)
    service = CourierBookingService(
        db,
        accounts=accounts,
        consignments=ConsignmentService(db, receivables=ReceivableService(db)),
        vault=CredentialVault(settings),
        settings=settings,
    )
    order = await _order(client, shop)

    with pytest.raises(ConflictError, match="manual courier mode"):
        await service.book(uuid.UUID(order["id"]))
    assert transport.calls == []


async def test_a_cancelled_order_cannot_be_booked(client, shop, db, booking, transport) -> None:
    from tests.test_auth_flow import auth_header

    order = await _order(client, shop)
    cancelled = await client.patch(
        f"/v1/orders/{order['id']}",
        headers=auth_header(shop),
        json={"status": "CANCELLED", "cancellation_reason": "Customer changed mind"},
    )
    assert cancelled.status_code == 200, cancelled.text

    with pytest.raises(ConflictError):
        await booking.book(uuid.UUID(order["id"]))
    # Refused locally: nothing was sent, so nothing can have been created.
    assert transport.calls_to("POST", "/create_order") == []


async def test_a_booking_records_an_immutable_provider_event(
    client, shop, db, booking, transport
) -> None:
    order = await _order(client, shop)
    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))
    await booking.book(uuid.UUID(order["id"]))

    consignment = await _consignment(db, order["id"])
    assert consignment is not None
    events = list(
        (
            await db.execute(
                sa.select(CourierEvent).where(CourierEvent.consignment_id == consignment.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(events) == 1
    assert events[0].raw_status == "in_review"
    assert events[0].normalized_status == str(ConsignmentStatus.BOOKED)
    assert events[0].status_undocumented is False


@pytest.fixture
def admin_settings(settings: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The running app with the admin console on (as ``tests/test_admin.py`` does)."""
    import json

    from app.core.config import get_settings, reset_settings_cache
    from tests.test_admin import BOOTSTRAP_TOKEN

    monkeypatch.setenv("ADMIN_API_TOKENS", json.dumps([BOOTSTRAP_TOKEN]))
    reset_settings_cache()
    try:
        yield get_settings()
    finally:
        monkeypatch.undo()
        reset_settings_cache()


async def test_support_finds_the_account_and_the_order_says_why(
    client, shop, booking, transport, admin_settings
) -> None:
    from app.admin.models import PlatformAdminRole
    from tests.test_admin import _provision_admin, admin_header
    from tests.test_auth_flow import auth_header

    order = await _refuse(client, shop, booking, transport)

    token = "INSECURE_DEV_support_courier_reason_tests_only_abcdefghijk"
    await _provision_admin(PlatformAdminRole.SUPPORT, token, admin_settings)
    listed = await client.get(
        "/v1/admin/courier-accounts",
        params={"reason": "CREATE_NOT_PERMITTED"},
        headers=admin_header(token),
    )
    assert listed.status_code == 200, listed.text
    rows = [row for row in listed.json() if row["tenant_id"] == shop["tenant_id"]]
    assert len(rows) == 1
    (row,) = rows
    assert (row["provider"], row["reason"], row["status"]) == (
        "steadfast",
        "CREATE_NOT_PERMITTED",
        "CONNECTED",
    )
    assert row["book_again_allowed"] is False and row["order_id"] == order["id"]
    assert API_KEY not in listed.text and SECRET_KEY not in listed.text
    other = await client.get(
        "/v1/admin/courier-accounts", params={"reason": "NOPE"}, headers=admin_header(token)
    )
    assert [r for r in other.json() if r["tenant_id"] == shop["tenant_id"]] == []

    detail = await client.get(f"/v1/orders/{order['id']}", headers=auth_header(shop))
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["booking_error_code"] == "COURIER_CREATE_REFUSED"
    assert body["book_again_allowed"] is False


# ------------------------------------------- a product without stock count --


async def _untracked_parcel(client, shop, db, booking, transport) -> tuple[uuid.UUID, Consignment]:
    product = await create_product(
        client, shop, name="Not counted", opening_stock=0, stock_tracking_enabled=False
    )
    order = await _order(client, shop, product=product)
    transport.enqueue("POST", "/create_order", body=bodies.create_ok(invoice=order["order_number"]))
    report = await booking.book(uuid.UUID(order["id"]))
    assert report.booked == 1
    parcel = await _consignment(db, order["id"])
    assert parcel is not None
    return uuid.UUID(product["id"]), parcel


async def _movements(db, product_id: uuid.UUID) -> int:
    return await db.scalar(
        sa.select(sa.func.count())
        .select_from(StockMovement)
        .where(StockMovement.product_id == product_id)
    )


async def test_a_product_that_does_not_track_stock_books_like_any_other(
    client, shop, db, booking, transport
) -> None:
    """The courier already took the parcel: the booking must be recorded (Q-3)."""
    product_id, parcel = await _untracked_parcel(client, shop, db, booking, transport)
    assert parcel.consignment_status is ConsignmentStatus.BOOKED
    assert await _movements(db, product_id) == 0
    assert await db.scalar(
        sa.select(CodReceivable.id).where(CodReceivable.consignment_id == parcel.id)
    )


async def test_an_untracked_parcel_can_be_cancelled(client, shop, db, booking, transport) -> None:
    product_id, parcel = await _untracked_parcel(client, shop, db, booking, transport)
    await db.commit()  # the request below writes through its own session
    cancelled = await client.post(
        f"/v1/consignments/{parcel.id}/outcome",
        json={"status": "CANCELLED"},
        headers=auth_header(shop),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert await _movements(db, product_id) == 0
