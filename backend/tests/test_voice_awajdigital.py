"""AwajDigital voice surveys (launch run 19, docs/providers/voice/awajdigital/CONTRACT.md).

The adapter against an ``httpx.MockTransport`` standing in for
api.awajdigital.com: the direct-order body, what each answer means (and which
may fall back), the lost-answer probe with the same ``request_id``. Then end to
end through the dispatcher and the webhook: the webhook body is never trusted
(the result is fetched), press 1 / 2 / 5-then-1 / 3, the 3-minute poll, the
estimated cost, and the Twilio-style fallback that never rings twice.
"""

from __future__ import annotations

import io
import json
import re
import uuid
import wave
from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import httpx
import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.common.feature_flags import FlagKey
from app.common.provider_health import ProviderHealth
from app.confirmations import calls, jobs
from app.confirmations.models import ConfirmationAttempt
from app.core.config import AppEnv, Settings, get_settings
from app.core.redaction import redact_text
from app.db.session import system_session
from app.voice import awaj_flow
from app.voice.awajdigital import (
    PROMPT_TEXT,
    AwajVoiceTransport,
    CallAudio,
    Prompt,
    SurveyResult,
    choice,
    estimated_cost_paisa,
    request_id,
    result_events,
)
from app.voice.manifest import VoiceCapability, VoiceFact, load_voice_manifest
from app.voice.models import VoiceCallCharge, VoiceProviderConnection
from app.voice.transport import (
    DtmfAction,
    DtmfOption,
    MockVoiceTransport,
    VoiceCall,
    VoiceCallOutcome,
    VoiceEventKind,
    build_fallback_transport,
    build_voice_transport,
)
from app.voice.tts import TtsFormat, is_wav_8k_mono, silent_wav
from tests.test_shop_contact_routing import _set_contact, _tenant_flag
from tests.test_voice_calls import (  # noqa: F401  (fixtures)
    NOON,
    Clock,
    _confirmation,
    _queued,
    _reset_voice,
    _rows,
    _shop,
    engine_on,
)

TOKEN = "test-awaj-token-0123456789"
SENDER = "8809610000000"
SECRET = "awaj-webhook-secret-0123456789abcdef"
AUDIO = "voice/00000000-0000-0000-0000-000000000000/intro-v1.wav"
AWAJ = "awajdigital"


def _phone() -> str:
    return f"017{uuid.uuid4().int % 100_000_000:08d}"


# --------------------------------------------------------------------- fakes ---


@dataclass
class FakeAwaj:
    """api.awajdigital.com: direct-order and the survey result."""

    created: list[dict[str, Any]] = field(default_factory=list)
    #: Scripted answers to the next creates: a status code or an exception.
    answers: deque[Any] = field(default_factory=deque)
    surveys: dict[str, dict[str, Any]] = field(default_factory=dict)
    results: dict[str, dict[str, Any]] = field(default_factory=dict)
    fetched: list[str] = field(default_factory=list)
    #: Unique across tests: the test database is shared, as survey ids are per account.
    next_id: int = field(default_factory=lambda: 10_000_000 + uuid.uuid4().int % 10**9)

    def finish(
        self,
        survey_id: str,
        *,
        status: str = "answered",
        keys: list[str] | None = None,
        duration: int | None = 14,
        complete: bool = True,
    ) -> None:
        self.results[survey_id] = {
            "status": status,
            "keys": keys or [],
            "duration": duration if status == "answered" else None,
            "complete": complete,
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        assert request.headers["accept"] == "application/json"
        if request.method == "POST" and request.url.path == "/api/v1/surveys/direct-order":
            body = json.loads(request.content)
            self.created.append(body)
            if self.answers:
                answer = self.answers.popleft()
                if isinstance(answer, Exception):
                    raise answer
                if answer != 201:
                    return httpx.Response(answer, json={"success": False, "message": "no"})
            if any(s["request_id"] == body["request_id"] for s in self.surveys.values()):
                return httpx.Response(409, json={"success": False, "message": "Request already"})
            self.next_id += 1
            survey_id = str(self.next_id)
            self.surveys[survey_id] = body
            return httpx.Response(
                201,
                json={
                    "success": True,
                    "survey": {"id": int(survey_id), "status": "surveying", "totalCount": 1},
                },
            )
        found = re.fullmatch(r"/api/surveys/(\d+)/result", request.url.path)
        if request.method == "GET" and found:
            survey_id = found.group(1)
            self.fetched.append(survey_id)
            body = self.surveys.get(survey_id)
            if body is None:
                return httpx.Response(404, json={"success": False, "message": "not found"})
            result = self.results.get(survey_id)
            complete = bool(result and result["complete"])
            number = {
                "number": body["phone_numbers"][0],
                "status": result["status"] if result else "pending",
                "duration": result["duration"] if result else None,
                "pressedKeys": result["keys"] if result else [],
            }
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "survey": {
                        "id": int(survey_id),
                        "status": "completed" if complete else "surveying",
                        "metadata": body.get("metadata"),
                    },
                    "isComplete": complete,
                    "numbers": [number],
                },
            )
        return httpx.Response(404)


