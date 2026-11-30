"""Azure AI Speech for shop intros (2026-12-01, docs/providers/tts/azure/CONTRACT.md).

The client against an ``httpx.MockTransport`` for the regional endpoint (no
key, no network): the SSML body, the key and format headers, which failures
the outbox retries and that a 429 is a quota refusal. Then the quota rule: a
shop keeps its intro or plays the generic one (no shop name, one shared file),
the operator hears about it once, and the shop's own intro still comes later.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.core.config import AppEnv, Settings, reset_settings_cache
from app.db.session import session_scope, system_session
from app.notifications.models import Notification, NotificationKind
from app.notifications.templates import render
from app.voice import intro
from app.voice.azure_tts import (
    OUTPUT_FORMATS,
    AzureTtsClient,
    ssml,
    synthesize_url,
    voice_locale,
)
from app.voice.intro import (
    GENERIC_INTRO_SCRIPT,
    IntroAudioService,
    generic_intro_key,
    intro_script,
)
from app.voice.tts import (
    DisabledTtsClient,
    FakeTtsClient,
    TtsAvailability,
    TtsError,
    TtsFormat,
    build_tts_client,
    silent_wav,
)
from tests.test_auth_flow import auth_header
from tests.test_voice_calls import _shop, _Tenant
from tests.test_voice_intro import (  # noqa: F401  (fixtures, imported for pytest)
    Store,
    _handle,
    _intros,
    _listen_and_turn_on,
    _requests,
    _status,
    admin_client,
    engine_on,
    live_voice,
    store,
    tts,
)

URL = "https://southeastasia.tts.speech.microsoft.com/cognitiveservices/v1"
#: An MP3 frame header and some bytes: what inspect_audio calls audio/mpeg.
MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" * 64
WAV_8K = silent_wav(milliseconds=300)


def _client(
    status: int = 200,
    content: bytes | None = None,
    *,
    seen: list[httpx.Request] | None = None,
    **kw: Any,
) -> AzureTtsClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if content is not None:
            body = content
        else:
            wav = request.headers["x-microsoft-outputformat"].startswith("riff-")
            body = WAV_8K if wav else MP3
        return httpx.Response(status, content=body)

    return AzureTtsClient(
        "test-key",
        "southeastasia",
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        **kw,
    )


def _phone() -> str:
    return f"017{uuid.uuid4().int % 100_000_000:08d}"


# ------------------------------------------------------------- the client ---


async def test_one_ssml_post_with_the_key_the_voice_and_the_format() -> None:
    seen: list[httpx.Request] = []
    client = _client(seen=seen)
    wav = await client.synthesize(
        "Rupa & 'Sons' <1>", language="bn-BD", audio_format=TtsFormat.WAV_8K_MONO
    )
    mp3 = await client.synthesize("আসসালামু আলাইকুম", language="bn-BD")
    assert (wav.content, wav.content_type) == (WAV_8K, "audio/wav")
    assert (mp3.content, mp3.content_type) == (MP3, "audio/mpeg")
    first, second = seen
    assert str(first.url) == URL and first.method == "POST"
    assert first.headers["ocp-apim-subscription-key"] == "test-key"
    assert "authorization" not in first.headers
    assert first.headers["content-type"] == "application/ssml+xml"
    assert first.headers["user-agent"] == "ecomsbd"
    assert first.headers["x-microsoft-outputformat"] == "riff-8khz-16bit-mono-pcm"
    assert second.headers["x-microsoft-outputformat"] == "audio-16khz-32kbitrate-mono-mp3"
    assert first.content.decode() == (
        "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='bn-BD'>"
        "<voice name='bn-BD-NabanitaNeural'>Rupa &amp; &apos;Sons&apos; &lt;1&gt;</voice></speak>"
    )
    assert "আসসালামু আলাইকুম" in second.content.decode("utf-8")
    assert OUTPUT_FORMATS == {
        TtsFormat.WAV_8K_MONO: "riff-8khz-16bit-mono-pcm",
        TtsFormat.MP3: "audio-16khz-32kbitrate-mono-mp3",
    }


@pytest.mark.parametrize(
    ("status", "content", "code", "retryable", "quota"),
    [
        (429, b"", "AZURE_TTS_429", True, True),
        (503, b"", "AZURE_TTS_503", True, False),
        (502, b"", "AZURE_TTS_502", True, False),
        (401, b"", "AZURE_TTS_401", False, False),
        (400, b"", "AZURE_TTS_400", False, False),
        (415, b"", "AZURE_TTS_415", False, False),
        (403, b"", "AZURE_TTS_403", False, False),
        (200, b"", "AZURE_TTS_EMPTY_AUDIO", True, False),
        (200, MP3, "AZURE_TTS_NOT_WAV_8K_MONO", False, False),
        (200, silent_wav(milliseconds=300, rate=16000), "AZURE_TTS_NOT_WAV_8K_MONO", False, False),
    ],
)
async def test_what_the_outbox_retries_and_what_is_a_quota(
    status: int, content: bytes, code: str, retryable: bool, quota: bool
) -> None:
    with pytest.raises(TtsError) as caught:
        await _client(status, content).synthesize(
            "x", language="bn-BD", audio_format=TtsFormat.WAV_8K_MONO
        )
    assert (caught.value.code, caught.value.retryable, caught.value.quota) == (
        code,
        retryable,
        quota,
    )


async def test_unreachable_is_retried_and_bad_text_is_not() -> None:
    def down(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    offline = AzureTtsClient(
        "test-key", "southeastasia", client=httpx.AsyncClient(transport=httpx.MockTransport(down))
    )
    with pytest.raises(TtsError) as caught:
        await offline.synthesize("x", language="bn-BD")
    assert (caught.value.code, caught.value.retryable) == ("AZURE_TTS_UNREACHABLE", True)
    for text in ("   ", "অ" * 2001):
        with pytest.raises(TtsError) as caught:
            await _client().synthesize(text, language="bn-BD")
        assert caught.value.code == "AZURE_TTS_TEXT_SIZE" and not caught.value.retryable


def test_settings_and_the_builder() -> None:
    assert synthesize_url("southeastasia") == URL
    assert voice_locale("bn-BD-NabanitaNeural") == "bn-BD"
    with pytest.raises(ValueError):
        synthesize_url("evil.example.com/x")
    assert "xml:lang='bn-BD'" in ssml("x", voice="bn-BD-PradeepNeural")
    with pytest.raises(ValueError, match="AZURE_SPEECH_KEY and AZURE_SPEECH_REGION"):
        Settings(app_env=AppEnv.LOCAL, tts_provider="azure", azure_speech_key="k")
    with pytest.raises(ValueError, match="AZURE_SPEECH_REGION"):
        Settings(app_env=AppEnv.LOCAL, azure_speech_region="South East Asia")
    with pytest.raises(ValueError, match="AZURE_TTS_VOICE"):
        Settings(app_env=AppEnv.LOCAL, azure_tts_voice="Nabanita")
    blank = Settings(app_env=AppEnv.LOCAL, azure_speech_key="", azure_speech_region="")
    assert blank.azure_speech_key is None and blank.azure_speech_region is None
    settings = Settings(
        app_env=AppEnv.LOCAL,
        tts_provider="azure",
        azure_speech_key="secret-key-material",
        azure_speech_region="southeastasia",
    )
    built = build_tts_client(settings)
    assert isinstance(built, AzureTtsClient) and built.name == "azure"
    assert built.availability() is TtsAvailability.AVAILABLE
    assert "secret-key-material" not in repr(built)
    assert settings.azure_tts_voice == "bn-BD-NabanitaNeural"
    assert AzureTtsClient(None, None).availability() is TtsAvailability.NOT_CONFIGURED
    # Google stays selectable; a disabled provider stays disabled.
    assert isinstance(build_tts_client(Settings(app_env=AppEnv.LOCAL)), DisabledTtsClient)


def test_the_operator_push_in_both_languages() -> None:
    en = render(NotificationKind.TTS_QUOTA_EXCEEDED, {"provider": "Azure"}, "en")
    bn = render(NotificationKind.TTS_QUOTA_EXCEEDED, {"provider": "Azure"}, "bn")
    assert en is not None and en[0] == "Azure text-to-speech quota reached"
    assert "generic" in en[1]
    assert bn is not None and bn[0].startswith("Azure")


def test_the_generic_script_is_the_intro_without_the_shop() -> None:
    assert intro_script("X").replace(" X থেকে", "") == GENERIC_INTRO_SCRIPT
    key = generic_intro_key("azure", TtsFormat.WAV_8K_MONO)
    assert key.startswith("voice/platform/intro-generic-azure-") and key.endswith(".wav")
    assert generic_intro_key("azure", TtsFormat.MP3).endswith(".mp3")


# ---------------------------------------------------------- shops' intros ---


@pytest.fixture
def operator(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], None]]:
    def set_operator(tenant_id: str) -> None:
        monkeypatch.setenv("FEEDBACK_NOTIFY_TENANT_ID", tenant_id)
        reset_settings_cache()

    yield set_operator
    monkeypatch.delenv("FEEDBACK_NOTIFY_TENANT_ID", raising=False)
    reset_settings_cache()


async def _operator_notes(tenant_id: str) -> list[Notification]:
    async with system_session("test: operator notes") as db:
        return list(
            (
                await db.scalars(
                    sa.select(Notification).where(
                        Notification.tenant_id == uuid.UUID(tenant_id),
                        Notification.kind == str(NotificationKind.TTS_QUOTA_EXCEEDED),
                    )
                )
            ).all()
        )


async def test_a_shops_intro_is_made_by_azure_and_the_generic_one_is_kept(
    client: AsyncClient,
    live_voice: Any,  # noqa: F811
    store: Store,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[httpx.Request] = []
    azure = _client(seen=seen)
    monkeypatch.setattr(intro, "tts_client", lambda: azure)
    shop = await _shop(client, _phone())
    queued = await client.post("/v1/voice/intro/request", headers=auth_header(shop))
    assert queued.status_code == 202 and queued.json()["tts_available"] is True
    (event,) = await _requests(shop["tenant_id"])
    with _Tenant(shop):
        async with session_scope() as db:
            await IntroAudioService(db).generate(event.tenant_id, event.payload["shop_name_key"])
    (made,) = await _intros(shop)
    # The mock provider plays MP3 (Twilio's case); AwajDigital's WAV is the other format.
    assert (made.state, made.source, made.content_type) == ("READY", "TTS", "audio/mpeg")
    assert made.storage_key.endswith("/intro-v1.mp3") and made.created_by == "tts:azure"
    assert store.files[made.storage_key] == (MP3, "audio/mpeg")
    shop_request, generic_request = seen
    assert intro_script(made.shop_name) in shop_request.content.decode("utf-8")
    assert GENERIC_INTRO_SCRIPT in generic_request.content.decode("utf-8")
    assert store.files[generic_intro_key("azure", TtsFormat.MP3)] == (MP3, "audio/mpeg")


async def test_a_quota_refusal_puts_the_generic_intro_on_and_tells_the_operator_once(
    client: AsyncClient,
    live_voice: Any,  # noqa: F811
    store: Store,  # noqa: F811
    tts: FakeTtsClient,  # noqa: F811
    operator: Callable[[str], None],
) -> None:
    operator_shop = await _shop(client, _phone())
    operator(operator_shop["tenant_id"])
    shop = await _shop(client, _phone())
    generic_key = generic_intro_key("fake", TtsFormat.MP3)
    store.files[generic_key] = (WAV_8K, "audio/wav")  # made earlier, by another shop's intro
    queued = await client.post("/v1/voice/intro/request", headers=auth_header(shop))
    assert queued.status_code == 202
    (event,) = await _requests(shop["tenant_id"])

    tts.fail_with = TtsError("AZURE_TTS_429", retryable=True, quota=True)
    for _ in range(2):  # the outbox retries; nothing doubles
        with pytest.raises(TtsError) as caught:
            await _handle(shop, event)
        assert caught.value.quota and caught.value.retryable
    (generic,) = await _intros(shop)
    assert (generic.version, generic.state, generic.source) == (1, "ON", "GENERIC")
    assert generic.storage_key == generic_key and generic.script == GENERIC_INTRO_SCRIPT
    assert generic.created_by == "tts:fake" and generic.approved_at is not None
    status = await _status(client, shop)
    assert status["status"] == "ON" and status["live"]["source"] == "GENERIC"
    assert len(await _operator_notes(operator_shop["tenant_id"])) == 1

    # The quota is back: the shop's own intro is made; the generic plays until
    # the seller listens and turns the new one on.
    tts.fail_with = None
    await _handle(shop, event)
    generic, own = await _intros(shop)
    assert (own.version, own.state, own.source) == (2, "READY", "TTS")
    assert generic.state == "ON"
    assert (await _listen_and_turn_on(client, shop, 2)).status_code == 200
    generic, own = await _intros(shop)
    assert (generic.state, generic.retired_reason, own.state) == ("RETIRED", "REPLACED", "ON")
    assert generic_key in store.files  # shared: never removed with one shop's version


async def test_a_quota_refusal_keeps_what_the_shop_has(
    client: AsyncClient,
    live_voice: Any,  # noqa: F811
    store: Store,  # noqa: F811
    tts: FakeTtsClient,  # noqa: F811
    operator: Callable[[str], None],
) -> None:
    operator_shop = await _shop(client, _phone())
    operator(operator_shop["tenant_id"])
    shop = await _shop(client, _phone())
    assert (
        await client.post("/v1/voice/intro/request", headers=auth_header(shop))
    ).status_code == 202
    (event,) = await _requests(shop["tenant_id"])
    tts.fail_with = TtsError("AZURE_TTS_429", retryable=True, quota=True)

    # No generic file and none can be made now: nothing changes, still retried.
    with pytest.raises(TtsError):
        await _handle(shop, event)
    assert await _intros(shop) == []
    assert [text for text, _ in tts.requests][-1] == GENERIC_INTRO_SCRIPT

    # The generic one goes on; the seller turns it off; a later refusal keeps it off.
    store.files[generic_intro_key("fake", TtsFormat.MP3)] = (WAV_8K, "audio/wav")
    with pytest.raises(TtsError):
        await _handle(shop, event)
    off = await client.post("/v1/voice/intro/turn-off", headers=auth_header(shop))
    assert off.status_code == 200
    with pytest.raises(TtsError):
        await _handle(shop, event)
    (generic,) = await _intros(shop)
    assert (generic.source, generic.state) == ("GENERIC", "READY")
    assert len(await _operator_notes(operator_shop["tenant_id"])) == 1

    # Asking again while a generic one exists (even turned off) queues a new request.
    again = await client.post("/v1/voice/intro/request", headers=auth_header(shop))
    assert again.status_code == 202
    assert len(await _requests(shop["tenant_id"])) == 2


async def test_a_quota_refusal_on_the_generic_intro_asks_again(
    client: AsyncClient,
    live_voice: Any,  # noqa: F811
    store: Store,  # noqa: F811
    tts: FakeTtsClient,  # noqa: F811
) -> None:
    shop = await _shop(client, _phone())
    store.files[generic_intro_key("fake", TtsFormat.MP3)] = (WAV_8K, "audio/wav")
    assert (
        await client.post("/v1/voice/intro/request", headers=auth_header(shop))
    ).status_code == 202
    (event,) = await _requests(shop["tenant_id"])
    tts.fail_with = TtsError("AZURE_TTS_429", retryable=True, quota=True)
    with pytest.raises(TtsError):
        await _handle(shop, event)  # no operator shop configured: logged only
    (generic,) = await _intros(shop)
    assert generic.state == "ON"
    # The outbox event may be exhausted by a long quota: the seller can ask again.
    again = await client.post("/v1/voice/intro/request", headers=auth_header(shop))
    assert again.status_code == 202
    events = await _requests(shop["tenant_id"])
    assert len(events) == 2
    assert {e.dedupe_key.endswith(":after-generic-v1") for e in events} == {True, False}
