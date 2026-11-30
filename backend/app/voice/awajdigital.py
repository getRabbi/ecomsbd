"""AwajDigital voice surveys behind :class:`~app.voice.transport.VoiceTransport`.

Written only from ``docs/providers/voice/awajdigital/CONTRACT.md`` (AwajDigital's
public API pages, read 2026-11-30); section numbers below refer to it.

One confirmation call is one *direct survey* to one number (§2): the shop's
intro is the question, keys 1 and 2 answer with a short recording, key 3
transfers the customer to the shop inside the same call (``option_type:
transfer``), any other key plays the "invalid key" prompt and repeats the
question. ``retry_count`` is always 0: ecomsbd retries, AwajDigital never re-rings.

The webhook carries no signature (§4), so it is only a hint: the outcome is
read from ``GET /api/surveys/:id/result`` with our own token (§3) and turned
into events here (:func:`result_events`); :mod:`app.voice.awaj_flow` applies them.

Which answers may fall back to the second provider (``fallback_ok``, §2.3):
connection refused, 5xx (documented as "Failed to create"), 401, 402, 403.
An answer lost after sending is asked once more with the same ``request_id``
(409 within 15 minutes = it exists): never a second call for one attempt.
Neither the customer's number nor any secret is ever logged.
"""

from __future__ import annotations

import asyncio
import hmac
import math
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, Protocol

import httpx

from app.common.phone import try_normalize_bd_phone
from app.core.config import Settings
from app.core.logging import get_logger
from app.voice.transport import (
    DtmfAction,
    InboundCall,
    VoiceActionOutcome,
    VoiceActionResult,
    VoiceAudio,
    VoiceAudioOutcome,
    VoiceAudioResult,
    VoiceAvailability,
    VoiceAvailabilityState,
    VoiceCall,
    VoiceCallOutcome,
    VoiceCallResult,
    VoiceEvent,
    VoiceEventKind,
    VoiceNotice,
)

__all__ = [
    "AWAJ",
    "PROMPT_TEXT",
    "AudioLinks",
    "AwajVoiceTransport",
    "CallAudio",
    "Prompt",
    "SurveyResult",
    "choice",
    "estimated_cost_paisa",
    "request_id",
    "result_events",
    "webhook_path",
]

log = get_logger("app.voice.awajdigital")

AWAJ = "awajdigital"
_CREATE = "/api/v1/surveys/direct-order"
_RESULT = "/api/surveys/{survey_id}/result"
_BALANCE = "/api/balance"
_WEBHOOK = "/v1/webhooks/voice/awajdigital"
#: §2: ``request_id`` is 16-64 characters.
_REQUEST_ID_MIN, _REQUEST_ID_MAX = 16, 64
#: §3: the keys a customer's answer can be.
_ANSWER_KEYS = frozenset("123")
#: §3: a survey whose status is one of these is over (``isComplete``).
_DONE = frozenset({"completed", "cancelled"})


class Prompt(StrEnum):
    """The fixed recordings of every call, made once by TTS (§2.2)."""

    THANKS = "THANKS"
    CANCELLED = "CANCELLED"
    #: Key 3 without a transfer (routing off, or no contact number).
    CALLBACK = "CALLBACK"
    RINGBACK = "RINGBACK"
    ALL_BUSY = "ALL_BUSY"
    INVALID = "INVALID"


PROMPT_TEXT: Mapping[Prompt, str] = {
    Prompt.THANKS: "ধন্যবাদ। আপনার অর্ডার কনফার্ম করা হয়েছে।",
    Prompt.CANCELLED: "আপনার অর্ডার বাতিল করা হয়েছে। ধন্যবাদ।",
    Prompt.CALLBACK: "ধন্যবাদ। দোকান শীঘ্রই আপনাকে কল করবে।",
    Prompt.RINGBACK: "দোকানের সাথে সংযোগ করা হচ্ছে। একটু অপেক্ষা করুন।",
    Prompt.ALL_BUSY: "দুঃখিত, দোকানের লাইন এখন ব্যস্ত। দোকান শীঘ্রই আপনাকে কল করবে।",
    Prompt.INVALID: "দুঃখিত, সঠিক বোতাম চাপুন।",
}