class Links:
    """Stand-in for R2AudioLinks: signed-looking links, or a failure."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.fail = False

    async def for_call(self, intro_ref: str) -> CallAudio:
        self.asked.append(intro_ref)
        if self.fail:
            raise RuntimeError("AWAJ_PROMPTS_NEED_TTS")
        return CallAudio(
            intro=f"https://r2.example.test/{intro_ref}?X-Amz-Signature=a",
            prompts={p: f"https://r2.example.test/{p.value}.wav?X-Amz-Signature=a" for p in Prompt},
        )


def _transport(
    fake: FakeAwaj, links: Links | None = None, base: str = "https://api.example.test"
) -> AwajVoiceTransport:
    return AwajVoiceTransport(
        api_token=TOKEN,
        sender=SENDER,
        webhook_secret=SECRET,
        public_base_url=base,
        base_url="https://api.awaj.example.test",
        links=links or Links(),
        client=httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)),
        probe_delay_seconds=0,
    )


def _call(**overrides: Any) -> VoiceCall:
    values: dict[str, Any] = {
        "to_e164": "+8801700000001",
        "client_ref": f"confirmation:{uuid.uuid4()}:1",
        "audio_ref": AUDIO,
        "metadata": {"confirmation_id": "c", "attempt": "1", "tenant_id": "t"},
    }
    values.update(overrides)
    return VoiceCall(**values)


def _timeout(request: httpx.Request | None = None) -> httpx.ReadTimeout:
    return httpx.ReadTimeout("read timed out")


# ------------------------------------------------------------- the adapter ---


async def test_one_number_one_question_keys_1_2_3_and_no_provider_retry() -> None:
    fake = FakeAwaj()
    call = _call()
    result = await _transport(fake).place_call(call)
    assert (result.outcome, result.provider_ref) == (VoiceCallOutcome.PLACED, str(fake.next_id))
    (body,) = fake.created
    assert body["request_id"] == call.client_ref and 16 <= len(body["request_id"]) <= 64
    assert body["sender"] == SENDER
    assert body["phone_numbers"] == ["01700000001"]  # 01XXXXXXXXX, one number
    assert body["question_voices"] == [f"https://r2.example.test/{AUDIO}?X-Amz-Signature=a"]
    assert body["invalid_voice"].endswith("/INVALID.wav?X-Amz-Signature=a")
    assert body["config"] == {"retry_count": 0}
    assert body["webhook_url"] == f"https://api.example.test/v1/webhooks/voice/awajdigital/{SECRET}"
    assert body["metadata"] == {
        "confirmation_id": "c",
        "attempt": "1",
        "tenant_id": "t",
        "client_ref": call.client_ref,
    }
    one, two, three = body["dtmf_options"]
    assert one == {"key": "1", "option_type": "voice", "voices": [one["voices"][0]]}
    assert one["voices"][0].endswith("/THANKS.wav?X-Amz-Signature=a")
    assert two["key"] == "2" and two["voices"][0].endswith("/CANCELLED.wav?X-Amz-Signature=a")
    # No transfer number: 3 says the shop will call back.
    assert three["option_type"] == "voice" and three["voices"][0].endswith(
        "/CALLBACK.wav?X-Amz-Signature=a"
    )
    assert "01700000001" not in repr(call) and "Signature" not in repr(
        CallAudio("x", {Prompt.THANKS: "y"})
    )


async def test_key_3_transfers_to_the_shop_with_ringback_and_busy_prompts() -> None:
    fake = FakeAwaj()
    await _transport(fake).place_call(_call(transfer_e164="+8801700000501"))
    three = fake.created[0]["dtmf_options"][2]
    assert three["key"] == "3" and three["option_type"] == "transfer"
    assert three["transfer_numbers"] == ["01700000501"]
    assert three["ringback_voice"].endswith("/RINGBACK.wav?X-Amz-Signature=a")
    assert three["all_busy_voice"].endswith("/ALL_BUSY.wav?X-Amz-Signature=a")


@pytest.mark.parametrize(
    ("status", "outcome", "fallback", "auth"),
    [
        (402, VoiceCallOutcome.FAILED, True, False),
        (403, VoiceCallOutcome.FAILED, True, True),
        (401, VoiceCallOutcome.FAILED, True, True),
        (500, VoiceCallOutcome.FAILED, True, False),
        (503, VoiceCallOutcome.FAILED, True, False),
        (409, VoiceCallOutcome.DUPLICATE, False, False),
        (400, VoiceCallOutcome.REJECTED, False, False),
        (422, VoiceCallOutcome.REJECTED, False, False),
    ],
)
async def test_what_each_answer_means(
    status: int, outcome: VoiceCallOutcome, fallback: bool, auth: bool
) -> None:
    fake = FakeAwaj(answers=deque([status]))
    result = await _transport(fake).place_call(_call())
    assert (result.outcome, result.fallback_ok, result.auth_failure) == (outcome, fallback, auth)
    assert len(fake.created) == 1
    assert result.may_have_called is (outcome is VoiceCallOutcome.DUPLICATE)


async def test_unreachable_or_no_audio_falls_back_without_a_request() -> None:
    fake = FakeAwaj(answers=deque([httpx.ConnectError("refused")]))
    result = await _transport(fake).place_call(_call())
    assert (result.outcome, result.fallback_ok, result.detail) == (
        VoiceCallOutcome.FAILED,
        True,
        "AWAJ_UNREACHABLE",
    )
    links = Links()
    links.fail = True
    quiet = FakeAwaj()
    result = await _transport(quiet, links).place_call(_call())
    assert (result.outcome, result.fallback_ok) == (VoiceCallOutcome.FAILED, True)
    assert quiet.created == []


@pytest.mark.parametrize(
    ("second", "outcome"),
    [
        (409, VoiceCallOutcome.DUPLICATE),  # the first one was created
        (201, VoiceCallOutcome.PLACED),  # it was not; this one is the only survey
        (500, VoiceCallOutcome.UNKNOWN),  # cannot tell: the seller, never a fallback
        ("timeout", VoiceCallOutcome.UNKNOWN),
    ],
)
async def test_a_lost_answer_is_asked_again_with_the_same_request_id(
    second: Any, outcome: VoiceCallOutcome
) -> None:
    fake = FakeAwaj(answers=deque([_timeout(), _timeout() if second == "timeout" else second]))
    result = await _transport(fake).place_call(_call())
    assert result.outcome is outcome and result.fallback_ok is False
    first, again = fake.created
    assert first == again


async def test_not_a_bd_mobile_or_a_segmented_call_is_refused_unsent() -> None:
    fake = FakeAwaj()
    transport = _transport(fake)
    assert (await transport.place_call(_call(to_e164="+14155550100"))).outcome is (
        VoiceCallOutcome.REJECTED
    )
    with_zero = _call(dtmf_options=(DtmfOption("0", DtmfAction.CONFIRM),))
    assert (await transport.place_call(with_zero)).outcome is VoiceCallOutcome.REJECTED
    assert fake.created == []
    # The generic signed-callback route never accepts AwajDigital's webhook.
    assert await transport.verify_callback({}, b"{}") is False


def test_the_answer_is_the_last_key_1_2_or_3() -> None:
    assert choice(("1",)) == "1"
    assert choice(("5", "1")) == "1"
    assert choice(("2", "4", "1")) == "1"
    assert choice(("3", "9")) == "3"
    assert choice(("5",)) is None and choice(()) is None


def test_a_finished_survey_becomes_events_and_an_unfinished_one_none() -> None:
    meta = {"client_ref": "confirmation:x:1"}
    answered = SurveyResult("9", True, meta, "answered", 45, ("5", "2"))
    kinds = [(e.kind, e.digit) for e in result_events(answered)]
    assert kinds == [
        (VoiceEventKind.ANSWERED, None),
        (VoiceEventKind.DTMF, "2"),
        (VoiceEventKind.COMPLETED, None),
    ]
    assert all(e.client_ref == "confirmation:x:1" for e in result_events(answered))
    no_key = SurveyResult("9", True, meta, "answered", 8, ("7",))
    assert [e.kind for e in result_events(no_key)] == [
        VoiceEventKind.ANSWERED,
        VoiceEventKind.COMPLETED,
    ]
    missed = SurveyResult("9", True, meta, "not_answered", None, ())
    assert [e.kind for e in result_events(missed)] == [VoiceEventKind.NO_ANSWER]
    failed = SurveyResult("9", True, meta, "failed", None, ())
    assert [e.kind for e in result_events(failed)] == [VoiceEventKind.FAILED]
    assert result_events(SurveyResult("9", False, meta, "answered", 5, ("5",))) == []


def test_cost_is_whole_minutes_rounded_up_at_55_paisa() -> None:
    assert [estimated_cost_paisa(s, 55) for s in (None, 0, 1, 60, 61, 125)] == [
        0,
        0,
        55,
        55,
        110,
        165,
    ]
    assert request_id("short") == "short-----------"


async def test_the_result_is_read_with_our_token() -> None:
    fake = FakeAwaj()
    transport = _transport(fake)
    placed = await transport.place_call(_call())
    assert placed.provider_ref is not None
    fake.finish(placed.provider_ref, keys=["5", "1"], duration=31)
    result = await transport.fetch_result(placed.provider_ref)
    assert result is not None and result.complete
    assert (result.number_status, result.duration_seconds, result.pressed) == (
        "answered",
        31,
        ("5", "1"),
    )
    assert result.metadata["client_ref"].startswith("confirmation:")
    assert await transport.fetch_result("not-a-number") is None
    assert await transport.fetch_result("1") is None  # 404


# ------------------------------------------------- manifest, settings, TTS ---


def test_the_shipped_manifest_is_ready_and_says_what_the_contract_says() -> None:
    manifest = load_voice_manifest(AWAJ)
    assert manifest is not None and manifest.ready_for_calls, (
        manifest and manifest.missing_for_calls
    )
    assert manifest.supports(VoiceCapability.DTMF_CAPTURE)
    assert manifest.supports(VoiceCapability.CALL_TRANSFER)
    assert manifest.supports(VoiceCapability.RESULT_FETCH)
    assert not manifest.supports(VoiceCapability.CALLBACK_SIGNATURE)
    assert not manifest.supports(VoiceCapability.INBOUND_CALLS)
    assert not manifest.supports(VoiceCapability.DYNAMIC_AUDIO)
    assert not manifest.supports(VoiceCapability.AUDIO_UPLOAD)  # fetched by URL
    assert manifest.audio_format == "wav_pcm16_8000_mono"
    assert manifest.fact(VoiceFact.PRICE_PER_MINUTE_PAISA) == 55
    assert manifest.call_warnings == ["MAX_CALL_SECONDS_UNKNOWN"]
    assert manifest.as_dict()["credential_source"] == "environment"


def test_a_provider_without_signature_or_result_fetch_is_still_not_ready() -> None:
    from app.voice.manifest import parse_voice_manifest

    unsigned = parse_voice_manifest(
        {
            "provider": "nosig",
            "capabilities": {
                "dtmf_capture": {"state": True, "verified_at": "2026-11-30", "evidence": "x"}
            },
        }
    )
    assert "CALLBACK_SIGNATURE_UNVERIFIED" in unsigned.missing_for_calls
    assert "MAX_CALL_SECONDS_UNVERIFIED" in unsigned.missing_for_calls


def _awaj_settings(**extra: Any) -> Settings:
    return Settings(
        app_env=AppEnv.LOCAL,
        voice_transport=AWAJ,
        awaj_api_token=TOKEN,
        awaj_sender=SENDER,
        awaj_webhook_secret=SECRET,
        **extra,
    )


def test_awajdigital_settings_need_token_sender_and_secret() -> None:
    with pytest.raises(ValueError, match="AWAJ_API_TOKEN, AWAJ_SENDER and AWAJ_WEBHOOK_SECRET"):
        Settings(app_env=AppEnv.LOCAL, voice_transport=AWAJ)
    with pytest.raises(ValueError, match="AWAJ_SENDER is a sender"):
        Settings(app_env=AppEnv.LOCAL, awaj_sender="01700000000")
    for bad in ("0961000000", "096100000000", "08610000000", "+8809610000000"):
        with pytest.raises(ValueError, match="AWAJ_SENDER is a sender"):
            Settings(app_env=AppEnv.LOCAL, awaj_sender=bad)


def test_awajdigital_sender_accepts_the_listed_09_form() -> None:
    # A live account lists its sender as 09… (11 digits); it is sent unchanged.
    settings = Settings(
        app_env=AppEnv.LOCAL,
        voice_transport=AWAJ,
        awaj_api_token=TOKEN,
        awaj_sender=" 09610000000 ",
        awaj_webhook_secret=SECRET,
    )
    assert settings.awaj_sender == "09610000000"
    assert settings.awaj_configured
    assert _awaj_settings().awaj_sender == SENDER
    with pytest.raises(ValueError, match="at least 24 characters"):
        Settings(app_env=AppEnv.LOCAL, awaj_webhook_secret="short")
    with pytest.raises(ValueError, match="VOICE_FALLBACK_TRANSPORT=twilio"):
        _awaj_settings(voice_fallback_transport="twilio")
    with pytest.raises(ValueError, match="must differ"):
        Settings(
            app_env=AppEnv.LOCAL,
            voice_transport="twilio",
            voice_fallback_transport="twilio",
            twilio_account_sid="AC" + "0" * 32,
            twilio_auth_token="t" * 32,
            twilio_caller_id="+8801700009999",
        )
    settings = _awaj_settings(
        voice_fallback_transport="twilio",
        twilio_account_sid="AC" + "0" * 32,
        twilio_auth_token="t" * 32,
        twilio_caller_id="+8801700009999",
    )
    primary = build_voice_transport(settings)
    backup = build_fallback_transport(settings)
    assert isinstance(primary, AwajVoiceTransport) and primary.availability().can_place_calls
    assert backup is not None and backup.name == "twilio"
    assert build_fallback_transport(_awaj_settings()) is None
    assert TOKEN not in repr(primary)


def test_the_webhook_token_never_reaches_a_log_line() -> None:
    line = f"POST /v1/webhooks/voice/awajdigital/{SECRET} 200"
    assert SECRET not in redact_text(line)
    assert redact_text(line).startswith("POST /v1/webhooks/voice/awajdigital/")


def _wav(rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * rate)
    return buffer.getvalue()


async def test_google_makes_linear16_at_8000_hz_and_its_header_is_checked() -> None:
    import base64

    from app.voice.google_tts import GoogleTtsClient
    from app.voice.tts import TtsError
    from tests.test_google_tts import FakeCredentials

    seen: list[dict[str, Any]] = []
    audio = {"content": _wav(8000)}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(
            200, json={"audioContent": base64.b64encode(audio["content"]).decode()}
        )

    client = GoogleTtsClient(
        None,
        credentials=FakeCredentials(),
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    made = await client.synthesize("ধন্যবাদ", language="bn-BD", audio_format=TtsFormat.WAV_8K_MONO)
    assert made.content_type == "audio/wav" and is_wav_8k_mono(made.content)
    assert seen[-1]["audioConfig"] == {"audioEncoding": "LINEAR16", "sampleRateHertz": 8000}
    mp3 = await client.synthesize("x", language="bn-BD")
    assert seen[-1]["audioConfig"] == {"audioEncoding": "MP3"} and mp3.content_type == "audio/mpeg"
    audio["content"] = _wav(16000)  # not what was asked: refused, not retried
    with pytest.raises(TtsError) as caught:
        await client.synthesize("x", language="bn-BD", audio_format=TtsFormat.WAV_8K_MONO)
    assert caught.value.code == "GOOGLE_TTS_NOT_WAV_8K_MONO" and not caught.value.retryable
    assert is_wav_8k_mono(silent_wav()) and not is_wav_8k_mono(b"ID3" + b"\x00" * 64)


def test_intros_are_made_as_wav_when_awajdigital_is_a_transport() -> None:
    from app.voice.intro import tts_format

    assert tts_format(_awaj_settings()) is TtsFormat.WAV_8K_MONO
    assert tts_format(Settings(app_env=AppEnv.LOCAL)) is TtsFormat.MP3


async def test_each_prompt_is_made_once_by_tts_and_signed_for_an_hour(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.voice import intro
    from app.voice.tts import FakeTtsClient

    class Store:
        def __init__(self) -> None:
            self.files: dict[str, bytes] = {}
            self.signed: list[tuple[str, int]] = []

        async def get(self, key: str) -> bytes:
            if key not in self.files:
                raise RuntimeError("R2 object operation failed")
            return self.files[key]

        async def put(self, key: str, content: bytes, content_type: str = "") -> None:
            assert content_type == "audio/wav"
            self.files[key] = content

        async def presigned_get_url(self, key: str, *, expires_seconds: int = 600) -> str:
            self.signed.append((key, expires_seconds))
            return f"https://r2.example.test/{key}"

    store, tts = Store(), FakeTtsClient()
    monkeypatch.setattr(intro, "audio_storage", lambda: store)
    monkeypatch.setattr(intro, "tts_client", lambda: tts)
    monkeypatch.setattr(awaj_flow, "_MADE", set())
    links = awaj_flow.R2AudioLinks()
    first = await links.for_call(AUDIO)
    assert first.intro == f"https://r2.example.test/{AUDIO}"
    assert set(first.prompts) == set(Prompt) and len(tts.requests) == len(Prompt)
    assert {text for text, _lang in tts.requests} == set(PROMPT_TEXT.values())
    assert set(tts.formats) == {TtsFormat.WAV_8K_MONO}
    assert {seconds for _key, seconds in store.signed} == {3600}
    awaj_flow._MADE.clear()  # a new process: found in R2, not made again
    await links.for_call(AUDIO)
    assert len(tts.requests) == len(Prompt)
    tts.available = False
    awaj_flow._MADE.clear()
    store.files.clear()
    with pytest.raises(RuntimeError, match="AWAJ_PROMPTS_NEED_TTS"):
        await links.for_call(AUDIO)


# ------------------------------------------------------------- end to end ---


@dataclass
class Live:
    fake: FakeAwaj
    transport: AwajVoiceTransport
    links: Links
    backup: MockVoiceTransport
    clock: Clock
    low_balance: list[str]


async def _clean() -> None:
    async with system_session("test: clean awajdigital") as db:
        for provider in (AWAJ, "mock"):
            await db.execute(
                sa.delete(VoiceProviderConnection).where(
                    VoiceProviderConnection.provider == provider
                )
            )
            await db.execute(sa.delete(ProviderHealth).where(ProviderHealth.provider == provider))


@pytest.fixture
async def live(engine_on: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Live]:  # noqa: F811
    fake, links = FakeAwaj(), Links()
    transport = _transport(fake, links, base=get_settings().public_base_url)
    backup = MockVoiceTransport()
    monkeypatch.setattr(calls, "voice_transport", lambda: transport)
    monkeypatch.setattr(calls, "fallback_transport", lambda: backup)

    async def audio(_db: Any, _tenant_id: uuid.UUID, **_kw: Any) -> str:
        return AUDIO

    monkeypatch.setattr(calls, "intro_audio_ref", audio)
    clock = Clock(NOON)
    for module in (jobs, calls, awaj_flow):
        monkeypatch.setattr(module, "utc_now", clock)
    pushed: list[str] = []

    async def low_balance() -> str:
        pushed.append("NOTIFIED")
        return "NOTIFIED"

    monkeypatch.setattr(awaj_flow, "notify_low_balance", low_balance)
    await _reset_voice()
    await _clean()
    async with system_session("test: awajdigital accounts") as db:
        for provider in (AWAJ, "mock"):
            db.add(
                VoiceProviderConnection(
                    provider=provider, enabled=True, created_by="test", updated_by="test", config={}
                )
            )
    yield Live(fake, transport, links, backup, clock, pushed)
    await _clean()
    await _reset_voice()


async def _placed(client: AsyncClient, live: Live) -> tuple[dict[str, Any], Any, str]:
    shop = await _shop(client, _phone())
    order = await _queued(client, shop, _phone())
    counts = await jobs.dispatch_confirmation_calls()
    assert counts.get("PLACED") == 1, counts
    return shop, order, str(live.fake.next_id)


async def _attempt(shop: dict[str, Any], order: Any) -> ConfirmationAttempt:
    row = await _confirmation(shop, order)
    (attempt,) = await _rows(
        shop, ConfirmationAttempt, ConfirmationAttempt.confirmation_id == row.id
    )
    return attempt


async def _hint(client: AsyncClient, survey_id: str, *, token: str = SECRET, lie: str = "2") -> int:
    """What AwajDigital posts; the body's own answer is a lie the route ignores."""
    response = await client.post(
        f"/v1/webhooks/voice/awajdigital/{token}",
        json={
            "survey_id": int(survey_id),
            "metadata": {},
            "results": [{"phone_number": "01700000000", "status": "answered", "response": lie}],
        },
    )
    return response.status_code


