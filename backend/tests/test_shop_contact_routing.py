"""Per-shop identity for platform SMS and voice (operator task 2026-11-29).

*   ``customer_contact_phone``: a shop setting (default the pickup phone),
    owner or manager only, stored encrypted.
*   With ``sms_call_line_enabled``, the confirm link and tracking SMS end with
    `` Call: <number>`` only while the whole SMS stays one GSM segment.
*   Press 3: the seller push stays; with ``callback_sms_enabled`` the customer
    also gets the shop's number by SMS (one segment, metered, once).
*   Voice routing behind ``voice_routing_enabled`` and the provider manifest
    (``call_transfer``, ``inbound_calls``; unverified = unsupported).

Fake HTTP and the mock voice transport only; numbers are ``01700000xxx``.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.audit import AuditAction, AuditLog
from app.common.feature_flags import FeatureFlag, FlagKey, FlagScope
from app.common.phone import try_normalize_bd_phone
from app.confirmations import calls, jobs
from app.core.clock import utc_now
from app.db.session import system_session
from app.notifications.models import Notification
from app.notifications.transport import MockSmsTransport, count_sms_segments, fits_one_gsm_segment
from app.tenants.contact import ContactSource, ShopContact, with_call_line
from app.tenants.models import Tenant
from app.voice import routing
from app.voice.manifest import VoiceCapability, mock_manifest, parse_voice_manifest
from app.voice.transport import (
    DisabledVoiceTransport,
    InboundCall,
    MockVoiceTransport,
    VoiceActionOutcome,
    VoiceEventKind,
    VoiceNotice,
)
from tests.conftest import _global_flag_on
from tests.conftest_billing import meter
from tests.conftest_commerce import create_order, grant_plan, signed_in_shop
from tests.test_auth_flow import auth_header
from tests.test_confirmation_links import (  # noqa: F401  (fixtures)
    BASE,
    NOON,
    _send,
    _unanswered,
    engine_on,
    link_on,
    sms,
)
from tests.test_messaging_sms import TEMPLATE, _gateway, _queue, _sms_shop
from tests.test_sms_alpha import _form, alpha_flag, clean_sms, sms_admin  # noqa: F401
from tests.test_voice_calls import (  # noqa: F401  (fixtures)
    Voice,
    _callback,
    _confirmation,
    _event,
    _queued,
    _rows,
    _run_handlers,
    _shop,
    voice,
)

CONTACT = "/v1/shop/customer-contact"
SHOP_NUMBER = "01700000501"
OTHER_NUMBER = "01700000502"
OK = {"error": 0, "msg": "Request successfully submitted", "data": {"request_id": 99}}


def _phone() -> str:
    return f"017{uuid.uuid4().int % 100_000_000:08d}"


def _contact(national: str) -> ShopContact:
    phone = try_normalize_bd_phone(national)
    assert phone is not None
    return ShopContact(phone, ContactSource.SHOP)


async def _set_contact(client: AsyncClient, shop: dict[str, Any], number: str) -> None:
    response = await client.patch(
        CONTACT, json={"customer_contact_phone": number}, headers=auth_header(shop)
    )
    assert response.status_code == 200, response.text


#: Launch run 19: these flags only show a switch; the shop's own goes with them.
_SWITCHES = {
    FlagKey.SMS_CALL_LINE_ENABLED: "sms_call_line",
    FlagKey.CALLBACK_SMS_ENABLED: "callback_sms",
}


async def _tenant_flag(shop: dict[str, Any], key: FlagKey) -> None:
    async with system_session("test: tenant flag") as db:
        if key in _SWITCHES:
            from app.tenants.models import Tenant

            tenant = await db.get(Tenant, uuid.UUID(shop["tenant_id"]))
            assert tenant is not None
            tenant.settings = {**(tenant.settings or {}), _SWITCHES[key]: True}
        db.add(
            FeatureFlag(
                key=str(key),
                scope=str(FlagScope.TENANT),
                tenant_id=uuid.UUID(shop["tenant_id"]),
                enabled=True,
                rollout_percentage=100,
            )
        )


# --------------------------------------------------------- the setting ---


async def test_the_contact_defaults_to_the_pickup_phone_and_is_stored_sealed(
    client: AsyncClient, unique_phone: str
) -> None:
    shop = await signed_in_shop(client, unique_phone)
    headers = auth_header(shop)
    assert (await client.get(CONTACT, headers=headers)).json() == {
        "customer_contact_phone": None,
        "source": None,
    }
    pickup = await client.patch(
        "/v1/tenant", json={"pickup_phone": "+8801700000509"}, headers=headers
    )
    assert pickup.status_code == 200, pickup.text
    assert (await client.get(CONTACT, headers=headers)).json() == {
        "customer_contact_phone": "01700000509",
        "source": "PICKUP",
    }

    # Normalised from any accepted shape; Bangla digits too.
    saved = await client.patch(
        CONTACT, json={"customer_contact_phone": "+880 1700-000501"}, headers=headers
    )
    assert saved.json() == {"customer_contact_phone": SHOP_NUMBER, "source": "SHOP"}
    async with system_session("test: read tenant") as db:
        tenant = await db.get(Tenant, uuid.UUID(shop["tenant_id"]))
        assert tenant is not None
        assert SHOP_NUMBER not in str(tenant.settings) and "1700000501" not in str(tenant.settings)
        assert tenant.settings["customer_contact_phone_last4"] == "0501"

    bad = await client.patch(CONTACT, json={"customer_contact_phone": "12345"}, headers=headers)
    assert bad.status_code == 422 and bad.json()["code"] == "INVALID_PHONE_NUMBER"
    # Empty = back to the pickup phone.
    cleared = await client.patch(CONTACT, json={"customer_contact_phone": ""}, headers=headers)
    assert cleared.json() == {"customer_contact_phone": "01700000509", "source": "PICKUP"}

    audits = await _rows(
        shop,
        AuditLog,
        AuditLog.action == str(AuditAction.SHOP_CONTACT_UPDATED),
        AuditLog.tenant_id == uuid.UUID(shop["tenant_id"]),
    )
    assert sorted(a.context["source"] for a in audits) == ["PICKUP", "SHOP"]
    assert "0501" not in str([a.context for a in audits])


async def test_owner_and_manager_only(client: AsyncClient, unique_phone: str) -> None:
    from app.tenants.roles import TenantRole
    from tests.test_team import _member_session

    shop = await signed_in_shop(client, unique_phone)
    await grant_plan(shop["tenant_id"], "pro")
    manager = await _member_session(
        client, shop, _phone().replace("017", "016", 1), TenantRole.MANAGER
    )
    operator = await _member_session(
        client, shop, _phone().replace("017", "018", 1), TenantRole.ORDER_OPERATOR
    )
    assert (
        await client.patch(
            CONTACT, json={"customer_contact_phone": SHOP_NUMBER}, headers=auth_header(manager)
        )
    ).status_code == 200
    assert (await client.get(CONTACT, headers=auth_header(manager))).json()["source"] == "SHOP"
    assert (await client.get(CONTACT, headers=auth_header(operator))).status_code == 403
    denied = await client.patch(
        CONTACT, json={"customer_contact_phone": OTHER_NUMBER}, headers=auth_header(operator)
    )
    assert denied.status_code == 403


# ---------------------------------------------------------- call line ---


def test_the_call_line_is_added_only_while_the_sms_stays_one_gsm_segment() -> None:
    contact = _contact(SHOP_NUMBER)
    short = "Rupkotha: order Tk 1,250. Confirm/cancel: https://app.ecomsbd.com/c/" + "A" * 22
    assert with_call_line(short, contact) == f"{short} Call: {SHOP_NUMBER}"
    assert fits_one_gsm_segment(with_call_line(short, contact))

    long = "x" * 150  # 150 + 18 > 160: a second segment
    assert with_call_line(long, contact) == long
    bangla = "রূপকথা: order Tk 1,250."  # UCS-2 already: never "one GSM segment"
    assert with_call_line(bangla, contact) == bangla
    assert with_call_line(short, None) == short
    assert not fits_one_gsm_segment("") and fits_one_gsm_segment("a" * 160)
    assert not fits_one_gsm_segment("a" * 159 + "€")  # € takes two septets


_LINK_TOKEN = re.compile(r"/c/([A-Za-z0-9_-]{22})")


async def _link_sms(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, sms_mock: MockSmsTransport, name: str
) -> str:
    shop = await signed_in_shop(client, _phone(), shop_name=name)
    await _set_contact(client, shop, SHOP_NUMBER)
    await _tenant_flag(shop, FlagKey.SMS_CALL_LINE_ENABLED)
    confirmation_id = await _unanswered(client, shop, _phone())
    monkeypatch.setattr(jobs, "utc_now", lambda: NOON)
    await jobs.follow_up_confirmations()
    await _send(shop, confirmation_id)
    (message,) = [m for m in sms_mock.sent if m.idempotency_key and "conflink" in m.idempotency_key]
    return message.body


async def test_the_confirm_link_carries_the_shop_number_when_it_fits(
    client: AsyncClient,
    link_on: None,  # noqa: F811
    sms: MockSmsTransport,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = await _link_sms(client, monkeypatch, sms, "Rupkotha")
    token = _LINK_TOKEN.search(body)
    assert token is not None
    assert body == (
        f"Rupkotha: order Tk 1,250. Confirm/cancel: {BASE}/c/{token.group(1)} Call: {SHOP_NUMBER}"
    )
    assert count_sms_segments(body) == 1


async def test_the_confirm_link_leaves_the_number_out_when_it_would_not_fit(
    client: AsyncClient,
    link_on: None,  # noqa: F811
    sms: MockSmsTransport,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = await _link_sms(client, monkeypatch, sms, "রূপকথা ফ্যাশন")
    assert "Call:" not in body and body.startswith("রূপকথা ফ্যাশন: order Tk 1,250.")


async def test_tracking_sms_carries_the_shop_number_only_when_it_fits(
    client: AsyncClient,
    unique_phone: str,
    sms_admin: Any,  # noqa: F811
    clean_sms: None,  # noqa: F811
    alpha_flag: None,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _gateway(client, monkeypatch, [])
    shop, headers, order, contact = await _sms_shop(client, unique_phone)
    await _set_contact(client, shop, SHOP_NUMBER)

    flag_off = await _queue(client, headers, order, contact)  # the default
    assert "Call:" not in flag_off["body"]
    await _tenant_flag(shop, FlagKey.SMS_CALL_LINE_ENABLED)

    short = await _queue(client, headers, order, contact)
    assert short["body"].endswith(f"is on its way. Call: {SHOP_NUMBER}")
    assert count_sms_segments(short["body"]) == 1

    long_template = {
        **TEMPLATE,
        "key": "sms_long",
        "body_en": "{shop_name}: order {order_number} " + "is packed and on its way " * 5,
    }
    assert (
        await client.post("/v1/messaging/templates", headers=headers, json=long_template)
    ).status_code == 201
    response = await client.post(
        "/v1/messaging/messages",
        headers=headers,
        json={
            "conversation_id": contact["id"],
            "order_id": order["id"],
            "template_key": "sms_long",
            "locale": "en",
            "idempotency_key": str(uuid.uuid4()),
        },
    )
    assert response.status_code == 202, response.text
    assert "Call:" not in response.json()["body"]


# ------------------------------------------------------------ press 3 ---


async def _sms_on(client: AsyncClient, shop: dict[str, Any]) -> None:
    enabled = await client.post(
        "/v1/messaging/channels/SMS", headers=auth_header(shop), json={"enabled": True}
    )
    assert enabled.status_code == 200, enabled.text


async def _press_3(client: AsyncClient, voice_: Voice, shop: dict[str, Any], customer: str) -> Any:
    order = await _queued(client, shop, customer)
    await jobs.dispatch_confirmation_calls()
    row = await _confirmation(shop, order)
    response = await _callback(client, voice_, _event(voice_, row, 1, VoiceEventKind.DTMF, "3"))
    assert response.status_code == 200, response.text
    return await _confirmation(shop, order)


async def test_press_3_sms_tells_the_customer_the_shop_number_once(
    client: AsyncClient,
    voice: Voice,  # noqa: F811
    sms_admin: Any,  # noqa: F811
    clean_sms: None,  # noqa: F811
    alpha_flag: None,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = await _gateway(client, monkeypatch, [httpx.Response(200, json=OK)])
    shop = await _shop(client, _phone())
    await grant_plan(shop["tenant_id"], "pro")  # an SMS allowance
    await _sms_on(client, shop)
    await _set_contact(client, shop, SHOP_NUMBER)
    await _tenant_flag(shop, FlagKey.CALLBACK_SMS_ENABLED)

    row = await _press_3(client, voice, shop, "01700000511")
    await _run_handlers(shop, row)  # each event twice: a retry sends nothing new

    (request,) = seen
    form = _form(request)
    assert form["msg"] == f"Test Shop apnake shighroi call korbe. Number: {SHOP_NUMBER}"
    assert form["to"] == "8801700000511"
    notes = await _rows(shop, Notification, Notification.kind == "CHAT_CALLBACK_REQUESTED")
    assert len(notes) == 1  # the seller push is still sent


async def test_press_3_sends_no_sms_with_the_flag_off_or_no_allowance(
    client: AsyncClient,
    voice: Voice,  # noqa: F811
    sms_admin: Any,  # noqa: F811
    clean_sms: None,  # noqa: F811
    alpha_flag: None,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = await _gateway(client, monkeypatch, [])
    off = await _shop(client, _phone())
    await grant_plan(off["tenant_id"], "pro")
    await _sms_on(client, off)
    await _set_contact(client, off, SHOP_NUMBER)
    row = await _press_3(client, voice, off, "01700000512")
    await _run_handlers(off, row)

    meter(monkeypatch, sms_segments=0)  # no SMS left
    free = await _shop(client, _phone())
    await _sms_on(client, free)
    await _set_contact(client, free, SHOP_NUMBER)
    await _tenant_flag(free, FlagKey.CALLBACK_SMS_ENABLED)
    row = await _press_3(client, voice, free, "01700000513")
    await _run_handlers(free, row)

    assert seen == []
    for shop in (off, free):
        notes = await _rows(shop, Notification, Notification.kind == "CHAT_CALLBACK_REQUESTED")
        assert len(notes) == 1


def test_the_callback_sms_is_one_segment_even_for_a_bangla_shop_name() -> None:
    from app.confirmations.callback_sms import callback_text

    text = callback_text("রূপকথা ফ্যাশন হাউস বাংলাদেশ লিমিটেড", SHOP_NUMBER)
    assert text is not None and count_sms_segments(text) == 1
    assert text.endswith(f"apnake shighroi call korbe. Number: {SHOP_NUMBER}")


# ------------------------------------------------------ voice routing ---


def test_routing_capabilities_unverified_are_unsupported() -> None:
    bare = parse_voice_manifest({"provider": "bare", "capabilities": {"call_transfer": True}})
    assert not bare.supports(VoiceCapability.CALL_TRANSFER)  # no dated source
    assert not bare.supports(VoiceCapability.INBOUND_CALLS)
    assert bare.as_dict()["capabilities"]["inbound_calls"]["state"] == "unknown"
    mock = mock_manifest()
    assert mock.supports(VoiceCapability.CALL_TRANSFER)
    assert mock.supports(VoiceCapability.INBOUND_CALLS)


async def test_the_mock_transfers_plays_and_parses_inbound_and_disabled_does_nothing() -> None:
    mock = MockVoiceTransport()
    assert (await mock.transfer_call("call-1", "+8801700000501")).done
    assert (
        await mock.transfer_call("call-1", "01700000501")
    ).outcome is VoiceActionOutcome.REJECTED
    mock.script_actions(VoiceActionOutcome.UNKNOWN)
    assert (await mock.play_notice("call-2", VoiceNotice.CONFIRMATION_ONLY)).outcome is (
        VoiceActionOutcome.UNKNOWN
    )
    assert mock.transfers == [("call-1", "+8801700000501")]
    call = InboundCall("in-1", "+8801700000520", "+8809600000000")
    headers, body = mock.inbound(call)
    assert await mock.verify_callback(headers, body)
    (parsed,) = mock.parse_inbound(body)
    assert (parsed.provider_ref, parsed.from_e164) == ("in-1", "+8801700000520")
    assert "1700000520" not in repr(parsed)
    with pytest.raises(ValueError):
        mock.parse_inbound(b'{"inbound": "x"}')

    disabled = DisabledVoiceTransport()
    assert (await disabled.transfer_call("c", "+8801700000501")).outcome is (
        VoiceActionOutcome.NOT_CONFIGURED
    )
    assert disabled.parse_inbound(body) == []


@pytest.fixture
def routed(voice: Voice, monkeypatch: pytest.MonkeyPatch) -> MockVoiceTransport:  # noqa: F811
    """The mock itself as the transport (it can transfer), with its manifest."""
    monkeypatch.setattr(calls, "voice_transport", lambda: voice.mock)
    monkeypatch.setattr(routing, "_manifest", lambda provider: mock_manifest())
    return voice.mock


async def test_press_3_is_transferred_to_the_shop_where_the_provider_can(
    client: AsyncClient,
    voice: Voice,  # noqa: F811
    routed: MockVoiceTransport,
) -> None:
    shop = await _shop(client, _phone())
    await _set_contact(client, shop, SHOP_NUMBER)
    await _tenant_flag(shop, FlagKey.VOICE_ROUTING_ENABLED)
    row = await _press_3(client, voice, shop, "01700000521")

    assert row.state == "SELLER_REVIEW"  # the seller is still asked, as before
    ((call_ref, to),) = routed.transfers
    assert to == "+8801700000501" and call_ref.startswith(routed.ref_prefix)
    audits = await _rows(shop, AuditLog, AuditLog.action == str(AuditAction.VOICE_CALL_ROUTED))
    assert [a.context["kind"] for a in audits] == ["PRESS_3"]


async def test_press_3_keeps_the_old_behaviour_without_call_transfer_or_the_flag(
    client: AsyncClient,
    voice: Voice,  # noqa: F811
    routed: MockVoiceTransport,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_flag = await _shop(client, _phone())
    await _set_contact(client, no_flag, SHOP_NUMBER)
    assert (await _press_3(client, voice, no_flag, "01700000522")).state == "SELLER_REVIEW"

    # A provider whose contract proves nothing about transfers.
    unproven = parse_voice_manifest({"provider": "mock"})
    monkeypatch.setattr(routing, "_manifest", lambda provider: unproven)
    unsupported = await _shop(client, _phone())
    await _set_contact(client, unsupported, SHOP_NUMBER)
    await _tenant_flag(unsupported, FlagKey.VOICE_ROUTING_ENABLED)
    assert (await _press_3(client, voice, unsupported, "01700000523")).state == "SELLER_REVIEW"
    assert routed.transfers == []


@pytest.fixture
async def routing_on(settings: Any) -> AsyncIterator[None]:
    async for _ in _global_flag_on(settings, str(FlagKey.VOICE_ROUTING_ENABLED)):
        yield


async def _inbound(client: AsyncClient, mock: MockVoiceTransport, caller: str) -> httpx.Response:
    call = InboundCall(f"in-{uuid.uuid4().hex[:12]}", "+88" + caller, "+8809600000000")
    headers, body = mock.inbound(call)
    return await client.post(
        "/v1/webhooks/voice/mock/inbound",
        content=body,
        headers={**headers, "content-type": "application/json"},
    )


async def test_an_inbound_call_from_one_shops_customer_goes_to_that_shop(
    client: AsyncClient,
    routed: MockVoiceTransport,
    routing_on: None,
) -> None:
    shop = await signed_in_shop(client, _phone(), shop_name="Rupkotha")
    await _set_contact(client, shop, SHOP_NUMBER)
    caller = _phone()
    await create_order(client, shop, phone=caller)

    response = await _inbound(client, routed, caller)
    assert response.status_code == 200, response.text
    assert response.json() == {"received": True, "processed": True}
    ((_ref, to),) = routed.transfers
    assert to == "+8801700000501" and routed.notices == []
    (note,) = await _rows(shop, Notification, Notification.kind == "INBOUND_CALL_ROUTED")
    assert caller not in note.body and note.payload["target"] == {"route": "orders"}


async def test_an_inbound_caller_with_several_shops_gets_their_numbers_by_sms(
    client: AsyncClient,
    routed: MockVoiceTransport,
    routing_on: None,
    sms_admin: Any,  # noqa: F811
    clean_sms: None,  # noqa: F811
    alpha_flag: None,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = await _gateway(client, monkeypatch, [httpx.Response(200, json=OK)])
    caller = _phone()
    for name, number in (("Rupkotha", SHOP_NUMBER), ("Nokshi", OTHER_NUMBER)):
        shop = await signed_in_shop(client, _phone(), shop_name=name)
        await _set_contact(client, shop, number)
        await create_order(client, shop, phone=caller)

    assert (await _inbound(client, routed, caller)).status_code == 200
    assert routed.transfers == []
    ((_ref, notice),) = routed.notices
    assert notice is VoiceNotice.NUMBERS_SENT_BY_SMS
    (request,) = seen
    form = _form(request)
    assert form["msg"] in (
        f"ecomsbd: Nokshi {OTHER_NUMBER}, Rupkotha {SHOP_NUMBER}",
        f"ecomsbd: Rupkotha {SHOP_NUMBER}, Nokshi {OTHER_NUMBER}",
    )
    assert form["to"] == "88" + caller


async def test_an_inbound_caller_with_no_open_order_hears_the_notice_only(
    client: AsyncClient, routed: MockVoiceTransport, routing_on: None
) -> None:
    assert (await _inbound(client, routed, _phone())).status_code == 200
    assert routed.transfers == []
    ((_ref, notice),) = routed.notices
    assert notice is VoiceNotice.CONFIRMATION_ONLY


async def test_orders_older_than_the_window_do_not_count(
    client: AsyncClient, routed: MockVoiceTransport, routing_on: None
) -> None:
    shop = await signed_in_shop(client, _phone())
    await _set_contact(client, shop, SHOP_NUMBER)
    caller = _phone()
    await create_order(client, shop, phone=caller)
    call = InboundCall("in-old", "+88" + caller, "+8809600000000")
    later = utc_now() + routing.INBOUND_WINDOW + timedelta(days=1)
    assert await routing.route_inbound("mock", call, transport=routed, now=later) is (
        routing.InboundOutcome.NOTICE_ONLY
    )
    assert routed.transfers == []


async def test_with_the_flag_off_an_inbound_call_is_not_routed(
    client: AsyncClient, routed: MockVoiceTransport
) -> None:
    shop = await signed_in_shop(client, _phone())
    await _set_contact(client, shop, SHOP_NUMBER)
    caller = _phone()
    await create_order(client, shop, phone=caller)
    assert (await _inbound(client, routed, caller)).status_code == 200
    assert routed.transfers == [] and routed.notices == []


async def test_an_inbound_webhook_needs_the_signature_and_is_deduplicated(
    client: AsyncClient, routed: MockVoiceTransport, routing_on: None
) -> None:
    caller = "+88" + _phone()
    call = InboundCall("in-dup", caller, "+8809600000000")
    headers, body = routed.inbound(call)
    refused = await client.post(
        "/v1/webhooks/voice/mock/inbound",
        content=body,
        headers={"x-mock-voice-signature": "0" * 64, "content-type": "application/json"},
    )
    assert refused.status_code == 401
    for _ in range(2):
        ok = await client.post(
            "/v1/webhooks/voice/mock/inbound",
            content=body,
            headers={**headers, "content-type": "application/json"},
        )
        assert ok.status_code == 200
    assert len(routed.notices) == 1  # the repeat changed nothing
    async with system_session("test: inbound stored") as db:
        from app.voice.models import VoiceCallbackDelivery

        stored = (
            await db.scalars(
                sa.select(VoiceCallbackDelivery).where(VoiceCallbackDelivery.provider == "mock")
            )
        ).all()
    assert all(caller[3:] not in row.raw_body for row in stored)