@dataclass(frozen=True, slots=True, repr=False)
class CallAudio:
    """Signed links (§2.1: WAV 8000 Hz mono URL entries) for one call."""

    intro: str
    prompts: Mapping[Prompt, str]

    def __repr__(self) -> str:  # links carry signatures
        return f"CallAudio(prompts={len(self.prompts)})"


class AudioLinks(Protocol):
    """Makes the links a call plays (:class:`app.voice.awaj_flow.R2AudioLinks`)."""

    async def for_call(self, intro_ref: str) -> CallAudio:
        """Raises when a recording cannot be made or signed (nothing is placed)."""
        ...


def webhook_path(secret: str) -> str:
    return f"{_WEBHOOK}/{secret}"


def request_id(client_ref: str) -> str:
    """§2: our idempotency key, ``confirmation:{id}:{attempt}``, at least 16."""
    return client_ref.ljust(_REQUEST_ID_MIN, "-")[:_REQUEST_ID_MAX]


def _national(e164: str | None) -> str | None:
    """§2: ``phone_numbers`` / ``transfer_numbers`` are ``01XXXXXXXXX``."""
    if not e164:
        return None
    phone = try_normalize_bd_phone(e164)
    return phone.national if phone is not None else None


# --------------------------------------------------------------------------- #
# Results (§3)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class SurveyResult:
    """Our one number's result, from the authenticated result API."""

    survey_id: str
    complete: bool
    #: Echoed from the create request (§2 ``metadata``): ``client_ref`` etc.
    metadata: Mapping[str, str]
    #: ``pending`` | ``answered`` | ``not_answered`` | ``failed``; ``None`` = no number.
    number_status: str | None
    duration_seconds: int | None
    pressed: tuple[str, ...]


def choice(pressed: tuple[str, ...]) -> str | None:
    """The customer's answer: the LAST key that is 1, 2 or 3 (a wrong key
    first, then 1, confirms); ``None`` = no answer key."""
    for key in reversed(pressed):
        if key in _ANSWER_KEYS:
            return key
    return None


def result_events(result: SurveyResult) -> list[VoiceEvent]:
    """A finished survey in our vocabulary; nothing until it is complete
    (mid-call, an invalid key may still be corrected)."""
    if not result.complete:
        return []
    ref = result.survey_id
    client_ref = result.metadata.get("client_ref") or None
    duration = result.duration_seconds
    if result.number_status == "answered":
        events = [VoiceEvent(VoiceEventKind.ANSWERED, ref, client_ref)]
        digit = choice(result.pressed)
        if digit is not None:
            events.append(
                VoiceEvent(
                    VoiceEventKind.DTMF, ref, client_ref, digit=digit, duration_seconds=duration
                )
            )
        # After a key this is late (recorded); without one it is "no input".
        events.append(
            VoiceEvent(VoiceEventKind.COMPLETED, ref, client_ref, duration_seconds=duration)
        )
        return events
    if result.number_status == "not_answered":
        return [VoiceEvent(VoiceEventKind.NO_ANSWER, ref, client_ref, duration_seconds=0)]
    # failed, or still pending in a cancelled survey: it never rang through.
    return [VoiceEvent(VoiceEventKind.FAILED, ref, client_ref, duration_seconds=duration or 0)]


def estimated_cost_paisa(duration_seconds: int | None, price_per_minute_paisa: int) -> int:
    """§8: whole minutes, rounded up (the increment is not documented)."""
    seconds = max(int(duration_seconds or 0), 0)
    return math.ceil(seconds / 60) * price_per_minute_paisa