async def test_press_1_confirms_from_the_fetched_result_not_the_webhook_body(
    client: AsyncClient, live: Live
) -> None:
    shop, order, survey = await _placed(client, live)
    attempt = await _attempt(shop, order)
    assert (attempt.provider, attempt.provider_ref, attempt.status) == (AWAJ, survey, "PLACED")
    body = live.fake.created[-1]
    assert body["metadata"]["tenant_id"] == shop["tenant_id"]
    assert body["metadata"]["attempt"] == "1"
    assert body["dtmf_options"][2]["option_type"] == "voice"  # routing off: no transfer

    assert await _hint(client, survey, token="wrong-token-0123456789abcdef") == 404
    assert live.fake.fetched == []
    assert await _hint(client, survey) == 200  # not finished yet: nothing applied
    assert (await _confirmation(shop, order)).state == "CALLING"

    live.fake.finish(survey, keys=["1"], duration=14)
    assert await _hint(client, survey, lie="2") == 200
    assert (await _confirmation(shop, order)).state == "CONFIRMED"
    done = await _attempt(shop, order)
    assert (done.dtmf, done.status, done.duration_seconds) == ("1", "CONFIRMED", 14)
    assert (done.cost_paisa, done.cost_quality) == (55, "ESTIMATED")

    fetched = len(live.fake.fetched)
    assert await _hint(client, survey) == 200  # a repeat: settled, not fetched again
    assert len(live.fake.fetched) == fetched
    assert live.backup.calls == []


