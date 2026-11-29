"""Twilio Programmable Voice behind :class:`~app.voice.transport.VoiceTransport`.

Written only from ``docs/providers/voice/twilio/CONTRACT.md`` (Twilio's public
docs, read 2026-11-30); section numbers below refer to it.

How one confirmation call runs:

1.  :meth:`TwilioVoiceTransport.place_call` creates the call (§2) with ``Url``
    = our signed TwiML URL and ``StatusCallback`` = our status URL.
2.  When the customer answers, Twilio fetches the TwiML URL. The reply
    (:func:`intro_twiml`) plays the shop's intro inside a one-digit
    ``<Gather>`` (6 s), repeats it once, then hangs up (§4).
3.  A key press posts ``Digits`` to the signed gather URL. It is applied to
    the confirmation state machine like any provider's DTMF event; the reply is
    ``<Hangup/>``, or for 3 with ``call_transfer`` a ``<Dial>`` to the shop.
4.  Status callbacks (ringing, answered, completed, busy, no-answer, failed)
    are verified with ``X-Twilio-Signature`` (§6) and deduplicated.
5.  ``Price`` is not in any callback (§3), so a completed call is fetched
    later (:meth:`TwilioVoiceTransport.fetch_price`).

Our TwiML and gather URLs also carry our own HMAC (``sig``) over what they
name, so a URL made for one call cannot be replayed for another. Neither the
customer's number nor any secret is ever logged.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.sax.saxutils import escape, quoteattr

import httpx

from app.core.config import Settings
from app.core.logging import get_logger
from app.voice.transport import (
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
    "GATHER_TIMEOUT_SECONDS",
    "SIGNATURE_HEADER",
    "TWILIO",
    "CallPrice",
    "TwilioVoiceTransport",
    "dial_twiml",
    "gather_path",
    "hangup_twiml",
    "intro_twiml",
    "status_path",
    "twilio_signature",
    "twiml_path",
]

log = get_logger("app.voice.twilio")

TWILIO = "twilio"
SIGNATURE_HEADER = "x-twilio-signature"
#: §4 Gather: one key, 6 seconds after the intro ends (operator, run 19).
GATHER_TIMEOUT_SECONDS = 6

_PATH = "/v1/webhooks/voice/twilio"
_CALL_SID = re.compile(r"^CA[0-9a-fA-F]{32}$")
_DIGITS = frozenset("0123456789*#")
#: §2 Errors that say the *account* cannot call (credentials, the caller id,
#: geographic permissions): every call would fail, so health goes to
#: NEEDS_RECONNECT and the breaker stops the dispatcher.
_ACCOUNT_ERRORS = frozenset({20003, 21210, 21215, 13227})
#: §5 ``CallStatus`` → our event. ``queued`` / ``initiated`` are not events.
_STATUS_EVENTS = {
    "ringing": VoiceEventKind.RINGING,
    "in-progress": VoiceEventKind.ANSWERED,
    "completed": VoiceEventKind.COMPLETED,
    "busy": VoiceEventKind.BUSY,
    "no-answer": VoiceEventKind.NO_ANSWER,
    "failed": VoiceEventKind.FAILED,
    "canceled": VoiceEventKind.FAILED,
}


def twiml_path() -> str:
    return f"{_PATH}/twiml"


def gather_path() -> str:
    return f"{_PATH}/gather"


def status_path() -> str:
    return f"{_PATH}/status"


# --------------------------------------------------------------------------- #
# Signatures
# --------------------------------------------------------------------------- #


def twilio_signature(auth_token: str, url: str, params: Iterable[tuple[str, str]]) -> str:
    """§6: Base64(HMAC-SHA1(auth token, URL + each POST name and value, sorted
    by name, no delimiters))."""
    data = url + "".join(name + value for name, value in sorted(params))
    digest = hmac.new(auth_token.encode(), data.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def _without_default_port(url: str) -> str:
    """§6: for voice over HTTPS Twilio drops the port before signing."""
    parts = urlsplit(url)
    if parts.scheme == "https" and parts.port == 443:
        return urlunsplit(parts._replace(netloc=parts.hostname or ""))
    return url


def _form(body: bytes) -> list[tuple[str, str]]:
    try:
        return parse_qsl(body.decode("utf-8"), keep_blank_values=True, strict_parsing=False)
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("a Twilio request is a form body") from exc


def _query(url: str | None) -> dict[str, str]:
    if not url:
        return {}
    return dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))


# --------------------------------------------------------------------------- #
# TwiML
# --------------------------------------------------------------------------- #

_XML = '<?xml version="1.0" encoding="UTF-8"?>'


def _gather(audio_url: str, action_url: str) -> str:
    return (
        f'<Gather input="dtmf" numDigits="1" timeout="{GATHER_TIMEOUT_SECONDS}" '
        f'method="POST" action={quoteattr(action_url)}>'
        f"<Play>{escape(audio_url)}</Play></Gather>"
    )


def intro_twiml(audio_url: str, first_action: str, second_action: str | None) -> str:
    """§4: the intro in a one-digit ``<Gather>``; with no key, once more, then
    ``<Hangup/>``. ``second_action`` ``None`` = no repeat (the repeat itself)."""
    gathers = _gather(audio_url, first_action)
    if second_action is not None:
        gathers += _gather(audio_url, second_action)
    return f"{_XML}<Response>{gathers}<Hangup/></Response>"


def dial_twiml(caller_id: str, number_e164: str, *, timeout_seconds: int) -> str:
    """§4 Dial: hand the call to the shop. No ``action``: when the shop does not
    answer, the call ends."""
    return (
        f"{_XML}<Response><Dial callerId={quoteattr(caller_id)} "
        f'timeout="{int(timeout_seconds)}" answerOnBridge="true">'
        f"<Number>{escape(number_e164)}</Number></Dial></Response>"
    )


def hangup_twiml() -> str:
    return f"{_XML}<Response><Hangup/></Response>"


def empty_twiml() -> str:
    return f"{_XML}<Response/>"


# --------------------------------------------------------------------------- #
# The adapter
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class CallPrice:
    """§3 Fetch a call. ``price`` is the absolute charge as a decimal, ``None``
    while Twilio has not priced the call yet."""

    status: str
    price: Decimal | None
    unit: str | None


class TwilioVoiceTransport:
    """Twilio REST + TwiML. Never raises into the dispatcher."""

    name = TWILIO

    def __init__(
        self,
        *,
        account_sid: str | None,
        auth_token: str | None,
        caller_id: str | None,
        public_base_url: str,
        api_base_url: str = "https://api.twilio.com",
        time_limit_seconds: int = 600,
        ring_timeout_seconds: int = 30,
        dial_timeout_seconds: int = 20,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._sid = account_sid or ""
        self._token = auth_token or ""
        self.caller_id = caller_id or ""
        self._base = public_base_url.rstrip("/")
        self._api = api_base_url.rstrip("/")
        self._time_limit = time_limit_seconds
        self._ring_timeout = ring_timeout_seconds
        self.dial_timeout_seconds = dial_timeout_seconds
        self._client = client
        self._timeout = timeout_seconds

    @classmethod
    def from_settings(cls, settings: Settings) -> TwilioVoiceTransport:
        token = settings.twilio_auth_token
        return cls(
            account_sid=settings.twilio_account_sid,
            auth_token=token.get_secret_value() if token is not None else None,
            caller_id=settings.twilio_caller_id,
            public_base_url=settings.public_base_url,
            api_base_url=settings.twilio_api_base_url,
            time_limit_seconds=settings.twilio_time_limit_seconds,
            ring_timeout_seconds=settings.twilio_ring_timeout_seconds,
            dial_timeout_seconds=settings.twilio_dial_timeout_seconds,
        )

    def __repr__(self) -> str:  # never the token
        return f"TwilioVoiceTransport(account=****{self._sid[-4:]})"

    # ---------------------------------------------------------- our URLs ---

    def _url_key(self) -> bytes:
        # Derived, so the auth token itself never signs anything but Twilio's scheme.
        return hmac.new(self._token.encode(), b"ecomsbd twiml url v1", hashlib.sha256).digest()

    def url_sig(self, *parts: str) -> str:
        mac = hmac.new(self._url_key(), "|".join(parts).encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(mac[:18]).decode()

    def url_sig_ok(self, given: str | None, *parts: str) -> bool:
        return bool(self._token and given) and hmac.compare_digest(str(given), self.url_sig(*parts))

    def twiml_url(self, client_ref: str, audio_ref: str, attempt: int = 1) -> str:
        """The TwiML Twilio fetches when the customer answers (``attempt`` 2 =
        the repeat after a key the script does not offer)."""
        query = {
            "ref": client_ref,
            "audio": audio_ref,
            "try": str(attempt),
            "sig": self.url_sig("twiml", client_ref, audio_ref, str(attempt)),
        }
        return f"{self._base}{twiml_path()}?{urlencode(query)}"

    def gather_url(self, client_ref: str, audio_ref: str, attempt: int) -> str:
        query = {
            "ref": client_ref,
            "audio": audio_ref,
            "try": str(attempt),
            "sig": self.url_sig("gather", client_ref, audio_ref, str(attempt)),
        }
        return f"{self._base}{gather_path()}?{urlencode(query)}"

    def status_url(self) -> str:
        return f"{self._base}{status_path()}"

    # ------------------------------------------------------------- calls ---

    def availability(self) -> VoiceAvailability:
        if not (self._sid and self._token and self.caller_id):
            return VoiceAvailability(
                VoiceAvailabilityState.NOT_CONFIGURED, self.name, detail="TWILIO_NOT_CONFIGURED"
            )
        return VoiceAvailability(VoiceAvailabilityState.AVAILABLE, self.name)

    def _calls_url(self, sid: str | None = None) -> str:
        base = f"{self._api}/2010-04-01/Accounts/{self._sid}/Calls"
        return f"{base}/{sid}.json" if sid else f"{base}.json"

    async def _send(
        self, method: str, url: str, form: list[tuple[str, str]] | None = None
    ) -> httpx.Response:
        auth = httpx.BasicAuth(self._sid, self._token)
        # Encoded here: StatusCallbackEvent repeats once per event (§2).
        content = urlencode(form).encode() if form is not None else None
        headers = {"Content-Type": "application/x-www-form-urlencoded"} if form else None
        if self._client is not None:
            return await self._client.request(
                method, url, content=content, headers=headers, auth=auth, timeout=self._timeout
            )
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await client.request(method, url, content=content, headers=headers, auth=auth)

    async def place_call(self, call: VoiceCall) -> VoiceCallResult:
        if not self.availability().can_place_calls:
            return VoiceCallResult(
                VoiceCallOutcome.NOT_CONFIGURED, self.name, detail="TWILIO_NOT_CONFIGURED"
            )
        if call.audio_ref is None:
            # The manifest says dynamic_audio false: one recording per call.
            return VoiceCallResult(
                VoiceCallOutcome.REJECTED, self.name, detail="TWILIO_ONE_RECORDING_ONLY"
            )
        form = [
            ("To", call.to_e164),
            ("From", self.caller_id),
            ("Url", self.twiml_url(call.client_ref, call.audio_ref)),
            ("Method", "POST"),
            ("StatusCallback", self.status_url()),
            ("StatusCallbackMethod", "POST"),
            ("StatusCallbackEvent", "ringing"),
            ("StatusCallbackEvent", "answered"),
            ("StatusCallbackEvent", "completed"),
            ("Timeout", str(self._ring_timeout)),
            ("TimeLimit", str(self._time_limit)),
        ]
        try:
            response = await self._send("POST", self._calls_url(), form)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            log.warning("twilio unreachable", extra=call.redacted())
            return VoiceCallResult(VoiceCallOutcome.FAILED, self.name, detail="TWILIO_UNREACHABLE")
        except httpx.HTTPError:
            # Sent, no answer: Twilio may have created the call (§2: no
            # idempotency key, so it is never sent again).
            log.warning("twilio answer lost", extra=call.redacted())
            return VoiceCallResult(VoiceCallOutcome.UNKNOWN, self.name, detail="TWILIO_NO_ANSWER")
        return self._call_result(response, call)

    def _call_result(self, response: httpx.Response, call: VoiceCall) -> VoiceCallResult:
        status = response.status_code
        body = _json(response)
        if 200 <= status < 300:
            sid = body.get("sid") if body else None
            if isinstance(sid, str) and _CALL_SID.fullmatch(sid):
                return VoiceCallResult(VoiceCallOutcome.PLACED, self.name, provider_ref=sid)
            return VoiceCallResult(
                VoiceCallOutcome.UNKNOWN, self.name, detail="TWILIO_UNREADABLE_ANSWER"
            )
        code = body.get("code") if body else None
        code = code if isinstance(code, int) and not isinstance(code, bool) else None
        extra = {**call.redacted(), "http_status": status, "twilio_code": code}
        if status >= 500:
            log.warning("twilio server error", extra=extra)
            return VoiceCallResult(VoiceCallOutcome.UNKNOWN, self.name, detail=f"TWILIO_{status}")
        if status == 429:
            log.warning("twilio rate limited", extra=extra)
            return VoiceCallResult(VoiceCallOutcome.FAILED, self.name, detail="TWILIO_429")
        account = status in (401, 403) or code in _ACCOUNT_ERRORS
        log.warning("twilio refused the call", extra=extra)
        return VoiceCallResult(
            VoiceCallOutcome.REJECTED,
            self.name,
            detail=f"TWILIO_{code or status}",
            auth_failure=account,
        )

    async def upload_audio(self, audio: VoiceAudio) -> VoiceAudioResult:
        # audio_upload false (§4): Twilio fetches the stored file by URL.
        return VoiceAudioResult(VoiceAudioOutcome.REJECTED, self.name, detail="TWILIO_PLAYS_BY_URL")

    async def fetch_price(self, call_sid: str) -> CallPrice | None:
        """§3: the call's status and charge; ``None`` when Twilio cannot be
        asked right now (try later)."""
        if not _CALL_SID.fullmatch(call_sid or "") or not self.availability().can_place_calls:
            return None
        try:
            response = await self._send("GET", self._calls_url(call_sid))
        except httpx.HTTPError:
            return None
        body = _json(response)
        if response.status_code != 200 or not body:
            log.warning("twilio call fetch refused", extra={"http_status": response.status_code})
            return None
        return CallPrice(
            status=str(body.get("status") or ""),
            price=_price(body.get("price")),
            unit=str(body["price_unit"]).upper() if body.get("price_unit") else None,
        )

    # --------------------------------------------------------- callbacks ---

    async def verify_callback(
        self, headers: Mapping[str, str], body: bytes, *, url: str | None = None
    ) -> bool:
        """§6. Without the URL Twilio requested there is nothing to check."""
        if not self._token or not url:
            return False
        lowered = {key.lower(): value for key, value in headers.items()}
        given = lowered.get(SIGNATURE_HEADER)
        if not given:
            return False
        try:
            params = _form(body)
        except ValueError:
            return False
        expected = twilio_signature(self._token, _without_default_port(url), params)
        if not hmac.compare_digest(given, expected):
            return False
        # A request signed for another account (a token shared by mistake)
        # is not ours.
        account = dict(params).get("AccountSid")
        return account is None or hmac.compare_digest(account, self._sid)

    def parse_callback(self, body: bytes, *, url: str | None = None) -> list[VoiceEvent]:
        """A status callback, or a gather action (``Digits``). Our ``ref`` comes
        from the URL Twilio signed."""
        params = dict(_form(body))
        sid = params.get("CallSid", "")
        if not _CALL_SID.fullmatch(sid):
            raise ValueError("a Twilio callback names its CallSid")
        client_ref = _query(url).get("ref") or None
        if "Digits" in params:
            digit = params["Digits"]
            if len(digit) != 1 or digit not in _DIGITS:
                return []
            return [
                VoiceEvent(
                    kind=VoiceEventKind.DTMF, provider_ref=sid, client_ref=client_ref, digit=digit
                )
            ]
        kind = _STATUS_EVENTS.get(params.get("CallStatus", ""))
        if kind is None:
            return []
        duration = params.get("CallDuration")
        terminal = kind not in (VoiceEventKind.RINGING, VoiceEventKind.ANSWERED)
        return [
            VoiceEvent(
                kind=kind,
                provider_ref=sid,
                client_ref=client_ref,
                occurred_at=_timestamp(params.get("Timestamp")),
                duration_seconds=int(duration)
                if terminal and duration and duration.isdigit()
                else None,
            )
        ]

    # ----------------------------------------------------------- routing ---

    async def transfer_call(self, call_ref: str, to_e164: str) -> VoiceActionResult:
        """§4 "Update a Call": redirect a live call to a ``<Dial>``. The press-3
        path does not need it (the gather reply carries the ``<Dial>``)."""
        if not _CALL_SID.fullmatch(call_ref or "") or not self.availability().can_place_calls:
            return VoiceActionResult(
                VoiceActionOutcome.REJECTED, self.name, detail="TWILIO_NOT_A_CALL"
            )
        twiml = dial_twiml(self.caller_id, to_e164, timeout_seconds=self.dial_timeout_seconds)
        try:
            response = await self._send("POST", self._calls_url(call_ref), [("Twiml", twiml)])
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            return VoiceActionResult(
                VoiceActionOutcome.FAILED, self.name, detail="TWILIO_UNREACHABLE"
            )
        except httpx.HTTPError:
            return VoiceActionResult(
                VoiceActionOutcome.UNKNOWN, self.name, detail="TWILIO_NO_ANSWER"
            )
        if 200 <= response.status_code < 300:
            return VoiceActionResult(VoiceActionOutcome.DONE, self.name)
        if response.status_code >= 500:
            return VoiceActionResult(
                VoiceActionOutcome.UNKNOWN, self.name, detail=f"TWILIO_{response.status_code}"
            )
        return VoiceActionResult(
            VoiceActionOutcome.REJECTED, self.name, detail=f"TWILIO_{response.status_code}"
        )

    async def play_notice(self, call_ref: str, notice: VoiceNotice) -> VoiceActionResult:
        # inbound_calls false (§8): no inbound call ever reaches us.
        return VoiceActionResult(VoiceActionOutcome.REJECTED, self.name, detail="TWILIO_NO_INBOUND")

    def parse_inbound(self, body: bytes) -> list[InboundCall]:
        return []


def _json(response: httpx.Response) -> dict[str, Any] | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def _price(value: Any) -> Decimal | None:
    """§3: a decimal string such as ``"-0.06000"``; stored as its absolute value."""
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return abs(amount) if amount.is_finite() else None


def _timestamp(value: str | None) -> datetime | None:
    """§5: ``Timestamp`` is RFC 2822."""
    if not value:
        return None
    try:
        return parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
