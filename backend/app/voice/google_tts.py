"""Google Cloud Text-to-Speech behind :class:`~app.voice.tts.TtsClient`.

Written only from ``docs/providers/tts/google/CONTRACT.md`` (Google's public
docs, read 2026-11-30): one ``POST text:synthesize`` with an OAuth2 access
token minted from a service account (scope ``cloud-platform``), MP3 out, or for
a telephone provider (AwajDigital) ``LINEAR16`` at 8000 Hz: a WAV whose header
is checked (16-bit, 8000 Hz, mono) before it is used (CONTRACT.md §7).

The shop intro is short (about 200 bytes of Bangla, the limit is 5000), made
once per shop name, so nothing is cached between requests beyond the access
token of this client instance. No text, key or token is ever logged.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
from typing import Any

import httpx
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2 import service_account

from app.core.config import Settings
from app.core.logging import get_logger
from app.voice.tts import TtsAudio, TtsAvailability, TtsError, TtsFormat, is_wav_8k_mono

__all__ = ["GOOGLE_TTS", "MAX_INPUT_BYTES", "SYNTHESIZE_URL", "GoogleTtsClient"]

log = get_logger("app.voice.tts")

GOOGLE_TTS = "google"
#: CONTRACT.md §1.
SYNTHESIZE_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
#: CONTRACT.md §2: "The input size is limited to 5000 bytes."
MAX_INPUT_BYTES = 5000
_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
#: CONTRACT.md §3 (MP3) and §7 (LINEAR16 resampled to 8000 Hz).
_AUDIO_CONFIG: dict[TtsFormat, dict[str, Any]] = {
    TtsFormat.MP3: {"audioEncoding": "MP3"},
    TtsFormat.WAV_8K_MONO: {"audioEncoding": "LINEAR16", "sampleRateHertz": 8000},
}
_TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105 - a URL, not a secret


def voice_language(voice: str) -> str:
    """``bn-IN-Wavenet-A`` → ``bn-IN`` (CONTRACT.md §3)."""
    match = re.fullmatch(r"([a-z]{2,3}-[A-Z]{2})-.+", voice)
    if match is None:
        raise ValueError("a Google voice name starts with its language")
    return match.group(1)


class GoogleTtsClient:
    name = GOOGLE_TTS

    def __init__(
        self,
        credentials_json: str | None,
        *,
        voice: str = "bn-IN-Wavenet-A",
        client: httpx.AsyncClient | None = None,
        credentials: Any = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self._voice = voice
        self._language = voice_language(voice)
        self._client = client
        self._timeout = timeout_seconds
        self._lock = asyncio.Lock()
        self._credentials = credentials
        if self._credentials is None and credentials_json:
            try:
                info = json.loads(credentials_json)
                if info.get("type") != "service_account" or info.get("token_uri") != _TOKEN_URI:
                    raise ValueError("not a service account")
                self._credentials = service_account.Credentials.from_service_account_info(
                    info, scopes=[_SCOPE]
                )
            except (ValueError, TypeError, KeyError, AttributeError):
                # Never echo the JSON: it holds a private key.
                raise ValueError(
                    "GOOGLE_TTS_CREDENTIALS_JSON must be a service-account key"
                ) from None

    @classmethod
    def from_settings(cls, settings: Settings) -> GoogleTtsClient:
        secret = settings.google_tts_credentials_json
        return cls(
            secret.get_secret_value() if secret is not None else None,
            voice=settings.google_tts_voice,
        )

    def __repr__(self) -> str:  # never the key
        return f"GoogleTtsClient(voice={self._voice!r})"

    def availability(self) -> TtsAvailability:
        return (
            TtsAvailability.AVAILABLE
            if self._credentials is not None
            else TtsAvailability.NOT_CONFIGURED
        )

    async def _token(self) -> str:
        async with self._lock:
            if not self._credentials.valid:

                def refresh() -> None:
                    request = GoogleAuthRequest()
                    try:
                        self._credentials.refresh(lambda **kw: request(timeout=15, **kw))
                    finally:
                        request.session.close()

                await asyncio.to_thread(refresh)
            return str(self._credentials.token)

    async def synthesize(
        self, text: str, *, language: str, audio_format: TtsFormat = TtsFormat.MP3
    ) -> TtsAudio:
        """Speak ``text`` with the configured voice. ``language`` (``bn-BD``) is
        the script's; the voice's own (``bn-IN``) is what Google is asked for,
        as Google has no Bangladesh voice (CONTRACT.md §3)."""
        if self._credentials is None:
            raise TtsError("GOOGLE_TTS_NOT_CONFIGURED", retryable=False)
        if not text.strip() or len(text.encode("utf-8")) > MAX_INPUT_BYTES:
            raise TtsError("GOOGLE_TTS_TEXT_SIZE", retryable=False)
        try:
            token = await self._token()
        except Exception as exc:  # google-auth raises its own RefreshError types
            log.warning("google tts token refused", extra={"error": type(exc).__name__})
            # A revoked or wrong key does not fix itself.
            raise TtsError("GOOGLE_TTS_AUTH", retryable=False) from None
        body = {
            "input": {"text": text},
            "voice": {"languageCode": self._language, "name": self._voice},
            "audioConfig": _AUDIO_CONFIG[audio_format],
        }
        headers = {"Authorization": f"Bearer {token}"}
        try:
            response = await self._post(body, headers)
        except httpx.HTTPError as exc:
            log.warning("google tts unreachable", extra={"error": type(exc).__name__})
            raise TtsError("GOOGLE_TTS_UNREACHABLE", retryable=True) from None
        status = response.status_code
        if status == 200:
            try:
                content = base64.b64decode(response.json()["audioContent"], validate=True)
            except (ValueError, KeyError, TypeError, binascii.Error):
                raise TtsError("GOOGLE_TTS_UNREADABLE_ANSWER", retryable=True) from None
            if not content:
                raise TtsError("GOOGLE_TTS_EMPTY_AUDIO", retryable=True)
            if audio_format is TtsFormat.WAV_8K_MONO and not is_wav_8k_mono(content):
                # §7: LINEAR16 "also contains a WAV header"; anything else is
                # not what the telephone provider accepts.
                raise TtsError("GOOGLE_TTS_NOT_WAV_8K_MONO", retryable=False)
            log.info(
                "google tts made audio",
                extra={"voice": self._voice, "bytes": len(content), "format": str(audio_format)},
            )
            content_type = "audio/mpeg" if audio_format is TtsFormat.MP3 else "audio/wav"
            return TtsAudio(content, content_type)
        log.warning("google tts refused", extra={"http_status": status, "voice": self._voice})
        if status == 429 or status >= 500:
            raise TtsError(f"GOOGLE_TTS_{status}", retryable=True)
        # 400 (voice / text), 401 / 403 (key, API not enabled on the project).
        raise TtsError(f"GOOGLE_TTS_{status}", retryable=False)

    async def _post(self, body: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
        if self._client is not None:
            return await self._client.post(
                SYNTHESIZE_URL, json=body, headers=headers, timeout=self._timeout
            )
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await client.post(SYNTHESIZE_URL, json=body, headers=headers)