@pytest.mark.parametrize(
    ("keys", "state", "dtmf"),
    [(["2"], "CANCELLED", "2"), (["5", "1"], "CONFIRMED", "1"), (["7"], "NO_ANSWER", None)],
)
async def test_press_2_cancels_and_a_wrong_key_then_1_confirms(
    client: AsyncClient, live: Live, keys: list[str], state: str, dtmf: str | None
) -> None:
    shop, order, survey = await _placed(client, live)
    live.fake.finish(survey, keys=keys, duration=61)
    assert await _hint(client, survey) == 200
    assert (await _confirmation(shop, order)).state == state
    attempt = await _attempt(shop, order)
    assert attempt.dtmf == dtmf and attempt.cost_paisa == 110


async def test_press_3_is_transferred_inside_the_call_and_the_seller_is_asked(
    client: AsyncClient, live: Live
) -> None:
    shop = await _shop(client, _phone())
    await _set_contact(client, shop, "01700000501")
    await _tenant_flag(shop, FlagKey.VOICE_ROUTING_ENABLED)
    order = await _queued(client, shop, _phone())
    assert (await jobs.dispatch_confirmation_calls()).get("PLACED") == 1
    survey = str(live.fake.next_id)
    three = live.fake.created[-1]["dtmf_options"][2]
    assert three["option_type"] == "transfer" and three["transfer_numbers"] == ["01700000501"]
    live.fake.finish(survey, keys=["3"], duration=95)
    assert await _hint(client, survey) == 200
    assert (await _confirmation(shop, order)).state == "SELLER_REVIEW"
    attempt = await _attempt(shop, order)
    assert (attempt.status, attempt.cost_paisa) == ("CALLBACK", 110)


