"""Create refused with a working key vs a bad key vs no answer, for every courier.

Launch run 18: Steadfast refused ``create_order`` with 401 while ``get_balance``
with the same key answered 200. The booking service tells the three cases apart
with one safe re-check, without knowing which courier it talks to. These tests
run that decision for each courier at the adapter seam (a stub adapter under
each provider's name, so each courier's own copy and panel hint are used);
``test_courier_booking`` runs it end to end over Steadfast's HTTP fakes.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.provider_health import ProviderHealth
from app.consignments.service import ConsignmentService
from app.core.context import RequestContext, set_context
from app.core.security import CredentialVault
from app.couriers import create_refused
from app.couriers.accounts import BookableReason, ConnectRequest, CourierAccountService
from app.couriers.adapter import (
    BookingOutcome,
    BookingPreview,
    BookingRequest,
    BookingResult,
    ValidationResult,
)
from app.couriers.booking import CourierBookingService
from app.couriers.registry import CourierAdapterRegistry
from app.money.service import ReceivableService
from tests.conftest_commerce import create_order, create_product, signed_in_shop

pytestmark = pytest.mark.usefixtures("courier_flags_on")

COURIERS = ("steadfast", "pathao", "redx", "carrybee")
NAMES = {"steadfast": "Steadfast", "pathao": "Pathao", "redx": "RedX", "carrybee": "Carrybee"}
AUTH = "INVALID_COURIER_CREDENTIALS"


class StubAdapter:
    """Answers like a courier would; counts what it was asked."""

    def __init__(self, provider: str) -> None:
        self.provider = provider
        self.check: ValidationResult | Exception = ValidationResult(valid=True)
        self.create = BookingResult(outcome=BookingOutcome.FAILED, error_code=AUTH)
        self.checks = 0
        self.creates = 0

    @property
    def bulk_chunk_size(self) -> int:
        return 10

    def describe_booking(self, req: BookingRequest, merchant_reference: str) -> BookingPreview:
        return BookingPreview(
            redacted_payload={"reference": merchant_reference},
            recipient_phone_masked="017******78",
            cod_taka=req.cod_amount.paisa // 100,
            cod_residual_paisa=req.cod_amount.paisa % 100,
        )

    async def validate_credentials(self, creds: Any) -> ValidationResult:
        self.checks += 1
        if isinstance(self.check, Exception):
            raise self.check
        return self.check

    async def create_consignment(
        self, creds: Any, req: BookingRequest, merchant_reference: str
    ) -> BookingResult:
        self.creates += 1
        return self.create

    async def create_bulk(self, creds: Any, reqs: list[BookingRequest]) -> list[BookingResult]:
        self.creates += 1
        return [self.create for _ in reqs]


def _credentials(provider: str) -> ConnectRequest:
    secret = {
        "redx": "",
        "carrybee": json.dumps({"client_secret": "cb-secret-1234", "client_context": "ctx-1"}),
    }.get(provider, "test-secret-wxyz")
    return ConnectRequest(provider=provider, api_key=f"{provider}-key-abcd", secret_key=secret)


@pytest.fixture(params=COURIERS)
def provider(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture
def adapter(provider: str) -> StubAdapter:
    return StubAdapter(provider)


@pytest.fixture
async def shop(client: AsyncClient, unique_phone: str) -> dict[str, Any]:
    session = await signed_in_shop(client, unique_phone, shop_name="Refused Shop")
    set_context(RequestContext(trace_id="test", tenant_id=uuid.UUID(session["tenant_id"])))
    return session


@pytest.fixture
async def booking(db, settings, shop, provider: str, adapter: StubAdapter) -> CourierBookingService:
    registry = CourierAdapterRegistry({provider: lambda: adapter})
    accounts = CourierAccountService(db, vault=CredentialVault(settings), registry=registry)
    await accounts.connect(_credentials(provider))
    await db.commit()
    adapter.checks = 0
    return CourierBookingService(
        db,
        accounts=accounts,
        consignments=ConsignmentService(db, receivables=ReceivableService(db)),
        vault=CredentialVault(settings),
        settings=settings,
    )


async def _order(client: AsyncClient, shop: dict[str, Any]) -> uuid.UUID:
    product = await create_product(client, shop, name="Item", sku=f"SKU-{uuid.uuid4().hex[:6]}")
    created = await create_order(
        client,
        shop,
        items=[{"product_id": product["id"], "quantity": 1, "unit_price_paisa": 90_000}],
        cod_amount_paisa=90_000,
        address="House 12, Road 3, Mirpur 10, Dhaka",
    )
    return uuid.UUID(created["order"]["id"])


async def _auth_failures(db, provider: str) -> int:
    """Auth failures recorded against this courier (rows can outlive a test)."""
    total = await db.scalar(
        sa.select(sa.func.coalesce(sa.func.sum(ProviderHealth.auth_failure_count), 0)).where(
            ProviderHealth.provider == provider
        )
    )
    return int(total or 0)


async def test_create_refused_with_a_working_key(
    client, shop, db, booking, adapter: StubAdapter, provider: str
) -> None:
    before = await _auth_failures(db, provider)
    report = await booking.book(await _order(client, shop), provider=provider)

    (item,) = report.items
    name = NAMES[provider]
    assert item.error_code == "COURIER_CREATE_REFUSED"
    assert (item.message or "").startswith(f"{name} accepts your API key")
    assert adapter.checks == 1
    account = await booking._accounts.for_provider(provider)
    assert account is not None and account.status == "CONNECTED" and account.has_credentials
    assert create_refused.reason_of(account) == "CREATE_NOT_PERMITTED"
    assert create_refused.panel_hint(provider)[0].startswith(f"In {name}:")
    assert await _auth_failures(db, provider) == before, "not an auth failure"
    bookable = {row.provider: row for row in await booking._accounts.bookable_couriers()}
    if bookable[provider].reason is not BookableReason.NEEDS_PICKUP_STORE:
        assert bookable[provider].reason is BookableReason.CREATE_NOT_PERMITTED


async def test_a_bad_key_stays_on_the_reconnect_path(
    client, shop, db, booking, adapter: StubAdapter, provider: str
) -> None:
    adapter.check = ValidationResult(valid=False, rejected=True, message="refused")
    before = await _auth_failures(db, provider)

    report = await booking.book(await _order(client, shop), provider=provider)

    (item,) = report.items
    assert item.error_code == AUTH
    assert (item.message or "").startswith(f"{NAMES[provider]} rejected the API key")
    # The NEEDS_RECONNECT path, as before: an auth failure, health NEEDS_RECONNECT.
    assert await _auth_failures(db, provider) == before + 1
    account = await booking._accounts.for_provider(provider)
    assert account is not None and create_refused.reason_of(account) is None


@pytest.mark.parametrize("answer", ["inconclusive", "raised"])
async def test_a_check_with_no_answer_is_retryable_and_marks_nothing(
    client, shop, db, booking, adapter: StubAdapter, provider: str, answer: str
) -> None:
    adapter.check = (
        ValidationResult(valid=False, rejected=False)
        if answer == "inconclusive"
        else TimeoutError("read timed out")
    )
    before = await _auth_failures(db, provider)

    report = await booking.book(await _order(client, shop), provider=provider)

    (item,) = report.items
    assert item.outcome == "NOT_BOOKED"
    assert item.error_code == "COURIER_CHECK_UNAVAILABLE"
    assert item.message == (
        f"{NAMES[provider]} is not answering right now. Book again in a little while. "
        "Nothing was booked."
    )
    assert await _auth_failures(db, provider) == before, "not counted against the key"
    account = await booking._accounts.for_provider(provider)
    assert account is not None and account.status == "CONNECTED"
    assert create_refused.reason_of(account) is None
