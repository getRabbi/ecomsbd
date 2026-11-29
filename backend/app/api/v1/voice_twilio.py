"""Twilio's voice webhooks (launch run 19, docs/providers/voice/twilio/CONTRACT.md).

Unauthenticated by necessity, like every provider callback: ``X-Twilio-Signature``
over the exact URL Twilio requested (§6) is what makes them safe, and the
TwiML / gather URLs also carry our own HMAC over the call they name.

*   ``POST /v1/webhooks/voice/twilio/twiml``  — the call's instructions (TwiML).
*   ``POST /v1/webhooks/voice/twilio/gather`` — a key press (TwiML reply).
*   ``POST /v1/webhooks/voice/twilio/status`` — progress events (204).

The URL is rebuilt from ``PUBLIC_BASE_URL`` + the path + the raw query string,
because ecomsbd made that URL itself; behind the proxy ``request.url`` would
carry the internal scheme and host.
"""

from __future__ import annotations

from urllib.parse import parse_qsl

from fastapi import APIRouter, Request, Response

from app.confirmations.calls import CALLBACK_MAX_BYTES
from app.core.config import get_settings
from app.voice import twilio_flow
from app.voice.twilio import empty_twiml

router = APIRouter(prefix="/webhooks/voice/twilio", tags=["webhooks"])

_TWIML = "text/xml"


def _signed_url(request: Request) -> str:
    query = request.scope.get("query_string", b"").decode("latin-1")
    base = get_settings().public_base_url.rstrip("/")
    return f"{base}{request.url.path}" + (f"?{query}" if query else "")


def _headers(request: Request) -> dict[str, str]:
    return {key.lower(): value for key, value in request.headers.items()}


def _query(request: Request) -> dict[str, str]:
    query = request.scope.get("query_string", b"").decode("latin-1")
    return dict(parse_qsl(query, keep_blank_values=True))


async def _body(request: Request) -> bytes | None:
    body = await request.body()
    return None if len(body) > CALLBACK_MAX_BYTES else body


@router.post("/twiml", include_in_schema=False)
async def twilio_twiml(request: Request) -> Response:
    body = await _body(request)
    if body is None:
        return Response(empty_twiml(), status_code=413, media_type=_TWIML)
    reply = await twilio_flow.twiml_reply(
        _headers(request), body, url=_signed_url(request), query=_query(request)
    )
    return Response(reply.body, status_code=reply.status_code, media_type=_TWIML)


@router.post("/gather", include_in_schema=False)
async def twilio_gather(request: Request) -> Response:
    body = await _body(request)
    if body is None:
        return Response(empty_twiml(), status_code=413, media_type=_TWIML)
    reply = await twilio_flow.gather_reply(
        _headers(request), body, url=_signed_url(request), query=_query(request)
    )
    return Response(reply.body, status_code=reply.status_code, media_type=_TWIML)


@router.post("/status", include_in_schema=False)
async def twilio_status(request: Request) -> Response:
    body = await _body(request)
    if body is None:
        return Response(status_code=413)
    status_code = await twilio_flow.status_reply(_headers(request), body, url=_signed_url(request))
    return Response(status_code=status_code)


__all__ = ["router"]
