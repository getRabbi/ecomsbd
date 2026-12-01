"""The text-to-speech port for shop intro recordings (V4 WP3.3).

A shop's confirmation-call intro speaks its name, so it is made once per shop
name. A real TTS provider is added only from its contract: Azure AI Speech
(:mod:`app.voice.azure_tts`, 2026-12-01, the one in use) or Google Cloud TTS
(:mod:`app.voice.google_tts`, launch run 19). Without one the builder returns
:class:`DisabledTtsClient` (``TTS_PROVIDER_REQUIRED``) and the operator records
the intro and uploads it in the admin console.

The port only turns text into audio bytes. Checking, storing and versioning the
result is :mod:`app.voice.intro`'s job, the same for a TTS file and an upload.
"""

from __future__ import annotations

import io
import wave
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.core.config import Settings

__all__ = [
    "TTS_PROVIDER_REQUIRED",
    "DisabledTtsClient",
    "FakeTtsClient",
    "TtsAudio",
    "TtsAvailability",
    "TtsClient",
    "TtsError",
    "TtsFormat",
    "build_tts_client",
    "is_wav_8k_mono",
]

#: Shown while no TTS contract exists; the operator uploads a recording instead.
TTS_PROVIDER_REQUIRED = "TTS_PROVIDER_REQUIRED"


class TtsAvailability(StrEnum):
    AVAILABLE = "AVAILABLE"
    NOT_CONFIGURED = "NOT_CONFIGURED"


class TtsFormat(StrEnum):
    """What the audio is made as (launch run 19)."""

    MP3 = "MP3"
    #: RIFF/WAVE, 16-bit PCM, 8000 Hz, one channel: what a telephone provider
    #: plays by link (AwajDigital's ``wav_pcm16_8000_mono``).
    WAV_8K_MONO = "WAV_8K_MONO"


def is_wav_8k_mono(content: bytes) -> bool:
    """Whether ``content`` is a readable 16-bit PCM WAV at 8000 Hz, mono."""
    if content[:4] != b"RIFF" or content[8:12] != b"WAVE":
        return False
    try:
        with wave.open(io.BytesIO(content), "rb") as handle:
            return (
                handle.getcomptype() == "NONE"
                and handle.getnchannels() == 1
                and handle.getsampwidth() == 2
                and handle.getframerate() == 8000
                and handle.getnframes() > 0
            )
    except (wave.Error, EOFError, ValueError):
        return False


@dataclass(frozen=True, slots=True, repr=False)
class TtsAudio:
    content: bytes
    #: ``audio/wav`` or ``audio/mpeg``; :mod:`app.voice.intro` checks the bytes anyway.
    content_type: str

    def __repr__(self) -> str:
        return f"TtsAudio({self.content_type}, {len(self.content)} bytes)"


class TtsError(Exception):
    """The provider could not make the audio. ``code`` is a machine code, never
    provider text; ``retryable`` says whether trying later may help; ``quota``
    marks the provider's quota or rate refusal (Azure 429), after which a shop
    keeps its intro or gets the generic one (:mod:`app.voice.intro`)."""

    def __init__(self, code: str, *, retryable: bool, quota: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.quota = quota


class TtsClient(Protocol):
    name: str

    def availability(self) -> TtsAvailability: ...

    async def synthesize(
        self, text: str, *, language: str, audio_format: TtsFormat = TtsFormat.MP3
    ) -> TtsAudio:
        """Speak ``text`` (``language`` is a BCP 47 tag, ``bn-BD``) as
        ``audio_format``. Raises :class:`TtsError`."""
        ...


class DisabledTtsClient:
    name = "disabled"

    def availability(self) -> TtsAvailability:
        return TtsAvailability.NOT_CONFIGURED

    async def synthesize(
        self, text: str, *, language: str, audio_format: TtsFormat = TtsFormat.MP3
    ) -> TtsAudio:
        raise TtsError(TTS_PROVIDER_REQUIRED, retryable=False)


def silent_wav(*, milliseconds: int = 500, rate: int = 8000) -> bytes:
    """A mono 16-bit PCM WAV of silence: what the fake returns."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * (rate * milliseconds // 1000))
    return buffer.getvalue()


class FakeTtsClient:
    """Local/test double. Records what it was asked to say; can be told to fail."""

    name = "fake"

    def __init__(self) -> None:
        self.requests: list[tuple[str, str]] = []
        #: The format of each request, in order.
        self.formats: list[TtsFormat] = []
        self.available = True
        self.fail_with: TtsError | None = None
        self.audio: TtsAudio | None = None

    def availability(self) -> TtsAvailability:
        return TtsAvailability.AVAILABLE if self.available else TtsAvailability.NOT_CONFIGURED

    async def synthesize(
        self, text: str, *, language: str, audio_format: TtsFormat = TtsFormat.MP3
    ) -> TtsAudio:
        self.requests.append((text, language))
        self.formats.append(audio_format)
        if self.fail_with is not None:
            raise self.fail_with
        return self.audio or TtsAudio(silent_wav(), "audio/wav")


def build_tts_client(settings: Settings) -> TtsClient:
    """``TTS_PROVIDER``: ``disabled`` (default), ``fake`` (local/test only),
    ``azure`` (docs/providers/tts/azure/CONTRACT.md) or ``google``
    (docs/providers/tts/google/CONTRACT.md, launch run 19)."""
    if settings.tts_provider == "fake":
        return FakeTtsClient()
    if settings.tts_provider == "azure":
        from app.voice.azure_tts import AzureTtsClient

        try:
            return AzureTtsClient.from_settings(settings)
        except ValueError:
            return DisabledTtsClient()
    if settings.tts_provider == "google":
        from app.voice.google_tts import GoogleTtsClient

        try:
            return GoogleTtsClient.from_settings(settings)
        except ValueError:
            # A malformed key must not take the API down: no TTS, the operator
            # can still upload a recording.
            return DisabledTtsClient()
    return DisabledTtsClient()
