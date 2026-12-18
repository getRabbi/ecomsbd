"""The shop's own opt-in switches and the global limits (launch run 19).

A platform flag on — even globally — only makes a switch visible: nothing
calls, SMSes or spends until the shop turns its switch on. Plus the
server-side ceilings (AI order reading per day and per shop, Autopilot per
day, the confirmed-order minimum) and the courier live verification the worker
records in the database.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import AuditAction, AuditLog
from app.common.feature_flags import FeatureFlag, FlagKey
from app.core.config import Settings
from app.db.session import session_scope, system_session
from app.pricing.seed import V2_BODY
from app.tenants.models import Tenant
from app.tenants.switches import ShopSwitch, set_switch, shop_switch_on, switch_states
from tests.conftest import _global_flag_on
from tests.conftest_commerce import create_order, grant_plan, signed_in_shop
from tests.test_auth_flow import auth_header

SWITCHES = "/v1/shop/switches"


def _phone() -> str:
    return f"017{uuid.uuid4().int % 100_000_000:08d}"


@pytest.fixture
async def voice_flag(settings: Settings) -> AsyncIterator[None]:
    async for _ in _global_flag_on(settings, str(FlagKey.VOICE_CONFIRMATION_ENABLED)):
        yield


@pytest.fixture
async def call_line_flag(settings: Settings) -> AsyncIterator[None]:
    async for _ in _global_flag_on(settings, str(FlagKey.SMS_CALL_LINE_ENABLED)):
        yield


def _by_key(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for item in body["switches"]}


async def _settings(tenant_id: uuid.UUID) -> dict[str, Any]:
    async with system_session("test: tenant settings") as db:
        tenant = await db.get(Tenant, tenant_id)
        assert tenant is not None
        return dict(tenant.settings or {})


# ------------------------------------------------------------------ the API ---


async def test_every_switch_is_off_and_unavailable_by_default(client: AsyncClient) -> None:
    shop = await signed_in_shop(client, _phone())
    response = await client.get(SWITCHES, headers=auth_header(shop))
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["key"] for item in body["switches"]] == [str(s) for s in ShopSwitch]
    for item in body["switches"]:
        assert (item["available"], item["enabled"], item["blocker"]) == (
            False,
            False,
            "NOT_AVAILABLE",
        ), item
    assert _by_key(body)["autopilot"]["read_only"] is True
    assert body["limits"] == {
        "voice_calls_per_shop_per_day": 30,
        "ai_readings_per_shop_per_month": V2_BODY["fair_use"]["ai_parse_monthly"],
        "autopilot_orders_per_shop_per_day": 20,
    }
    refused = await client.patch(
        SWITCHES, json={"key": "voice_calls", "enabled": True}, headers=auth_header(shop)
    )
    assert refused.status_code == 403 and refused.json()["code"] == "FEATURE_DISABLED"
    # Turning off always works, even while unavailable.
    off = await client.patch(
        SWITCHES, json={"key": "voice_calls", "enabled": False}, headers=auth_header(shop)
    )
    assert off.status_code == 200


async def test_a_global_flag_shows_the_switch_and_only_the_shop_turns_it_on(
    client: AsyncClient, call_line_flag: None
) -> None:
    shop = await signed_in_shop(client, _phone())
    tenant_id = uuid.UUID(shop["tenant_id"])
    line = _by_key((await client.get(SWITCHES, headers=auth_header(shop))).json())["sms_call_line"]
    assert (line["available"], line["enabled"]) == (True, False)

    from app.tenants.contact import call_line_contact

    async with system_session("test: call line") as db:
        assert await call_line_contact(db, await db.get(Tenant, tenant_id)) is None

    on = await client.patch(
        SWITCHES, json={"key": "sms_call_line", "enabled": True}, headers=auth_header(shop)
    )
    assert on.status_code == 200, on.text
    assert _by_key(on.json())["sms_call_line"]["enabled"] is True
    assert (await _settings(tenant_id))["sms_call_line"] is True
    async with system_session("test: call line on") as db:
        tenant = await db.get(Tenant, tenant_id)
        contact = await call_line_contact(db, tenant)
        assert contact is not None or _by_key(on.json())["sms_call_line"]["blocker"] == "NO_CONTACT"
    async with system_session("test: audit") as db:
        audits = (
            await db.scalars(
                sa.select(AuditLog).where(
                    AuditLog.tenant_id == tenant_id,
                    AuditLog.action == str(AuditAction.SHOP_SWITCH_UPDATED),
                )
            )
        ).all()
    assert [(a.context["switch"], a.context["enabled"]) for a in audits] == [
        ("sms_call_line", True)
    ]


async def test_owner_and_manager_only(client: AsyncClient) -> None:
    from app.tenants.roles import TenantRole
    from tests.test_team import _member_session

    shop = await signed_in_shop(client, _phone())
    await grant_plan(shop["tenant_id"], "pro")
    manager = await _member_session(
        client, shop, _phone().replace("017", "016", 1), TenantRole.MANAGER
    )
    operator = await _member_session(
        client, shop, _phone().replace("017", "018", 1), TenantRole.ORDER_OPERATOR
    )
    assert (await client.get(SWITCHES, headers=auth_header(manager))).status_code == 200
    assert (await client.get(SWITCHES, headers=auth_header(operator))).status_code == 403
    denied = await client.patch(
        SWITCHES, json={"key": "ai_parse", "enabled": False}, headers=auth_header(operator)
    )
    assert denied.status_code == 403


async def test_autopilot_is_read_only_here_and_bd_courier_needs_the_shops_own_key(
    client: AsyncClient, settings: Settings
) -> None:
    shop = await signed_in_shop(client, _phone())
    autopilot = await client.patch(
        SWITCHES, json={"key": "autopilot", "enabled": True}, headers=auth_header(shop)
    )
    assert autopilot.status_code == 422
    async for _ in _global_flag_on(settings, str(FlagKey.BDCOURIER_ENABLED)):
        listed = _by_key((await client.get(SWITCHES, headers=auth_header(shop))).json())
        assert listed["bdcourier"]["blocker"] == "KEY_REQUIRED"
        refused = await client.patch(
            SWITCHES, json={"key": "bdcourier", "enabled": True}, headers=auth_header(shop)
        )
        assert refused.status_code == 422
        assert refused.json()["details"]["blocker"] == "CREDENTIALS_REQUIRED"
    unknown = await client.patch(
        SWITCHES, json={"key": "nope", "enabled": True}, headers=auth_header(shop)
    )
    assert unknown.status_code == 422


# ----------------------------------------------------------- what it stops ---


async def test_voice_calls_wait_for_the_shops_switch_and_turning_it_on_asks_for_the_intro(
    client: AsyncClient, voice_flag: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.common.outbox import OutboxEvent, OutboxTopic
    from app.confirmations import calls
    from app.voice import intro
    from app.voice.transport import MockVoiceTransport
    from app.voice.tts import FakeTtsClient

    mock = MockVoiceTransport()
    monkeypatch.setattr(calls, "voice_transport", lambda: mock)
    tts = FakeTtsClient()
    monkeypatch.setattr(intro, "tts_client", lambda: tts)
    shop = await signed_in_shop(client, _phone())
    tenant_id = uuid.UUID(shop["tenant_id"])
    async with system_session("test: gate") as db:
        gate = await calls.voice_gate(db, tenant_id)
    assert (gate.on, gate.reason) == (False, "SHOP_SWITCH_OFF")

    on = await client.patch(
        SWITCHES, json={"key": "voice_calls", "enabled": True}, headers=auth_header(shop)
    )
    assert on.status_code == 200, on.text
    voice = _by_key(on.json())["voice_calls"]
    assert voice["enabled"] is True and voice["blocker"] == "INTRO_NEEDED"
    assert voice["detail"] == {"intro": "NONE", "daily_cap": 30}
    async with system_session("test: intro asked") as db:
        asked = (
            await db.scalars(
                sa.select(OutboxEvent).where(
                    OutboxEvent.tenant_id == tenant_id,
                    OutboxEvent.topic == str(OutboxTopic.VOICE_INTRO_REQUESTED),
                )
            )
        ).all()
        assert len(asked) == 1
        gate = await calls.voice_gate(db, tenant_id)
    # Past the switch now; the gate waits for the intro the seller turns on.
    assert gate.reason not in ("SHOP_SWITCH_OFF", "FLAG_OFF")


async def test_ai_reading_needs_the_switch_and_stops_at_the_platforms_day(
    system_db: AsyncSession, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.common.cache import InMemoryBackend
    from app.common.feature_flags import FlagScope
    from app.orders.parser import enhanced
    from app.orders.parser.ai_client import FakeAiParseClient
    from tests.test_ai_parse import LOOSE_TEXT, answer

    tenant = Tenant(name="Switch AI Shop", business_category="CLOTHING")
    system_db.add(tenant)
    await system_db.flush()
    system_db.add(
        FeatureFlag(
            key=str(FlagKey.AI_PARSE_ENABLED),
            scope=FlagScope.TENANT,
            tenant_id=tenant.id,
            enabled=True,
            rollout_percentage=100,
        )
    )
    await system_db.flush()
    fake = FakeAiParseClient(answer())

    def parser() -> enhanced.EnhancedOrderParser:
        return enhanced.EnhancedOrderParser(
            system_db, settings, client=fake, cache=InMemoryBackend()
        )

    off = await parser().parse(LOOSE_TEXT, tenant_id=tenant.id)
    # The switch is off: no model call, and nothing says the model failed.
    assert fake.calls == []
    assert enhanced.AI_PARSE_UNAVAILABLE not in off.warnings
    assert enhanced.AI_PARSE_LIMIT_REACHED not in off.warnings
    tenant.settings = {"ai_parse": True}
    await system_db.flush()
    assert await shop_switch_on(system_db, tenant.id, ShopSwitch.AI_PARSE)
    await parser().parse(f"{LOOSE_TEXT} #1", tenant_id=tenant.id)
    assert len(fake.calls) == 1

    async def busy_day() -> int:
        return settings.ai_parse_daily_global_cap

    monkeypatch.setattr(enhanced, "ai_parse_used_today", busy_day)
    capped = await parser().parse(f"{LOOSE_TEXT} #2", tenant_id=tenant.id)
    assert len(fake.calls) == 1, "no model call past the platform's day"
    assert enhanced.AI_PARSE_LIMIT_REACHED in capped.warnings
    assert capped.phones, "the rules still read the order"


async def test_ai_reading_has_the_books_monthly_cap_per_shop(
    system_db: AsyncSession, settings: Settings
) -> None:
    from app.entitlements.catalog import Entitlement
    from app.entitlements.service import EntitlementService

    tenant = Tenant(name="Free Launch AI Shop", business_category="CLOTHING")
    system_db.add(tenant)
    await system_db.flush()
    service = EntitlementService(system_db, settings=settings)
    cap = V2_BODY["fair_use"]["ai_parse_monthly"]
    assert await service.limit(tenant.id, Entitlement.AI_PARSE_MONTHLY) == cap


def test_autopilot_caps_come_from_config(settings: Settings) -> None:
    from app.autopilot import service as autopilot
    from app.delivery_rules.models import ShopDeliveryRules

    assert autopilot.min_confirmed_orders() == settings.autopilot_min_confirmed_orders == 5
    row = ShopDeliveryRules(autopilot_daily_cap=30)
    assert autopilot.daily_cap(row) == 20
    row.autopilot_daily_cap = 7
    assert autopilot.daily_cap(row) == 7


async def test_switch_states_and_set_switch_work_in_a_tenant_session(
    client: AsyncClient, call_line_flag: None
) -> None:
    from app.core.context import RequestContext, clear_context, set_context

    shop = await signed_in_shop(client, _phone())
    tenant_id = uuid.UUID(shop["tenant_id"])
    token = set_context(RequestContext(trace_id="test", tenant_id=tenant_id))
    try:
        async with session_scope() as db:
            state = await set_switch(db, tenant_id, ShopSwitch.CALLBACK_SMS, False)
            assert state.enabled is False
            states = {s.switch: s for s in await switch_states(db, tenant_id)}
            assert states[ShopSwitch.SMS_CALL_LINE].available is True
            assert states[ShopSwitch.CALLBACK_SMS].available is False
    finally:
        clear_context(token)


# ---------------------------------------------------- courier live verified ---


async def test_the_first_real_polled_status_live_verifies_the_courier_once(
    client: AsyncClient,
) -> None:
    from app.consignments.models import Consignment
    from app.core.context import RequestContext, clear_context, set_context
    from app.couriers.live_verification import (
        live_verification,
        live_verified,
        record_courier_live_verifications,
        verification_key,
    )
    from app.couriers.models import CourierEvent, CourierEventKind, CourierEventSource

    async with system_session("test: clean live") as db:
        await db.execute(
            sa.delete(FeatureFlag).where(FeatureFlag.key.like("courier_live_verified:%"))
        )
        assert not await live_verified(db, "carrybee")

    shop = await signed_in_shop(client, _phone())
    tenant_id = uuid.UUID(shop["tenant_id"])
    order = (await create_order(client, shop, phone=_phone()))["order"]
    token = set_context(RequestContext(trace_id="test", tenant_id=tenant_id))
    try:
        async with session_scope() as db:
            parcel = Consignment(
                order_id=uuid.UUID(order["id"]),
                provider="carrybee",
                provider_consignment_id="CB-LIVE-1",
                merchant_reference=f"live-{uuid.uuid4().hex[:8]}",
            )
            db.add(parcel)
            await db.flush()
            # A manual parcel's event never counts.
            db.add(
                CourierEvent(
                    provider="carrybee",
                    kind=str(CourierEventKind.STATUS),
                    source=str(CourierEventSource.BOOKING_CALL),
                    consignment_id=parcel.id,
                    raw_status="Pending",
                    dedupe_key=f"t-{uuid.uuid4().hex[:20]}",
                )
            )
            db.add(
                CourierEvent(
                    provider="carrybee",
                    kind=str(CourierEventKind.STATUS),
                    source=str(CourierEventSource.POLL),
                    consignment_id=parcel.id,
                    provider_consignment_id="CB-LIVE-1",
                    raw_status="Picked",
                    normalized_status="PICKED_UP",
                    dedupe_key=f"t-{uuid.uuid4().hex[:20]}",
                )
            )
            parcel_id = parcel.id
    finally:
        clear_context(token)

    first = await record_courier_live_verifications()
    again = await record_courier_live_verifications()
    assert first["recorded"] >= 1 and again["recorded"] == 0
    async with system_session("test: live row") as db:
        evidence = await live_verification(db, "carrybee")
        assert evidence is not None
        assert evidence["order_id"] == order["id"]
        assert evidence["consignment_id"] == str(parcel_id)
        assert (evidence["status"], evidence["source"]) == ("Picked", "POLL")
        assert await live_verified(db, "carrybee")
        rows = (
            await db.scalars(
                sa.select(FeatureFlag).where(FeatureFlag.key == verification_key("carrybee"))
            )
        ).all()
        assert len(rows) == 1
        # The operator can withdraw it; the job never writes it again.
        rows[0].enabled = False
        await db.flush()
        assert not await live_verified(db, "carrybee")
    assert (await record_courier_live_verifications())["recorded"] == 0
    async with system_session("test: clean live after") as db:
        await db.execute(
            sa.delete(FeatureFlag).where(FeatureFlag.key.like("courier_live_verified:%"))
        )