def _int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _parse_result(survey_id: str, body: dict[str, Any]) -> SurveyResult | None:
    survey = body.get("survey")
    numbers = body.get("numbers")
    if not isinstance(survey, dict) or not isinstance(numbers, list):
        return None
    if str(survey.get("id")) != survey_id:
        return None
    raw_meta = survey.get("metadata")
    metadata = (
        {str(key): str(value) for key, value in raw_meta.items() if value is not None}
        if isinstance(raw_meta, dict)
        else {}
    )
    complete = body.get("isComplete") is True or str(survey.get("status")) in _DONE
    number = numbers[0] if numbers and isinstance(numbers[0], dict) else None
    if number is None:
        return SurveyResult(survey_id, complete, metadata, None, None, ())
    keys = number.get("pressedKeys")
    pressed = tuple(str(key) for key in keys) if isinstance(keys, list) else ()
    return SurveyResult(
        survey_id=survey_id,
        complete=complete,
        metadata=metadata,
        number_status=str(number.get("status") or "") or None,
        duration_seconds=_int(number.get("duration")),
        pressed=pressed,
    )


# --------------------------------------------------------------------------- #
# The adapter
# --------------------------------------------------------------------------- #


class AwajVoiceTransport:
    """AwajDigital REST. Never raises into the dispatcher."""

    name = AWAJ

    def __init__(
        self,
        *,
        api_token: str | None,
        sender: str | None,
        webhook_secret: str | None,
        public_base_url: str,
        base_url: str = "https://api.awajdigital.com",
        links: AudioLinks | None = None,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
        probe_delay_seconds: float = 2.0,
    ) -> None:
        self._token = api_token or ""
        self.sender = sender or ""
        self._secret = webhook_secret or ""
        self._public = public_base_url.rstrip("/")
        self._base = base_url.rstrip("/")
        self._links = links
        self._client = client
        self._timeout = timeout_seconds
        self._probe_delay = probe_delay_seconds

    @classmethod
    def from_settings(cls, settings: Settings) -> AwajVoiceTransport:
        token = settings.awaj_api_token
        secret = settings.awaj_webhook_secret
        return cls(
            api_token=token.get_secret_value() if token is not None else None,
            sender=settings.awaj_sender,
            webhook_secret=secret.get_secret_value() if secret is not None else None,
            public_base_url=settings.public_base_url,
            base_url=settings.awaj_base_url,
        )

    def __repr__(self) -> str:  # never the token
        return f"AwajVoiceTransport(sender=****{self.sender[-4:]})"

    def availability(self) -> VoiceAvailability:
        if not (self._token and self.sender and self._secret):
            return VoiceAvailability(
                VoiceAvailabilityState.NOT_CONFIGURED, self.name, detail="AWAJ_NOT_CONFIGURED"
            )
        return VoiceAvailability(VoiceAvailabilityState.AVAILABLE, self.name)

    # ------------------------------------------------------------ webhook ---

    def webhook_url(self) -> str:
        return f"{self._public}{webhook_path(self._secret)}"

    def webhook_token_ok(self, given: str | None) -> bool:
        return bool(self._secret and given) and hmac.compare_digest(
            str(given).encode(), self._secret.encode()
        )

    # --------------------------------------------------------------- HTTP ---

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }

    async def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> httpx.Response:
        url = f"{self._base}{path}"
        if self._client is not None:
            return await self._client.request(
                method, url, json=body, headers=self._headers(), timeout=self._timeout
            )
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await client.request(method, url, json=body, headers=self._headers())

    def _audio(self) -> AudioLinks:
        if self._links is None:
            from app.voice.awaj_flow import R2AudioLinks

            self._links = R2AudioLinks()
        return self._links

    # -------------------------------------------------------------- calls ---

    def _options(self, call: VoiceCall, audio: CallAudio) -> list[dict[str, Any]]:
        """§2.2: 1 thanks, 2 cancelled, 3 transfer (or the callback prompt)."""
        transfer = _national(call.transfer_e164)
        options: list[dict[str, Any]] = []
        for option in call.dtmf_options:
            if option.action is DtmfAction.CONFIRM:
                entry = {"option_type": "voice", "voices": [audio.prompts[Prompt.THANKS]]}
            elif option.action is DtmfAction.CANCEL:
                entry = {"option_type": "voice", "voices": [audio.prompts[Prompt.CANCELLED]]}
            elif transfer is not None:
                entry = {
                    "option_type": "transfer",
                    "transfer_numbers": [transfer],
                    "ringback_voice": audio.prompts[Prompt.RINGBACK],
                    "all_busy_voice": audio.prompts[Prompt.ALL_BUSY],
                }
            else:
                entry = {"option_type": "voice", "voices": [audio.prompts[Prompt.CALLBACK]]}
            options.append({"key": option.digit, **entry})
        return options

    async def place_call(self, call: VoiceCall) -> VoiceCallResult:
        if not self.availability().can_place_calls:
            return VoiceCallResult(
                VoiceCallOutcome.NOT_CONFIGURED, self.name, detail="AWAJ_NOT_CONFIGURED"
            )
        if call.audio_ref is None:
            # The manifest says dynamic_audio false: one recording per call.
            return VoiceCallResult(
                VoiceCallOutcome.REJECTED, self.name, detail="AWAJ_ONE_RECORDING_ONLY"
            )
        number = _national(call.to_e164)
        if number is None or any(o.digit not in "123456789" for o in call.dtmf_options):
            # §2: Bangladeshi numbers only; keys 1-9 only.
            return VoiceCallResult(VoiceCallOutcome.REJECTED, self.name, detail="AWAJ_NOT_ALLOWED")
        try:
            audio = await self._audio().for_call(call.audio_ref)
        except Exception as exc:  # nothing was sent: another provider may call
            log.warning(
                "awajdigital call audio unavailable",
                extra={**call.redacted(), "error": type(exc).__name__},
            )
            return VoiceCallResult(
                VoiceCallOutcome.FAILED,
                self.name,
                detail="AWAJ_AUDIO_UNAVAILABLE",
                fallback_ok=True,
            )
        body: dict[str, Any] = {
            "request_id": request_id(call.client_ref),
            "sender": self.sender,
            "phone_numbers": [number],
            "question_voices": [audio.intro],
            "invalid_voice": audio.prompts[Prompt.INVALID],
            "dtmf_options": self._options(call, audio),
            "metadata": {**dict(call.metadata), "client_ref": call.client_ref},
            "webhook_url": self.webhook_url(),
            "config": {"retry_count": 0},
        }
        try:
            response = await self._request("POST", _CREATE, body)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            log.warning("awajdigital unreachable", extra=call.redacted())
            return VoiceCallResult(
                VoiceCallOutcome.FAILED, self.name, detail="AWAJ_UNREACHABLE", fallback_ok=True
            )
        except httpx.HTTPError:
            # Sent, no answer. §2: the same request_id within 15 minutes is a
            # 409, so asking again tells "created" from "not created".
            log.warning("awajdigital answer lost; asking again", extra=call.redacted())
            return await self._probe(body, call)
        return self._created(response, call)

    async def _probe(self, body: dict[str, Any], call: VoiceCall) -> VoiceCallResult:
        await asyncio.sleep(self._probe_delay)
        try:
            response = await self._request("POST", _CREATE, body)
        except httpx.HTTPError:
            return VoiceCallResult(VoiceCallOutcome.UNKNOWN, self.name, detail="AWAJ_NO_ANSWER")
        result = self._created(response, call)
        if result.outcome in (VoiceCallOutcome.PLACED, VoiceCallOutcome.DUPLICATE):
            return result
        # The first request may still have been created: never a second call.
        return VoiceCallResult(
            VoiceCallOutcome.UNKNOWN, self.name, detail=f"AWAJ_NO_ANSWER_{response.status_code}"
        )

    def _created(self, response: httpx.Response, call: VoiceCall) -> VoiceCallResult:
        status = response.status_code
        extra = {**call.redacted(), "http_status": status}
        if 200 <= status < 300:
            body = _json(response)
            survey = body.get("survey") if body else None
            survey_id = _int(survey.get("id")) if isinstance(survey, dict) else None
            if body and body.get("success") is not False and survey_id is not None:
                return VoiceCallResult(
                    VoiceCallOutcome.PLACED, self.name, provider_ref=str(survey_id)
                )
            log.warning("awajdigital answer unreadable", extra=extra)
            return VoiceCallResult(
                VoiceCallOutcome.UNKNOWN, self.name, detail="AWAJ_UNREADABLE_ANSWER"
            )
        if status == 409:
            # §2: this request_id was already used: the attempt is there.
            return VoiceCallResult(VoiceCallOutcome.DUPLICATE, self.name, detail="AWAJ_409")
        log.warning("awajdigital refused the call", extra=extra)
        detail = f"AWAJ_{status}"
        if status >= 500 or status == 402:
            # §7: 500 "Failed to create"; §2: 402 insufficient balance.
            return VoiceCallResult(
                VoiceCallOutcome.FAILED, self.name, detail=detail, fallback_ok=True
            )
        if status in (401, 403):
            # The token, the sender or the audio-URL permission: every call fails.
            return VoiceCallResult(
                VoiceCallOutcome.FAILED,
                self.name,
                detail=detail,
                auth_failure=True,
                fallback_ok=True,
            )
        if status == 429:
            return VoiceCallResult(VoiceCallOutcome.FAILED, self.name, detail=detail)
        # 400 / 422: our request is wrong; repeating it anywhere is pointless.
        return VoiceCallResult(VoiceCallOutcome.REJECTED, self.name, detail=detail)

    async def fetch_result(self, survey_id: str) -> SurveyResult | None:
        """§3, with our own token; ``None`` when it cannot be read right now."""
        if not survey_id.isdigit() or not self.availability().can_place_calls:
            return None
        try:
            response = await self._request("GET", _RESULT.format(survey_id=survey_id))
        except httpx.HTTPError as exc:
            log.warning("awajdigital result unreachable", extra={"error": type(exc).__name__})
            return None
        body = _json(response)
        if response.status_code != 200 or not body or body.get("success") is False:
            log.warning("awajdigital result refused", extra={"http_status": response.status_code})
            return None
        return _parse_result(survey_id, body)

    async def balance(self) -> Decimal | None:
        """§6: the account's balance in BDT; ``None`` when it cannot be read."""
        try:
            response = await self._request("GET", _BALANCE)
        except httpx.HTTPError:
            return None
        body = _json(response)
        if response.status_code != 200 or not body:
            return None
        try:
            return Decimal(str(body.get("balance")))
        except (InvalidOperation, ValueError):
            return None

    async def upload_audio(self, audio: VoiceAudio) -> VoiceAudioResult:
        # audio_upload false (§2.1): AwajDigital fetches the WAV by URL.
        return VoiceAudioResult(VoiceAudioOutcome.REJECTED, self.name, detail="AWAJ_PLAYS_BY_URL")

    # ------------------------------------------------------- callbacks ---

    async def verify_callback(
        self, headers: Mapping[str, str], body: bytes, *, url: str | None = None
    ) -> bool:
        # §4: no signature. The webhook route never trusts a body; it fetches
        # the result (app.voice.awaj_flow), so the generic route refuses it.
        return False

    def parse_callback(self, body: bytes, *, url: str | None = None) -> list[VoiceEvent]:
        return []

    async def transfer_call(self, call_ref: str, to_e164: str) -> VoiceActionResult:
        # §2.2: the transfer is set up when the call is placed, not afterwards.
        return VoiceActionResult(
            VoiceActionOutcome.REJECTED, self.name, detail="AWAJ_TRANSFER_IN_CALL"
        )

    async def play_notice(self, call_ref: str, notice: VoiceNotice) -> VoiceActionResult:
        return VoiceActionResult(VoiceActionOutcome.REJECTED, self.name, detail="AWAJ_NO_INBOUND")

    def parse_inbound(self, body: bytes) -> list[InboundCall]:
        return []


def _json(response: httpx.Response) -> dict[str, Any] | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None
