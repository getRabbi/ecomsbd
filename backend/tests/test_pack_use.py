"""A shop is never sold a credit pack it cannot use (call packs without automatic calls).

The rule itself runs here (flag per shop, and a provider that can call); the other payment
tests switch it on with ``packs_run``.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from httpx import AsyncClient

from app.billing.models import BillingPaymentSubmission
from app.billing.online_models import OnlinePayment
from app.common.feature_flags import FeatureFlag, FlagKey, FlagScope
from app.db.session import system_session
from app.voice.transport import VoiceAvailabilityState
from tests.conftest import _global_flag_on
from tests.conftest_billing import meter
from tests.conftest_commerce import signed_in_shop
from tests.conftest_online import (  # noqa: F401  (fixtures)
    START,
    Eps,
    eps_server,
    order,
    pay_env,
    rows,
    web,
    web_shop,
)
from tests.test_admin import BOOTSTRAP_TOKEN, admin_header
from tests.test_auth_flow import auth_header
from tests.test_manual_payments import (
    ACCOUNTS,
    PACKS,
    PAY,
    PRICES,
    _another_phone,
    _env,
    _trx,
)

CALLS = "CALLS_100"
SMS = "SMS_200"


@pytest_asyncio.fixture
async def trx_open(settings: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    """Paying by bKash or Nagad is open, SMS can be sent, and a provider can call."""
    from app.core.config import reset_settings_cache

    _env(
        monkeypatch,
        MANUAL_PAYMENT_ACCOUNTS=json.dumps(ACCOUNTS),
        ADMIN_API_TOKENS=json.dumps([BOOTSTRAP_TOKEN]),
    )
    try:
        async for _ in _global_flag_on(settings, str(FlagKey.MANUAL_PAYMENTS_ENABLED)):
            meter(monkeypatch)
            _providers(monkeypatch)
            yield
    finally:
        monkeypatch.undo()
        reset_settings_cache()


def _providers(monkeypatch: pytest.MonkeyPatch, *, calls: bool = True, sms: bool = True) -> None:
    from app.billing import pack_use
    from app.confirmations import calls as confirmation_calls

    state = VoiceAvailabilityState.AVAILABLE if calls else VoiceAvailabilityState.UNAVAILABLE
    transport = SimpleNamespace(availability=lambda: SimpleNamespace(state=state))
    monkeypatch.setattr(confirmation_calls, "voice_transport", lambda: transport)
    monkeypatch.setattr(confirmation_calls, "fallback_transport", lambda: None)

    async def sends(_db: Any) -> bool:
        return sms

    monkeypatch.setattr(pack_use, "sms_can_be_sent", sends)


async def _calls_for(shop: dict[str, Any], enabled: bool = True) -> None:
    async with system_session("test: automatic calls for one shop") as db:
        db.add(
            FeatureFlag(
                key=str(FlagKey.VOICE_CONFIRMATION_ENABLED),
                scope=FlagScope.TENANT,
                tenant_id=uuid.UUID(shop["tenant_id"]),
                enabled=enabled,
            )
        )


async def _shelf(client: AsyncClient, shop: dict[str, Any], **headers: str) -> dict[str, Any]:
    response = await client.get(PACKS, headers={**auth_header(shop), **headers})
    assert response.status_code == 200, response.text
    return response.json()


async def _pay(client: AsyncClient, shop: dict[str, Any], pack: str, trx: str | None = None) -> Any:
    return await client.post(
        PAY,
        json={
            "pack_code": pack,
            "method": "BKASH",
            "payer_number": "01700000077",
            "trx_id": trx or _trx(),
        },
        headers=auth_header(shop),
    )


def _kinds(packs: list[dict[str, Any]]) -> set[str]:
    return {pack["kind"] for pack in packs}


@pytest.mark.usefixtures("trx_open")
async def test_a_shop_without_automatic_calls_is_sold_sms_only(
    client: AsyncClient, unique_phone: str
) -> None:
    shop = await signed_in_shop(client, unique_phone)
    body = await _shelf(client, shop)
    # An installed app offers all of ``packs``, so a call pack is not in it.
    assert body["available"] is True and _kinds(body["packs"]) == {"SMS"}
    assert _kinds(body["not_usable"]) == {"CALLS"}
    assert {p["unavailable_reason"] for p in body["not_usable"]} == {"CALLS_NOT_AVAILABLE"}

    refused = await _pay(client, shop, CALLS)
    assert refused.status_code == 403, refused.text
    assert refused.json()["details"]["code"] == "PACK_NOT_USABLE"
    assert "স্বয়ংক্রিয় কল" in refused.json()["message_bn"]
    tenant = uuid.UUID(shop["tenant_id"])
    assert not await rows(BillingPaymentSubmission, BillingPaymentSubmission.tenant_id == tenant)
    bought = await _pay(client, shop, SMS)
    assert bought.status_code == 201, bought.text


@pytest.mark.usefixtures("trx_open")
async def test_an_eligible_shop_that_has_calls_off_may_still_buy(
    client: AsyncClient, unique_phone: str
) -> None:
    from app.tenants.models import Tenant

    shop = await signed_in_shop(client, unique_phone)
    await _calls_for(shop)
    body = await _shelf(client, shop)
    assert _kinds(body["packs"]) == {"SMS", "CALLS"} and body["not_usable"] == []
    off = {p["kind"]: p["switched_off"] for p in body["packs"]}
    assert off == {"SMS": False, "CALLS": True}
    assert (await _pay(client, shop, CALLS)).status_code == 201

    async with system_session("test: calls on") as db:
        tenant = await db.get(Tenant, uuid.UUID(shop["tenant_id"]))
        assert tenant is not None
        tenant.settings = {**(tenant.settings or {}), "voice_calls": True}
    body = await _shelf(client, shop)
    assert not any(p["switched_off"] for p in body["packs"])

    # The flag is the shop's own: the next shop is not sold calls.
    other = await signed_in_shop(client, _another_phone())
    assert (await _pay(client, other, CALLS)).status_code == 403


@pytest.mark.usefixtures("trx_open")
async def test_no_provider_means_no_pack_and_a_sent_payment_still_counts(
    client: AsyncClient, unique_phone: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop = await signed_in_shop(client, unique_phone)
    await _calls_for(shop)
    trx = _trx()
    sent = await _pay(client, shop, CALLS, trx)
    assert sent.status_code == 201, sent.text

    _providers(monkeypatch, calls=False, sms=False)
    body = await _shelf(client, shop)
    assert body["packs"] == [] and _kinds(body["not_usable"]) == {"SMS", "CALLS"}
    for pack in (CALLS, SMS):
        assert (await _pay(client, shop, pack)).status_code == 403
    # The same TrxID again gets its own row back, and staff can still give what was paid for.
    again = await _pay(client, shop, CALLS, trx)
    assert again.status_code == 200 and again.json()["id"] == sent.json()["id"]
    approved = await client.post(
        f"/v1/admin/payments/{sent.json()['id']}/approve", json={}, headers=admin_header()
    )
    assert approved.status_code == 200, approved.text
    credit = {c["kind"]: c for c in (await _shelf(client, shop))["credit"]}
    assert credit["CALLS"]["extra_remaining"] == 100


async def test_online_checkout_never_starts_for_a_pack_the_shop_cannot_use(
    client: AsyncClient,
    unique_phone: str,
    eps_server: Eps,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.tenants.switches import runs_for_shop

    monkeypatch.setattr("app.billing.pack_use.runs_for_shop", runs_for_shop)
    _providers(monkeypatch)
    shop = await web_shop(client, unique_phone)
    call_pack = {"pack_code": CALLS, "expected_total_paisa": PRICES[CALLS]}
    refused = await client.post(START, json=order(**call_pack), headers=web(shop))
    assert refused.status_code == 403, refused.text
    assert refused.json()["details"]["reason"] == "CALLS_NOT_AVAILABLE"
    assert not eps_server.calls
    assert not await rows(OnlinePayment, OnlinePayment.tenant_id == uuid.UUID(shop["tenant_id"]))

    await _calls_for(shop)
    started = await client.post(START, json=order(**call_pack), headers=web(shop))
    assert started.status_code == 201, started.text