async def test_without_a_webhook_the_dispatcher_polls_after_three_minutes(
    client: AsyncClient, live: Live
) -> None:
    shop, order, survey = await _placed(client, live)
    live.fake.finish(survey, status="not_answered")
    live.clock.at = NOON + timedelta(minutes=2)
    await jobs.dispatch_confirmation_calls()
    assert survey not in live.fake.fetched
    live.clock.at = NOON + timedelta(minutes=4)
    counts = await jobs.dispatch_confirmation_calls()
    assert counts.get("awaj_APPLIED") == 1, counts
    assert (await _confirmation(shop, order)).state == "NO_ANSWER"
    attempt = await _attempt(shop, order)
    assert (attempt.status, attempt.cost_paisa) == ("NO_ANSWER", 0)
    live.clock.at = NOON + timedelta(minutes=5)
    await jobs.dispatch_confirmation_calls()  # no longer CALLING: not polled again
    assert live.fake.fetched.count(survey) == 1


async def test_402_falls_back_once_records_the_provider_and_tells_the_operator(
    client: AsyncClient, live: Live
) -> None:
    live.fake.answers.append(402)
    shop = await _shop(client, _phone())
    order = await _queued(client, shop, _phone())
    counts = await jobs.dispatch_confirmation_calls()
    assert counts.get("fallback") == 1 and counts.get("PLACED") == 1, counts
    assert len(live.fake.created) == 1 and len(live.backup.calls) == 1
    (fallback_call,) = live.backup.calls
    assert fallback_call.client_ref == live.fake.created[0]["request_id"]
    attempt = await _attempt(shop, order)
    assert attempt.provider == "mock"
    assert attempt.provider_ref == live.backup.provider_ref_for(fallback_call.client_ref)
    (charge,) = await _rows(shop, VoiceCallCharge, VoiceCallCharge.attempt_id == attempt.id)
    assert charge.provider == "mock"
    assert live.low_balance == ["NOTIFIED"]
    assert (await _confirmation(shop, order)).state == "CALLING"


