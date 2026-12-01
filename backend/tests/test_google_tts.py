"""Google Cloud TTS for shop intros (launch run 19, docs/providers/tts/google/CONTRACT.md).

The client against an ``httpx.MockTransport`` for texttospeech.googleapis.com
and stand-in credentials (no key, no network): the request body, MP3 out, and
which failures the outbox retries. Then a shop's intro made through it and
stored as MP3, ready for Twilio's ``<Play>``.
"""

from __future__ import annotations

import base64
import json
import uuid
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from app.core.config import AppEnv, Settings
from app.voice import intro
from app.voice.google_tts import SYNTHESIZE_URL, GoogleTtsClient, voice_language
from app.voice.intro import GENERIC_INTRO_SCRIPT, IntroAudioService, intro_script
from app.voice.tts import DisabledTtsClient, TtsAvailability, TtsError, build_tts_client
from tests.test_auth_flow import auth_header
from tests.test_voice_calls import _shop, _Tenant
from tests.test_voice_intro import (  # noqa: F401  # noqa: F401
    Store,
    _intros,
    _requests,
    admin_client,
    engine_on,
    live_voice,
    store,
)

#: An MP3 frame header and some bytes: what inspect_audio calls audio/mpeg.
MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" * 64


class FakeCredentials:
    """google-auth's shape: ``valid``, ``token``, ``refresh(request)``."""

    def __init__(self, *, fail: bool = False) -> None:
        self.valid = False
        self.token: str | None = None
        self.refreshes = 0
        self.fail = fail

    def refresh(self, _request: Any) -> None:
        self.refreshes += 1
        if self.fail:
            raise RuntimeError("invalid_grant")
        self.valid, self.token = True, "test-access-token"


def _client(
    status: int = 200, payload: Any = None, *, seen: list[httpx.Request] | None = None, **kw: Any
) -> GoogleTtsClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        body = payload if payload is not None else {"audioContent": base64.b64encode(MP3).decode()}
        return httpx.Response(status, json=body)

    return GoogleTtsClient(
        None,
        credentials=kw.pop("credentials", FakeCredentials()),
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        **kw,
    )


async def test_one_synthesize_request_with_the_voice_and_mp3() -> None:
    seen: list[httpx.Request] = []
    client = _client(seen=seen)
    audio = await client.synthesize("আসসালামু আলাইকুম", language="bn-BD")
    assert audio.content == MP3 and audio.content_type == "audio/mpeg"
    (request,) = seen
    assert str(request.url) == SYNTHESIZE_URL
    assert request.headers["authorization"] == "Bearer test-access-token"
    assert json.loads(request.content) == {
        "input": {"text": "আসসালামু আলাইকুম"},
        "voice": {"languageCode": "bn-IN", "name": "bn-IN-Wavenet-A"},
        "audioConfig": {"audioEncoding": "MP3"},
    }
    # The token is reused while valid.
    creds = FakeCredentials()
    reused = _client(credentials=creds)
    await reused.synthesize("এক", language="bn-BD")
    await reused.synthesize("দুই", language="bn-BD")
    assert creds.refreshes == 1


@pytest.mark.parametrize(
    ("status", "payload", "code", "retryable"),
    [
        (429, {}, "GOOGLE_TTS_429", True),
        (503, {}, "GOOGLE_TTS_503", True),
        (403, {"error": {"status": "PERMISSION_DENIED"}}, "GOOGLE_TTS_403", False),
        (400, {"error": {"status": "INVALID_ARGUMENT"}}, "GOOGLE_TTS_400", False),
        (200, {"audioContent": "not base64!"}, "GOOGLE_TTS_UNREADABLE_ANSWER", True),
        (200, {"audioContent": ""}, "GOOGLE_TTS_EMPTY_AUDIO", True),
    ],
)
async def test_what_the_outbox_retries(
    status: int, payload: Any, code: str, retryable: bool
) -> None:
    with pytest.raises(TtsError) as caught:
        await _client(status, payload).synthesize("x", language="bn-BD")
    assert (caught.value.code, caught.value.retryable) == (code, retryable)


async def test_a_refused_key_or_oversized_text_is_not_retried() -> None:
    with pytest.raises(TtsError) as caught:
        await _client(credentials=FakeCredentials(fail=True)).synthesize("x", language="bn-BD")
    assert (caught.value.code, caught.value.retryable) == ("GOOGLE_TTS_AUTH", False)
    with pytest.raises(TtsError) as caught:
        await _client().synthesize("অ" * 2000, language="bn-BD")  # 6000 bytes
    assert caught.value.code == "GOOGLE_TTS_TEXT_SIZE" and not caught.value.retryable


def test_settings_and_the_builder() -> None:
    assert voice_language("bn-IN-Wavenet-A") == "bn-IN"
    with pytest.raises(ValueError, match="GOOGLE_TTS_CREDENTIALS_JSON is required"):
        Settings(app_env=AppEnv.LOCAL, tts_provider="google")
    with pytest.raises(ValueError, match="GOOGLE_TTS_VOICE"):
        Settings(app_env=AppEnv.LOCAL, google_tts_voice="Wavenet")
    # A malformed key leaves the API up with no TTS (the operator can upload).
    broken = Settings(app_env=AppEnv.LOCAL, tts_provider="google", google_tts_credentials_json="{}")
    assert isinstance(build_tts_client(broken), DisabledTtsClient)
    with pytest.raises(ValueError) as caught:
        GoogleTtsClient('{"type": "service_account", "private_key": "secret-material"}')
    assert "secret-material" not in str(caught.value)
    unconfigured = GoogleTtsClient(None)
    assert unconfigured.availability() is TtsAvailability.NOT_CONFIGURED
    assert "secret" not in repr(_client())


async def test_a_shops_intro_is_made_as_mp3_by_google(
    client: AsyncClient,
    live_voice: Any,  # noqa: F811
    store: Store,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[httpx.Request] = []
    google = _client(seen=seen)
    monkeypatch.setattr(intro, "tts_client", lambda: google)
    shop = await _shop(client, f"017{uuid.uuid4().int % 100_000_000:08d}")
    queued = await client.post("/v1/voice/intro/request", headers=auth_header(shop))
    assert queued.status_code == 202 and queued.json()["tts_available"] is True
    (event,) = await _requests(shop["tenant_id"])
    with _Tenant(shop):
        from app.db.session import session_scope

        async with session_scope() as db:
            await IntroAudioService(db).generate(event.tenant_id, event.payload["shop_name_key"])
    (made,) = await _intros(shop)
    assert (made.state, made.source, made.content_type) == ("READY", "TTS", "audio/mpeg")
    assert made.storage_key.endswith("/intro-v1.mp3") and made.created_by == "tts:google"
    assert store.files[made.storage_key] == (MP3, "audio/mpeg")
    request, generic = seen  # the generic intro is made once, after the first shop's
    assert json.loads(request.content)["input"]["text"] == intro_script(made.shop_name)
    assert json.loads(generic.content)["input"]["text"] == GENERIC_INTRO_SCRIPT
