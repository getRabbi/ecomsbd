"""Twilio voice (launch run 19, docs/providers/voice/twilio/CONTRACT.md).

The adapter against an ``httpx.MockTransport`` standing in for api.twilio.com,
and the three webhooks end to end: a dispatched call, its TwiML, a key press
(1 confirms, 3 dials the shop), the status callbacks and the price fetch.
Every Twilio request here is signed with the documented algorithm (§6).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx
import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.audit import AuditAction, AuditLog
from app.common.feature_flags import FlagKey
from app.common.outbox import OutboxEvent, OutboxTopic
from app.common.provider_health import ProviderHealth
from app.confirmations import calls, jobs
from app.confirmations.models import ConfirmationAttempt
from app.core.config import AppEnv, Settings, get_settings, reset_settings_cache
from app.core.errors import AppError, ErrorCode, ValidationError
from app.db.session import session_scope, system_session
from app.voice import intro as intro_module
from app.voice.manifest import VoiceCapability, VoiceFact, load_voice_manifest
from app.voice.models import VoiceCallbackDelivery, VoiceCallEvent, VoiceProviderConnection
from app.voice.service import VoiceConnectionService, VoiceConnectionUpdate
from app.voice.transport import (
    VoiceAvailabilityState,
    VoiceCall,
    VoiceCallOutcome,
    VoiceEventKind,
    build_voice_transport,
)
from app.voice.twilio import (
    CallPrice,
    TwilioVoiceTransport,
    dial_twiml,
    intro_twiml,
    twilio_signature,
)
from app.voice.twilio_flow import call_cost
from tests.test_shop_contact_routing import _set_contact, _tenant_flag
from tests.test_voice_calls import (  # noqa: F401  (fixtures)
    NOON,
    Clock,
    _confirmation,
    _queued,
    _rows,
    _shop,
    _Tenant,
    engine_on,
)

SID = "AC" + "0" * 31 + "1"
TOKEN = "test-auth-token-0123456789abcdef"
CALLER = "+8801700009999"
AUDIO = "voice/00000000-0000-0000-0000-000000000000/intro-v1.mp3"


def _phone() -> str:
    return f"017{uuid.uuid4().int % 100_000_000:08d}"


def _call_sid() -> str:
    return "CA" + uuid.uuid4().hex


# --------------------------------------------------------------------- fakes ---


@dataclass
class FakeTwilio:
    """api.twilio.com: answers ``POST Calls.json`` and ``GET Calls/{sid}.json``."""

    created: list[list[tuple[str, str]]] = field(default_factory=list)
    create_status: int = 201
    create_body: dict[str, Any] | None = None
    price: str | None = "-0.06000"
    price_unit: str = "USD"
    sids: list[str] = field(default_factory=list)
    raises: Exception | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.raises is not None:
            raise self.raises
        assert request.headers["authorization"].startswith("Basic ")
        if request.method == "POST" and request.url.path.endswith("/Calls.json"):
            form = parse_qsl(request.content.decode(), keep_blank_values=True)
            self.created.append(form)
            if self.create_body is not None:
                return httpx.Response(self.create_status, json=self.create_body)
            sid = _call_sid()
            self.sids.append(sid)
            return httpx.Response(self.create_status, json={"sid": sid, "status": "queued"})
        if request.method == "GET":
            return httpx.Response(
                200,
                json={"status": "completed", "price": self.price, "price_unit": self.price_unit},
            )
        return httpx.Response(200, json={"sid": request.url.path.rsplit("/", 1)[-1][:-5]})


def _transport(fake: FakeTwilio, base: str = "https://api.example.test") -> TwilioVoiceTransport:
    return TwilioVoiceTransport(
        account_sid=SID,
        auth_token=TOKEN,
        caller_id=CALLER,
        public_base_url=base,
        client=httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)),
    )


class FakeStore:
    def __init__(self) -> None:
        self.signed: list[tuple[str, int]] = []

    async def presigned_get_url(self, key: str, *, expires_seconds: int = 600) -> str:
        self.signed.append((key, expires_seconds))
        return f"https://r2.example.test/{key}?X-Amz-Signature=abc&X-Amz-Expires={expires_seconds}"

    async def put(self, key: str, content: bytes, content_type: str = "") -> None:
        raise AssertionError("not used")

    async def get(self, key: str) -> bytes:
        raise AssertionError("not used")


def _call(**overrides: Any) -> VoiceCall:
    values: dict[str, Any] = {
        "to_e164": "+8801700000001",
        "client_ref": f"confirmation:{uuid.uuid4()}:1",
        "audio_ref": AUDIO,
    }
    values.update(overrides)
    return VoiceCall(**values)


# ------------------------------------------------------------ signature §6 ---


def test_the_signature_matches_twilios_documented_example() -> None:
    params = [
        ("CallSid", "CA1234567890ABCDE"),
        ("Caller", "+14158675310"),
        ("Digits", "1234"),
        ("From", "+14158675310"),
        ("To", "+18005551212"),
    ]
    signature = twilio_signature("12345", "https://example.com/myapp.php?foo=1&bar=2", params)
    assert signature == "L/OH5YylLD5NRKLltdqwSvS0BnU="


async def test_verify_needs_the_url_the_header_and_this_account() -> None:
    transport = _transport(FakeTwilio())
    url = "https://api.example.test/v1/webhooks/voice/twilio/status"
    form = {"AccountSid": SID, "CallSid": _call_sid(), "CallStatus": "ringing"}
    body = urlencode(form).encode()
    good = {"X-Twilio-Signature": twilio_signature(TOKEN, url, form.items())}
    assert await transport.verify_callback(good, body, url=url)
    # Twilio drops :443 for voice over HTTPS before signing.
    assert await transport.verify_callback(good, body, url=url.replace(".test/", ".test:443/"))
    assert not await transport.verify_callback(good, body)  # no URL, nothing to check
    assert not await transport.verify_callback({}, body, url=url)
    assert not await transport.verify_callback(good, body + b"&Digits=1", url=url)
    assert not await transport.verify_callback(good, body, url=url + "?x=1")
    other = {**form, "AccountSid": "AC" + "f" * 32}
    signed_other = {"x-twilio-signature": twilio_signature(TOKEN, url, other.items())}
    assert not await transport.verify_callback(signed_other, urlencode(other).encode(), url=url)


# --------------------------------------------------------------- calls §2 ---


async def test_a_call_is_created_with_our_signed_twiml_and_status_urls() -> None:
    fake = FakeTwilio()
    transport = _transport(fake)
    call = _call()
    result = await transport.place_call(call)

    assert result.outcome is VoiceCallOutcome.PLACED and result.provider_ref == fake.sids[0]
    (form,) = fake.created
    fields = dict(form)
    assert fields["To"] == "+8801700000001" and fields["From"] == CALLER
    assert fields["Method"] == "POST" and fields["StatusCallbackMethod"] == "POST"
    assert [v for k, v in form if k == "StatusCallbackEvent"] == [
        "ringing",
        "answered",
        "completed",
    ]
    assert fields["Timeout"] == "30" and fields["TimeLimit"] == "600"
    assert fields["StatusCallback"] == "https://api.example.test/v1/webhooks/voice/twilio/status"
    twiml = urlsplit(fields["Url"])
    assert twiml.path == "/v1/webhooks/voice/twilio/twiml"
    query = dict(parse_qsl(twiml.query))
    assert query["ref"] == call.client_ref and query["audio"] == AUDIO and query["try"] == "1"
    assert transport.url_sig_ok(query["sig"], "twiml", call.client_ref, AUDIO, "1")
    assert not transport.url_sig_ok(query["sig"], "twiml", f"{call.client_ref}9", AUDIO, "1")
    assert "+8801700000001" not in repr(transport) and TOKEN not in repr(transport)


@pytest.mark.parametrize(
    ("status", "body", "outcome", "auth", "detail"),
    [
        (401, {"code": 20003}, VoiceCallOutcome.REJECTED, True, "TWILIO_20003"),
        (400, {"code": 21211}, VoiceCallOutcome.REJECTED, False, "TWILIO_21211"),
        (400, {"code": 21219}, VoiceCallOutcome.REJECTED, False, "TWILIO_21219"),
        (400, {"code": 21210}, VoiceCallOutcome.REJECTED, True, "TWILIO_21210"),
        (400, {"code": 13227}, VoiceCallOutcome.REJECTED, True, "TWILIO_13227"),
        (429, {"code": 20429}, VoiceCallOutcome.FAILED, False, "TWILIO_429"),
        (503, {}, VoiceCallOutcome.UNKNOWN, False, "TWILIO_503"),
        (201, {"status": "queued"}, VoiceCallOutcome.UNKNOWN, False, "TWILIO_UNREADABLE_ANSWER"),
    ],
)
async def test_what_each_answer_means(
    status: int, body: dict[str, Any], outcome: VoiceCallOutcome, auth: bool, detail: str
) -> None:
    fake = FakeTwilio(create_status=status, create_body=body)
    result = await _transport(fake).place_call(_call())
    assert (result.outcome, result.auth_failure, result.detail) == (outcome, auth, detail)


async def test_no_connection_is_failed_and_a_lost_answer_is_unknown() -> None:
    unreachable = FakeTwilio(raises=httpx.ConnectError("refused"))
    assert (await _transport(unreachable).place_call(_call())).outcome is VoiceCallOutcome.FAILED
    lost = FakeTwilio(raises=httpx.ReadTimeout("slow"))
    assert (await _transport(lost).place_call(_call())).outcome is VoiceCallOutcome.UNKNOWN


async def test_one_recording_only_and_nothing_without_credentials() -> None:
    from app.voice.transport import SegmentKind, VoiceSegment

    fake = FakeTwilio()
    segments = (VoiceSegment(SegmentKind.AUDIO, audio_ref=AUDIO),)
    result = await _transport(fake).place_call(_call(audio_ref=None, segments=segments))
    assert result.outcome is VoiceCallOutcome.REJECTED and fake.created == []
    bare = TwilioVoiceTransport(
        account_sid=None, auth_token=None, caller_id=None, public_base_url="https://x"
    )
    assert bare.availability().state is VoiceAvailabilityState.NOT_CONFIGURED
    assert (await bare.place_call(_call())).outcome is VoiceCallOutcome.NOT_CONFIGURED
    assert not await bare.verify_callback({"x-twilio-signature": "x"}, b"", url="https://x")


# ----------------------------------------------------------- callbacks §5 ---


def test_status_callbacks_and_key_presses_become_events() -> None:
    transport = _transport(FakeTwilio())
    sid = _call_sid()
    url = "https://api.example.test/v1/webhooks/voice/twilio/gather?ref=confirmation%3Aabc%3A1"

    def parse(**form: str) -> list[Any]:
        return transport.parse_callback(urlencode({"CallSid": sid, **form}).encode(), url=url)

    expected = {
        "ringing": VoiceEventKind.RINGING,
        "in-progress": VoiceEventKind.ANSWERED,
        "completed": VoiceEventKind.COMPLETED,
        "busy": VoiceEventKind.BUSY,
        "no-answer": VoiceEventKind.NO_ANSWER,
        "failed": VoiceEventKind.FAILED,
        "canceled": VoiceEventKind.FAILED,
    }
    for status, kind in expected.items():
        (event,) = parse(CallStatus=status, CallDuration="17")
        assert event.kind is kind and event.provider_ref == sid
        assert event.client_ref == "confirmation:abc:1"
        assert event.duration_seconds == (None if status in ("ringing", "in-progress") else 17)
    assert parse(CallStatus="queued") == [] and parse(CallStatus="initiated") == []
    (press,) = parse(CallStatus="in-progress", Digits="3")
    assert press.kind is VoiceEventKind.DTMF and press.digit == "3"
    assert parse(CallStatus="in-progress", Digits="") == []
    (stamped,) = parse(CallStatus="completed", Timestamp="Mon, 30 Nov 2026 06:00:00 +0000")
    assert stamped.occurred_at is not None and stamped.occurred_at.year == 2026
    with pytest.raises(ValueError):
        transport.parse_callback(b"CallStatus=completed")


def test_twiml_gathers_one_key_repeats_once_and_escapes_links() -> None:
    xml = intro_twiml("https://r2/x.mp3?a=1&b=2", "https://h/g?try=1&s=x", "https://h/g?try=2")
    assert xml.count('<Gather input="dtmf" numDigits="1" timeout="6" method="POST"') == 2
    assert xml.count("<Play>https://r2/x.mp3?a=1&amp;b=2</Play>") == 2
    assert xml.endswith("<Hangup/></Response>") and "&b=" not in xml
    single = intro_twiml("https://r2/x.mp3", "https://h/g?try=2", None)
    assert single.count("<Gather") == 1
    dial = dial_twiml(CALLER, "+8801700000501", timeout_seconds=20)
    assert f'<Dial callerId="{CALLER}" timeout="20" answerOnBridge="true">' in dial
    assert "<Number>+8801700000501</Number>" in dial


def test_cost_is_taka_as_reported_or_usd_at_the_rate() -> None:
    usd = CallPrice("completed", Decimal("0.06"), "USD")
    assert call_cost(usd, Decimal("124.35")) == (746, "FX")
    assert call_cost(usd, None) == (None, "NO_FX_RATE")
    assert call_cost(CallPrice("completed", Decimal("7.5"), "BDT"), None) == (750, "REPORTED")
    assert call_cost(CallPrice("completed", None, None), Decimal(1)) == (None, "UNPRICED")


# ----------------------------------------------------- manifest + settings ---


def test_the_shipped_manifest_is_ready_and_says_what_the_contract_says() -> None:
    manifest = load_voice_manifest("twilio")
    assert manifest is not None and manifest.ready_for_calls, (
        manifest and manifest.missing_for_calls
    )
    assert manifest.supports(VoiceCapability.DTMF_CAPTURE)
    assert manifest.supports(VoiceCapability.CALL_TRANSFER)
    assert not manifest.supports(VoiceCapability.INBOUND_CALLS)
    assert not manifest.supports(VoiceCapability.DYNAMIC_AUDIO)
    assert not manifest.supports(VoiceCapability.AUDIO_UPLOAD)  # fetched by URL
    assert manifest.credential_source == "environment"
    assert manifest.fact(VoiceFact.MAX_CALL_SECONDS) == 600
    assert manifest.as_dict()["credential_source"] == "environment"


def test_twilio_settings_need_all_three_secrets() -> None:
    with pytest.raises(ValueError, match="TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and"):
        Settings(app_env=AppEnv.LOCAL, voice_transport="twilio")
    with pytest.raises(ValueError, match="TWILIO_ACCOUNT_SID is AC"):
        Settings(app_env=AppEnv.LOCAL, twilio_account_sid="nope")
    with pytest.raises(ValueError, match=r"TWILIO_CALLER_ID must be an E.164"):
        Settings(app_env=AppEnv.LOCAL, twilio_caller_id="01700000000")
    settings = Settings(
        app_env=AppEnv.LOCAL,
        voice_transport="twilio",
        twilio_account_sid=SID,
        twilio_auth_token=TOKEN,
        twilio_caller_id=CALLER,
    )
    transport = build_voice_transport(settings)
    assert isinstance(transport, TwilioVoiceTransport)
    assert transport.availability().can_place_calls


@pytest.fixture
def twilio_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name, value in {
        "VOICE_TRANSPORT": "twilio",
        "TWILIO_ACCOUNT_SID": SID,
        "TWILIO_AUTH_TOKEN": TOKEN,
        "TWILIO_CALLER_ID": CALLER,
    }.items():
        monkeypatch.setenv(name, value)
    reset_settings_cache()
    try:
        yield
    finally:
        monkeypatch.undo()
        reset_settings_cache()


async def _clean_twilio() -> None:
    async with system_session("test: clean twilio") as db:
        await db.execute(
            sa.delete(VoiceProviderConnection).where(VoiceProviderConnection.provider == "twilio")
        )
        await db.execute(sa.delete(ProviderHealth).where(ProviderHealth.provider == "twilio"))


async def test_the_console_switches_twilio_but_never_takes_its_secrets(settings: Any) -> None:
    from app.api.deps import get_vault

    manifest = load_voice_manifest("twilio")
    assert manifest is not None
    await _clean_twilio()
    try:
        async with system_session("test: twilio console") as db:
            service = VoiceConnectionService(db, get_vault(settings), {"twilio": manifest})
            for change in (
                VoiceConnectionUpdate(credentials={"account_sid": SID, "auth_token": TOKEN}),
                VoiceConnectionUpdate(callback_secret="x" * 32),
                VoiceConnectionUpdate(caller_id=CALLER),
            ):
                with pytest.raises(ValidationError):
                    await service.update("twilio", change, actor="t")
            # This deployment's transport is not Twilio: it cannot be turned on.
            with pytest.raises(AppError) as caught:
                await service.update("twilio", VoiceConnectionUpdate(enabled=True), actor="t")
            assert caught.value.code is ErrorCode.VOICE_PROVIDER_NOT_READY
            assert "DEPLOYMENT_CREDENTIALS_MISSING" in caught.value.details["missing"]
            row = await service.update("twilio", VoiceConnectionUpdate(enabled=False), actor="t")
            assert row.enabled is False and not row.has_credentials
    finally:
        await _clean_twilio()


async def test_with_the_secrets_deployed_the_console_turns_twilio_on(
    settings: Any, twilio_env: None
) -> None:
    from app.api.deps import get_vault

    manifest = load_voice_manifest("twilio")
    assert manifest is not None
    await _clean_twilio()
    try:
        async with system_session("test: twilio on") as db:
            service = VoiceConnectionService(db, get_vault(get_settings()), {"twilio": manifest})
            row = await service.update(
                "twilio", VoiceConnectionUpdate(enabled=True, reason="run 19"), actor="t"
            )
            assert row.enabled is True and row.credentials_encrypted is None
    finally:
        await _clean_twilio()


# ------------------------------------------------------------- end to end ---


@dataclass
class Live:
    fake: FakeTwilio
    transport: TwilioVoiceTransport
    store: FakeStore
    clock: Clock


@pytest.fixture
async def live(engine_on: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Live]:  # noqa: F811
    fake = FakeTwilio()
    transport = _transport(fake, base=get_settings().public_base_url)
    store = FakeStore()
    monkeypatch.setattr(calls, "voice_transport", lambda: transport)

    async def audio(_db: Any, _tenant_id: uuid.UUID, **_kw: Any) -> str:
        return AUDIO

    monkeypatch.setattr(calls, "intro_audio_ref", audio)
    monkeypatch.setattr(intro_module, "audio_storage", lambda: store)
    clock = Clock(NOON)
    monkeypatch.setattr(jobs, "utc_now", clock)
    monkeypatch.setattr(calls, "utc_now", clock)
    await _clean_twilio()
    async with system_session("test: twilio account") as db:
        await db.execute(sa.delete(VoiceCallEvent).where(VoiceCallEvent.provider == "twilio"))
        await db.execute(
            sa.delete(VoiceCallbackDelivery).where(VoiceCallbackDelivery.provider == "twilio")
        )
        db.add(
            VoiceProviderConnection(
                provider="twilio", enabled=True, created_by="test", updated_by="test", config={}
            )
        )
    yield Live(fake, transport, store, clock)
    await _clean_twilio()


async def _post(
    client: AsyncClient, url: str, form: dict[str, str], *, sign: str | None = None
) -> Any:
    """What Twilio sends: the form, signed over the full URL (§6)."""
    parts = urlsplit(url)
    signature = twilio_signature(TOKEN, sign or url, form.items())
    return await client.post(
        f"{parts.path}?{parts.query}" if parts.query else parts.path,
        content=urlencode(form),
        headers={
            "content-type": "application/x-www-form-urlencoded",
            "x-twilio-signature": signature,
        },
    )


async def _answered(client: AsyncClient, live: Live) -> tuple[dict[str, Any], Any, str, str]:
    """A dispatched call the customer answered: shop, order, CallSid, gather URL."""
    shop = await _shop(client, _phone())
    order = await _queued(client, shop, _phone())
    counts = await jobs.dispatch_confirmation_calls()
    assert counts.get("PLACED") == 1, counts
    fields = dict(live.fake.created[-1])
    sid = live.fake.sids[-1]
    answered = {"AccountSid": SID, "CallSid": sid, "CallStatus": "in-progress"}
    response = await _post(client, fields["Url"], answered)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/xml")
    xml = response.text
    assert xml.count("<Gather") == 2 and "https://r2.example.test/" in xml
    assert live.store.signed == [(AUDIO, 600)] * len(live.store.signed)
    gather = xml.split('action="', 1)[1].split('"', 1)[0].replace("&amp;", "&")
    return shop, order, sid, gather


async def test_press_1_confirms_and_the_call_hangs_up(client: AsyncClient, live: Live) -> None:
    shop, order, sid, gather = await _answered(client, live)
    response = await _post(
        client,
        gather,
        {"AccountSid": SID, "CallSid": sid, "CallStatus": "in-progress", "Digits": "1"},
    )
    assert response.status_code == 200 and response.text.endswith("<Response><Hangup/></Response>")
    row = await _confirmation(shop, order)
    assert row.state == "CONFIRMED"
    (attempt,) = await _rows(
        shop, ConfirmationAttempt, ConfirmationAttempt.confirmation_id == row.id
    )
    assert attempt.provider == "twilio" and attempt.provider_ref == sid and attempt.dtmf == "1"

    # The completed callback: recorded (late), 204, and the price is fetched later.
    done = {"AccountSid": SID, "CallSid": sid, "CallStatus": "completed", "CallDuration": "14"}
    status = await _post(client, live.transport.status_url(), done)
    assert status.status_code == 204
    again = await _post(client, live.transport.status_url(), done)
    assert again.status_code == 204  # a repeat is harmless
    (due,) = await _rows(
        shop, OutboxEvent, OutboxEvent.topic == str(OutboxTopic.VOICE_CALL_PRICE_DUE)
    )
    assert due.payload == {"attempt_id": str(attempt.id), "call_sid": sid, "try": 1}

    import app.voice.jobs  # noqa: F401  (registers the handler, as the worker does)
    from app.worker.jobs import HANDLERS

    with _Tenant(shop):
        async with session_scope() as db:
            await HANDLERS[due.topic](db, due)
    (priced,) = await _rows(shop, ConfirmationAttempt, ConfirmationAttempt.id == attempt.id)
    assert (priced.cost_paisa, priced.cost_quality, priced.duration_seconds) == (746, "FX", 14)


async def test_press_3_dials_the_shop_from_the_verified_caller_id(
    client: AsyncClient, live: Live
) -> None:
    shop, order, sid, gather = await _answered(client, live)
    await _set_contact(client, shop, "01700000501")
    await _tenant_flag(shop, FlagKey.VOICE_ROUTING_ENABLED)
    press = {"AccountSid": SID, "CallSid": sid, "CallStatus": "in-progress", "Digits": "3"}
    response = await _post(client, gather, press)
    assert response.status_code == 200, response.text
    assert f'<Dial callerId="{CALLER}"' in response.text
    assert "<Number>+8801700000501</Number>" in response.text
    assert (await _confirmation(shop, order)).state == "SELLER_REVIEW"
    audits = await _rows(
        shop,
        AuditLog,
        AuditLog.action == str(AuditAction.VOICE_CALL_ROUTED),
        AuditLog.tenant_id == uuid.UUID(shop["tenant_id"]),
    )
    assert [(a.context["kind"], a.context["outcome"]) for a in audits] == [("PRESS_3", "DIAL")]
    # Twilio retrying the same request gets the same answer.
    retry = await _post(client, gather, press)
    assert "<Dial" in retry.text


async def test_press_3_without_routing_hangs_up_and_the_seller_is_asked(
    client: AsyncClient, live: Live
) -> None:
    shop, order, sid, gather = await _answered(client, live)
    await _set_contact(client, shop, "01700000501")
    press = {"AccountSid": SID, "CallSid": sid, "CallStatus": "in-progress", "Digits": "3"}
    response = await _post(client, gather, press)
    assert response.text.endswith("<Response><Hangup/></Response>")
    assert (await _confirmation(shop, order)).state == "SELLER_REVIEW"


async def test_an_unoffered_key_repeats_the_intro_once(client: AsyncClient, live: Live) -> None:
    shop, order, sid, gather = await _answered(client, live)
    response = await _post(
        client,
        gather,
        {"AccountSid": SID, "CallSid": sid, "CallStatus": "in-progress", "Digits": "9"},
    )
    assert response.text.count("<Gather") == 1 and "try=2" in response.text
    second = response.text.split('action="', 1)[1].split('"', 1)[0].replace("&amp;", "&")
    last = await _post(
        client,
        second,
        {"AccountSid": SID, "CallSid": sid, "CallStatus": "in-progress", "Digits": "8"},
    )
    assert last.text.endswith("<Response><Hangup/></Response>")
    assert (await _confirmation(shop, order)).state == "CALLING"


async def test_unsigned_or_rewritten_requests_are_refused(client: AsyncClient, live: Live) -> None:
    shop, order, sid, gather = await _answered(client, live)
    press = {"AccountSid": SID, "CallSid": sid, "CallStatus": "in-progress", "Digits": "1"}
    parts = urlsplit(gather)
    unsigned = await client.post(
        f"{parts.path}?{parts.query}",
        content=urlencode(press),
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert unsigned.status_code == 403 and "<Hangup/>" in unsigned.text
    # Signed by "Twilio", but our own sig no longer matches what the URL names.
    rewritten = gather.replace("try=1", "try=2")
    refused = await _post(client, rewritten, press)
    assert refused.status_code == 403
    bad_status = await _post(
        client,
        live.transport.status_url(),
        {"AccountSid": SID, "CallSid": sid, "CallStatus": "busy"},
        sign="https://elsewhere.test/status",
    )
    assert bad_status.status_code == 401
    assert (await _confirmation(shop, order)).state == "CALLING"


async def test_the_routes_are_closed_when_twilio_is_not_this_deployments_transport(
    client: AsyncClient,
) -> None:
    for path in ("twiml", "gather", "status"):
        response = await client.post(
            f"/v1/webhooks/voice/twilio/{path}",
            content="CallSid=x",
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        assert response.status_code == 404