async def test_a_lost_answer_never_falls_back(client: AsyncClient, live: Live) -> None:
    live.fake.answers.extend([_timeout(), 500])
    shop = await _shop(client, _phone())
    order = await _queued(client, shop, _phone())
    counts = await jobs.dispatch_confirmation_calls()
    assert counts.get("UNKNOWN") == 1, counts
    assert live.backup.calls == [] and len(live.fake.created) == 2
    assert (await _confirmation(shop, order)).state == "SELLER_REVIEW"


async def test_a_refused_request_goes_to_the_seller_not_the_fallback(
    client: AsyncClient, live: Live
) -> None:
    live.fake.answers.append(422)
    shop = await _shop(client, _phone())
    order = await _queued(client, shop, _phone())
    counts = await jobs.dispatch_confirmation_calls()
    assert counts.get("REJECTED") == 1, counts
    assert live.backup.calls == []
    assert (await _confirmation(shop, order)).state == "SELLER_REVIEW"


async def test_while_awajdigital_is_off_the_fallback_places_every_call(
    client: AsyncClient, live: Live
) -> None:
    async with system_session("test: awaj off") as db:
        await db.execute(
            sa.update(VoiceProviderConnection)
            .where(VoiceProviderConnection.provider == AWAJ)
            .values(enabled=False)
        )
    shop = await _shop(client, _phone())
    order = await _queued(client, shop, _phone())
    counts = await jobs.dispatch_confirmation_calls()
    assert counts.get("PLACED") == 1, counts
    assert live.fake.created == [] and len(live.backup.calls) == 1
    assert (await _attempt(shop, order)).provider == "mock"


async def test_the_route_is_closed_when_awajdigital_is_not_a_transport(
    client: AsyncClient,
) -> None:
    response = await client.post(f"/v1/webhooks/voice/awajdigital/{SECRET}", json={"survey_id": 1})
    assert response.status_code == 404
