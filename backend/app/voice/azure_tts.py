"""Azure AI Speech text to speech behind :class:`~app.voice.tts.TtsClient`.

Written only from ``docs/providers/tts/azure/CONTRACT.md`` (Microsoft's own
docs, read 2026-12-01): one ``POST`` of SSML to the region's
``/cognitiveservices/v1`` with the resource key in ``Ocp-Apim-Subscription-Key``
(no token exchange), the audio comes back as the response body. For a
telephone provider (AwajDigital) it is ``riff-8khz-16bit-mono-pcm``, a WAV whose
header is checked (16-bit, 8000 Hz, mono) before it is used; for Twilio an MP3.

A 429 ("You exceeded the quota or rate of requests allowed for your resource")
raises a retryable :class:`~app.voice.tts.TtsError` marked ``quota``:
:mod:`app.voice.intro` then keeps the shop's intro or plays the generic one
(CONTRACT.md §8). No text, key or audio is ever logged.
"""

from __future__ import annotations

import re
from xml.sax.saxutils import escape

import httpx

from app.core.config import Settings
from app.core.logging import get_logger
from app.voice.tts import TtsAudio, TtsAvailability, TtsError, TtsFormat, is_wav_8k_mono

__all__ = [
    "AZURE_TTS",
    "MAX_TEXT_CHARS",
    "OUTPUT_FORMATS",
    "AzureTtsClient",
    "synthesize_url",
    "voice_locale",
]

log = get_logger("app.voice.tts")

AZURE_TTS = "azure"
#: CONTRACT.md §5.
OUTPUT_FORMATS: dict[TtsFormat, str] = {
    TtsFormat.WAV_8K_MONO: "riff-8khz-16bit-mono-pcm",
    TtsFormat.MP3: "audio-16khz-32kbitrate-mono-mp3",
}
#: CONTRACT.md §8: no REST size limit is documented; this one is ours (the
#: intro is about 150 characters).
MAX_TEXT_CHARS = 2000
#: CONTRACT.md §3: "must be fewer than 255 characters".
_USER_AGENT = "ecomsbd"
#: Entities beyond ``& < >`` (CONTRACT.md §4: quotes and apostrophes too).
_ENTITIES = {'"': "&quot;", "'": "&apos;"}


def synthesize_url(region: str) -> str:
    """CONTRACT.md §1: ``https://<region>.tts.speech.microsoft.com/cognitiveservices/v1``."""
    if not re.fullmatch(r"[a-z0-9]+", region):
        raise ValueError("an Azure region is lower-case letters and digits")
    return f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"


def voice_locale(voice: str) -> str:
    """``bn-BD-NabanitaNeural`` → ``bn-BD`` (CONTRACT.md §7)."""
    match = re.fullmatch(r"([a-z]{2,3}-[A-Z]{2})-[A-Za-z0-9]+", voice)
    if match is None:
        raise ValueError("an Azure voice name starts with its locale")
    return match.group(1)


def ssml(text: str, *, voice: str) -> str:
    """CONTRACT.md §4: ``speak`` (version, xmlns, xml:lang) around one ``voice``."""
    return (
        "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' "
        f"xml:lang='{voice_locale(voice)}'><voice name='{voice}'>"
        f"{escape(text, _ENTITIES)}</voice></speak>"
    )


class AzureTtsClient:
    name = AZURE_TTS

    def __init__(
        self,
        key: str | None,
        region: str | None,
        *,
        voice: str = "bn-BD-NabanitaNeural",
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self._key = key or None
        self._region = region or None
        self._url = synthesize_url(region) if region else None
        self._voice = voice
        voice_locale(voice)  # a bad name fails here, not on the first call
        self._client = client
        self._timeout = timeout_seconds

    @classmethod
    def from_settings(cls, settings: Settings) -> AzureTtsClient:
        secret = settings.azure_speech_key
        return cls(
            secret.get_secret_value() if secret is not None else None,
            settings.azure_speech_region,
            voice=settings.azure_tts_voice,
        )

    def __repr__(self) -> str:  # never the key
        return f"AzureTtsClient(region={self._region!r}, voice={self._voice!r})"

    def availability(self) -> TtsAvailability:
        return (
            TtsAvailability.AVAILABLE
            if self._key is not None and self._url is not None
            else TtsAvailability.NOT_CONFIGURED
        )

    async def synthesize(
        self, text: str, *, language: str, audio_format: TtsFormat = TtsFormat.MP3
    ) -> TtsAudio:
        """Speak ``text`` with the configured voice; ``language`` (``bn-BD``)
        is the script's, the SSML carries the voice's own locale."""
        if self._key is None or self._url is None:
            raise TtsError("AZURE_TTS_NOT_CONFIGURED", retryable=False)
        if not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise TtsError("AZURE_TTS_TEXT_SIZE", retryable=False)
        headers = {
            "Ocp-Apim-Subscription-Key": self._key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": OUTPUT_FORMATS[audio_format],
            "User-Agent": _USER_AGENT,
        }
        body = ssml(text, voice=self._voice).encode("utf-8")
        try:
            response = await self._post(self._url, body, headers)
        except httpx.HTTPError as exc:
            log.warning("azure tts unreachable", extra={"error": type(exc).__name__})
            raise TtsError("AZURE_TTS_UNREACHABLE", retryable=True) from None
        status = response.status_code
        if status == 200:
            content = response.content
            if not content:
                raise TtsError("AZURE_TTS_EMPTY_AUDIO", retryable=True)
            if audio_format is TtsFormat.WAV_8K_MONO and not is_wav_8k_mono(content):
                # §5: only RIFF/WAVE, PCM 16-bit, 8000 Hz, mono is played.
                raise TtsError("AZURE_TTS_NOT_WAV_8K_MONO", retryable=False)
            log.info(
                "azure tts made audio",
                extra={"voice": self._voice, "bytes": len(content), "format": str(audio_format)},
            )
            content_type = "audio/mpeg" if audio_format is TtsFormat.MP3 else "audio/wav"
            return TtsAudio(content, content_type)
        log.warning("azure tts refused", extra={"http_status": status, "voice": self._voice})
        if status == 429:
            # §6/§8: the resource's quota or rate. The caller keeps or falls back.
            raise TtsError("AZURE_TTS_429", retryable=True, quota=True)
        if status >= 500:
            raise TtsError(f"AZURE_TTS_{status}", retryable=True)
        # 400 (SSML / header), 401 (key or region), 415, anything undocumented.
        raise TtsError(f"AZURE_TTS_{status}", retryable=False)

    async def _post(self, url: str, body: bytes, headers: dict[str, str]) -> httpx.Response:
        if self._client is not None:
            return await self._client.post(
                url, content=body, headers=headers, timeout=self._timeout
            )
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await client.post(url, content=body, headers=headers)
